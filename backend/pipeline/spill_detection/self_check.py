"""Runnable sanity check for tiling/stitching/postprocess — no model or network needed.

python -m backend.pipeline.spill_detection.self_check
"""

import numpy as np
from rasterio.crs import CRS
from rasterio.transform import from_origin
from shapely.geometry import Point, shape

from backend.pipeline.spill_detection.geometry import footprint_wgs84
from backend.pipeline.spill_detection.postprocess import clean_mask
from backend.pipeline.spill_detection.preprocessing import acquisition_start
from backend.pipeline.spill_detection.stitching import stitch_tiles
from backend.pipeline.spill_detection.tiling import tile_scene


def check_tile_stitch_roundtrip() -> None:
    rng = np.random.default_rng(0)
    scene = rng.random((900, 700, 2)).astype(np.float32)
    tiles, padded_shape = tile_scene(scene, tile_size=256, overlap=32)

    # "prediction" = the tile's own first channel, reshaped to (256,256,1) — stitching a
    # known signal back should reconstruct the original within blending tolerance
    tile_probs = [(t, t.array[:, :, :1]) for t in tiles]
    stitched = stitch_tiles(tile_probs, padded_shape, tile_size=256)

    original_padded = np.pad(
        scene[:, :, 0], ((0, padded_shape[0] - scene.shape[0]), (0, padded_shape[1] - scene.shape[1]))
    )
    assert np.allclose(stitched, original_padded, atol=1e-4), "stitched reconstruction diverged from input"
    print("tile/stitch roundtrip OK")


def check_clean_mask_drops_small_blobs() -> None:
    prob = np.zeros((100, 100), dtype=np.float32)
    prob[10:40, 10:40] = 0.9  # a real 30x30 blob, keep
    prob[80:82, 80:82] = 0.9  # a 2x2 speckle blob, drop

    mask = clean_mask(prob, threshold=0.5, min_area_px=50)
    assert mask[20, 20], "large blob should survive"
    assert not mask[80, 80], "tiny speckle blob should be dropped"
    print("postprocess min-area filter OK")


def check_acquisition_start_from_product_name() -> None:
    name = "backend/data/scenes/S1A_IW_GRDH_1SDV_20170810T024714_20170810T024738_017855_01DEF7_F48C.SAFE"
    assert acquisition_start(name) == "2017-08-10T02:47:14+00:00"
    print("acquisition time parse OK")


def check_footprint_excludes_nodata() -> None:
    valid = np.ones((100, 100), dtype=bool)
    valid[:, 60:] = False
    transform = from_origin(71.0, 20.0, 0.01, 0.01)
    fp = shape(footprint_wgs84(valid, transform, CRS.from_epsg(4326)))
    assert fp.contains(Point(71.3, 19.5)), "observed area must be inside footprint"
    assert not fp.contains(Point(71.8, 19.5)), "no-data area must be outside footprint"
    print("scene footprint OK")


if __name__ == "__main__":
    check_tile_stitch_roundtrip()
    check_clean_mask_drops_small_blobs()
    check_acquisition_start_from_product_name()
    check_footprint_excludes_nodata()
    print("all self-checks passed")
