"""OpenDrift readers backed by constants or cached CMEMS/ERA5 NetCDF files."""

import os

import pandas as pd
import xarray as xr
from opendrift.readers import reader_constant, reader_netCDF_CF_generic

CMEMS_DATASET = "cmems_mod_glo_phy_my_0.083deg_P1D-m"


def constant_readers(current=(0.0, 0.0), wind=(0.0, 0.0)) -> list:
    return [
        reader_constant.Reader(
            {
                "x_sea_water_velocity": current[0],
                "y_sea_water_velocity": current[1],
                "x_wind": wind[0],
                "y_wind": wind[1],
            }
        )
    ]


def cf_wind(ds: xr.Dataset) -> xr.Dataset:
    """Normalize the current CDS ERA5 NetCDF layout to OpenDrift CF names."""
    if "valid_time" in ds.coords:
        ds = ds.rename({"valid_time": "time"})
    ds = ds.drop_vars([variable for variable in ("number", "expver") if variable in ds.variables])
    ds["u10"].attrs["standard_name"] = "eastward_wind"
    ds["v10"].attrs["standard_name"] = "northward_wind"
    return ds


def fetch_currents(bbox, t_start, t_end, path, dataset_id=CMEMS_DATASET) -> str:
    if os.path.exists(path):
        return path
    import copernicusmarine

    pad = pd.Timedelta(days=1)
    copernicusmarine.subset(
        dataset_id=dataset_id,
        variables=["uo", "vo"],
        minimum_longitude=bbox[0],
        maximum_longitude=bbox[2],
        minimum_latitude=bbox[1],
        maximum_latitude=bbox[3],
        start_datetime=(t_start - pad).strftime("%Y-%m-%dT%H:%M:%S"),
        end_datetime=(t_end + pad).strftime("%Y-%m-%dT%H:%M:%S"),
        minimum_depth=0,
        maximum_depth=1,
        output_filename=os.path.basename(path),
        output_directory=os.path.dirname(path) or ".",
    )
    return path


def fetch_wind(bbox, t_start, t_end, path) -> str:
    if os.path.exists(path):
        return path
    import cdsapi

    days = pd.date_range(t_start.normalize(), t_end.normalize(), freq="D")
    raw = path + ".raw.nc"
    cdsapi.Client().retrieve(
        "reanalysis-era5-single-levels",
        {
            "product_type": ["reanalysis"],
            "variable": ["10m_u_component_of_wind", "10m_v_component_of_wind"],
            "year": sorted({f"{day.year}" for day in days}),
            "month": sorted({f"{day.month:02d}" for day in days}),
            "day": sorted({f"{day.day:02d}" for day in days}),
            "time": [f"{hour:02d}:00" for hour in range(24)],
            "area": [bbox[3], bbox[0], bbox[1], bbox[2]],
            "data_format": "netcdf",
            "download_format": "unarchived",
        },
        raw,
    )
    with xr.open_dataset(raw) as ds:
        cf_wind(ds.load()).to_netcdf(path)
    os.remove(raw)
    return path


def real_readers(bbox, t_start, t_end, cache_dir, incident_id) -> list:
    os.makedirs(cache_dir, exist_ok=True)
    current = fetch_currents(bbox, t_start, t_end, os.path.join(cache_dir, f"{incident_id}_cur.nc"))
    wind = fetch_wind(bbox, t_start, t_end, os.path.join(cache_dir, f"{incident_id}_wind.nc"))
    return [reader_netCDF_CF_generic.Reader(current), reader_netCDF_CF_generic.Reader(wind)]
