"""Batched multi-horizon OpenDrift forward integration."""

import math
from datetime import timedelta

import numpy as np
import pandas as pd
from opendrift.models.oceandrift import OceanDrift

from backend.pipeline.forecast.config import ForecastConfig
from backend.pipeline.forecast.seed import Mixture


def _validate_horizons(cfg: ForecastConfig) -> tuple[int, ...]:
    horizons = tuple(cfg.horizons_h)
    if not horizons:
        raise ValueError("at least one horizon is required")
    if cfg.time_step_min <= 0:
        raise ValueError("time_step_min must be positive")
    for hours in horizons:
        if hours <= 0:
            raise ValueError("horizons must be positive")
        if (hours * 60) % cfg.time_step_min:
            raise ValueError(
                f"horizon {hours}h must be a multiple of time_step_min ({cfg.time_step_min} min)"
            )
    return horizons


def run_forward(
    mixture: Mixture, readers: list, T: pd.Timestamp, cfg: ForecastConfig
) -> dict[int, dict]:
    """Return final particle positions and grounded flags for every configured horizon."""

    horizons = _validate_horizons(cfg)
    if len(mixture.lon) == 0:
        return {
            hours: {
                "lon": np.empty(0, dtype=float),
                "lat": np.empty(0, dtype=float),
                "grounded": np.empty(0, dtype=bool),
            }
            for hours in horizons
        }

    timestamp = pd.Timestamp(T)
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    else:
        timestamp = timestamp.tz_convert("UTC")
    start = timestamp.tz_localize(None).to_pydatetime()

    # Express both the integration step and output interval in integer units.
    # The GCD guarantees that every requested horizon is an actual output frame.
    step_units = [round(hours * 60 / cfg.time_step_min) for hours in horizons]
    output_step_units = math.gcd(*step_units)
    output_interval = timedelta(minutes=cfg.time_step_min * output_step_units)

    ocean = OceanDrift(loglevel=50)
    ocean.add_reader(readers)
    ocean.set_config("environment:constant:horizontal_diffusivity", cfg.horizontal_diffusivity)
    ocean.set_config("general:coastline_action", "previous")
    ocean.seed_elements(
        lon=mixture.lon,
        lat=mixture.lat,
        time=start,
        wind_drift_factor=mixture.wind_drift_factor,
    )
    ocean.run(
        end_time=start + timedelta(hours=max(horizons)),
        time_step=timedelta(minutes=cfg.time_step_min),
        time_step_output=output_interval,
    )

    result = ocean.result
    active_status = 0
    frames = {}
    for hours in horizons:
        frame = round(hours * 60 / cfg.time_step_min) // output_step_units
        frames[hours] = {
            "lon": result.lon.values[:, frame].astype(float),
            "lat": result.lat.values[:, frame].astype(float),
            "grounded": result.status.values[:, frame].astype(float) != active_status,
        }
    return frames
