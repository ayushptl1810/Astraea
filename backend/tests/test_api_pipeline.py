import json

from backend.services.incident_store import IncidentStore
from backend.services.pipeline_runner import PipelineOptions, run_pipeline


def test_pipeline_runner_calls_stage2_stage3_and_usp_in_order(tmp_path, monkeypatch):
    store = IncidentStore(tmp_path)
    incident_id = store.create()["incident_id"]
    incident_dir = store.incident_dir(incident_id)
    (incident_dir / "stage1.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "detection_time": "2025-03-01T06:00:00Z",
                "features": [],
            }
        )
    )
    (incident_dir / "ais.csv").write_text("MMSI,BaseDateTime,LAT,LON,SOG,COG\n")
    calls = []

    def stage2(*args, **kwargs):
        calls.append("stage2")
        (incident_dir / "attribution.json").write_text(
            json.dumps({"incident_id": incident_id, "detection_time": "2025-03-01T06:00:00Z", "ranking": []})
        )

    def stage3(*args, **kwargs):
        calls.append("stage3")
        forecast_dir = args[0] / "forecast"
        forecast_dir.mkdir(exist_ok=True)
        (forecast_dir / "forecast.json").write_text(json.dumps({"horizons": []}))

    def tracking(*args, **kwargs):
        calls.append("tracking")

    def evidence(*args, **kwargs):
        calls.append("evidence")

    monkeypatch.setattr("backend.services.pipeline_runner.run_stage2", stage2)
    monkeypatch.setattr("backend.services.pipeline_runner.run_stage3", stage3)
    monkeypatch.setattr("backend.services.pipeline_runner.run_tracking", tracking)
    monkeypatch.setattr("backend.services.pipeline_runner.run_evidence", evidence)

    result = run_pipeline(
        incident_dir,
        tmp_path / "tracking.db",
        PipelineOptions(run_stage1=False),
    )

    assert calls == ["stage2", "stage3", "tracking", "evidence"]
    assert result["status"] == "completed"
