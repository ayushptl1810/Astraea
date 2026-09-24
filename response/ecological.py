"""USP 2: MPA-based ecological priority overlay.

MVP coverage is limited to marine protected-area boundaries from Protected
Planet. Ports and fishing-effort layers are intentionally not implied.
"""

from __future__ import annotations

import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pyproj import Transformer
from shapely.geometry import box, shape
from shapely.ops import transform as shapely_transform


PROTECTED_PLANET_SEARCH_URL = "https://api.protectedplanet.net/v4/protected_areas/search"
NEARBY_KM = 10.0
DATA_COVERAGE_NOTE = (
    "MPA boundaries only (Protected Planet/WDPA); ports and fishing-effort layers "
    "not included in this MVP"
)


def _as_geometry(value):
    return value if hasattr(value, "geom_type") else shape(value)


def _distance_km(first, second) -> float:
    center = first.centroid
    transformer = Transformer.from_crs(
        "EPSG:4326",
        f"+proj=aeqd +lat_0={center.y} +lon_0={center.x} +units=m +datum=WGS84",
        always_xy=True,
    )
    to_metric = transformer.transform
    return shapely_transform(to_metric, first).distance(
        shapely_transform(to_metric, second)
    ) / 1000.0


def priority_score(geometry, mpas: list[dict]) -> dict:
    """Classify geometry as high/medium/low based on MPA overlap and distance."""

    geometry = _as_geometry(geometry)
    overlapping = []
    nearest_name = None
    nearest_km = None
    for mpa in mpas:
        protected_area = _as_geometry(mpa["geometry"])
        if geometry.intersects(protected_area):
            overlapping.append(mpa["name"])
            if nearest_km is None or nearest_km > 0.0:
                nearest_name, nearest_km = mpa["name"], 0.0
            continue
        distance_km = _distance_km(geometry, protected_area)
        if nearest_km is None or distance_km < nearest_km:
            nearest_name, nearest_km = mpa["name"], distance_km

    if overlapping:
        priority = "high"
    elif nearest_km is not None and nearest_km <= NEARBY_KM:
        priority = "medium"
    else:
        priority = "low"

    return {
        "nearest_mpa": (
            {"name": nearest_name, "distance_km": round(nearest_km, 2)}
            if nearest_name is not None
            else None
        ),
        "overlapping_mpas": overlapping,
        "priority": priority,
        "data_coverage": DATA_COVERAGE_NOTE,
    }


def _request_json(params: dict) -> dict:
    query = urlencode(params)
    request = Request(
        f"{PROTECTED_PLANET_SEARCH_URL}?{query}",
        headers={"User-Agent": "SIH26-147-response-priority/1.0"},
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch_mpas(
    bbox: tuple[float, float, float, float],
    cache_path: str,
    token: str | None = None,
) -> list[dict]:
    """Fetch and cache marine protected areas intersecting ``bbox``.

    Protected Planet v4 filters by country/marine status rather than bbox, so
    the API result is filtered locally. ``WDPA_COUNTRY_ISO3`` defaults to IND
    for this India-focused project and can be changed for another scene.
    """

    if os.path.exists(cache_path):
        with open(cache_path) as file:
            return json.load(file)
    if len(bbox) != 4:
        raise ValueError("bbox must be (min_lon, min_lat, max_lon, max_lat)")
    min_lon, min_lat, max_lon, max_lat = (float(value) for value in bbox)
    if not min_lon < max_lon or not min_lat < max_lat:
        raise ValueError("bbox must have increasing longitude and latitude bounds")

    api_token = token or os.environ.get("WDPA_TOKEN")
    if not api_token:
        raise RuntimeError("WDPA_TOKEN is required for Protected Planet API access")

    country = os.environ.get("WDPA_COUNTRY_ISO3", "IND")
    region = box(min_lon, min_lat, max_lon, max_lat)
    areas = []
    page = 1
    per_page = 50
    while True:
        payload = _request_json(
            {
                "token": api_token,
                "country": country,
                "marine": "true",
                "with_geometry": "true",
                "page": page,
                "per_page": per_page,
            }
        )
        records = payload.get("protected_areas", [])
        for record in records:
            feature = record.get("geojson") or {}
            geometry = feature.get("geometry") if feature.get("type") == "Feature" else feature
            if not geometry:
                continue
            if region.intersects(shape(geometry)):
                areas.append(
                    {
                        "name": record.get("name_english") or record.get("name") or str(record.get("site_id")),
                        "geometry": geometry,
                    }
                )
        if len(records) < per_page:
            break
        page += 1

    os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
    with open(cache_path, "w") as file:
        json.dump(areas, file)
    return areas
