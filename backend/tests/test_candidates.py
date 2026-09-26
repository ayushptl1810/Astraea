import numpy as np
import pandas as pd

from backend.pipeline.attribution import candidates
from backend.pipeline.attribution.config import Config


T = pd.Timestamp("2025-03-01T12:00Z")


def _track():
    times = pd.date_range("2025-03-01T00:00Z", "2025-03-01T12:00Z", freq="10min")
    return pd.DataFrame(
        {
            "MMSI": 1,
            "BaseDateTime": times,
            "LON": np.linspace(71.0, 72.0, len(times)),
            "LAT": 19.0,
        }
    )


def test_generate_only_windows_inside_track_and_within_reach():
    cfg = Config(max_age_h=24)
    cands = candidates.generate({1: _track()}, T, 71.5, 19.0, 500.0, cfg)
    assert cands
    assert [candidate.cid for candidate in cands] == list(range(len(cands)))
    assert all(candidate.t0 >= pd.Timestamp("2025-03-01T00:00Z") and candidate.t1 <= T for candidate in cands)
    six = pd.Timestamp("2025-03-01T06:00Z")
    assert all(abs(candidate.t0 + (candidate.t1 - candidate.t0) / 2 - six) <= pd.Timedelta(hours=2) for candidate in cands)


def test_generate_empty_when_nothing_can_reach():
    assert candidates.generate({1: _track()}, T, 75.0, 19.0, 500.0, Config(max_age_h=24)) == []


def test_make_seeds_snaps_to_step_grid_and_follows_track():
    cfg = Config(time_step_min=15)
    candidate = candidates.Candidate(0, 1, pd.Timestamp("2025-03-01T06:00Z"), pd.Timestamp("2025-03-01T06:30Z"))
    seeds = candidates.make_seeds([candidate], {1: _track()}, T, 40, cfg, np.random.default_rng(0))
    assert len(seeds.lon) == 40 and (seeds.cid == 0).all()
    assert np.all(seeds.age_s % 900 == 0) and seeds.age_s.min() >= 900
    assert 71.45 < seeds.lon.min() and seeds.lon.max() < 71.55
    assert ((seeds.wind_drift_factor >= cfg.wind_drift_min) & (seeds.wind_drift_factor <= cfg.wind_drift_max)).all()


def test_make_seeds_empty_input():
    seeds = candidates.make_seeds([], {}, T, 10, Config(), np.random.default_rng(0))
    assert len(seeds.lon) == 0
