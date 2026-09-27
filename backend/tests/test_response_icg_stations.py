import pytest

from backend.pipeline.response.icg_stations import coordinating_regions, cross_border_check, region_for


@pytest.mark.parametrize(
    ("lon", "lat", "region"),
    [
        (69.8, 22.5, "North-West"),  # Gulf of Kutch
        (72.8, 18.9, "West"),  # Mumbai
        (75.5, 11.0, "West"),  # Kerala coast
        (80.3, 13.1, "East"),  # Chennai
        (87.0, 21.0, "North-East"),  # Odisha / Bengal
        (92.7, 11.6, "Andaman & Nicobar"),  # Port Blair
    ],
)
def test_region_for_known_coastal_points(lon, lat, region):
    assert region_for(lon, lat)["region"] == region


def test_region_for_outside_indian_waters_is_none():
    assert region_for(48.7, 28.4) is None  # Kuwait


def test_coast_guard_overlay_lists_the_five_official_regions():
    regions = coordinating_regions()
    assert len(regions) == 5
    assert {item["region"] for item in regions} == {
        "North-West",
        "West",
        "East",
        "North-East",
        "Andaman & Nicobar",
    }
    assert {item["headquarters"] for item in regions} == {
        "Gandhinagar",
        "Mumbai",
        "Chennai",
        "Kolkata",
        "Port Blair",
    }


def test_coast_guard_overlay_returns_copies():
    first = coordinating_regions()
    first[0]["region"] = "changed"
    assert coordinating_regions()[0]["region"] == "North-West"


def test_cross_border_check_flags_sri_lanka():
    result = cross_border_check([(80.5, 7.5)])  # inside Sri Lanka's box
    assert result["country"] == "Sri Lanka"
    assert result["sacep_notification"] is True


def test_cross_border_check_none_when_all_points_indian():
    assert cross_border_check([(72.8, 18.9), (80.3, 13.1)]) is None


def test_cross_border_check_checks_every_point():
    # first point is inside India, second drifts into Bangladesh's box
    result = cross_border_check([(72.8, 18.9), (90.0, 21.5)])
    assert result["country"] == "Bangladesh"
