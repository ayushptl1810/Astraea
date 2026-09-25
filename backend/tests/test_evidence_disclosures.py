from evidence.disclosures import classify, stage1_known_issue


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


def test_classify_unmatched_string_falls_back_to_info_other():
    result = classify(["some future disclosure text nobody wrote a pattern for yet"])
    assert result[0].category == "other" and result[0].severity == "info"


def test_classify_empty_list():
    assert classify([]) == []


def test_stage1_known_issue_is_a_blocker():
    disclosure = stage1_known_issue()
    assert disclosure.severity == "blocker" and disclosure.category == "stage1_known_issue"
    assert "issue.md" in disclosure.message or "displaced" in disclosure.message
