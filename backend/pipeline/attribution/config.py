"""All Stage 2 tunables in one place.

The resolved dataclass is serialized into ``attribution.json`` for reproducibility.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Config:
    max_age_h: float = 48.0
    max_drift_speed_ms: float = 0.6
    release_step_min: int = 30
    release_duration_min: int = 30
    n_particles: int = 50
    min_particles: int = 5
    max_elements: int = 500_000
    wind_drift_min: float = 0.02
    wind_drift_max: float = 0.04
    horizontal_diffusivity: float = 10.0
    time_step_min: int = 15
    grid_m: float = 250.0
    tolerance_m: float = 1000.0
    tau: float = 0.1  # fit -> log-likelihood temperature; heuristic, uncalibrated
    null_prior: float = 0.5
    null_fit: float = 0.2  # floor for the "no listed vessel" fit; raised per incident by the chance-fit estimate
    null_shifts: int = 12  # displaced copies of the slick used to estimate what fit pure coincidence gives
    null_shift_min_m: float = 5000.0
    null_shift_max_m: float = 20000.0
    min_fit_for_prior: float = 0.2
    confident_posterior: float = 0.8  # below this a vessel is reported as "possible source", not "suspect"
    prior_weights: dict = field(
        default_factory=lambda: {"ais_gap": 1.5, "speed_drop": 0.7, "course_dev": 0.5, "type": 0.3}
    )
    gap_min: float = 30.0
    speed_drop_frac: float = 0.5
    course_std_deg: float = 45.0
    cluster_gap_m: float = 2500.0  # blobs closer than this are one incident; 5 km fused separate Kuwait slicks
    seed: int = 0
