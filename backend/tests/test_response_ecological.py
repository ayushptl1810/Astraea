import json

from shapely.geometry import box

from backend.pipeline.response import ecological
from backend.pipeline.response.ecological import (
    assess,
    fetch_fishing,
    fetch_protected_areas,
    fetch_species,
    priority_score,
)


SLICK = box(71.0, 19.0, 71.02, 19.01)
AREAS = [
    {"name": "Overlapping Reserve", "geometry": box(71.005, 19.002, 71.03, 19.02).__geo_interface__},
    {"name": "Nearby Sanctuary", "geometry": box(71.10, 19.10, 71.12, 19.12).__geo_interface__},
    {"name": "Far Reserve", "geometry": box(72.0, 20.0, 72.02, 20.02).__geo_interface__},
]


def _ring(x0, y0, x1, y1):
    return [{"lon": x, "lat": y} for x, y in [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]


def test_priority_high_when_slick_overlaps_area_even_if_centroid_outside():
    edge_slick = box(70.99, 18.99, 71.006, 19.003)
    result = priority_score(edge_slick, AREAS)
    assert result["priority"] == "high"
    assert "Overlapping Reserve" in result["overlapping_protected_areas"]


def test_priority_medium_within_10km_no_overlap():
    result = priority_score(box(70.90, 18.90, 70.95, 18.95), AREAS)
    assert result["priority"] == "medium"


def test_priority_low_when_far_from_everything():
    result = priority_score(box(60.0, 10.0, 60.02, 10.02), AREAS)
    assert result["priority"] == "low"
    assert result["overlapping_protected_areas"] == []


def test_species_and_fishing_each_raise_one_level():
    far = box(60.0, 10.0, 60.02, 10.02)
    species = {"species_recorded": 900, "threatened_count": 12, "threatened": []}
    fishing = {"fishing_hours": 5000.0, "vessels": 40, "top_flags": [], "window": "x"}
    assert priority_score(far, AREAS, species=species)["priority"] == "medium"
    result = priority_score(far, AREAS, species=species, fishing=fishing)
    assert result["priority"] == "high" and len(result["drivers"]) == 2


def test_no_areas_gives_null_nearest():
    result = priority_score(SLICK, [])
    assert result["nearest_protected_area"] is None and result["priority"] == "low"


def test_overpass_way_and_relation_become_polygons(monkeypatch):
    payload = {
        "elements": [
            {"type": "way", "id": 1, "tags": {"name": "Way Reserve"}, "geometry": _ring(71, 19, 71.1, 19.1)},
            {
                "type": "relation",
                "id": 2,
                "tags": {"name": "Relation Park", "protect_class": "2"},
                "members": [
                    {"role": "outer", "geometry": _ring(72, 20, 72.1, 20.1)[:3]},
                    {"role": "outer", "geometry": _ring(72, 20, 72.1, 20.1)[2:]},
                ],
            },
            {"type": "way", "id": 3, "tags": {}, "geometry": _ring(73, 21, 73.1, 21.1)[:3]},  # open way
        ]
    }
    monkeypatch.setattr(ecological, "_http_json", lambda url, **kw: payload)
    areas = fetch_protected_areas((70.0, 18.0, 74.0, 22.0))
    assert [a["name"] for a in areas] == ["Way Reserve", "Relation Park"]
    assert areas[1]["protect_class"] == "2"
    assert all(a["geometry"]["type"] in {"Polygon", "MultiPolygon"} for a in areas)


def test_overpass_falls_back_to_mirror(monkeypatch):
    calls = []

    def fake(url, **kw):
        calls.append(url)
        if url == ecological.OVERPASS_URLS[0]:
            raise ValueError("html error page")
        return {"elements": []}

    monkeypatch.setattr(ecological, "_http_json", fake)
    assert fetch_protected_areas((70.0, 18.0, 74.0, 22.0)) == []
    assert calls == list(ecological.OVERPASS_URLS)


def test_species_counts_only_cr_en_vu(monkeypatch):
    def fake(url, **kw):
        if "/redlist" in url:
            return {
                "results": [
                    {"scientificName": "A", "category": "VU", "class": "Aves"},
                    {"scientificName": "B", "category": "CR", "class": "Mammalia"},
                    {"scientificName": "C", "category": "NT", "class": "Aves"},
                ]
            }
        return {"total": 2108}

    monkeypatch.setattr(ecological, "_http_json", fake)
    species = fetch_species((70.0, 18.0, 71.0, 19.0))
    assert species["species_recorded"] == 2108
    assert species["threatened_count"] == 2
    assert [s["name"] for s in species["threatened"]] == ["B", "A"]


def test_fishing_sums_flags_and_sends_bearer(monkeypatch):
    seen = {}

    def fake(url, data=None, headers=None):
        seen.update(url=url, headers=headers, body=json.loads(data))
        return {
            "entries": [
                {
                    "public-global-fishing-effort:v3.0": [
                        {"flag": "IND", "hours": 900.5, "vesselIDs": 30},
                        {"flag": "LKA", "hours": 99.5, "vesselIDs": 4},
                    ]
                }
            ]
        }

    monkeypatch.setattr(ecological, "_http_json", fake)
    fishing = fetch_fishing(SLICK, token="t")
    assert fishing["fishing_hours"] == 1000.0 and fishing["vessels"] == 34
    assert fishing["top_flags"][0]["flag"] == "IND"
    assert seen["headers"]["Authorization"] == "Bearer t"
    assert seen["body"]["geojson"]["type"] == "Polygon"


def test_fishing_aggregates_hotspot_cells_by_rounded_position(monkeypatch):
    def fake(url, data=None, headers=None):
        return {
            "entries": [
                {
                    "public-global-fishing-effort:v3.0": [
                        {"flag": "IND", "hours": 5.0, "vesselIDs": 1, "lat": 18.001, "lon": 70.001},
                        {"flag": "LKA", "hours": 3.0, "vesselIDs": 1, "lat": 18.002, "lon": 70.002},
                        {"flag": "IND", "hours": 2.0, "vesselIDs": 1, "lat": 19.5, "lon": 71.5},
                    ]
                }
            ]
        }

    monkeypatch.setattr(ecological, "_http_json", fake)
    fishing = fetch_fishing(SLICK, token="t")
    assert fishing["hotspots"][0] == {"lat": 18.0, "lon": 70.0, "hours": 8.0}
    assert fishing["hotspots"][1] == {"lat": 19.5, "lon": 71.5, "hours": 2.0}


def test_assess_reports_failed_source_as_gap_and_retries_only_it(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ecological, "fetch_protected_areas", lambda bbox: calls.append("pa") or AREAS)
    monkeypatch.setattr(
        ecological,
        "fetch_species",
        lambda bbox: calls.append("sp") or {"species_recorded": 1, "threatened_count": 0, "threatened": []},
    )

    def no_token(geometry, token=None):
        calls.append("fi")
        raise RuntimeError("GFW_TOKEN not set")

    monkeypatch.setattr(ecological, "fetch_fishing", no_token)
    cache = tmp_path / "ecology_sources.json"
    result = assess(SLICK, str(cache))
    assert result["priority"] == "high"
    assert result["fishing"] is None
    assert result["gaps"] == ["fishing: RuntimeError: GFW_TOKEN not set"]
    assert result["protected_areas"][0]["geometry"]["type"] == "Polygon"
    assert result["protected_areas"][0]["overlaps"] is True

    calls.clear()
    assess(SLICK, str(cache))
    assert calls == ["fi"]
