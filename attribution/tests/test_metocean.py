import numpy as np
import pandas as pd
import xarray as xr
from opendrift.readers import reader_netCDF_CF_generic

from attribution import metocean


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


def test_fetch_skips_download_when_cached(tmp_path):
    path = tmp_path / "cur.nc"
    path.write_bytes(b"cached")
    timestamp = pd.Timestamp("2025-03-01T00:00Z")
    assert metocean.fetch_currents((70, 18, 72, 20), timestamp, timestamp, str(path)) == str(path)
    assert metocean.fetch_wind((70, 18, 72, 20), timestamp, timestamp, str(path)) == str(path)
