import numpy as np
import pandas as pd
import pytest

from backend.pipeline.attribution import metocean
from backend.pipeline.forecast.config import ForecastConfig
from backend.pipeline.forecast.seed import Mixture
from backend.pipeline.forecast.simulate import run_forward


T = pd.Timestamp("2025-03-01T06:00Z")


def test_run_forward_lands_on_every_horizon_frame():
    cfg = ForecastConfig(horizons_h=(20, 44), horizontal_diffusivity=0.0)
    n = 20
    mixture = Mixture(
        lon=np.full(n, 71.0),
        lat=np.full(n, 19.0),
        wind_drift_factor=np.full(n, 0.03),
        component=np.full(n, 111),
        weight=np.full(n, 1.0 / n),
    )

    result = run_forward(mixture, metocean.constant_readers((0.3, 0.0), (5.0, 0.0)), T, cfg)

    assert set(result) == {20, 44}
    for hours in (20, 44):
        assert len(result[hours]["lon"]) == n
        assert not np.isnan(result[hours]["lon"]).any()
    assert result[44]["lon"].mean() > result[20]["lon"].mean() > 71.0


def test_run_forward_empty_mixture():
    cfg = ForecastConfig(horizons_h=(24, 48))
    empty = Mixture(*(np.empty(0) for _ in range(5)))

    result = run_forward(empty, metocean.constant_readers(), T, cfg)

    assert all(len(result[h]["lon"]) == 0 for h in (24, 48))


def test_horizons_must_be_multiples_of_time_step():
    cfg = ForecastConfig(horizons_h=(25.1, 48), time_step_min=15)
    n = 5
    mixture = Mixture(
        np.full(n, 71.0),
        np.full(n, 19.0),
        np.full(n, 0.03),
        np.full(n, 111),
        np.full(n, 1 / n),
    )

    with pytest.raises(ValueError, match="multiple of time_step_min"):
        run_forward(mixture, metocean.constant_readers(), T, cfg)


def test_horizons_must_be_positive():
    cfg = ForecastConfig(horizons_h=(0, 24))
    mixture = Mixture(
        np.array([71.0]), np.array([19.0]), np.array([0.03]), np.array([111]), np.array([1.0])
    )

    with pytest.raises(ValueError, match="positive"):
        run_forward(mixture, metocean.constant_readers(), T, cfg)
