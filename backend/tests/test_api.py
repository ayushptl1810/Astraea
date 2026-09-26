import json

from fastapi.testclient import TestClient

from backend.main import create_app


STAGE1 = {
    "type": "FeatureCollection",
    "detection_time": "2025-03-01T06:00:00Z",
    "source": "test-scene",
    "features": [],
}
AIS = "MMSI,BaseDateTime,LAT,LON,SOG,COG\n200000001,2025-03-01T05:00:00Z,19.0,71.0,10,90\n"


def client(tmp_path):
    return TestClient(create_app(tmp_path))


def test_health_endpoint(tmp_path):
    response = client(tmp_path).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_incident_stores_validated_inputs_without_using_client_paths(tmp_path):
    response = client(tmp_path).post(
        "/api/v1/incidents",
        files={
            "stage1_geojson": ("scene.geojson", json.dumps(STAGE1), "application/geo+json"),
            "ais_csv": ("traffic.csv", AIS, "text/csv"),
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert len(body["incident_id"]) == 32
    assert body["status"] == "created"
    assert body["artifacts"] == ["ais.csv", "stage1.geojson"]
    assert (tmp_path / body["incident_id"] / "stage1.geojson").exists()
    assert not (tmp_path / "scene.geojson").exists()


def test_create_incident_rejects_invalid_stage1_document(tmp_path):
    response = client(tmp_path).post(
        "/api/v1/incidents",
        files={
            "stage1_geojson": ("scene.geojson", '{"type": "NotAFeatureCollection"}', "application/geo+json"),
        },
    )

    assert response.status_code == 422
    assert "FeatureCollection" in response.json()["detail"]


def test_create_incident_requires_stage1_or_sar_input(tmp_path):
    response = client(tmp_path).post(
        "/api/v1/incidents",
        files={"ais_csv": ("traffic.csv", AIS, "text/csv")},
    )

    assert response.status_code == 422


def test_tactics_endpoint_validates_and_returns_all_applicable_tactics(tmp_path):
    response = client(tmp_path).post(
        "/api/v1/response/tactics",
        json={
            "wind_speed_ms": 8.0,
            "wave_height_m": 0.5,
            "current_speed_ms": 0.2,
        },
    )

    assert response.status_code == 200
    tactics = {item["tactic"] for item in response.json()}
    assert {"mechanical_recovery", "dispersant", "natural_attenuation"} <= tactics


def test_icg_regions_endpoint_returns_authority_overlay(tmp_path):
    response = client(tmp_path).get("/api/v1/response/icg-regions")

    assert response.status_code == 200
    assert len(response.json()["regions"]) == 5


def test_result_endpoints_serve_pipeline_artifacts(tmp_path):
    app = create_app(tmp_path)
    test_client = TestClient(app)
    created = test_client.post(
        "/api/v1/incidents",
        files={"stage1_geojson": ("scene.geojson", json.dumps(STAGE1), "application/geo+json")},
    )
    incident_id = created.json()["incident_id"]
    store = app.state.incident_store
    store.write_artifact(incident_id, "attribution.json", b'{"ranking": []}')
    store.write_artifact(incident_id, "forecast/forecast.json", b'{"horizons": []}')
    store.write_artifact(incident_id, "evidence/evidence.json", b'{"scope_disclaimer": "test"}')
    store.write_artifact(incident_id, "evidence/evidence.md", b"# Evidence")

    assert test_client.get(f"/api/v1/incidents/{incident_id}/attribution").json() == {"ranking": []}
    assert test_client.get(f"/api/v1/incidents/{incident_id}/forecast").json() == {"horizons": []}
    assert test_client.get(f"/api/v1/incidents/{incident_id}/evidence").json() == {"scope_disclaimer": "test"}
    assert test_client.get(f"/api/v1/incidents/{incident_id}/evidence/markdown").text == "# Evidence"


def test_incident_run_is_accepted_as_an_async_job(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    response = TestClient(app).post(
        "/api/v1/incidents",
        files={
            "stage1_geojson": ("scene.geojson", json.dumps(STAGE1), "application/geo+json"),
            "ais_csv": ("traffic.csv", AIS, "text/csv"),
        },
    )
    incident_id = response.json()["incident_id"]

    def fake_start(_incident_id, _options):
        record = app.state.incident_store.get(_incident_id)
        record["status"] = "queued"
        return record

    monkeypatch.setattr(app.state.pipeline_orchestrator, "start", fake_start)
    run = TestClient(app).post(f"/api/v1/incidents/{incident_id}/run", json={})

    assert run.status_code == 202
    assert run.json()["status"] == "queued"


def test_missing_artifact_returns_not_found(tmp_path):
    response = client(tmp_path).get("/api/v1/incidents/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/forecast")

    assert response.status_code == 404


def test_api_key_is_enforced_when_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY", "test-secret")
    secured = TestClient(create_app(tmp_path))

    assert secured.get("/health").status_code == 200
    assert secured.post(
        "/api/v1/response/tactics",
        json={"wind_speed_ms": 8, "wave_height_m": 0.5, "current_speed_ms": 0.2},
    ).status_code == 401
    assert secured.post(
        "/api/v1/response/tactics",
        headers={"X-API-Key": "test-secret"},
        json={"wind_speed_ms": 8, "wave_height_m": 0.5, "current_speed_ms": 0.2},
    ).status_code == 200
