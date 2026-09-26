import numpy as np
import xarray as xr
from shapely.geometry import Point, box

from backend.pipeline.forecast import seed
from backend.pipeline.forecast.config import ForecastConfig


SLICK = box(71.0, 19.0, 71.02, 19.01)


def test_load_vessel_particles_reads_stage2_particles_file(tmp_path):
    path = tmp_path / "particles_at_detection.nc"
    xr.Dataset(
        {
            "lon": ("particle", [71.0, 71.01, 80.0]),
            "lat": ("particle", [19.0, 19.005, 13.0]),
            "wind_drift_factor": ("particle", [0.03, 0.025, 0.02]),
            "mmsi": ("particle", [111, 111, 222]),
            "weight": ("particle", [0.2, 0.2, 0.6]),
        }
    ).to_netcdf(path)

    loaded = seed.load_vessel_particles(str(path))

    assert set(loaded) == {111, 222}
    assert len(loaded[111]["lon"]) == 2
    assert len(loaded[222]["lon"]) == 1
    np.testing.assert_allclose(loaded[111]["lon"], [71.0, 71.01])


def test_load_vessel_particles_missing_file_returns_empty(tmp_path):
    assert seed.load_vessel_particles(str(tmp_path / "nope.nc")) == {}


def test_seed_null_stays_inside_slick_and_samples_windage_range():
    cfg = ForecastConfig(wind_drift_min=0.02, wind_drift_max=0.04)

    lon, lat, wind_drift = seed.seed_null(SLICK, 200, cfg, np.random.default_rng(0))

    assert len(lon) == len(lat) == len(wind_drift) == 200
    assert all(SLICK.contains(Point(x, y)) for x, y in zip(lon, lat))
    assert (wind_drift >= cfg.wind_drift_min).all()
    assert (wind_drift <= cfg.wind_drift_max).all()


def test_build_mixture_weights_sum_to_one_and_null_only_when_no_vessels():
    cfg = ForecastConfig()

    mixture = seed.build_mixture({}, {}, SLICK, 1.0, cfg, np.random.default_rng(0))

    assert np.isclose(mixture.weight.sum(), 1.0)
    assert (mixture.component == -1).all()
    assert len(mixture.lon) == cfg.n_particles_null


def test_build_mixture_blends_vessel_and_null_weight_without_renormalizing():
    cfg = ForecastConfig(n_particles_null=100)
    vessel_particles = {
        111: {
            "lon": np.full(10, 71.0),
            "lat": np.full(10, 19.0),
            "wind_drift_factor": np.full(10, 0.03),
        }
    }

    mixture = seed.build_mixture(
        vessel_particles, {111: 0.06}, SLICK, 0.94, cfg, np.random.default_rng(0)
    )

    assert np.isclose(mixture.weight[mixture.component == 111].sum(), 0.06)
    assert np.isclose(mixture.weight[mixture.component == -1].sum(), 0.94)
    assert np.isclose(mixture.weight.sum(), 1.0)


def test_build_mixture_rejects_invalid_null_weight():
    cfg = ForecastConfig(n_particles_null=10)

    with np.testing.assert_raises_regex(ValueError, "between 0 and 1"):
        seed.build_mixture({}, {}, SLICK, 1.1, cfg, np.random.default_rng(0))
