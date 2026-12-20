import numpy as np

from backend.pipeline.spill_detection import darkspot


def _sea(shape=(600, 600), level_db=-20.0, seed=0):
    # multiplicative speckle in linear power (ENL ~4, like GRD), then back to dB
    rng = np.random.default_rng(seed)
    lin = 10 ** (level_db / 10) * rng.gamma(4.0, 1 / 4.0, size=shape)
    return 10 * np.log10(lin)


def test_sharp_slick_accepted_soft_lowwind_patch_and_coastal_lee_rejected():
    vv = _sea()
    valid = np.ones(vv.shape, bool)
    # a long, thin, sharp-edged slick: 7 dB of damping (mineral oil range)
    vv[290:305, 60:420] -= 7.0
    # a broad low-wind patch: up to 5 dB darker but fading out gradually
    yy, xx = np.mgrid[:600, :600]
    vv -= 5.0 * np.exp(-(((yy - 470) / 60.0) ** 2 + ((xx - 470) / 60.0) ** 2))
    # land in the top-right corner with a dark sheltered strip along its edge
    valid[:120, 480:] = False
    vv[:130, 465:480] -= 7.0

    mask, candidates = darkspot.detect(vv, valid, res_m=20.0)

    accepted = [c for c in candidates if c["accepted"]]
    assert len(accepted) == 1
    assert mask[290:305, 100:400].mean() > 0.7  # the slick
    assert mask[440:500, 440:500].mean() < 0.05  # the low-wind patch
    assert not mask[:130, 465:480].any()  # the coastal lee strip
    reasons = {r for c in candidates if not c["accepted"] for r in c["rejected_because"]}
    assert "touches_no_data" in reasons


def test_calm_harbour_behind_land_is_rejected_but_identical_open_water_slick_is_kept():
    vv = _sea(shape=(700, 700), seed=3)
    valid = np.ones(vv.shape, bool)
    valid[:200, :] = False  # land along the whole top edge, ~4 km of it
    vv[250:262, 200:420] -= 7.0  # dark sharp blob 1 km below the land: a sheltered harbour basin
    vv[600:612, 200:420] -= 7.0  # identical blob in open water, 8 km from land

    mask, candidates = darkspot.detect(vv, valid, res_m=20.0)

    assert mask[600:612, 220:400].mean() > 0.7
    assert not mask[250:262, 200:420].any()
    sheltered = [c for c in candidates if "sheltered_by_land" in c["rejected_because"]]
    assert sheltered and all(c["shelter_frac"] > darkspot.MAX_SHELTER_FRAC for c in sheltered)
    open_water = [c for c in candidates if c["accepted"]]
    assert open_water and all(c["shelter_frac"] == 0.0 for c in open_water)


def test_plain_sea_gives_nothing():
    vv = _sea(seed=1)
    mask, candidates = darkspot.detect(vv, np.ones(vv.shape, bool), res_m=20.0)
    assert not mask.any() and not [c for c in candidates if c["accepted"]]


def test_features_report_measurements_not_a_fake_probability():
    from rasterio.crs import CRS
    from rasterio.transform import from_origin

    vv = _sea()
    vv[290:305, 60:420] -= 7.0
    valid = np.ones(vv.shape, bool)
    mask, candidates = darkspot.detect(vv, valid, res_m=20.0)
    features = darkspot.features(mask, candidates, from_origin(500000, 5100000, 20, 20), CRS.from_epsg(32630))

    assert len(features) >= 1
    props = features[0]
    assert props["detector"] == "darkspot" and "confidence" not in props
    assert props["contrast_db"] >= darkspot.MIN_CONTRAST_DB
    assert 1.0 < sum(f["area_m2"] for f in features) / 1e6 < 4.0  # 15x360 px at 20 m = 2.16 km2
