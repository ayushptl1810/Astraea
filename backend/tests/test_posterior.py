from backend.pipeline.attribution import posterior
from backend.pipeline.attribution.config import Config


def _f(**flags):
    return {"ais_gap": 0.0, "speed_drop": 0.0, "course_dev": 0.0, "type": 0.0, **flags}


def test_many_irrelevant_vessels_do_not_dilute_null():
    best = {mmsi: {"fit": 0.0} for mmsi in range(50)}
    _, null_posterior = posterior.rank(best, {mmsi: _f() for mmsi in best}, Config())
    assert null_posterior > 0.8


def test_good_fit_with_behaviour_flags_wins():
    best = {mmsi: {"fit": 0.05} for mmsi in range(30)}
    best[7] = {"fit": 0.7}
    features = {mmsi: _f() for mmsi in best}
    features[7] = _f(ais_gap=1.0, speed_drop=1.0)
    ranking, null_posterior = posterior.rank(best, features, Config())
    assert ranking[0]["mmsi"] == 7 and ranking[0]["posterior"] > 0.8
    assert abs(sum(item["posterior"] for item in ranking) + null_posterior - 1) < 1e-9


def test_behaviour_alone_cannot_make_a_suspect():
    ranking, null_posterior = posterior.rank(
        {1: {"fit": 0.0}},
        {1: _f(ais_gap=1.0, speed_drop=1.0, course_dev=1.0, type=1.0)},
        Config(),
    )
    assert ranking[0]["prior_logodds"] == 0.0 and null_posterior > 0.5


def test_no_vessels_means_null_certain():
    assert posterior.rank({}, {}, Config()) == ([], 1.0)


def test_crowd_of_perfect_fits_is_weak_evidence_in_dense_traffic():
    best = {mmsi: {"fit": 1.0} for mmsi in range(900)}
    features = {mmsi: _f() for mmsi in best}
    ranking, naive_null = posterior.rank(best, features, Config())
    _, honest_null = posterior.rank(best, features, Config(), chance_fit=1.0)
    assert naive_null < 0.01  # the old behaviour: confident that one of the crowd did it
    assert honest_null > 0.4 and max(item["posterior"] for item in ranking) < 0.05


def test_unique_good_fit_still_wins_when_chance_fit_is_low():
    best = {mmsi: {"fit": 0.05} for mmsi in range(30)}
    best[7] = {"fit": 0.9}
    ranking, null_posterior = posterior.rank(best, {mmsi: _f() for mmsi in best}, Config(), chance_fit=0.1)
    assert ranking[0]["mmsi"] == 7 and ranking[0]["posterior"] > 0.8 and null_posterior < 0.2


def _chance_fit(centres, spread_deg=0.01):
    import numpy as np
    from shapely.geometry import box

    from backend.pipeline.attribution.pipeline import _chance_fit as chance_fit

    rng = np.random.default_rng(0)
    slick = box(-118.002, 33.598, -117.998, 33.602)
    footprint = box(-118.5, 33.1, -117.5, 34.1)
    lon = np.concatenate([c[0] + rng.normal(0, spread_deg, 20) for c in centres])
    lat = np.concatenate([c[1] + rng.normal(0, spread_deg, 20) for c in centres])
    bounds = np.arange(0, 20 * len(centres) + 1, 20)
    return chance_fit(slick, footprint, bounds, len(centres), lon, lat, Config(seed=0))


def test_chance_fit_is_high_when_traffic_covers_the_scene():
    import numpy as np

    rng = np.random.default_rng(1)
    centres = [(-118 + rng.uniform(-0.2, 0.2), 33.6 + rng.uniform(-0.2, 0.2)) for _ in range(1500)]
    assert _chance_fit(centres) > 0.5


def test_chance_fit_is_zero_when_traffic_is_far_from_every_displaced_slick():
    assert _chance_fit([(-118.4, 33.2)] * 5) == 0.0
