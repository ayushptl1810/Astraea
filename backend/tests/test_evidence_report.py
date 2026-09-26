import json

from backend.pipeline.attribution.config import Config
from backend.pipeline.attribution.synthetic import twin
from backend.pipeline.evidence import pipeline, render, report


SCOPE_DISCLAIMER = "Investigative evidence packet, not proof of liability."


def test_report_traces_every_field_to_the_twin_fixture(tmp_path):
    result = twin(0, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    assert result["culprit_rank1"]
    with open(tmp_path / "twin" / "attribution.json") as file:
        attribution = json.load(file)
    top = attribution["ranking"][0]

    model = report.build(str(tmp_path / "twin"), is_synthetic=True)

    assert model["incident_id"] == attribution["incident_id"]
    assert model["scope_disclaimer"] == SCOPE_DISCLAIMER
    assert model["attribution"]["ranking"][0]["mmsi"] == top["mmsi"]
    assert model["attribution"]["null_hypothesis"]["posterior"] == attribution["null_hypothesis"]["posterior"]
    assert model["detection"]["detection_time"] == attribution["detection_time"]
    assert model["forecast"] is None and model["repeat_offender"] is None


def test_report_shows_ais_gaps_for_every_ranked_vessel_not_just_top_three(tmp_path):
    twin(1, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20, release_step_min=15))
    with open(tmp_path / "twin" / "attribution.json") as file:
        attribution = json.load(file)
    assert attribution["ranking"]

    model = report.build(str(tmp_path / "twin"), is_synthetic=True)

    reported_mmsis = {window["mmsi"] for window in model["timeline"]["candidate_windows"]}
    ranked_mmsis = {item["mmsi"] for item in attribution["ranking"]}
    assert reported_mmsis == ranked_mmsis
    for window, item in zip(model["timeline"]["candidate_windows"], attribution["ranking"]):
        assert window["ais_gaps"] == item.get("ais_gaps", [])


def test_report_flags_synthetic_only_when_synthetic(tmp_path):
    twin(2, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    synthetic_model = report.build(str(tmp_path / "twin"), is_synthetic=True)
    real_model = report.build(str(tmp_path / "twin"), is_synthetic=False)
    categories_synth = {item["category"] for item in synthetic_model["uncertainty"]["disclosures"]}
    categories_real = {item["category"] for item in real_model["uncertainty"]["disclosures"]}
    assert "synthetic_fixture" in categories_synth
    assert "synthetic_fixture" not in categories_real
    assert "stage1_known_issue" not in categories_real


def test_report_includes_priority_and_tactics_with_gaps_disclosed(tmp_path):
    twin(5, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    priority = {
        "priority": "high",
        "drivers": ["slick overlaps 1 protected area(s)"],
        "nearest_protected_area": {"name": "Marine National Park", "distance_km": 0.0},
        "species": {"species_recorded": 10, "threatened_count": 1, "threatened": [{"name": "X", "category": "EN"}]},
        "fishing": None,
        "gaps": ["fishing: RuntimeError: GFW_TOKEN not set"],
    }
    tactics = {
        "conditions": {"wind_speed_ms": 6.0, "wave_height_m": 0.5, "current_speed_ms": 0.2},
        "tactics": [{"tactic": "mechanical_recovery", "confidence": "meets threshold", "source": "NOAA"}],
        "coordinating_authority": {"region": "West", "headquarters": "Mumbai"},
        "gaps": [],
    }
    (tmp_path / "twin" / "priority.json").write_text(json.dumps(priority))
    (tmp_path / "twin" / "tactics.json").write_text(json.dumps(tactics))

    model = report.build(str(tmp_path / "twin"), is_synthetic=True)
    assert model["response"]["priority"]["priority"] == "high"
    assert model["response"]["tactics"]["coordinating_authority"]["region"] == "West"
    gaps = [d for d in model["uncertainty"]["disclosures"] if d["category"] == "response_data_gap"]
    assert len(gaps) == 1 and "GFW_TOKEN" in gaps[0]["message"]

    markdown = render.to_markdown(model)
    assert "## Response priority" in markdown and "## Response tactics" in markdown
    assert "Indian Coast Guard West (Mumbai)" in markdown and "mechanical_recovery" in markdown


def test_markdown_has_every_section_and_exact_disclaimer(tmp_path):
    twin(3, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    model = report.build(str(tmp_path / "twin"), is_synthetic=True)
    markdown = render.to_markdown(model)
    for heading in ("Detection", "Attribution", "Timeline", "Uncertainty"):
        assert heading in markdown
    assert SCOPE_DISCLAIMER in markdown


def test_pipeline_run_writes_both_files(tmp_path):
    twin(4, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    pipeline.run(str(tmp_path / "twin"), str(tmp_path / "out"), is_synthetic=True)
    assert (tmp_path / "out" / "evidence.json").exists()
    assert (tmp_path / "out" / "evidence.md").exists()


def test_report_includes_the_replay_and_its_disclosures_when_present(tmp_path):
    twin(6, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    hindcast = {"method": "backtrack ...", "leadHours": 26.8, "observedFromHours": -10,
                "reconnection": {"median_gap_km": 1.8, "within_5km": 1.0}, "frames": [{"hours": 0, "points": [[1, 2]]}]}
    (tmp_path / "twin" / "hindcast.json").write_text(json.dumps(hindcast))

    model = report.build(str(tmp_path / "twin"), is_synthetic=True)
    assert model["replay"]["observed_from_hours"] == -10 and model["replay"]["median_gap_km"] == 1.8
    assert "frames" not in model["replay"]  # the report carries the summary, not the particle cloud
    categories = {d["category"] for d in model["uncertainty"]["disclosures"]}
    assert {"replay_bridge", "observed_release_window"} <= categories
    assert "## Source-to-SAR replay" in render.to_markdown(model)
