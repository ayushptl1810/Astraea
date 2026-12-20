"""Glue real metocean NetCDF values into the pure response tactic engine."""

from __future__ import annotations

import json
import math
import os
import threading

import pandas as pd
import xarray as xr
from shapely.geometry import shape

from backend.pipeline.response.tactics import recommend

NEAREST_WINDOW_DEG = 0.5  # fallback averaging window when the nearest cell is land-masked
METOCEAN_PAD_DEG = 0.5
METOCEAN_TIMEOUT_S = 180  # ERA5 queue can stall for hours; fail into a gap instead of hanging


def _within(seconds: float, function, *args):
    """Run ``function`` but give up after ``seconds`` (the stuck request keeps running in a daemon thread)."""
    box: dict = {}

    def target() -> None:
        try:
            box["value"] = function(*args)
        except BaseException as error:  # re-raised in the caller below
            box["error"] = error

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise TimeoutError(f"{function.__name__} still queued after {seconds:.0f}s")
    if "error" in box:
        raise box["error"]
    return box["value"]


def _window_mean(field: xr.DataArray, longitude: float, latitude: float) -> float:
    lon = next(name for name in ("longitude", "lon") if name in field.coords)
    lat = next(name for name in ("latitude", "lat") if name in field.coords)
    near = field.where(
        (abs(field[lon] - longitude) <= NEAREST_WINDOW_DEG)
        & (abs(field[lat] - latitude) <= NEAREST_WINDOW_DEG)
    )
    return float(near.mean(skipna=True).item())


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
        if "depth" in dataset.coords:
            dataset = dataset.sel(depth=0, method="nearest")
        variable = next((name for name in variables if name in dataset), None)
        if variable is None:
            raise ValueError(f"none of {variables!r} found in {path}")
        field = dataset[variable]
        point = field
        for coordinate, value in (("longitude", longitude), ("lon", longitude), ("latitude", latitude), ("lat", latitude)):
            if coordinate in point.coords:
                point = point.sel({coordinate: value}, method="nearest")
        value = float(point.squeeze(drop=True).item())
        if math.isnan(value):  # coastal slick: nearest grid cell is land in ERA5/CMEMS
            value = _window_mean(field, longitude, latitude)
    return value


def sample_conditions(
    wind_path: str,
    wave_path: str,
    current_path: str,
    longitude: float,
    latitude: float,
    at_time=None,
) -> dict:
    """Wind, wave and current magnitudes at a point; ValueError if any is missing."""

    wind_u = _sample(wind_path, ("u10", "10m_u_component_of_wind"), longitude, latitude, at_time)
    wind_v = _sample(wind_path, ("v10", "10m_v_component_of_wind"), longitude, latitude, at_time)
    wave_height = _sample(wave_path, ("swh", "significant_wave_height"), longitude, latitude, at_time)
    current_u = _sample(current_path, ("uo", "x_sea_water_velocity"), longitude, latitude, at_time)
    current_v = _sample(current_path, ("vo", "y_sea_water_velocity"), longitude, latitude, at_time)
    conditions = {
        "wind_speed_ms": math.hypot(wind_u, wind_v),
        "wave_height_m": wave_height,
        "current_speed_ms": math.hypot(current_u, current_v),
    }
    missing = [name for name, value in conditions.items() if math.isnan(value)]
    if missing:
        raise ValueError(f"no sea-surface values near the slick for {', '.join(missing)}")
    return {name: round(value, 3) for name, value in conditions.items()}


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
    conditions = sample_conditions(wind_path, wave_path, current_path, longitude, latitude, at_time)
    return recommend(**conditions, oil_viscosity_cst=oil_viscosity_cst)


def _cross_border_points(incident_dir: str, centroid) -> list[tuple[float, float]]:
    """Slick centroid plus the furthest forecast contour's extent, if a forecast exists.

    Checking only the detection point misses a spill that drifts toward a
    border after release; the furthest horizon's 0.5-probability contour is
    the cheapest available proxy for "where it could end up."
    """

    points = [(centroid.x, centroid.y)]
    forecast_path = os.path.join(incident_dir, "forecast", "forecast.json")
    if not os.path.exists(forecast_path):
        return points
    with open(forecast_path) as file:
        forecast = json.load(file)
    horizons = forecast.get("horizons") or []
    if not horizons:
        return points
    contour = (horizons[-1].get("contours") or {}).get("0.5")
    if not contour:
        return points
    min_lon, min_lat, max_lon, max_lat = shape(contour).bounds
    points.extend([(min_lon, min_lat), (min_lon, max_lat), (max_lon, min_lat), (max_lon, max_lat)])
    return points


def _covering(cache_dir: str, at_time, kind: str, point) -> str | None:
    """A cached ``<time>_*_<kind>.nc`` (e.g. from Stage 2) whose grid and times already cover the slick."""
    import glob

    import xarray as xr

    for path in sorted(glob.glob(os.path.join(cache_dir, f"{at_time:%Y%m%dT%H%M%S}_*_{kind}.nc"))):
        try:
            with xr.open_dataset(path) as ds:
                inside = (
                    float(ds.longitude.min()) <= point.x <= float(ds.longitude.max())
                    and float(ds.latitude.min()) <= point.y <= float(ds.latitude.max())
                    and pd.Timestamp(ds.time.min().values) <= at_time.tz_localize(None) <= pd.Timestamp(ds.time.max().values)
                )
        except Exception:
            continue
        if inside:
            return path
    return None


def respond(incident_dir: str, cache_dir: str, oil_viscosity_cst: float | None = None) -> dict:
    """USP 5 for one incident: sea state at the slick, viable tactics, ICG authority.

    Wind/current reuse Stage 2's cached ERA5/CMEMS files when present; waves
    are fetched from ERA5. A metocean failure becomes a ``gaps`` entry and
    leaves ``tactics`` null rather than failing the incident.
    Raises ValueError when Stage 1 found no slick.
    """

    from backend.pipeline.attribution.metocean import fetch_currents, fetch_waves, fetch_wind
    from backend.pipeline.response.ecological import slick_geometry
    from backend.pipeline.response.icg_stations import cross_border_check, region_for

    centroid = shape(slick_geometry(os.path.join(incident_dir, "stage1.geojson"))).centroid
    with open(os.path.join(incident_dir, "attribution.json")) as file:
        attribution = json.load(file)
    detection_time = pd.Timestamp(attribution["detection_time"])
    incident_id = attribution.get("incident_id") or (
        f"{detection_time:%Y%m%dT%H%M%S}_{centroid.y:.3f}_{centroid.x:.3f}"
    )

    gaps = []
    authority = region_for(centroid.x, centroid.y)
    if authority is None:
        gaps.append("coordinating_authority: slick is outside Indian waters, no ICG region applies")
    cross_border = cross_border_check(_cross_border_points(incident_dir, centroid))

    conditions = tactics = None
    try:
        bbox = (
            centroid.x - METOCEAN_PAD_DEG,
            centroid.y - METOCEAN_PAD_DEG,
            centroid.x + METOCEAN_PAD_DEG,
            centroid.y + METOCEAN_PAD_DEG,
        )
        t_start = detection_time - pd.Timedelta(days=1)
        os.makedirs(cache_dir, exist_ok=True)
        wind_path = os.path.join(cache_dir, f"{incident_id}_wind.nc")
        current_path = os.path.join(cache_dir, f"{incident_id}_cur.nc")
        wind = _within(METOCEAN_TIMEOUT_S, fetch_wind, bbox, t_start, detection_time, _covering(cache_dir, detection_time, "wind", centroid) or wind_path)
        current = _within(METOCEAN_TIMEOUT_S, fetch_currents, bbox, t_start, detection_time, _covering(cache_dir, detection_time, "cur", centroid) or current_path)
        waves = _within(METOCEAN_TIMEOUT_S, fetch_waves, bbox, t_start, detection_time, os.path.join(cache_dir, f"{incident_id}_waves.nc"))
        conditions = sample_conditions(wind, waves, current, centroid.x, centroid.y, detection_time)
        tactics = recommend(**conditions, oil_viscosity_cst=oil_viscosity_cst)
    except Exception as error:  # surfaced in gaps, never silent
        gaps.append(f"metocean: {type(error).__name__}: {error}")

    return {
        "location": {"longitude": round(centroid.x, 5), "latitude": round(centroid.y, 5)},
        "at_time": detection_time.isoformat(),
        "conditions": conditions,
        "tactics": tactics,
        "coordinating_authority": authority,
        "cross_border": cross_border,
        "gaps": gaps,
    }
