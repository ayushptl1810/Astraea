import json

from backend.pipeline.attribution import metocean
from backend.pipeline.forecast import scene
from backend.pipeline.forecast.config import ForecastConfig


FAST = ForecastConfig(horizons_h=(6,), n_particles_null=50)


def _stage2_scene(tmp_path, n_incidents):
    from shapely.geometry import box

    out = tmp_path / "stage2_out"
    incidents = []
    for i in range(n_incidents):
        incident_dir = out / f"incident_{i + 1:02d}"
        incident_dir.mkdir(parents=True)
        offset = i * 0.5
        slick = box(71.0 + offset, 19.0, 71.02 + offset, 19.01)
        (incident_dir / "stage1.geojson").write_text(
            json.dumps(
                {
                    "type": "FeatureCollection",
                    "detection_time": "2025-03-01T06:00:00",
                    "features": [
                        {
                            "type": "Feature",
                            "geometry": slick.__geo_interface__,
                            "properties": {},
                        }
                    ],
                }
            )
        )
        (incident_dir / "attribution.json").write_text(
            json.dumps(
                {
                    "detection_time": "2025-03-01T06:00:00",
                    "null_hypothesis": {"posterior": 1.0},
                    "ranking": [],
                }
            )
        )
        incidents.append({"incident": f"incident_{i + 1:02d}"})
    (out / "scene.json").write_text(json.dumps({"incidents": incidents}))
    return out


def test_run_scene_forecast_covers_every_incident_and_reports_runtime(tmp_path):
    scene_dir = _stage2_scene(tmp_path, 3)

    result = scene.run_scene_forecast(
        str(scene_dir),
        str(tmp_path / "forecast_out"),
        readers=metocean.constant_readers(),
        metocean_label="constant",
        cfg=FAST,
    )

    assert len(result["incidents"]) == 3
    assert result["total_runtime_s"] >= 0
    for entry in result["incidents"]:
        assert (tmp_path / "forecast_out" / entry["incident"] / "forecast.json").exists()
    assert (tmp_path / "forecast_out" / "scene.json").exists()
