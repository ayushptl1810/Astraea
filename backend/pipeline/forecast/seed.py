"""Build Stage 3's posterior-predictive seed mixture.

Vessel particles are copied from Stage 2 at detection time.  The null
hypothesis is represented by a fresh ensemble sampled from the observed slick,
so a weak attribution remains a weak component of the forecast instead of
being silently renormalized into certainty.
"""

import os
from dataclasses import dataclass

import numpy as np
import xarray as xr
from shapely.geometry import Point

from backend.pipeline.forecast.config import ForecastConfig


@dataclass
class Mixture:
    lon: np.ndarray
    lat: np.ndarray
    wind_drift_factor: np.ndarray
    component: np.ndarray
    weight: np.ndarray


def load_vessel_particles(particles_nc_path: str) -> dict[int, dict]:
    """Load Stage 2's ``particles_at_detection.nc`` grouped by MMSI.

    The file is optional: Stage 2 deliberately omits it when no candidate was
    considered, which is the pure-null Stage 3 case.
    """

    if not os.path.exists(particles_nc_path):
        return {}
    with xr.open_dataset(particles_nc_path) as dataset:
        if dataset.sizes.get("particle", 0) == 0:
            return {}
        mmsi = np.asarray(dataset["mmsi"].values)
        return {
            int(vessel): {
                "lon": np.asarray(dataset["lon"].values)[mmsi == vessel],
                "lat": np.asarray(dataset["lat"].values)[mmsi == vessel],
                "wind_drift_factor": np.asarray(dataset["wind_drift_factor"].values)[mmsi == vessel],
            }
            for vessel in np.unique(mmsi)
        }


def seed_null(
    slick, n_particles: int, cfg: ForecastConfig, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Sample null particles uniformly inside a Shapely slick geometry."""

    if n_particles < 0:
        raise ValueError("n_particles must be non-negative")
    if n_particles == 0:
        empty = np.empty(0, dtype=float)
        return empty, empty.copy(), empty.copy()
    if slick is None or slick.is_empty:
        raise ValueError("cannot seed null particles from an empty slick")

    min_lon, min_lat, max_lon, max_lat = slick.bounds
    lon = np.empty(n_particles, dtype=float)
    lat = np.empty(n_particles, dtype=float)
    filled = 0
    while filled < n_particles:
        remaining = n_particles - filled
        batch = min(max(4 * remaining, 16), 10_000)
        candidate_lon = rng.uniform(min_lon, max_lon, batch)
        candidate_lat = rng.uniform(min_lat, max_lat, batch)
        inside = np.fromiter(
            (
                slick.contains(Point(candidate_x, candidate_y))
                for candidate_x, candidate_y in zip(candidate_lon, candidate_lat)
            ),
            dtype=bool,
            count=batch,
        )
        accepted = min(int(inside.sum()), remaining)
        if accepted:
            lon[filled : filled + accepted] = candidate_lon[inside][:accepted]
            lat[filled : filled + accepted] = candidate_lat[inside][:accepted]
            filled += accepted

    wind_drift = rng.uniform(cfg.wind_drift_min, cfg.wind_drift_max, n_particles)
    return lon, lat, wind_drift


def build_mixture(
    vessel_particles: dict[int, dict],
    vessel_weights: dict[int, float],
    slick,
    null_weight: float,
    cfg: ForecastConfig,
    rng: np.random.Generator,
) -> Mixture:
    """Combine vessel and null particles without changing their component weights."""

    if not 0.0 <= null_weight <= 1.0:
        raise ValueError("null_weight must be between 0 and 1")

    longitude_parts = []
    latitude_parts = []
    wind_drift_parts = []
    component_parts = []
    weight_parts = []

    for mmsi, particles in vessel_particles.items():
        if mmsi not in vessel_weights:
            continue
        longitude = np.asarray(particles["lon"], dtype=float)
        latitude = np.asarray(particles["lat"], dtype=float)
        wind_drift = np.asarray(particles["wind_drift_factor"], dtype=float)
        if not (len(longitude) == len(latitude) == len(wind_drift)):
            raise ValueError(f"particle arrays for MMSI {mmsi} have different lengths")
        if len(longitude) == 0:
            continue
        weight = float(vessel_weights[mmsi])
        if weight < 0.0:
            raise ValueError("component weights must be non-negative")
        longitude_parts.append(longitude)
        latitude_parts.append(latitude)
        wind_drift_parts.append(wind_drift)
        component_parts.append(np.full(len(longitude), int(mmsi), dtype=np.int64))
        weight_parts.append(np.full(len(longitude), weight / len(longitude), dtype=float))

    if null_weight > 0.0:
        longitude, latitude, wind_drift = seed_null(slick, cfg.n_particles_null, cfg, rng)
        if len(longitude) == 0:
            raise ValueError("n_particles_null must be positive when null_weight is positive")
        longitude_parts.append(longitude)
        latitude_parts.append(latitude)
        wind_drift_parts.append(wind_drift)
        component_parts.append(np.full(len(longitude), -1, dtype=np.int64))
        weight_parts.append(np.full(len(longitude), null_weight / len(longitude), dtype=float))

    empty_float = np.empty(0, dtype=float)
    empty_component = np.empty(0, dtype=np.int64)
    empty_weight = np.empty(0, dtype=float)
    return Mixture(
        lon=np.concatenate(longitude_parts) if longitude_parts else empty_float,
        lat=np.concatenate(latitude_parts) if latitude_parts else empty_float.copy(),
        wind_drift_factor=np.concatenate(wind_drift_parts) if wind_drift_parts else empty_float.copy(),
        component=np.concatenate(component_parts) if component_parts else empty_component,
        weight=np.concatenate(weight_parts) if weight_parts else empty_weight,
    )
