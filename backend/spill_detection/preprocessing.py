"""Raw Sentinel-1 GRD .SAFE product -> calibrated, geocoded, despeckled Sigma0-dB GeoTIFF.

Validated against a real product (S1A_IW_GRDH_1SDV_20170810T024714_..._F48C, the Kuwait
Al Khiran spill scene). GDAL's own Sentinel-1 calibration (`CALIBRATION=SIGMA0` open
option / `SENTINEL1_CALIB:SIGMA0:...` subdataset) turned out to be a silent no-op on
this GDAL build (3.12.4) — it returned the same raw digital-number array with or
without it, and the `SIGMA0`-named subdataset path fails outright ("Measurement bands
not found"). So calibration here is done manually from the calibration LUT XML that
ships inside every product (`annotation/calibration/calibration-*-<pol>-*.xml`), the
same `sigma0 = (DN^2 - noise) / sigmaNought^2` denoised-Sigma0 formula ESA's own docs
and SNAP use by default (the `noise-*-<pol>-*.xml` LUT, same file structure). First
pass skipped the noise subtraction — real-scene inference then produced near-zero
confidence everywhere despite the model validating at 0.85 F1 on Zenodo's held-out
split, because raw DN^2 and the noise floor sit at comparable magnitude in exactly the
low-backscatter regions oil slicks live in. With noise subtraction: Sigma0 dB roughly
[-38, +18] before, now correctly attributable to real backscatter, not noise floor.

Known simplifications:
  - Full native GRD resolution (~25000x16000px) is way more than a demo needs and
    blew past a laptop's RAM the first time this ran (several float64 full-scene
    arrays x 2 polarizations). `downsample_factor` reads the raw bands pre-decimated
    via GDAL (`out_shape`, decimated during the read itself, not after loading full
    res) — default 8x cuts each dimension by 8, ~64x less memory. Raise it back
    toward 1 only on a machine with real headroom.
  - No terrain correction (no DEM) — geocoding is GCP-based ellipsoid warping, same
    category of approximation as SNAP's "ellipsoid correction" mode, not full RTC.
  - Speckle filtering is a plain median filter, not adaptive Lee/Refined-Lee — cheap,
    known to over-smooth edges a bit.
"""

import argparse
from datetime import datetime, timezone
import glob
import os
import re

import numpy as np
import rasterio
from rasterio.control import GroundControlPoint
from rasterio.enums import Resampling
from rasterio.io import MemoryFile
from rasterio.vrt import WarpedVRT
from scipy.ndimage import median_filter

try:
    from global_land_mask import globe
except ImportError:  # optional — land masking is skipped if it's not installed
    globe = None

POLARIZATIONS = ("VV", "VH")
_CALIB_VECTOR_RE = re.compile(
    r"<line>(\d+)</line>\s*<pixel count=\"\d+\">([^<]+)</pixel>\s*"
    r"<sigmaNought count=\"\d+\">([^<]+)</sigmaNought>"
)
_NOISE_VECTOR_RE = re.compile(
    r"<line>(\d+)</line>\s*<pixel count=\"\d+\">([^<]+)</pixel>\s*"
    r"<noiseLut count=\"\d+\">([^<]+)</noiseLut>"
)
_NOISE_RANGE_VECTOR_RE = re.compile(
    r"<line>(\d+)</line>\s*<pixel count=\"\d+\">([^<]+)</pixel>\s*"
    r"<noiseRangeLut count=\"\d+\">([^<]+)</noiseRangeLut>"
)
_ACQ_RE = re.compile(r"_(\d{8}T\d{6})_\d{8}T\d{6}_")


def acquisition_start(safe_dir: str) -> str:
    """Return the ISO UTC start time embedded in a Sentinel-1 product name."""
    match = _ACQ_RE.search(os.path.basename(os.path.normpath(safe_dir)))
    if not match:
        raise ValueError(f"can't parse acquisition time from {safe_dir!r}")
    return datetime.strptime(match.group(1), "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).isoformat()


def _find_raw_subdataset(manifest_path: str, polarization: str) -> str:
    with rasterio.open(manifest_path) as src:
        subdatasets = src.subdatasets
    candidates = [sd for sd in subdatasets if polarization in sd.upper() and "AMPLITUDE" in sd.upper()]
    if not candidates:
        raise ValueError(f"no {polarization} subdataset found in {manifest_path}. Available: {subdatasets}")
    return candidates[0]


def _parse_vectors(matches: list[str], vector_re: re.Pattern, kind: str) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray]]:
    if not matches:
        raise ValueError(f"no {kind} XML found")
    vectors = vector_re.findall(open(matches[0]).read())
    if not vectors:
        raise ValueError(f"no {kind}Vector entries parsed from {matches[0]}")

    lines = np.array([int(v[0]) for v in vectors], dtype=np.float64)
    # each line can have its own pixel sampling (noise LUTs are ragged; calibration
    # LUTs happen to be uniform but this handles both without assuming so)
    pixel_lists = [np.array([float(x) for x in v[1].split()], dtype=np.float64) for v in vectors]
    value_lists = [np.array([float(x) for x in v[2].split()], dtype=np.float64) for v in vectors]
    return lines, pixel_lists, value_lists


def _sigma_nought_lut(safe_dir: str, polarization: str) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray]]:
    matches = glob.glob(os.path.join(safe_dir, "annotation", "calibration", f"calibration-*-{polarization.lower()}-*.xml"))
    return _parse_vectors(matches, _CALIB_VECTOR_RE, "calibration")


def _noise_lut(safe_dir: str, polarization: str) -> tuple[np.ndarray, list[np.ndarray], list[np.ndarray]]:
    matches = glob.glob(os.path.join(safe_dir, "annotation", "calibration", f"noise-*-{polarization.lower()}-*.xml"))
    try:
        return _parse_vectors(matches, _NOISE_VECTOR_RE, "noise")
    except ValueError:
        # ESA products use both the legacy noiseVector/noiseLut form and the
        # newer noiseRangeVector/noiseRangeLut form.  They carry the same LUT
        # information; only the XML element names differ.
        return _parse_vectors(matches, _NOISE_RANGE_VECTOR_RE, "noise")


def _interp_lut(
    lines: np.ndarray, pixel_lists: list[np.ndarray], value_lists: list[np.ndarray],
    shape: tuple[int, int], downsample_factor: int,
) -> np.ndarray:
    # shape is already decimated; the LUT is defined in original full-res line/pixel
    # coordinates, so map each decimated cell back to its approximate full-res position
    h, w = shape
    query_rows = np.arange(h) * downsample_factor
    query_cols = np.arange(w) * downsample_factor

    # stage 1: interpolate along the pixel (column) axis, per line — each line can
    # have its own pixel sampling, so this can't be a single vectorized 2D op
    per_line = np.empty((len(lines), w))
    for i in range(len(lines)):
        per_line[i] = np.interp(query_cols, pixel_lists[i], value_lists[i])

    # stage 2: interpolate along the line (row) axis, vectorized across all columns
    idx_hi = np.clip(np.searchsorted(lines, query_rows), 1, len(lines) - 1)
    idx_lo = idx_hi - 1
    frac = np.clip((query_rows - lines[idx_lo]) / (lines[idx_hi] - lines[idx_lo]), 0.0, 1.0)
    return per_line[idx_lo] * (1 - frac)[:, None] + per_line[idx_hi] * frac[:, None]


def _calibrated_sigma0_linear(dn: np.ndarray, safe_dir: str, polarization: str, downsample_factor: int) -> np.ndarray:
    sigma_nought = _interp_lut(*_sigma_nought_lut(safe_dir, polarization), dn.shape, downsample_factor)
    noise = _interp_lut(*_noise_lut(safe_dir, polarization), dn.shape, downsample_factor)

    # ESA's denoised-Sigma0 formula (what SNAP applies by default) — without this, low-
    # backscatter regions (exactly where oil slicks show up) are dominated by the
    # sensor's own noise floor rather than real signal, since raw DN^2 and the noise
    # LUT sit at comparable magnitude there. Confirmed missing: real-scene inference
    # produced near-zero confidence everywhere despite a validated (0.85 F1) model.
    dn_power = dn.astype(np.float64) ** 2
    denoised_power = np.clip(dn_power - noise, 0.0, None)
    return denoised_power / (sigma_nought**2)


def _geocode(sigma0_linear: np.ndarray, gcps: list[GroundControlPoint], gcp_crs, target_crs: str) -> tuple[np.ndarray, "Affine", np.ndarray]:
    height, width = sigma0_linear.shape
    with MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff", height=height, width=width, count=1,
            dtype="float32", gcps=gcps, crs=gcp_crs, nodata=0.0,
        ) as mem_ds:
            mem_ds.write(sigma0_linear.astype(np.float32), 1)
        with memfile.open() as mem_ds:
            with WarpedVRT(mem_ds, src_crs=gcp_crs, crs=target_crs, resampling=Resampling.bilinear) as vrt:
                # the geocoded canvas is rectangular but the satellite swath is a
                # rotated strip, so corners outside actual coverage get warp-filled
                # with 0 — read_masks() flags those so they don't masquerade as real
                # (extremely dark) sigma0 readings once converted to dB
                data = vrt.read(1)
                coverage = vrt.read_masks(1) > 0
                return data, vrt.transform, coverage


def _read_geocoded_sigma0(
    manifest_path: str, safe_dir: str, polarization: str, target_crs: str, downsample_factor: int
) -> tuple[np.ndarray, "Affine", np.ndarray]:
    subdataset = _find_raw_subdataset(manifest_path, polarization)
    with rasterio.open(subdataset) as src:
        out_shape = (src.height // downsample_factor, src.width // downsample_factor)
        dn = src.read(1, out_shape=out_shape, resampling=Resampling.average)
        gcps, gcp_crs = src.get_gcps()

    # GCPs are in full-res row/col; scale them to match the decimated raster's grid
    scaled_gcps = [
        GroundControlPoint(row=g.row / downsample_factor, col=g.col / downsample_factor, x=g.x, y=g.y, z=g.z)
        for g in gcps
    ]

    sigma0_linear = _calibrated_sigma0_linear(dn, safe_dir, polarization, downsample_factor)
    return _geocode(sigma0_linear, scaled_gcps, gcp_crs, target_crs)


def _land_mask(shape: tuple[int, int], transform, crs: str) -> np.ndarray | None:
    if globe is None or crs.upper() != "EPSG:4326":
        return None  # global_land_mask works in lat/lon; skip for other target CRS
    rows, cols = np.indices(shape)
    lon, lat = transform * (cols, rows)
    return globe.is_land(lat, lon)


def raw_to_sigma0_db(
    manifest_path: str, out_path: str, target_crs: str = "EPSG:4326", despeckle_size: int = 3, downsample_factor: int = 8
) -> None:
    safe_dir = os.path.dirname(manifest_path)
    bands = {}
    transform = None
    coverage = None
    for pol in POLARIZATIONS:
        sigma0_linear, transform, pol_coverage = _read_geocoded_sigma0(
            manifest_path, safe_dir, pol, target_crs, downsample_factor
        )
        sigma0_db = 10 * np.log10(np.clip(sigma0_linear, 1e-10, None))
        # ponytail: plain median filter, not adaptive Lee — see module docstring
        bands[pol] = median_filter(sigma0_db, size=despeckle_size)
        coverage = pol_coverage if coverage is None else (coverage & pol_coverage)

    invalid = ~coverage
    land = _land_mask(bands["VV"].shape, transform, target_crs)
    if land is not None:
        invalid = invalid | land
    for pol in POLARIZATIONS:
        bands[pol] = np.where(invalid, np.nan, bands[pol])

    height, width = bands["VV"].shape
    with rasterio.open(
        out_path, "w", driver="GTiff", height=height, width=width, count=2,
        dtype="float32", crs=target_crs, transform=transform, nodata=np.nan,
    ) as dst:
        dst.write(bands["VV"], 1)
        dst.write(bands["VH"], 2)
        # Stage 2 must simulate drift to the SAR pass time, not processing time.
        dst.update_tags(ACQUISITION_START=acquisition_start(safe_dir))
    print(f"wrote {out_path} ({width}x{height}, VV/VH Sigma0 dB, land-masked={land is not None})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest_path", help="path to manifest.safe inside the .SAFE directory")
    parser.add_argument("out_path", help="output 2-band Sigma0-dB GeoTIFF path")
    parser.add_argument("--target-crs", default="EPSG:4326")
    parser.add_argument("--downsample-factor", type=int, default=8, help="read raw bands at 1/Nth resolution")
    args = parser.parse_args()
    raw_to_sigma0_db(args.manifest_path, args.out_path, args.target_crs, downsample_factor=args.downsample_factor)
