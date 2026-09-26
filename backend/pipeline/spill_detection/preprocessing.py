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
import rasterio.windows
from rasterio.vrt import WarpedVRT
from rasterio.warp import calculate_default_transform, reproject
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
    shape: tuple[int, int], downsample_factor: int, row0: int = 0, col0: int = 0,
) -> np.ndarray:
    # shape is already decimated (and may be a window starting at row0/col0); the LUT is
    # defined in full-res line/pixel coordinates, so map each cell back to that position
    h, w = shape
    query_rows = row0 + np.arange(h) * downsample_factor
    query_cols = col0 + np.arange(w) * downsample_factor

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


def _azimuth_noise(
    safe_dir: str, polarization: str, shape: tuple[int, int], downsample_factor: int, row0: int = 0, col0: int = 0,
) -> np.ndarray:
    """Azimuth scaling of the noise LUT (IPF >= 2.9 products); 1.0 where absent.

    Full ESA noise = range LUT x azimuth LUT, per sub-swath block. Ignoring it left the
    VH band sitting at the noise floor on real scenes.
    """
    h, w = shape
    rows = row0 + np.arange(h) * downsample_factor
    cols = col0 + np.arange(w) * downsample_factor
    out = np.ones(shape)
    matches = glob.glob(os.path.join(safe_dir, "annotation", "calibration", f"noise-*-{polarization.lower()}-*.xml"))
    if not matches:
        return out
    xml = open(matches[0]).read()
    for block in re.findall(r"<noiseAzimuthVector>(.*?)</noiseAzimuthVector>", xml, re.S):
        def field(tag):
            return re.search(f"<{tag}[^>]*>([^<]+)</{tag}>", block).group(1)

        a0, a1, r0, r1 = (int(field(t)) for t in ("firstAzimuthLine", "lastAzimuthLine", "firstRangeSample", "lastRangeSample"))
        lines = np.array(field("line").split(), float)
        lut = np.array(field("noiseAzimuthLut").split(), float)
        rsel, csel = (rows >= a0) & (rows <= a1), (cols >= r0) & (cols <= r1)
        out[np.ix_(rsel, csel)] = np.interp(rows[rsel], lines, lut)[:, None]
    return out


def _calibrated_sigma0_linear(
    dn: np.ndarray, safe_dir: str, polarization: str, downsample_factor: int, row0: int = 0, col0: int = 0,
) -> np.ndarray:
    args = (dn.shape, downsample_factor, row0, col0)
    sigma_nought = _interp_lut(*_sigma_nought_lut(safe_dir, polarization), *args)
    noise = _interp_lut(*_noise_lut(safe_dir, polarization), *args) * _azimuth_noise(safe_dir, polarization, *args)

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


def _land_mask(shape: tuple[int, int], transform, crs: str, step: int = 1) -> np.ndarray | None:
    """Land pixels (global_land_mask, ~1 km). ``step`` > 1 samples a coarse grid and
    upsamples — the mask's own resolution makes per-pixel lookups at 20 m pointless."""
    if globe is None:
        return None
    from pyproj import Transformer

    rows, cols = np.mgrid[0 : shape[0] : step, 0 : shape[1] : step]
    x, y = transform * (cols + 0.5, rows + 0.5)
    if str(crs).upper() == "EPSG:4326":
        lon, lat = x, y
    else:
        lon, lat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform(x, y)
    land = globe.is_land(lat, lon)
    return np.kron(land, np.ones((step, step), bool))[: shape[0], : shape[1]] if step > 1 else land


def utm_crs(longitude: float, latitude: float) -> str:
    return f"EPSG:{(32600 if latitude >= 0 else 32700) + int((longitude + 180) // 6) + 1}"


def aoi_to_sigma0_db(
    manifest_path: str, out_path: str, longitude: float, latitude: float,
    half_deg: float = 0.2, resolution_m: float = 20.0,
) -> None:
    """Area-of-interest mode: native-resolution window around a point -> local UTM grid.

    What real-scene detection needs (see darkspot.py): full resolution before any
    averaging, the complete range x azimuth noise model, GRD border noise (DN == 0)
    masked instead of turned into -100 dB "dark water", land masked, square metre
    pixels. No speckle filter: the detector smooths in linear power itself.
    """
    safe_dir = os.path.dirname(manifest_path)
    target = utm_crs(longitude, latitude)
    bands, transform, width, height = {}, None, None, None
    for pol in POLARIZATIONS:
        with rasterio.open(_find_raw_subdataset(manifest_path, pol)) as src:
            gcps, gcp_crs = src.get_gcps()
            near = [g for g in gcps if abs(g.x - longitude) <= half_deg * 1.5 and abs(g.y - latitude) <= half_deg * 1.5]
            if not near:
                raise ValueError(f"({longitude}, {latitude}) is not inside {os.path.basename(safe_dir)}")
            r0, r1 = int(min(g.row for g in near)), min(int(max(g.row for g in near)), src.height)
            c0, c1 = int(min(g.col for g in near)), min(int(max(g.col for g in near)), src.width)
            dn = src.read(1, window=rasterio.windows.Window(c0, r0, c1 - c0, r1 - r0)).astype(np.float64)
        linear = _calibrated_sigma0_linear(dn, safe_dir, pol, 1, row0=r0, col0=c0)
        linear[dn == 0] = np.nan  # border noise / no signal, not dark water
        local = [GroundControlPoint(row=g.row - r0, col=g.col - c0, x=g.x, y=g.y, z=g.z) for g in gcps]
        if transform is None:
            transform, width, height = calculate_default_transform(
                gcp_crs, target, dn.shape[1], dn.shape[0], gcps=local, resolution=resolution_m
            )
        dst = np.full((height, width), np.nan, np.float32)
        reproject(
            linear.astype(np.float32), dst, gcps=local, src_crs=gcp_crs, src_nodata=np.nan,
            dst_transform=transform, dst_crs=target, dst_nodata=np.nan, resampling=Resampling.average,
        )
        bands[pol] = 10 * np.log10(np.clip(dst, 1e-10, None))
        bands[pol][np.isnan(dst)] = np.nan

    land = _land_mask((height, width), transform, target, step=10)
    if land is not None:
        for pol in POLARIZATIONS:
            bands[pol][land] = np.nan
    with rasterio.open(
        out_path, "w", driver="GTiff", height=height, width=width, count=2, dtype="float32",
        crs=target, transform=transform, nodata=np.nan, compress="deflate",
    ) as dst_file:
        dst_file.write(bands["VV"].astype(np.float32), 1)
        dst_file.write(bands["VH"].astype(np.float32), 2)
        dst_file.update_tags(
            ACQUISITION_START=acquisition_start(safe_dir),
            PREPROCESSING=f"aoi lon={longitude} lat={latitude} half_deg={half_deg} res_m={resolution_m} noise=range*azimuth",
        )
    print(f"wrote {out_path} ({width}x{height} @ {resolution_m:g} m, {target}, land-masked={land is not None})")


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
    parser.add_argument("--aoi", nargs=2, type=float, metavar=("LON", "LAT"),
                        help="area-of-interest mode (recommended for detection): native-resolution window around this point")
    parser.add_argument("--half-deg", type=float, default=0.2, help="AOI half-width in degrees")
    parser.add_argument("--resolution", type=float, default=20.0, help="AOI output pixel size in metres")
    args = parser.parse_args()
    if args.aoi:
        aoi_to_sigma0_db(args.manifest_path, args.out_path, *args.aoi, half_deg=args.half_deg, resolution_m=args.resolution)
    else:
        raw_to_sigma0_db(args.manifest_path, args.out_path, args.target_crs, downsample_factor=args.downsample_factor)
