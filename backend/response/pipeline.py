"""Glue real metocean NetCDF values into the pure response tactic engine."""

from __future__ import annotations

import math

import pandas as pd
import xarray as xr

from response.tactics import recommend


def _sample(
    path: str,
    variables: tuple[str, ...],
    longitude: float,
    latitude: float,
    at_time=None,
) -> float:
    with xr.open_dataset(path) as dataset:
        if "valid_time" in dataset.coords and "time" not in dataset.coords:
            dataset = dataset.rename({"valid_time": "time"})
        if at_time is not None and "time" in dataset.coords:
            timestamp = pd.Timestamp(at_time)
            if timestamp.tzinfo is not None:
                timestamp = timestamp.tz_convert("UTC").tz_localize(None)
            dataset = dataset.sel(time=timestamp, method="nearest")
        for coordinate, value in (("longitude", longitude), ("lon", longitude), ("latitude", latitude), ("lat", latitude)):
            if coordinate in dataset.coords:
                dataset = dataset.sel({coordinate: value}, method="nearest")
        if "depth" in dataset.coords:
            dataset = dataset.sel(depth=0, method="nearest")
        variable = next((name for name in variables if name in dataset), None)
        if variable is None:
            raise ValueError(f"none of {variables!r} found in {path}")
        value = dataset[variable].squeeze(drop=True).item()
    return float(value)


def recommend_from_metocean(
    wind_path: str,
    wave_path: str,
    current_path: str,
    longitude: float,
    latitude: float,
    at_time=None,
    oil_viscosity_cst: float | None = None,
) -> list[dict]:
    """Recommend tactics from cached wind, wave, and current fields.

    The response engine remains explicit-number and deterministic. This helper
    samples the nearest grid cell/time from the NetCDF files produced by the
    existing ERA5/CMEMS fetchers, then computes vector magnitudes before
    delegating to :func:`response.tactics.recommend`.
    """
    wind_u = _sample(wind_path, ("u10", "10m_u_component_of_wind"), longitude, latitude, at_time)
    wind_v = _sample(wind_path, ("v10", "10m_v_component_of_wind"), longitude, latitude, at_time)
    wave_height = _sample(wave_path, ("swh", "significant_wave_height"), longitude, latitude, at_time)
    current_u = _sample(current_path, ("uo", "x_sea_water_velocity"), longitude, latitude, at_time)
    current_v = _sample(current_path, ("vo", "y_sea_water_velocity"), longitude, latitude, at_time)
    return recommend(
        wind_speed_ms=math.hypot(wind_u, wind_v),
        wave_height_m=wave_height,
        current_speed_ms=math.hypot(current_u, current_v),
        oil_viscosity_cst=oil_viscosity_cst,
    )
