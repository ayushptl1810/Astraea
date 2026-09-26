import numpy as np
import pandas as pd
import xarray as xr
from opendrift.readers import reader_netCDF_CF_generic

from backend.pipeline.attribution import metocean


def test_constant_readers_provide_wind_and_current():
    (reader,) = metocean.constant_readers((0.3, 0.1), (5.0, 2.0))
    assert {"x_sea_water_velocity", "y_sea_water_velocity", "x_wind", "y_wind"} <= set(reader.variables)


def test_cf_wind_makes_new_cds_era5_readable_by_opendrift(tmp_path):
    times = pd.date_range("2025-03-01", periods=6, freq="h")
    shape = (6, 3, 3)
    ds = xr.Dataset(
        {
            "u10": (("valid_time", "latitude", "longitude"), np.full(shape, 5.0, np.float32)),
            "v10": (("valid_time", "latitude", "longitude"), np.zeros(shape, np.float32)),
        },
        coords={"valid_time": times, "latitude": [20.0, 19.0, 18.0], "longitude": [70.0, 71.0, 72.0], "number": 0},
    )
    path = tmp_path / "wind.nc"
    metocean.cf_wind(ds).to_netcdf(path)
    assert {"x_wind", "y_wind"} <= set(reader_netCDF_CF_generic.Reader(str(path)).variables)


def test_cf_waves_normalizes_cds_swh_dataset():
    ds = xr.Dataset(
        {
            "swh": (("valid_time", "latitude", "longitude"), np.full((1, 2, 2), 1.25, np.float32)),
        },
        coords={
            "valid_time": pd.date_range("2025-03-01", periods=1, freq="h"),
            "latitude": [20.0, 19.0],
            "longitude": [70.0, 71.0],
            "number": 0,
        },
    )
    normalized = metocean.cf_waves(ds)
    assert "time" in normalized.coords
    assert normalized["swh"].attrs["standard_name"] == "sea_surface_wave_significant_height"
    assert float(normalized["swh"].isel(time=0, latitude=0, longitude=0)) == 1.25


def test_fetch_skips_download_when_cached(tmp_path):
    path = tmp_path / "cur.nc"
    path.write_bytes(b"cached")
    timestamp = pd.Timestamp("2025-03-01T00:00Z")
    assert metocean.fetch_currents((70, 18, 72, 20), timestamp, timestamp, str(path)) == str(path)
    assert metocean.fetch_wind((70, 18, 72, 20), timestamp, timestamp, str(path)) == str(path)
    assert metocean.fetch_waves((70, 18, 72, 20), timestamp, timestamp, str(path)) == str(path)


def test_drift_bounds_cover_the_farthest_possible_drift():
    from shapely.geometry import box

    slick = box(-5.8, 46.0, -5.6, 46.1)
    min_lon, min_lat, max_lon, max_lat = metocean.drift_bounds(slick, hours=48, max_speed_ms=0.6)
    reach_km = 48 * 3600 * 0.6 / 1000  # 103.7 km
    assert (max_lat - 46.1) * 111 >= reach_km and (46.0 - min_lat) * 111 >= reach_km
    # longitude degrees are shorter at 46 N, so the pad in degrees must be wider
    assert (max_lon - -5.6) > (max_lat - 46.1)
    assert (max_lon - -5.6) * 111 * np.cos(np.radians(46.05)) >= reach_km


def test_drift_bounds_grow_with_the_horizon():
    from shapely.geometry import box

    slick = box(9.4, 43.2, 9.5, 43.3)
    short = metocean.drift_bounds(slick, hours=6)
    long = metocean.drift_bounds(slick, hours=48)
    assert long[0] < short[0] and long[2] > short[2]
