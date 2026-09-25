import numpy as np

from spill_detection.quality import assess_detection_quality, accepted_features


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


def test_tile_padding_uses_the_model_floor_when_requested():
    from spill_detection.tiling import tile_scene

    image = np.ones((5, 5, 2), dtype=np.float32)
    tiles, padded_shape = tile_scene(image, tile_size=4, overlap=1, pad_value=-35.0)

    assert padded_shape == (7, 7)
    padded = np.full(padded_shape + (2,), np.nan, dtype=np.float32)
    for tile in tiles:
        padded[tile.y : tile.y + 4, tile.x : tile.x + 4] = tile.array
    assert np.all(padded[5:, :, :] == -35.0)
    assert np.all(padded[:, 5:, :] == -35.0)
