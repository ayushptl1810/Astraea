import json

from backend.pipeline.attribution.config import Config
from backend.pipeline.attribution.synthetic import twin
from backend.pipeline.tracking.db import history, ingest, repeat_offenders


def _fabricate_incident(tmp_path, name, mmsi, posterior):
    incident_dir = tmp_path / name
    incident_dir.mkdir()
    payload = {
        "incident_id": name,
        "detection_time": f"2025-03-01T06:{len(name):02d}:00+00:00",
        "ranking": [{"mmsi": mmsi, "name": "SYN", "posterior": posterior, "label": "possible source"}],
        "null_hypothesis": {"posterior": 1 - posterior},
        "source": "fabricated",
    }
    path = incident_dir / "attribution.json"
    path.write_text(json.dumps(payload))
    return path


def test_ingest_is_idempotent_reingesting_same_incident_does_not_duplicate(tmp_path):
    db_path = str(tmp_path / "tracking.db")
    path = _fabricate_incident(tmp_path, "incident_a", mmsi=111, posterior=0.4)
    ingest(db_path, str(path))
    ingest(db_path, str(path))
    assert len(history(db_path, 111)) == 1


def test_repeat_offender_flagged_even_when_no_single_incident_reaches_suspect_label(tmp_path):
    db_path = str(tmp_path / "tracking.db")
    for i, posterior in enumerate((0.35, 0.32, 0.40)):
        path = _fabricate_incident(tmp_path, f"incident_{i}", mmsi=222, posterior=posterior)
        ingest(db_path, str(path))
    offenders = repeat_offenders(db_path, min_incidents=2, min_posterior=0.3)
    assert any(item["mmsi"] == 222 and item["n_incidents"] == 3 for item in offenders)
    total = next(item["cumulative_posterior"] for item in offenders if item["mmsi"] == 222)
    assert abs(total - (0.35 + 0.32 + 0.40)) < 1e-9


def test_history_returns_newest_first_across_twin_incidents(tmp_path):
    db_path = str(tmp_path / "tracking.db")
    twin(0, str(tmp_path / "t0"), cfg=Config(max_age_h=36, n_particles=20))
    twin(1, str(tmp_path / "t1"), cfg=Config(max_age_h=36, n_particles=20))
    for name in ("t0", "t1"):
        ingest(db_path, str(tmp_path / name / "attribution.json"))
    with open(tmp_path / "t0" / "attribution.json") as file:
        mmsi0 = json.load(file)["ranking"][0]["mmsi"]
    sightings = history(db_path, mmsi0)
    assert len(sightings) >= 1 and sightings[0]["mmsi"] == mmsi0


def test_repeat_offenders_below_min_posterior_excluded(tmp_path):
    db_path = str(tmp_path / "tracking.db")
    for i in range(3):
        path = _fabricate_incident(tmp_path, f"weak_{i}", mmsi=333, posterior=0.1)
        ingest(db_path, str(path))
    assert repeat_offenders(db_path, min_incidents=2, min_posterior=0.3) == []
