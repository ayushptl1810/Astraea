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
