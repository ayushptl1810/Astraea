"""Hindcast replay: how the oil got from the source into the slick SAR observed.

1. Seed particles inside the Stage 1 slick at the SAR time.
2. Backtrack them with OpenDrift (negative time step, same CMEMS/ERA5 readers as
   Stage 2, advection only — reverse-time diffusion is ill-posed).
3. Bridge each track to the documented source: its release is the moment its
   backtrack passes closest to the source, and a correction that fades linearly
   from the full gap at release to zero at the SAR time pins it there.

Played forward, every particle leaves the source and finishes exactly on the SAR
slick. The correction size is the model's reconnection error and is reported
(``reconnection``), never hidden: small gaps mean the currents/winds explain the
slick; large gaps mean the drift is partly imposed by the bridge.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from opendrift.models.oceandrift import OceanDrift
from pyproj import Geod
from shapely.geometry import Point, shape
from shapely.ops import unary_union

FRAMES_PER_HOUR = 2  # 30-minute output
TIME_STEP_MIN = 15
WIND_DRIFT_FACTOR = 0.03  # middle of the 2-4% range Stage 2/3 use
DISPLAY_STEP_H = 2  # matches the frontend replay step
FORWARD_DIFFUSIVITY = 10.0  # m^2/s, Stage 3's ForecastConfig value
METHOD = (
    "backtrack from SAR slick (OpenDrift, advection only, CMEMS+ERA5) + bridge to documented source; "
    "forward from SAR slick with the Stage 3 forecast drift"
)
_GEOD = Geod(ellps="WGS84")


def _utc_naive(timestamp) -> datetime:
    ts = pd.Timestamp(timestamp)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return ts.tz_localize(None).to_pydatetime()


def seed_in_slick(slick, n: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    minx, miny, maxx, maxy = slick.bounds
    points: list[tuple[float, float]] = []
    while len(points) < n:
        xs, ys = rng.uniform(minx, maxx, 4 * n), rng.uniform(miny, maxy, 4 * n)
        points += [(x, y) for x, y in zip(xs, ys) if slick.contains(Point(x, y))]
    lon, lat = np.array(points[:n]).T
    return lon, lat


def backtrack(lon, lat, readers, T, hours: float) -> tuple[np.ndarray, np.ndarray]:
    """Positions (n, frames) going back in time; frame 0 is T, frame k is T - k/FRAMES_PER_HOUR h."""
    frames = int(round(hours * FRAMES_PER_HOUR))
    ocean = OceanDrift(loglevel=50)
    ocean.add_reader(readers)
    ocean.set_config("environment:constant:horizontal_diffusivity", 0.0)
    ocean.set_config("general:coastline_action", "previous")
    ocean.seed_elements(lon=np.asarray(lon), lat=np.asarray(lat), time=_utc_naive(T), wind_drift_factor=WIND_DRIFT_FACTOR)
    ocean.run(
        duration=timedelta(hours=frames / FRAMES_PER_HOUR),
        time_step=-timedelta(minutes=TIME_STEP_MIN),
        time_step_output=-timedelta(minutes=60 // FRAMES_PER_HOUR),
    )
    return (
        ocean.result.lon.values.astype(float)[:, : frames + 1],
        ocean.result.lat.values.astype(float)[:, : frames + 1],
    )


def forward(lon, lat, readers, T, hours: float) -> tuple[np.ndarray, np.ndarray]:
    """The same particles carried forward from T (frame 0) — the forecast half of the replay.

    Unlike the backtrack this runs with Stage 3's horizontal diffusion: spreading
    forward in time is physical.
    """
    frames = int(round(hours * FRAMES_PER_HOUR))
    ocean = OceanDrift(loglevel=50)
    ocean.add_reader(readers)
    ocean.set_config("environment:constant:horizontal_diffusivity", FORWARD_DIFFUSIVITY)
    ocean.set_config("general:coastline_action", "previous")
    ocean.seed_elements(lon=np.asarray(lon), lat=np.asarray(lat), time=_utc_naive(T), wind_drift_factor=WIND_DRIFT_FACTOR)
    ocean.run(
        duration=timedelta(hours=frames / FRAMES_PER_HOUR),
        time_step=timedelta(minutes=TIME_STEP_MIN),
        time_step_output=timedelta(minutes=60 // FRAMES_PER_HOUR),
    )
    return (
        ocean.result.lon.values.astype(float)[:, : frames + 1],
        ocean.result.lat.values.astype(float)[:, : frames + 1],
    )


def bridge(LON: np.ndarray, LAT: np.ndarray, source: tuple[float, float]):
    """Return (release_frame, bridged lon, bridged lat, gap_km) per particle.

    Frames after a particle's release frame (earlier in time) are NaN: that oil
    had not been released yet.
    """
    n, frames = LON.shape
    LON, LAT = LON.copy(), LAT.copy()
    # a particle deactivated (e.g. stranded) mid-backtrack keeps its last known position
    for grid in (LON, LAT):
        for k in range(1, frames):
            missing = ~np.isfinite(grid[:, k])
            grid[missing, k] = grid[missing, k - 1]
    distance = _GEOD.inv(LON, LAT, np.full_like(LON, source[0]), np.full_like(LAT, source[1]))[2] / 1000.0
    release = np.argmin(distance[:, 1:], axis=1) + 1  # closest approach, never the SAR frame itself
    blon, blat = np.full((n, frames), np.nan), np.full((n, frames), np.nan)
    gap_km = distance[np.arange(n), release]
    for i, k in enumerate(release):
        weight = np.arange(k + 1) / k  # 0 at SAR time, 1 at release
        blon[i, : k + 1] = LON[i, : k + 1] + (source[0] - LON[i, k]) * weight
        blat[i, : k + 1] = LAT[i, : k + 1] + (source[1] - LAT[i, k]) * weight
    return release, blon, blat, gap_km


def _frame(hours: int, column_lon: np.ndarray, column_lat: np.ndarray) -> dict:
    alive = np.isfinite(column_lon) & np.isfinite(column_lat)
    return {
        "hours": hours,
        "points": [[round(float(x), 5), round(float(y), 5)] for x, y in zip(column_lon[alive], column_lat[alive])],
    }


def build(slick, readers, T, source, lead_hours: float, n_particles: int = 1500,
          display_particles: int = 600, seed: int = 0,
          forward_readers=None, forward_hours: float = 48) -> dict:
    rng = np.random.default_rng(seed)
    lon, lat = seed_in_slick(slick, n_particles, rng)
    LON, LAT = backtrack(lon, lat, readers, T, lead_hours)
    _, blon, blat, gap_km = bridge(LON, LAT, source)
    shown = slice(0, min(display_particles, n_particles))
    last = int(lead_hours // DISPLAY_STEP_H) * DISPLAY_STEP_H
    frames = []
    for hours in range(-last, 1, DISPLAY_STEP_H):
        k = min(int(round(-hours * FRAMES_PER_HOUR)), blon.shape[1] - 1)
        frames.append(_frame(hours, blon[shown, k], blat[shown, k]))
    if forward_readers is not None:
        # the displayed particles continue from exactly where they sit at the SAR pass
        FLON, FLAT = forward(lon[shown], lat[shown], forward_readers, T, forward_hours)
        for hours in range(DISPLAY_STEP_H, int(forward_hours) + 1, DISPLAY_STEP_H):
            k = min(hours * FRAMES_PER_HOUR, FLON.shape[1] - 1)
            frames.append(_frame(hours, FLON[:, k], FLAT[:, k]))
    return {
        "method": METHOD,
        "source": [float(source[0]), float(source[1])],
        "leadHours": float(lead_hours),
        "forwardHours": float(forward_hours) if forward_readers is not None else 0.0,
        # earliest replay moment with any observed oil: the release period SAR can vouch for
        "observedFromHours": next((f["hours"] for f in frames if f["points"] and f["hours"] <= 0), 0),
        "particles": int(n_particles),
        "frames": frames,
        "reconnection": {
            "median_gap_km": round(float(np.median(gap_km)), 1),
            "within_2km": round(float(np.mean(gap_km <= 2)), 3),
            "within_5km": round(float(np.mean(gap_km <= 5)), 3),
            "within_10km": round(float(np.mean(gap_km <= 10)), 3),
        },
    }


def run_incident(
    incident_dir: str, source: tuple[float, float], lead_hours: float, cache_dir: str, forward_hours: float = 48,
) -> dict:
    """Source -> SAR -> forecast replay for a stored incident; writes hindcast.json.

    Reuses Stage 2's cached metocean for the backtrack and Stage 3's ``_fwd`` cache
    for the forward half; if the forward metocean is unavailable the replay stops at
    the SAR pass instead of inventing motion.
    """
    from backend.pipeline.attribution.metocean import drift_bounds, real_readers

    with open(os.path.join(incident_dir, "attribution.json")) as file:
        attribution = json.load(file)
    with open(os.path.join(incident_dir, "stage1.geojson")) as file:
        features = [f for f in json.load(file).get("features", []) if f.get("geometry")]
    if not features:
        raise ValueError("no Stage 1 slick to backtrack from")
    slick = unary_union([shape(f["geometry"]) for f in features])
    T = pd.Timestamp(attribution["detection_time"])
    readers = real_readers(
        slick.buffer(0.5).bounds, T - pd.Timedelta(hours=lead_hours + 2), T, cache_dir, attribution["incident_id"]
    )
    try:
        forward_readers = real_readers(
            drift_bounds(slick, forward_hours), T, T + pd.Timedelta(hours=forward_hours), cache_dir,
            f"{attribution['incident_id']}_fwd{forward_hours:g}h",  # shared with Stage 3's cache
        )
    except Exception:  # no forward metocean: show the replay up to the SAR pass only
        forward_readers = None
    result = build(slick, readers, T, source, lead_hours, forward_readers=forward_readers, forward_hours=forward_hours)
    with open(os.path.join(incident_dir, "hindcast.json"), "w") as file:
        json.dump(result, file)
    return result


def run_forward_only(
    incident_dir: str, forward_readers, forward_hours: float = 48, n_particles: int = 1500, display_particles: int = 600,
    back_readers=None, back_hours: float = 0,
) -> dict:
    """Particle replay around the SAR pass when the release point is not published.

    Particles are seeded in the detected slick, drifted forward, and (with ``back_readers``)
    backtracked advection-only for ``back_hours``. There is no bridge to a source: ``source`` and
    ``reconnection`` are null, so nothing implies the oil was traced to a release point.
    Writes hindcast.json in the same frame format.
    """
    with open(os.path.join(incident_dir, "attribution.json")) as file:
        attribution = json.load(file)
    with open(os.path.join(incident_dir, "stage1.geojson")) as file:
        features = [f for f in json.load(file).get("features", []) if f.get("geometry")]
    if not features:
        raise ValueError("no Stage 1 slick to drift")
    slick = unary_union([shape(f["geometry"]) for f in features])
    T = pd.Timestamp(attribution["detection_time"])
    lon, lat = seed_in_slick(slick, n_particles, np.random.default_rng(0))
    shown = slice(0, min(display_particles, n_particles))
    frames = []
    if back_readers is not None and back_hours > 0:
        BLON, BLAT = backtrack(lon[shown], lat[shown], back_readers, T, back_hours)
        last = int(back_hours // DISPLAY_STEP_H) * DISPLAY_STEP_H
        for hours in range(-last, 0, DISPLAY_STEP_H):
            k = min(int(round(-hours * FRAMES_PER_HOUR)), BLON.shape[1] - 1)
            frames.append(_frame(hours, BLON[:, k], BLAT[:, k]))
    frames.append(_frame(0, lon[shown], lat[shown]))
    FLON, FLAT = forward(lon[shown], lat[shown], forward_readers, T, forward_hours)
    for hours in range(DISPLAY_STEP_H, int(forward_hours) + 1, DISPLAY_STEP_H):
        k = min(hours * FRAMES_PER_HOUR, FLON.shape[1] - 1)
        frames.append(_frame(hours, FLON[:, k], FLAT[:, k]))
    result = {
        "method": (
            "backtrack from the SAR slick (advection only) and forward drift (OpenDrift, Stage 3 metocean); "
            "release point unpublished, so no bridge to a source"
        ),
        "source": None,
        "leadHours": float(back_hours),
        "forwardHours": float(forward_hours),
        "observedFromHours": frames[0]["hours"] if frames else 0,
        "particles": int(n_particles),
        "frames": frames,
        "reconnection": None,
    }
    with open(os.path.join(incident_dir, "hindcast.json"), "w") as file:
        json.dump(result, file)
    return result
