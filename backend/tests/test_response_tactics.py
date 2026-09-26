from backend.pipeline.response.tactics import recommend


def _tactics(wind, wave, current, viscosity=None):
    return {item["tactic"] for item in recommend(wind, wave, current, viscosity)}


def test_calm_conditions_favor_mechanical_recovery():
    assert "mechanical_recovery" in _tactics(wind=5.0, wave=0.4, current=0.2)


def test_high_waves_exclude_mechanical_recovery():
    assert "mechanical_recovery" not in _tactics(wind=5.0, wave=1.2, current=0.2)


def test_fast_current_excludes_mechanical_recovery():
    assert "mechanical_recovery" not in _tactics(wind=5.0, wave=0.4, current=0.6)


def test_moderate_wind_favors_dispersant_when_viscosity_known_and_low():
    assert "dispersant" in _tactics(wind=8.0, wave=0.5, current=0.2, viscosity=2000)


def test_dispersant_excluded_above_extreme_wind():
    assert "dispersant" not in _tactics(wind=15.0, wave=3.5, current=0.2, viscosity=2000)


def test_recommend_degrades_gracefully_when_viscosity_unknown():
    result = recommend(wind_speed_ms=8.0, wave_height_m=0.5, current_speed_ms=0.2, oil_viscosity_cst=None)
    dispersant = next(item for item in result if item["tactic"] == "dispersant")
    assert dispersant["confidence"] == "marginal"
    assert "unknown" in dispersant["source"]


def test_in_situ_burn_present_when_waves_match_thickness_not_modeled():
    result = recommend(wind_speed_ms=10.0, wave_height_m=0.7, current_speed_ms=0.2)
    assert any(item["tactic"] == "in_situ_burn" for item in result)


def test_natural_attenuation_never_recommended_as_primary():
    for result in (recommend(1, 0.1, 0.1), recommend(20, 5, 2)):
        assert all(item["tactic"] != "natural_attenuation" or item["confidence"] == "not recommended" for item in result)


def test_every_recommendation_cites_a_source():
    for item in recommend(wind_speed_ms=8.0, wave_height_m=0.5, current_speed_ms=0.2, oil_viscosity_cst=2000):
        assert item["source"]
