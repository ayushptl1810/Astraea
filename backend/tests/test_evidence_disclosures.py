from backend.pipeline.evidence.disclosures import classify, synthetic_fixture


REAL_DISCLOSURES = [
    "Stage 1 reported no slick; nothing to attribute.",
    "No AIS vessel could have reached the slick within 48 h.",
    "Dense traffic (600 candidates): particles per candidate cut to 20.",
    "Metocean download failed (ConnectionError: timed out); zero wind/current used, drift is diffusion only.",
    "MMSI 200000027: AIS silent 2025-03-01T01:31:32+00:00 to 2025-03-01T02:31:32+00:00; track interpolated as a straight line.",
]


def test_classify_maps_every_real_disclosure_to_a_known_category():
    result = classify(REAL_DISCLOSURES)
    assert [item.category for item in result] == [
        "no_detection",
        "no_ais_coverage",
        "dense_traffic",
        "metocean_fallback",
        "ais_gap",
    ]
    assert [item.severity for item in result] == ["blocker", "caveat", "info", "caveat", "info"]
    assert result[0].message == REAL_DISCLOSURES[0]


def test_missing_scene_footprint_is_not_reported_as_no_detection():
    result = classify(["No scene footprint from Stage 1: every simulated particle counts as observable."])
    assert result[0].category == "no_scene_footprint" and result[0].severity == "info"


def test_classify_unmatched_string_falls_back_to_info_other():
    result = classify(["some future disclosure text nobody wrote a pattern for yet"])
    assert result[0].category == "other" and result[0].severity == "info"


def test_classify_empty_list():
    assert classify([]) == []


def test_synthetic_fixture_is_a_caveat():
    disclosure = synthetic_fixture()
    assert disclosure.severity == "caveat" and disclosure.category == "synthetic_fixture"


def test_darkspot_detector_is_disclosed_and_unet_is_not():
    from backend.pipeline.evidence.disclosures import detector_method

    disclosure = detector_method("darkspot")
    assert disclosure.category == "detector_method" and disclosure.severity == "caveat"
    assert "not detected" in disclosure.message
    assert detector_method("unet") is None and detector_method(None) is None


def test_analyst_outline_is_disclosed_as_not_auto_detected():
    from backend.pipeline.evidence.disclosures import detector_method

    disclosure = detector_method("analyst")
    assert disclosure.category == "detector_method" and disclosure.severity == "caveat"
    assert "analyst" in disclosure.message and "not" in disclosure.message


def test_stage1_withheld_geometry_is_a_blocker():
    message = "Stage 1 withheld low-confidence geometry (fragmented_output, broad_output); nothing to attribute."
    result = classify([message])
    assert result[0].category == "stage1_low_confidence" and result[0].severity == "blocker"


def test_response_gap_is_a_caveat():
    result = classify(["Response data unavailable — fishing: RuntimeError: GFW_TOKEN not set"])
    assert result[0].category == "response_data_gap" and result[0].severity == "caveat"


HINDCAST = {
    "leadHours": 26.8,
    "observedFromHours": -10,
    "reconnection": {"median_gap_km": 1.8, "within_5km": 1.0},
    "frames": [],
}


def test_replay_discloses_the_bridge_and_the_unseen_early_release():
    from backend.pipeline.evidence.disclosures import replay_disclosures

    items = {d.category: d for d in replay_disclosures(HINDCAST)}
    assert "1.8 km" in items["replay_bridge"].message and "100%" in items["replay_bridge"].message
    unseen = items["observed_release_window"]
    assert "10 h" in unseen.message and "17 h" in unseen.message  # 26.8 - 10 = 16.8 -> ~17 h
    assert unseen.severity == "caveat"


def test_no_unseen_release_disclosure_when_oil_is_visible_from_the_start():
    from backend.pipeline.evidence.disclosures import replay_disclosures

    items = {d.category for d in replay_disclosures(dict(HINDCAST, observedFromHours=-26))}
    assert items == {"replay_bridge"}


def test_forward_only_replay_does_not_claim_a_bridged_source():
    from backend.pipeline.evidence.disclosures import replay_disclosures

    items = replay_disclosures({"source": None, "reconnection": None, "leadHours": 0.0, "observedFromHours": 0})
    assert [item.category for item in items] == ["forward_replay_only"]
