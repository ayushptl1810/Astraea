"""Stage 1 detection: preprocessed SAR scene -> slick polygons + measurements.

Expects `input_path` to be a 2-band (VV, VH) Sigma0-dB GeoTIFF from `preprocessing.py`
— ideally its area-of-interest mode (native resolution, full noise model, land and
border masked). Two detectors:

- ``darkspot`` (default): classical dark-spot detection with physical acceptance rules;
  see darkspot.py for why it replaced the U-Net on real scenes.
- ``unet``: the trained checkpoint. Kept for comparison; on real Sentinel-1 scenes it
  does not detect documented slicks and mostly emits a tile-centre prior.
"""

import argparse
import json
import math
import sys
from datetime import datetime, timezone

import numpy as np
import rasterio

from backend.pipeline.spill_detection.geometry import extract_features, footprint_wgs84
from backend.pipeline.spill_detection.package import build_output
from backend.pipeline.spill_detection.quality import accepted_features, assess_detection_quality

DB_FLOOR = -35.0


def _pixel_size_m(transform, crs) -> float:
    if crs is not None and crs.is_geographic:
        lat = transform.f + transform.e * 0.5  # rough scene latitude is enough for a pixel size
        return 0.5 * (abs(transform.a) * 111320 * math.cos(math.radians(lat)) + abs(transform.e) * 110540)
    return 0.5 * (abs(transform.a) + abs(transform.e))


def _detect_darkspot(img, valid, transform, crs):
    from backend.pipeline.spill_detection import darkspot, harbours

    exclude, harbour_filter = None, "disabled"
    if harbours.enabled():
        try:
            exclude, harbour_filter = harbours.zone_mask(valid.shape, transform, crs), "applied"
        except Exception as error:  # reported in quality, never silently skipped
            harbour_filter = f"unavailable: {type(error).__name__}: {error}"
    mask, candidates = darkspot.detect(img[..., 0], valid, _pixel_size_m(transform, crs), exclude)
    features = darkspot.features(mask, candidates, transform, crs)
    # a real slick in a ~40 km AOI can cover several % of it; the U-Net's 0.5% "broad
    # output" limit and VH-floor check guard against model failure modes, not this one
    quality = assess_detection_quality(
        features, mask, valid, img, db_min=DB_FLOOR, max_detection_fraction=0.05, max_vh_floor_fraction=1.01
    )
    rejected: dict[str, int] = {}
    for c in candidates:
        for reason in c["rejected_because"]:
            rejected[reason] = rejected.get(reason, 0) + 1
    quality.update(
        detector="darkspot",
        candidates_considered=len(candidates),
        candidates_rejected=rejected,
        harbour_filter=harbour_filter,
    )
    return mask, features, quality


def _detect_unet(img, valid, transform, crs, device):
    import torch

    from backend.pipeline.spill_detection.model import load_model
    from backend.pipeline.spill_detection.postprocess import clean_mask
    from backend.pipeline.spill_detection.stitching import stitch_tiles
    from backend.pipeline.spill_detection.tiling import neutral_fill, tile_scene

    loaded = load_model(device)
    # NaN (land / no coverage) and tile padding are filled with typical sea — never the
    # dB floor, which the model reads as oil — and re-nulled after prediction.
    img_filled, fill = neutral_fill(img, floor=loaded.db_min)
    tiles, padded_shape = tile_scene(img_filled, tile_size=loaded.tile_size, pad_value=fill)
    tile_probs = []
    with torch.no_grad():
        for tile in tiles:
            norm = loaded.normalize(tile.array)
            x = torch.from_numpy(norm.transpose(2, 0, 1)).unsqueeze(0).float().to(device)
            tile_probs.append((tile, torch.sigmoid(loaded.model(x))[0].permute(1, 2, 0).cpu().numpy()))
    prob_map = stitch_tiles(tile_probs, padded_shape, loaded.tile_size)[: img.shape[0], : img.shape[1]]
    prob_map = np.where(valid, prob_map, 0.0)
    mask = clean_mask(prob_map)
    features = extract_features(mask, prob_map, transform, crs)
    quality = assess_detection_quality(features, mask, valid, img, db_min=loaded.db_min)
    quality["detector"] = "unet"
    return mask, features, quality


def run(
    input_path: str,
    output_path: str,
    device: str = "cpu",
    detection_time: str | None = None,
    detector: str = "darkspot",
) -> None:
    with rasterio.open(input_path) as src:
        img = np.dstack([src.read(1), src.read(2)]).astype(np.float32)  # (H, W, 2) VV, VH
        transform, crs = src.transform, src.crs
        detection_time = detection_time or src.tags().get("ACQUISITION_START")

    if detection_time is None:
        sys.exit(
            "ERROR: input has no ACQUISITION_START tag (made by an older preprocessing.py?). "
            "Pass --detection-time e.g. 2017-08-10T02:47:14Z; Stage 2 needs the real SAR pass time."
        )
    acquired = datetime.fromisoformat(detection_time.replace("Z", "+00:00"))
    if acquired.tzinfo is None:
        acquired = acquired.replace(tzinfo=timezone.utc)

    if crs is None:
        print(
            "WARNING: input has no CRS — area_m2/centroid_lat/lon will be meaningless. "
            "Georeference the scene with preprocessing.py first.",
            file=sys.stderr,
        )

    valid = ~np.isnan(img).any(axis=2)
    if detector == "darkspot":
        _, features, quality = _detect_darkspot(img, valid, transform, crs)
    elif detector == "unet":
        _, features, quality = _detect_unet(img, valid, transform, crs, device)
    else:
        raise ValueError(f"unknown detector {detector!r}; use 'darkspot' or 'unet'")

    output_features = accepted_features(features, quality)
    output = build_output(
        output_features,
        acquired,
        source=input_path,
        scene_footprint=footprint_wgs84(valid, transform, crs),
        quality=quality,
    )
    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)
    print(f"{len(output_features)} feature(s) -> {output_path} (detector={detector}, quality={quality['status']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input_path", help="2-band Sigma0-dB VV/VH GeoTIFF")
    parser.add_argument("output_path", help="GeoJSON output path")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--detection-time", help="ISO UTC SAR acquisition time; overrides the GeoTIFF tag")
    parser.add_argument("--detector", choices=("darkspot", "unet"), default="darkspot")
    args = parser.parse_args()
    run(args.input_path, args.output_path, args.device, args.detection_time, args.detector)
