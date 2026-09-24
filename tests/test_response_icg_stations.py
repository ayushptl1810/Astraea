from response.icg_stations import coordinating_regions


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
