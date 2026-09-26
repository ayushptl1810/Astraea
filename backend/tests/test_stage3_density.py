import numpy as np
from shapely.geometry import Point, shape

from backend.pipeline.forecast.config import ForecastConfig
from backend.pipeline.forecast.density import DensityGrid


def test_grid_covers_all_components_not_just_the_largest():
    rng = np.random.default_rng(0)
    lon = np.concatenate([rng.normal(71.0, 0.005, 400), [71.5]])
    lat = np.concatenate([rng.normal(19.0, 0.005, 400), [19.0]])

    grid = DensityGrid(ForecastConfig(grid_m=500), lon, lat)
    col, row = grid.to_cell(np.array([71.5]), np.array([19.0]))

    assert 0 <= row[0] < grid.shape[0]
    assert 0 <= col[0] < grid.shape[1]


def test_accumulate_conserves_weight_and_contours_capture_target_mass():
    rng = np.random.default_rng(1)
    lon = rng.normal(71.0, 0.02, 5000)
    lat = rng.normal(19.0, 0.01, 5000)
    weight = np.full(5000, 1.0 / 5000)
    grid = DensityGrid(ForecastConfig(grid_m=500), lon, lat)

    accumulated = grid.accumulate(lon, lat, weight)
    contours = grid.contours(accumulated, (0.5, 0.9))
    poly50, poly90 = shape(contours["0.5"]), shape(contours["0.9"])

    assert np.isclose(accumulated.sum(), 1.0, atol=1e-9)
    assert poly50.area < poly90.area
    assert poly90.contains(poly50.centroid)
    assert poly50.contains(Point(71.0, 19.0))


def test_grounded_particles_still_counted_in_density():
    lon = np.array([71.0, 71.001])
    lat = np.array([19.0, 19.0])
    weight = np.array([0.3, 0.7])
    grid = DensityGrid(ForecastConfig(grid_m=250), lon, lat)

    accumulated = grid.accumulate(lon, lat, weight)

    assert np.isclose(accumulated.sum(), 1.0)


def test_empty_density_grid_rejects_empty_particle_extent():
    with np.testing.assert_raises_regex(ValueError, "at least one"):
        DensityGrid(ForecastConfig(), np.empty(0), np.empty(0))
