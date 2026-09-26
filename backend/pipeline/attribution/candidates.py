"""Vessel/release-window hypotheses and particle seeding."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backend.pipeline.attribution.ais import haversine_m, position_at
from backend.pipeline.attribution.config import Config


@dataclass(frozen=True)
class Candidate:
    cid: int
    mmsi: int
    t0: pd.Timestamp
    t1: pd.Timestamp


@dataclass
class Seeds:
    lon: np.ndarray
    lat: np.ndarray
    age_s: np.ndarray
    wind_drift_factor: np.ndarray
    cid: np.ndarray  # ascending and contiguous per candidate; pipeline slices on this


def generate(tracks, T, slick_lon, slick_lat, slick_radius_m, cfg: Config) -> list[Candidate]:
    duration = pd.Timedelta(minutes=cfg.release_duration_min)
    starts = pd.date_range(
        T - pd.Timedelta(hours=cfg.max_age_h),
        T - duration,
        freq=f"{cfg.release_step_min}min",
    )
    reach_m = (T - starts).total_seconds().to_numpy() * cfg.max_drift_speed_ms + slick_radius_m
    candidates_out: list[Candidate] = []
    for mmsi, track in tracks.items():
        if len(track) < 2:
            continue
        lon, lat = position_at(track, starts + duration / 2)
        ok = ~np.isnan(lon) & (haversine_m(lon, lat, slick_lon, slick_lat) <= reach_m)
        for t0 in starts[ok]:
            candidates_out.append(Candidate(len(candidates_out), int(mmsi), t0, t0 + duration))
    return candidates_out


def make_seeds(cands, tracks, T, n_particles: int, cfg: Config, rng: np.random.Generator) -> Seeds:
    step_s = cfg.time_step_min * 60
    parts = []
    for candidate in cands:
        age = (T - candidate.t0).total_seconds() - rng.uniform(
            0, (candidate.t1 - candidate.t0).total_seconds(), n_particles
        )
        # snap to the step grid anchored at T so the run is a whole number of steps
        # (OpenDrift requires output/step to be an integer); never seed at T itself
        age = np.maximum(np.round(age / step_s) * step_s, step_s)
        lon, lat = position_at(tracks[candidate.mmsi], T - pd.to_timedelta(age, unit="s"))
        ok = ~np.isnan(lon)
        count = int(ok.sum())
        windage = rng.uniform(cfg.wind_drift_min, cfg.wind_drift_max, count)
        parts.append((lon[ok], lat[ok], age[ok], windage, np.full(count, candidate.cid)))
    if not parts:
        return Seeds(*(np.empty(0) for _ in range(5)))
    return Seeds(*(np.concatenate(column) for column in zip(*parts)))
