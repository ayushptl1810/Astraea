"""Run Stage 3 once for every incident in a Stage 2 scene."""

import json
import os
import time

from backend.pipeline.forecast.config import ForecastConfig
from backend.pipeline.forecast.pipeline import run_incident


def run_scene_forecast(
    scene_out_dir, forecast_out_dir, cfg=ForecastConfig(), **run_incident_kwargs
) -> dict:
    with open(os.path.join(scene_out_dir, "scene.json")) as file:
        stage2_scene = json.load(file)

    started = time.monotonic()
    results = []
    for entry in stage2_scene.get("incidents", []):
        name = entry["incident"]
        result = run_incident(
            os.path.join(scene_out_dir, name),
            os.path.join(forecast_out_dir, name),
            cfg=cfg,
            **run_incident_kwargs,
        )
        results.append(
            {
                "incident": name,
                "runtime_s": result.get("runtime_s"),
                "n_horizons": len(result["horizons"]),
            }
        )

    summary = {
        "incidents": results,
        "total_runtime_s": round(time.monotonic() - started, 1),
    }
    os.makedirs(forecast_out_dir, exist_ok=True)
    with open(os.path.join(forecast_out_dir, "scene.json"), "w") as file:
        json.dump(summary, file, indent=2)
    return summary
