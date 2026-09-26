import numpy as np

from backend.pipeline.spill_detection.quality import assess_detection_quality, accepted_features


def _feature(area_m2: float) -> dict:
    return {"area_m2": area_m2, "confidence": 0.9}


def test_broad_fragmented_model_output_is_rejected_from_stage2_handoff():
    valid = np.ones((100, 100), dtype=bool)
    mask = np.zeros((100, 100), dtype=bool)
    mask[:10, :] = True  # 10% of the observed scene, far beyond a compact slick
    features = [_feature(100_000.0) for _ in range(11)]

    quality = assess_detection_quality(features, mask, valid, np.full((100, 100, 2), -20.0))

    assert quality["status"] == "low_confidence"
    assert "fragmented_output" in quality["reasons"]
    assert "broad_output" in quality["reasons"]
    assert accepted_features(features, quality) == []


def test_compact_output_remains_available_for_attribution():
    valid = np.ones((100, 100), dtype=bool)
    mask = np.zeros((100, 100), dtype=bool)
    mask[40:45, 40:45] = True
    features = [_feature(25_000.0)]

    quality = assess_detection_quality(features, mask, valid, np.full((100, 100, 2), -20.0))

    assert quality["status"] == "ok"
    assert accepted_features(features, quality) == features


def test_vh_floor_saturation_is_reported_as_low_confidence():
    valid = np.ones((10, 10), dtype=bool)
    mask = np.zeros((10, 10), dtype=bool)
    mask[2:4, 2:4] = True
    image = np.full((10, 10, 2), -20.0)
    image[..., 1] = -100.0

    quality = assess_detection_quality([_feature(4_000.0)], mask, valid, image)

    assert quality["status"] == "low_confidence"
    assert "vh_floor_saturation" in quality["reasons"]


def test_no_data_and_padding_get_neutral_sea_not_the_oil_dark_floor():
    # A flat -35 dB fill looks like a giant slick to the model; every real-scene
    # false positive sat on that fill boundary. Fill must be per-band typical sea.
    from backend.pipeline.spill_detection.tiling import neutral_fill, tile_scene

    image = np.empty((5, 5, 2), dtype=np.float32)
    image[..., 0], image[..., 1] = -14.0, -30.0
    image[0, 0, 0] = -20.0  # one dark valid pixel must survive untouched
    image[3:, 3:, :] = np.nan  # outside the swath / land
    image[1, 4, 1] = np.nan  # a pixel missing in only one band is invalid too

    filled, fill = neutral_fill(image, floor=-35.0)
    assert np.allclose(fill, [-14.0, -30.0])
    assert not np.isnan(filled).any()
    assert np.all(filled[3:, 3:] == fill) and np.all(filled[1, 4] == fill)
    assert filled[0, 0, 0] == -20.0

    tiles, padded_shape = tile_scene(filled, tile_size=4, overlap=1, pad_value=fill)
    assert padded_shape == (7, 7)
    padded = np.full(padded_shape + (2,), np.nan, dtype=np.float32)
    for tile in tiles:
        padded[tile.y : tile.y + 4, tile.x : tile.x + 4] = tile.array
    assert np.all(padded[5:, :] == fill) and np.all(padded[:, 5:] == fill)
    assert (padded <= -35.0).sum() == 0


def test_neutral_fill_falls_back_to_floor_when_nothing_is_valid():
    from backend.pipeline.spill_detection.tiling import neutral_fill

    filled, fill = neutral_fill(np.full((3, 3, 2), np.nan, dtype=np.float32), floor=-35.0)
    assert np.all(fill == -35.0) and np.all(filled == -35.0)
