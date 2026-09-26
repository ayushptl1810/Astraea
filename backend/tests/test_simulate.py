import numpy as np
import pandas as pd

from backend.pipeline.attribution import metocean, simulate
from backend.pipeline.attribution.candidates import Seeds
from backend.pipeline.attribution.config import Config


T = pd.Timestamp("2025-03-01T06:00Z")


def test_batched_run_keeps_seed_order_and_matches_analytic_windage():
    seeds = Seeds(
        lon=np.array([71.0, 71.0]),
        lat=np.array([19.2, 19.0]),
        age_s=np.array([3 * 3600.0, 6 * 3600.0]),
        wind_drift_factor=np.array([0.03, 0.02]),
        cid=np.array([0, 1]),
    )
    readers = metocean.constant_readers((0.0, 0.0), (5.0, 0.0))
    lon, lat = simulate.run(seeds, readers, T, Config(horizontal_diffusivity=0.0))
    shift_m = np.array([0.03 * 5 * 3 * 3600, 0.02 * 5 * 6 * 3600])
    expected_dlon = shift_m / (111_320 * np.cos(np.radians([19.2, 19.0])))
    np.testing.assert_allclose(lon - 71.0, expected_dlon, rtol=0.02)
    np.testing.assert_allclose(lat, [19.2, 19.0], atol=1e-4)


def test_empty_seeds():
    empty = Seeds(*(np.empty(0) for _ in range(5)))
    lon, lat = simulate.run(empty, metocean.constant_readers(), T, Config())
    assert len(lon) == 0 and len(lat) == 0
