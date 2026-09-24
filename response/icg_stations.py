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
