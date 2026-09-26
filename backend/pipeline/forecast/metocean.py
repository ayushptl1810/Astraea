"""Operational forecast readers for Stage 3.

The wind source is NOAA's public NOMADS GFS 0.25-degree GRIB2 feed.  NOMADS
is a file/subsetting service rather than a key-authenticated JSON API, so this
module downloads only the 10-metre U/V wind fields over the incident region,
decodes them to a small CF-NetCDF cache, and hands that cache to OpenDrift's
existing NetCDF reader.
"""

from __future__ import annotations

import math
import os
import shutil
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import xarray as xr
from opendrift.readers import reader_netCDF_CF_generic

from backend.pipeline.attribution.metocean import fetch_currents


GFS_FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
CMEMS_FORECAST_DATASET = "cmems_mod_glo_phy_anfc_merged-uv_PT1H-i"
USER_AGENT = "SIH26-147-stage3-forecast/1.0"


def _utc(value) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def _netcdf_time(value) -> pd.Timestamp:
    """Return a timezone-naive UTC timestamp suitable for NetCDF datetime64."""

    return _utc(value).tz_localize(None)


def gfs_cycle_for(detection_time) -> pd.Timestamp:
    """Choose the completed GFS cycle immediately before the detection window.

    A cycle is deliberately kept one six-hour run behind the cycle containing
    ``detection_time``.  That avoids requesting an operational file before its
    post-cycle publication delay has elapsed while still leaving the forecast
    valid at detection time.
    """

    timestamp = _utc(detection_time)
    cycle_hour = (timestamp.hour // 6) * 6
    cycle = timestamp.normalize() + pd.Timedelta(hours=cycle_hour - 6)
    return cycle


def _forecast_hour(cycle: pd.Timestamp, valid_time: pd.Timestamp) -> int:
    elapsed = (_utc(valid_time) - _utc(cycle)).total_seconds() / 3600
    if elapsed < 0 or not math.isclose(elapsed, round(elapsed)):
        raise ValueError("GFS valid time must be an integer forecast hour after its cycle")
    return int(round(elapsed))


def gfs_filter_url(cycle, valid_time, bbox: tuple[float, float, float, float]) -> str:
    """Build a NOMADS GRIB-filter URL for regional 10-metre U/V winds."""

    cycle = _utc(cycle)
    valid_time = _utc(valid_time)
    if len(bbox) != 4:
        raise ValueError("bbox must be (min_lon, min_lat, max_lon, max_lat)")
    min_lon, min_lat, max_lon, max_lat = (float(value) for value in bbox)
    if not min_lon < max_lon or not min_lat < max_lat:
        raise ValueError("bbox must have increasing longitude and latitude bounds")

    forecast_hour = _forecast_hour(cycle, valid_time)
    filename = f"gfs.t{cycle.hour:02d}z.pgrb2.0p25.f{forecast_hour:03d}"
    directory = f"/gfs.{cycle:%Y%m%d}/{cycle:%H}/atmos"
    query = {
        "file": filename,
        "lev_10_m_above_ground": "on",
        "var_UGRD": "on",
        "var_VGRD": "on",
        "subregion": "",
        "leftlon": f"{min_lon:g}",
        "rightlon": f"{max_lon:g}",
        "toplat": f"{max_lat:g}",
        "bottomlat": f"{min_lat:g}",
        "dir": directory,
    }
    return f"{GFS_FILTER_URL}?{urlencode(query)}"


def gfs_valid_times(t_start, t_end, cycle) -> list[pd.Timestamp]:
    """Return 3-hour GFS frames bracketing a requested interval."""

    start = _utc(t_start)
    end = _utc(t_end)
    cycle = _utc(cycle)
    if end < start:
        raise ValueError("t_end must not precede t_start")
    if start < cycle:
        raise ValueError("GFS cycle must not follow the requested start time")

    start_hours = (start - cycle).total_seconds() / 3600
    end_hours = (end - cycle).total_seconds() / 3600
    first_step = math.floor(start_hours / 3)
    last_step = math.ceil(end_hours / 3)
    return [
        cycle + pd.Timedelta(hours=3 * step)
        for step in range(first_step, last_step + 1)
    ]


def _component_name(dataset: xr.Dataset, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in dataset.data_vars:
            return name
    raise ValueError(
        f"GFS dataset does not contain any of {candidates}; "
        f"found {tuple(dataset.data_vars)}"
    )


def _coordinate_name(dataset: xr.Dataset, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in dataset.coords:
            return name
    raise ValueError(
        f"GFS dataset does not contain any coordinate from {candidates}; "
        f"found {tuple(dataset.coords)}"
    )


def normalize_gfs_wind(dataset: xr.Dataset, valid_time) -> xr.Dataset:
    """Convert a decoded GFS frame into OpenDrift-compatible CF-NetCDF."""

    latitude = _coordinate_name(dataset, ("latitude", "lat"))
    longitude = _coordinate_name(dataset, ("longitude", "lon"))
    u_name = _component_name(dataset, ("u10", "10u", "ugrd", "u"))
    v_name = _component_name(dataset, ("v10", "10v", "vgrd", "v"))

    def frame(name: str) -> xr.DataArray:
        value = dataset[name]
        extra_dims = [dimension for dimension in value.dims if dimension not in {latitude, longitude}]
        if extra_dims:
            value = value.isel({dimension: 0 for dimension in extra_dims}, drop=True)
        return value.squeeze(drop=True).transpose(latitude, longitude)

    u = frame(u_name)
    v = frame(v_name)
    latitudes = np.asarray(dataset[latitude].values, dtype=float)
    longitudes = np.asarray(dataset[longitude].values, dtype=float)
    u_values = np.asarray(u.values, dtype=float)
    v_values = np.asarray(v.values, dtype=float)

    if latitudes[0] > latitudes[-1]:
        latitudes = latitudes[::-1]
        u_values = u_values[::-1, :]
        v_values = v_values[::-1, :]
    if longitudes[0] > longitudes[-1]:
        longitudes = longitudes[::-1]
        u_values = u_values[:, ::-1]
        v_values = v_values[:, ::-1]

    return xr.Dataset(
        {
            "x_wind": (
                ("time", "latitude", "longitude"),
                u_values[np.newaxis, ...],
                {"standard_name": "eastward_wind", "units": "m s-1"},
            ),
            "y_wind": (
                ("time", "latitude", "longitude"),
                v_values[np.newaxis, ...],
                {"standard_name": "northward_wind", "units": "m s-1"},
            ),
        },
        coords={
            "time": [_netcdf_time(valid_time)],
            "latitude": latitudes,
            "longitude": longitudes,
        },
        attrs={"Conventions": "CF-1.8", "source": "NOAA NOMADS GFS 0.25 degree"},
    )


def _decode_gfs(path: Path, valid_time: pd.Timestamp) -> xr.Dataset:
    try:
        import cfgrib  # noqa: F401  # imported for its xarray backend registration
    except ModuleNotFoundError as error:
        raise RuntimeError(
            "GFS GRIB2 decoding requires cfgrib and the eccodes library; "
            "install backend/requirements.txt"
        ) from error

    try:
        with xr.open_dataset(
            path,
            engine="cfgrib",
            backend_kwargs={
                "filter_by_keys": {"typeOfLevel": "heightAboveGround", "level": 10}
            },
        ) as dataset:
            return normalize_gfs_wind(dataset.load(), valid_time)
    except Exception as error:
        raise RuntimeError(f"could not decode GFS GRIB2 file {path}: {error}") from error


def _download(url: str, path: Path) -> None:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    partial = path.with_name(path.name + ".part")
    try:
        with urlopen(request, timeout=180) as response, partial.open("wb") as output:
            first_bytes = response.read(4)
            if first_bytes != b"GRIB":
                body = first_bytes + response.read(256)
                raise RuntimeError(
                    f"NOMADS returned a non-GRIB response for {url}: {body[:160]!r}"
                )
            output.write(first_bytes)
            shutil.copyfileobj(response, output)
        os.replace(partial, path)
    except Exception:
        if partial.exists():
            partial.unlink()
        raise


def fetch_gfs_wind(
    bbox: tuple[float, float, float, float],
    t_start,
    t_end,
    path: str,
    *,
    cycle=None,
    downloader: Callable[[str, Path], None] = _download,
    decoder: Callable[[Path, pd.Timestamp], xr.Dataset] = _decode_gfs,
    sleep_fn: Callable[[float], None] = time.sleep,
    request_interval_s: float = 10.0,
) -> str:
    """Download/cache and decode only the GFS frames needed by OpenDrift."""

    output_path = Path(path)
    if output_path.exists():
        return str(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cycle = gfs_cycle_for(t_start) if cycle is None else _utc(cycle)
    valid_times = gfs_valid_times(t_start, t_end, cycle)
    grib_dir = output_path.parent / f".{output_path.stem}_grib"
    grib_dir.mkdir(parents=True, exist_ok=True)
    decoded = []
    downloaded = False
    for valid_time in valid_times:
        forecast_hour = _forecast_hour(cycle, valid_time)
        grib_path = grib_dir / f"f{forecast_hour:03d}.grib2"
        if not grib_path.exists():
            if downloaded and request_interval_s > 0:
                sleep_fn(request_interval_s)
            downloader(gfs_filter_url(cycle, valid_time, bbox), grib_path)
            downloaded = True
        decoded.append(decoder(grib_path, valid_time))

    merged = xr.concat(decoded, dim="time").sortby("time")
    merged = merged.assign_coords(
        time=pd.DatetimeIndex(pd.to_datetime(merged.time.values, utc=True)).tz_localize(None)
    )
    partial = output_path.with_name(output_path.name + ".part")
    try:
        merged.to_netcdf(partial)
        os.replace(partial, output_path)
    except Exception:
        if partial.exists():
            partial.unlink()
        raise
    finally:
        for dataset in decoded:
            dataset.close()
        merged.close()
    return str(output_path)


def real_readers(bbox, t_start, t_end, cache_dir, incident_id) -> list:
    """Build CMEMS forecast-current + NOAA GFS wind readers."""

    os.makedirs(cache_dir, exist_ok=True)
    current = fetch_currents(
        bbox,
        t_start,
        t_end,
        os.path.join(cache_dir, f"{incident_id}_cur_forecast_{_utc(t_end):%Y%m%dT%H%M%S}.nc"),
        dataset_id=CMEMS_FORECAST_DATASET,
    )
    wind = fetch_gfs_wind(
        bbox,
        t_start,
        t_end,
        os.path.join(cache_dir, f"{incident_id}_gfs_wind_{_utc(t_end):%Y%m%dT%H%M%S}.nc"),
    )
    return [reader_netCDF_CF_generic.Reader(current), reader_netCDF_CF_generic.Reader(wind)]
