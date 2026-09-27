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


SACEP_SOURCE = "https://sacep.org/programmes/south-asian-seas/regional-oil-spill-contingency-plan"

# ponytail: neighbouring-EEZ bounding boxes, not official maritime boundaries —
# same honesty tradeoff as INDIA_WATERS above. Swap in real EEZ polygons if a
# precise transboundary trigger ever matters.
_NEIGHBOR_EEZ = (
    {"country": "Sri Lanka", "bbox": (79.0, 5.0, 82.5, 10.0), "authority": "Sri Lanka Coast Guard / MEPA"},
    {"country": "Bangladesh", "bbox": (88.0, 20.5, 92.7, 23.0), "authority": "Bangladesh Coast Guard / DoE"},
    {"country": "Pakistan", "bbox": (60.8, 23.5, 68.0, 25.5), "authority": "Pakistan Maritime Security Agency"},
)


def cross_border_check(points: list[tuple[float, float]]) -> dict | None:
    """SACEP transboundary flag if any given (lon, lat) falls in a neighbour's EEZ box.

    ``points`` should include the slick centroid and the forecast cone's extent
    so a spill that drifts toward a border triggers this even if it was
    detected well inside Indian waters.
    """

    for longitude, latitude in points:
        for neighbor in _NEIGHBOR_EEZ:
            min_lon, min_lat, max_lon, max_lat = neighbor["bbox"]
            if min_lon <= longitude <= max_lon and min_lat <= latitude <= max_lat:
                return {
                    "country": neighbor["country"],
                    "authority": neighbor["authority"],
                    "sacep_notification": True,
                    "basis": "approximate EEZ bounding box, not official maritime boundary",
                    "source": SACEP_SOURCE,
                }
    return None
