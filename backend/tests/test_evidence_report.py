import json

from attribution.config import Config
from attribution.synthetic import twin
from evidence import pipeline, render, report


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


def test_report_appends_stage1_known_issue_unless_synthetic(tmp_path):
    twin(2, str(tmp_path / "twin"), cfg=Config(max_age_h=36, n_particles=20))
    synthetic_model = report.build(str(tmp_path / "twin"), is_synthetic=True)
    real_model = report.build(str(tmp_path / "twin"), is_synthetic=False)
    categories_synth = {item["category"] for item in synthetic_model["uncertainty"]["disclosures"]}
    categories_real = {item["category"] for item in real_model["uncertainty"]["disclosures"]}
    assert "stage1_known_issue" not in categories_synth
    assert "stage1_known_issue" in categories_real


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
