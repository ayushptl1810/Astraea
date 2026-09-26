"""One batched OpenDrift run for all candidate particles."""

from datetime import timedelta

import numpy as np
import pandas as pd
from opendrift.models.oceandrift import OceanDrift

from backend.pipeline.attribution.candidates import Seeds
from backend.pipeline.attribution.config import Config


def run(seeds: Seeds, readers: list, T: pd.Timestamp, cfg: Config) -> tuple[np.ndarray, np.ndarray]:
    """Return positions at T in seed order, with NaN for deactivated elements."""
    if len(seeds.lon) == 0:
        return np.empty(0), np.empty(0)
    end = T.tz_convert("UTC").tz_localize(None).to_pydatetime()
    ocean = OceanDrift(loglevel=50)
    ocean.add_reader(readers)
    # config must be set before seeding; OpenDrift refuses afterwards
    ocean.set_config("environment:constant:horizontal_diffusivity", cfg.horizontal_diffusivity)
    ocean.set_config("general:coastline_action", "previous")
    ocean.seed_elements(
        lon=seeds.lon,
        lat=seeds.lat,
        time=[end - timedelta(seconds=float(age)) for age in seeds.age_s],
        wind_drift_factor=seeds.wind_drift_factor,
    )
    # single output frame at T; make_seeds' step-grid snapping keeps output/step an integer
    ocean.run(
        end_time=end,
        time_step=timedelta(minutes=cfg.time_step_min),
        time_step_output=timedelta(seconds=float(seeds.age_s.max())),
    )
    return ocean.result.lon.values[:, -1].astype(float), ocean.result.lat.values[:, -1].astype(float)
