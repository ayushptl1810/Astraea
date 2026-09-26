"""Official Indian Coast Guard coordinating-authority regions.

This is intentionally an authority overlay, not nearest-station routing. The
official organisation page identifies five regions and their headquarters;
exact station proximity and live asset positions remain out of scope.
"""

from copy import deepcopy


OFFICIAL_SOURCE = "https://www.indiancoastguard.gov.in/coast-guard-organisation"

_REGIONS = (
    {"region": "North-West", "headquarters": "Gandhinagar", "source": OFFICIAL_SOURCE},
    {"region": "West", "headquarters": "Mumbai", "source": OFFICIAL_SOURCE},
    {"region": "East", "headquarters": "Chennai", "source": OFFICIAL_SOURCE},
    {"region": "North-East", "headquarters": "Kolkata", "source": OFFICIAL_SOURCE},
    {"region": "Andaman & Nicobar", "headquarters": "Port Blair", "source": OFFICIAL_SOURCE},
)


def coordinating_regions() -> list[dict]:
    """Return copies of the five official region/headquarters records."""
    return deepcopy(_REGIONS)


INDIA_WATERS = (65.0, 4.0, 95.0, 25.0)  # lon/lat box around India's EEZ
SOUTHERN_TIP_LON = 77.5  # Kanyakumari: west coast vs east coast
WEST_SPLIT_LAT = 20.2  # Maharashtra/Gujarat coast boundary (Daman)
EAST_SPLIT_LAT = 19.1  # Andhra Pradesh/Odisha coast boundary


def region_for(longitude: float, latitude: float) -> dict | None:
    """Coordinating ICG region for a point, or None outside Indian waters.

    ponytail: coastline split by fixed lat/lon lines, not the official
    maritime boundaries; neighbouring-country waters inside the box are
    misassigned. Swap in real region polygons if exact jurisdiction matters.
    """

    min_lon, min_lat, max_lon, max_lat = INDIA_WATERS
    if not (min_lon <= longitude <= max_lon and min_lat <= latitude <= max_lat):
        return None
    if longitude >= 91.5 and latitude <= 14.5:
        name = "Andaman & Nicobar"
    elif longitude < SOUTHERN_TIP_LON:
        name = "North-West" if latitude >= WEST_SPLIT_LAT else "West"
    else:
        name = "North-East" if latitude >= EAST_SPLIT_LAT else "East"
    region = next(item for item in _REGIONS if item["region"] == name)
    return {**region, "basis": "approximate coastline split, not official boundary"}
