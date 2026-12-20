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


def cf_waves(ds: xr.Dataset) -> xr.Dataset:
    """Normalize ERA5 ``swh`` to a stable CF-labelled wave dataset.

    ERA5's combined wind-wave and swell variable is exposed by CDS/eccodes as
    ``swh``.  It is kept under that source name so the cached file remains
    faithful to the download, while the CF standard name makes its meaning
    explicit to downstream response code.
    """
    if "valid_time" in ds.coords:
        ds = ds.rename({"valid_time": "time"})
    ds = ds.drop_vars([variable for variable in ("number", "expver") if variable in ds.variables])
    if "swh" not in ds:
        raise ValueError("ERA5 wave dataset does not contain the expected swh variable")
    ds["swh"].attrs["standard_name"] = "sea_surface_wave_significant_height"
    ds["swh"].attrs.setdefault("units", "m")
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


CMEMS_WAVE_DATASET = "cmems_mod_glo_wav_my_0.2deg_PT3H-i"


def fetch_waves(bbox, t_start, t_end, path) -> str:
    """Significant wave height cached as ``swh``: ERA5 first, CMEMS wave reanalysis if CDS fails.

    CDS queues can reject or stall; the CMEMS reanalysis (VHM0) is an independent source
    of the same quantity, so a CDS outage does not blank the sea state.
    """
    if os.path.exists(path):
        return path
    try:
        return _fetch_waves_era5(bbox, t_start, t_end, path)
    except Exception:
        return _fetch_waves_cmems(bbox, t_start, t_end, path)


def _fetch_waves_cmems(bbox, t_start, t_end, path) -> str:
    import copernicusmarine

    raw = path + ".cmems.nc"
    pad = pd.Timedelta(hours=6)
    copernicusmarine.subset(
        dataset_id=CMEMS_WAVE_DATASET,
        variables=["VHM0"],
        minimum_longitude=bbox[0],
        maximum_longitude=bbox[2],
        minimum_latitude=bbox[1],
        maximum_latitude=bbox[3],
        start_datetime=(t_start - pad).strftime("%Y-%m-%dT%H:%M:%S"),
        end_datetime=(t_end + pad).strftime("%Y-%m-%dT%H:%M:%S"),
        output_filename=os.path.basename(raw),
        output_directory=os.path.dirname(raw) or ".",
    )
    with xr.open_dataset(raw) as ds:
        out = ds.load().rename({"VHM0": "swh"})
    out["swh"].attrs.update(standard_name="sea_surface_wave_significant_height", units="m")
    out.to_netcdf(path)
    os.remove(raw)
    return path


def _fetch_waves_era5(bbox, t_start, t_end, path) -> str:
    import cdsapi

    days = pd.date_range(t_start.normalize(), t_end.normalize(), freq="D")
    raw = path + ".raw.nc"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    cdsapi.Client().retrieve(
        "reanalysis-era5-single-levels",
        {
            "product_type": ["reanalysis"],
            "variable": ["significant_height_of_combined_wind_waves_and_swell"],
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
        cf_waves(ds.load()).to_netcdf(path)
    os.remove(raw)
    return path


MAX_DRIFT_SPEED_MS = 0.6  # same bound Stage 2 uses for candidate reach


def drift_bounds(geometry, hours: float, max_speed_ms: float = MAX_DRIFT_SPEED_MS) -> tuple[float, float, float, float]:
    """Lon/lat box around ``geometry`` that the fastest plausible drift cannot leave in ``hours``.

    Metocean fetched for a smaller box stops particles dead at its edge (no current,
    no wind), which shows up as oil piling into a straight line.
    """
    import math

    min_lon, min_lat, max_lon, max_lat = geometry.bounds
    pad_lat = 1.2 * hours * 3600 * max_speed_ms / 111_000 + 0.1
    pad_lon = pad_lat / math.cos(math.radians(0.5 * (min_lat + max_lat)))
    return (min_lon - pad_lon, min_lat - pad_lat, max_lon + pad_lon, max_lat + pad_lat)


def real_readers(bbox, t_start, t_end, cache_dir, incident_id) -> list:
    os.makedirs(cache_dir, exist_ok=True)
    current = fetch_currents(bbox, t_start, t_end, os.path.join(cache_dir, f"{incident_id}_cur.nc"))
    wind = fetch_wind(bbox, t_start, t_end, os.path.join(cache_dir, f"{incident_id}_wind.nc"))
    return [reader_netCDF_CF_generic.Reader(current), reader_netCDF_CF_generic.Reader(wind)]
