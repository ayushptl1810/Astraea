"""All Stage 3 tunables in one place.

The configuration is serialized into ``forecast.json`` so a forecast can be
reproduced from the incident output alone.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ForecastConfig:
    horizons_h: tuple = (24, 48)
    time_step_min: int = 15
    forecast_window_days: float = 5.0
    n_particles_null: int = 300
    wind_drift_min: float = 0.02
    wind_drift_max: float = 0.04
    horizontal_diffusivity: float = 10.0
    density_levels: tuple = (0.5, 0.9)
    grid_m: float = 500.0
    grid_pad_cells: int = 4
    seed: int = 0
