"""Stage 1 inference: raw-preprocessed SAR scene -> oil mask + geometry + confidence.

Expects `input_path` to already be a 2-band (VV, VH) Sigma0-dB GeoTIFF — the same
convention the training tiles used. Run `preprocessing.py` first to turn a raw
Sentinel-1 .SAFE product into that form (calibration, geocoding, speckle filter,
land mask); it's a separate CLI step, not chained in here automatically.
"""

import argparse
import json
import sys
from datetime import datetime, timezone

import numpy as np
import rasterio
import torch

from spill_detection.geometry import extract_features, footprint_wgs84
from spill_detection.model import load_model
from spill_detection.package import build_output
from spill_detection.postprocess import clean_mask
from spill_detection.quality import accepted_features, assess_detection_quality
from spill_detection.stitching import stitch_tiles
from spill_detection.tiling import tile_scene


def run(input_path: str, output_path: str, device: str = "cpu", detection_time: str | None = None) -> None:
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
            "WARNING: input has no CRS — geometry.py's area_m2/centroid_lat/lon will be "
            "meaningless. Real georeferencing needs preprocessing.py (not built yet).",
            file=sys.stderr,
        )

    loaded = load_model(device)
    # preprocessing.py's land/no-coverage mask writes NaN — left as-is, NaN propagates
    # through tiling -> model -> stitch_tiles' overlap blend and silently poisons real
    # detections near any land/no-coverage boundary (prob_map > threshold is always
    # False for NaN, so it fails quiet, not loud). Fill for model input, then re-null
    # afterward so masked regions can never produce a "detection" either way.
    valid = ~np.isnan(img).any(axis=2)
    img_filled = np.nan_to_num(img, nan=loaded.db_min)
    tiles, padded_shape = tile_scene(img_filled, tile_size=loaded.tile_size, pad_value=loaded.db_min)

    tile_probs = []
    with torch.no_grad():
        for tile in tiles:
            norm = loaded.normalize(tile.array)
            x = torch.from_numpy(norm.transpose(2, 0, 1)).unsqueeze(0).float().to(device)
            prob = torch.sigmoid(loaded.model(x))[0].permute(1, 2, 0).cpu().numpy()
            tile_probs.append((tile, prob))

    prob_map = stitch_tiles(tile_probs, padded_shape, loaded.tile_size)[: img.shape[0], : img.shape[1]]
    prob_map = np.where(valid, prob_map, 0.0)
    mask = clean_mask(prob_map)
    features = extract_features(mask, prob_map, transform, crs)
    quality = assess_detection_quality(features, mask, valid, img, db_min=loaded.db_min)
    output_features = accepted_features(features, quality)
    footprint = footprint_wgs84(valid, transform, crs)
    output = build_output(
        output_features,
        acquired,
        source=input_path,
        scene_footprint=footprint,
        quality=quality,
    )

    with open(output_path, "w") as f:
        json.dump(output, f, indent=2)
    print(f"{len(output_features)} feature(s) -> {output_path} (quality={quality['status']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input_path", help="2-band Sigma0-dB VV/VH GeoTIFF")
    parser.add_argument("output_path", help="GeoJSON output path")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--detection-time", help="ISO UTC SAR acquisition time; overrides the GeoTIFF tag")
    args = parser.parse_args()
    run(args.input_path, args.output_path, args.device, args.detection_time)
