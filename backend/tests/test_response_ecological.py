from shapely.geometry import box

from response import ecological
from response.ecological import fetch_mpas, priority_score


SLICK = box(71.0, 19.0, 71.02, 19.01)
MPAS = [
    {"name": "Overlapping Reserve", "geometry": box(71.005, 19.002, 71.03, 19.02).__geo_interface__},
    {"name": "Nearby Sanctuary", "geometry": box(71.10, 19.10, 71.12, 19.12).__geo_interface__},
    {"name": "Far Reserve", "geometry": box(72.0, 20.0, 72.02, 20.02).__geo_interface__},
]


def test_priority_high_when_slick_overlaps_mpa_even_if_centroid_outside():
    edge_slick = box(70.99, 18.99, 71.006, 19.003)
    result = priority_score(edge_slick, MPAS)
    assert result["priority"] == "high"
    assert "Overlapping Reserve" in result["overlapping_mpas"]


def test_priority_medium_within_10km_no_overlap():
    non_overlapping = box(70.90, 18.90, 70.95, 18.95)
    result = priority_score(non_overlapping, MPAS)
    assert result["priority"] != "low"


def test_priority_low_when_far_from_everything():
    result = priority_score(box(60.0, 10.0, 60.02, 10.02), MPAS)
    assert result["priority"] == "low"
    assert result["overlapping_mpas"] == []


def test_data_coverage_string_present_and_honest():
    result = priority_score(SLICK, MPAS)
    assert "MPA" in result["data_coverage"] and "ports" in result["data_coverage"]


def test_no_mpas_in_range_gives_null_nearest():
    result = priority_score(SLICK, [])
    assert result["nearest_mpa"] is None and result["priority"] == "low"


def test_fetch_mpas_uses_v4_shape_and_cache(tmp_path, monkeypatch):
    calls = []

    def fake_request(params):
        calls.append(params)
        return {
            "protected_areas": [
                {
                    "site_id": 123,
                    "name_english": "Marine Reserve",
                    "geojson": {
                        "type": "Feature",
                        "geometry": box(71.0, 19.0, 71.1, 19.1).__geo_interface__,
                    },
                },
                {
                    "site_id": 456,
                    "name_english": "Outside Area",
                    "geojson": {
                        "type": "Feature",
                        "geometry": box(75.0, 25.0, 75.1, 25.1).__geo_interface__,
                    },
                },
            ]
        }

    monkeypatch.setattr(ecological, "_request_json", fake_request)
    cache = tmp_path / "mpas.json"
    result = fetch_mpas((70.9, 18.9, 71.2, 19.2), str(cache), token="test-token")
    assert [item["name"] for item in result] == ["Marine Reserve"]
    assert calls[0]["marine"] == "true"
    assert calls[0]["with_geometry"] == "true"
    cached = fetch_mpas((70.9, 18.9, 71.2, 19.2), str(cache))
    assert cached[0]["name"] == result[0]["name"]
    assert cached[0]["geometry"]["type"] == "Polygon"
    assert len(calls) == 1
