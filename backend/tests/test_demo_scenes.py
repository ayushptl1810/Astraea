import json

from fastapi.testclient import TestClient

from backend.main import create_app

ULYSSE = "ULYSSE-CSL-VIRGINIA-2018-10-07"
SQUARE = {"type": "Polygon", "coordinates": [[[9.4, 43.2], [9.5, 43.2], [9.5, 43.3], [9.4, 43.3], [9.4, 43.2]]]}


def _register_fake_run(app, label=ULYSSE):
    store = app.state.incident_store
    incident_id = store.create()["incident_id"]
    path = store.incident_dir(incident_id)
    (path / "stage1.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "quality": {"status": "ok", "detector": "darkspot", "candidates_considered": 12},
        "features": [{"type": "Feature", "geometry": SQUARE, "properties": {"area_m2": 41.1e6}}],
    }))
    (path / "forecast").mkdir()
    (path / "forecast" / "forecast.json").write_text(json.dumps({
        "mode": "reanalysis-backtest",
        "horizons": [{"hours": 24, "spread_km2": 107.2, "contours": {"0.5": SQUARE, "0.9": SQUARE}}],
    }))
    (path / "priority.json").write_text(json.dumps({"priority": "high", "drivers": ["slick overlaps 3 protected area(s)"]}))
    (path / "tactics.json").write_text(json.dumps({"tactics": [
        {"tactic": "mechanical_recovery", "confidence": "meets threshold"},
        {"tactic": "natural_attenuation", "confidence": "not recommended"},
    ]}))
    (path / "attribution.json").write_text(json.dumps({
        "ranking": [{"mmsi": 636019009, "name": "CSL VIRGINIA", "posterior": 0.05, "label": "possible source"}],
        "null_hypothesis": {"posterior": 0.65},
    }))
    store.update(incident_id, label=label)
    return incident_id


GRANDE = "GRANDE-AMERICA-2019-03-12"
HUNTINGTON = "HUNTINGTON-BEACH-2021-10-03"


def test_catalog_serves_all_scenes(tmp_path):
    response = TestClient(create_app(tmp_path)).get("/api/v1/demo-scenes")

    assert response.status_code == 200
    scenes = response.json()["scenes"]
    assert [scene["id"] for scene in scenes] == [ULYSSE, GRANDE, HUNTINGTON]
    for scene in scenes:
        backend = scene["backend"]
        assert backend["quicklookAvailable"] is True  # bundled with the seed, so CI has it
        assert backend["pipelineReady"] is False and scene["pipeline"] is None  # nothing registered in tmp store
        assert "path" not in backend
        assert scene["image"] == f"/api/v1/demo-scenes/{scene['id']}/quicklook"


def test_hidden_scene_is_not_listed_or_served(tmp_path, monkeypatch):
    from backend.services import demo_scenes

    hidden = [dict(scene, hidden=True) if scene["id"] == GRANDE else scene for scene in demo_scenes._SCENES]
    monkeypatch.setattr(demo_scenes, "_SCENES", hidden)
    client = TestClient(create_app(tmp_path))
    assert [s["id"] for s in client.get("/api/v1/demo-scenes").json()["scenes"]] == [ULYSSE, HUNTINGTON]
    assert client.get(f"/api/v1/demo-scenes/{GRANDE}/quicklook").status_code == 404


def test_analyst_outline_is_labelled_as_not_auto_detected(tmp_path):
    app = create_app(tmp_path)
    incident_id = _register_fake_run(app, label=GRANDE)
    stage1_path = app.state.incident_store.incident_dir(incident_id) / "stage1.geojson"
    stage1 = json.loads(stage1_path.read_text())
    stage1["quality"]["detector"] = "analyst"
    stage1_path.write_text(json.dumps(stage1))

    scene = next(s for s in TestClient(app).get("/api/v1/demo-scenes").json()["scenes"] if s["id"] == GRANDE)
    assert scene["pipeline"]["detector"] == "analyst"
    assert "analyst" in scene["footprintLabel"] and "not auto-detected" in scene["footprintLabel"]


def test_ulysse_quicklook_is_served_from_the_sar_product(tmp_path):
    response = TestClient(create_app(tmp_path)).get(f"/api/v1/demo-scenes/{ULYSSE}/quicklook")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")


def test_registered_run_replaces_drawn_slick_with_pipeline_output(tmp_path):
    app = create_app(tmp_path)
    incident_id = _register_fake_run(app)

    scene = TestClient(app).get("/api/v1/demo-scenes").json()["scenes"][0]

    pipeline = scene["pipeline"]
    assert pipeline["incidentId"] == incident_id
    assert pipeline["detector"] == "darkspot"
    assert len(pipeline["detection"]["polygons"]) == 1 and pipeline["detection"]["areaKm2"] == 41.1
    assert pipeline["forecast"][0]["hours"] == 24 and pipeline["forecast"][0]["contour50"]
    assert pipeline["priority"] == "high"
    assert pipeline["viableTactics"] == ["mechanical_recovery"]
    assert pipeline["topCandidates"][0]["name"] == "CSL VIRGINIA"
    assert scene["backend"]["pipelineReady"] is True and scene["backend"]["mode"] == "pipeline"
    assert scene["slickAreaKm2"] == 41.1
    assert pipeline["hindcast"] is None  # no hindcast.json written for this incident


def test_hindcast_frames_are_served_when_present(tmp_path):
    app = create_app(tmp_path)
    incident_id = _register_fake_run(app)
    hindcast = {
        "method": "backtrack ...",
        "reconnection": {"median_gap_km": 10.0, "within_5km": 0.3},
        "frames": [{"hours": -2, "points": [[9.47, 43.25]]}, {"hours": 0, "points": [[9.45, 43.26]]}],
    }
    (app.state.incident_store.incident_dir(incident_id) / "hindcast.json").write_text(json.dumps(hindcast))

    served = TestClient(app).get("/api/v1/demo-scenes").json()["scenes"][0]["pipeline"]["hindcast"]
    assert [f["hours"] for f in served["frames"]] == [-2, 0]
    assert served["reconnection"]["median_gap_km"] == 10.0
