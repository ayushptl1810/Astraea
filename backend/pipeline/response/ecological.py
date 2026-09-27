"""USP 2: ecological/economic response-priority overlay from three live sources.

- OpenStreetMap Overpass: protected-area boundaries (keyless, global).
- OBIS: marine species checklist and IUCN red-list species (keyless, global).
- Global Fishing Watch 4Wings: apparent fishing effort (free ``GFW_TOKEN``).
  This is an economic-activity proxy, not a biodiversity layer.

Every source fails independently. A failed source becomes an entry in
``gaps`` instead of failing the whole assessment, so the report stays honest
about what it could not see.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pyproj import Transformer
from shapely.geometry import LineString, Polygon, box, mapping, shape
from shapely.ops import polygonize, unary_union
from shapely.ops import transform as shapely_transform


OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OBIS_URL = "https://api.obis.org/v3"
GFW_REPORT_URL = "https://gateway.api.globalfishingwatch.org/v3/4wings/report"
USER_AGENT = "SIH26-147-response-priority/1.0"
TIMEOUT_S = 45

NEARBY_KM = 10.0
SEARCH_PAD_DEG = 0.25  # ~25 km around the slick so nearby areas are found
THREATENED = ("CR", "EN", "VU")
THREATENED_ESCALATE = 5  # threatened species count that raises priority one level
FISHING_ESCALATE_HOURS = 1000.0  # annual fishing hours that raise priority one level
FISHING_WINDOW_DAYS = 365
PRIORITY_GEOMETRY_SIMPLIFY_DEG = 0.001
LEVELS = ("low", "medium", "high")
SOURCES = ("protected_areas", "species", "fishing")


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


def _http_json(url: str, *, data: bytes | None = None, headers: dict | None = None) -> dict:
    request = Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urlopen(request, timeout=TIMEOUT_S) as response:
        return json.load(response)


def search_bbox(geometry) -> tuple[float, float, float, float]:
    min_lon, min_lat, max_lon, max_lat = _as_geometry(geometry).bounds
    return (
        round(min_lon - SEARCH_PAD_DEG, 4),
        round(min_lat - SEARCH_PAD_DEG, 4),
        round(max_lon + SEARCH_PAD_DEG, 4),
        round(max_lat + SEARCH_PAD_DEG, 4),
    )


def slick_geometry(stage1_path) -> dict:
    """Union of every slick polygon in a Stage 1 GeoJSON, as GeoJSON."""

    with open(stage1_path) as file:
        document = json.load(file)
    polygons = [shape(f["geometry"]) for f in document.get("features", []) if f.get("geometry")]
    if not polygons:
        raise ValueError("stage1.geojson contains no slick geometry")
    return mapping(unary_union(polygons))


# --- Source 1: OpenStreetMap protected areas -------------------------------


def _overpass_geometry(element: dict):
    if element["type"] == "way":
        points = [(node["lon"], node["lat"]) for node in element.get("geometry", [])]
        return Polygon(points) if len(points) >= 4 and points[0] == points[-1] else None
    lines = [
        LineString([(node["lon"], node["lat"]) for node in member["geometry"]])
        for member in element.get("members", [])
        if member.get("role") in ("outer", "") and len(member.get("geometry", [])) >= 2
    ]
    polygons = list(polygonize(unary_union(lines))) if lines else []
    return unary_union(polygons) if polygons else None


def fetch_protected_areas(bbox: tuple[float, float, float, float]) -> list[dict]:
    min_lon, min_lat, max_lon, max_lat = bbox
    area = f"({min_lat},{min_lon},{max_lat},{max_lon})"
    query = (
        "[out:json][timeout:40];("
        f'way["boundary"="protected_area"]{area};relation["boundary"="protected_area"]{area};'
        f'way["leisure"="nature_reserve"]{area};relation["leisure"="nature_reserve"]{area};'
        ");out geom;"
    )
    body = urlencode({"data": query}).encode()
    last_error = None
    for url in OVERPASS_URLS:
        try:
            payload = _http_json(url, data=body)
            break
        except Exception as error:  # mirror down, rate-limited, or HTML error page
            last_error = error
    else:
        raise RuntimeError(f"Overpass unavailable: {last_error}")

    areas = {}
    for element in payload.get("elements", []):
        geometry = _overpass_geometry(element)
        if geometry is None or geometry.is_empty:
            continue
        tags = element.get("tags", {})
        osm_id = f"{element['type']}/{element['id']}"
        areas[osm_id] = {
            "name": tags.get("name:en") or tags.get("name") or f"OSM {osm_id}",
            "osm_id": osm_id,
            "protect_class": tags.get("protect_class"),
            "geometry": mapping(geometry.buffer(0)),
        }
    return list(areas.values())


def protected_area_overlay(
    areas: list[dict] | None,
    slick_geometry=None,
    overlapping_names: set[str] | None = None,
) -> list[dict]:
    """Return compact protected-area geometry for map overlays.

    The source cache keeps full-resolution OSM geometry for scoring and
    reproducibility. The API artifact only needs a simplified display shape,
    plus whether the slick intersects it, so the case-file map stays small.
    """

    slick = _as_geometry(slick_geometry) if slick_geometry is not None else None
    names = overlapping_names or set()
    overlay = []
    for area in areas or []:
        geometry = area.get("geometry")
        if not geometry:
            continue
        simplified = _as_geometry(geometry).simplify(
            PRIORITY_GEOMETRY_SIMPLIFY_DEG,
            preserve_topology=True,
        )
        if simplified.is_empty:
            continue
        name = area.get("name") or "Unnamed protected area"
        overlay.append(
            {
                "name": name,
                "osm_id": area.get("osm_id"),
                "protect_class": area.get("protect_class"),
                "overlaps": bool(
                    (slick is not None and slick.intersects(_as_geometry(geometry)))
                    or name in names
                ),
                "geometry": mapping(simplified),
            }
        )
    return overlay


# --- Source 2: OBIS marine species ------------------------------------------


def fetch_species(bbox: tuple[float, float, float, float]) -> dict:
    wkt = box(*bbox).wkt
    checklist = _http_json(f"{OBIS_URL}/checklist?{urlencode({'geometry': wkt, 'size': 1})}")
    redlist = _http_json(f"{OBIS_URL}/checklist/redlist?{urlencode({'geometry': wkt, 'size': 500})}")
    threatened = sorted(
        (
            {
                "name": item.get("scientificName"),
                "category": item.get("category"),
                "class": item.get("class"),
                "records": item.get("records", 0),
            }
            for item in redlist.get("results", [])
            if item.get("category") in THREATENED
        ),
        key=lambda item: THREATENED.index(item["category"]),
    )
    return {
        "species_recorded": int(checklist.get("total", 0)),
        "threatened_count": len(threatened),
        "threatened": threatened[:15],
    }


# --- Source 3: Global Fishing Watch fishing effort -------------------------


FISHING_HOTSPOT_LIMIT = 40


def fetch_fishing(geometry, token: str | None = None) -> dict:
    api_token = token or os.environ.get("GFW_TOKEN")
    if not api_token:
        raise RuntimeError("GFW_TOKEN not set")
    end = date.today() - timedelta(days=5)  # GFW publishes with a few days' lag
    start = end - timedelta(days=FISHING_WINDOW_DAYS)
    params = urlencode(
        {
            "spatial-resolution": "LOW",
            "temporal-resolution": "ENTIRE",
            # Un-aggregated so each row carries a grid cell's lat/lon, not just a
            # per-flag total — that's what lets the map plot fishing hotspots.
            "spatial-aggregation": "false",
            "group-by": "FLAG",
            "datasets[0]": "public-global-fishing-effort:latest",
            "date-range": f"{start.isoformat()},{end.isoformat()}",
            "format": "JSON",
        }
    )
    payload = _http_json(
        f"{GFW_REPORT_URL}?{params}",
        data=json.dumps({"geojson": mapping(_as_geometry(geometry))}).encode(),
        headers={"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"},
    )
    by_flag: dict[str, dict] = {}
    by_cell: dict[tuple[float, float], dict] = {}
    for entry in payload.get("entries", []):
        for rows in entry.values():
            for row in rows or []:
                hours = float(row.get("hours") or 0.0)
                flag = row.get("flag") or "UNK"
                bucket = by_flag.setdefault(flag, {"flag": flag, "hours": 0.0, "vessels": 0})
                bucket["hours"] += hours
                bucket["vessels"] += int(row.get("vesselIDs") or 0)

                lat, lon = row.get("lat"), row.get("lon")
                if lat is None or lon is None:
                    continue
                key = (round(float(lat), 2), round(float(lon), 2))
                cell = by_cell.setdefault(key, {"lat": key[0], "lon": key[1], "hours": 0.0})
                cell["hours"] += hours
    flags = sorted(by_flag.values(), key=lambda item: item["hours"], reverse=True)
    hotspots = sorted(by_cell.values(), key=lambda item: item["hours"], reverse=True)
    return {
        "fishing_hours": round(sum(item["hours"] for item in flags), 1),
        "vessels": sum(item["vessels"] for item in flags),
        "top_flags": [{**item, "hours": round(item["hours"], 1)} for item in flags[:5]],
        "hotspots": [{**item, "hours": round(item["hours"], 1)} for item in hotspots[:FISHING_HOTSPOT_LIMIT]],
        "window": f"{start.isoformat()}/{end.isoformat()}",
    }


# --- Scoring ---------------------------------------------------------------


def priority_score(
    geometry,
    protected_areas: list[dict] | None,
    species: dict | None = None,
    fishing: dict | None = None,
) -> dict:
    """Base level from protected-area overlap/distance, raised one level for
    each of: many threatened species present, heavy fishing activity."""

    geometry = _as_geometry(geometry)
    overlapping = []
    nearest_name = None
    nearest_km = None
    for area in protected_areas or []:
        protected_area = _as_geometry(area["geometry"])
        if geometry.intersects(protected_area):
            overlapping.append(area["name"])
            nearest_name, nearest_km = area["name"], 0.0
            continue
        distance_km = _distance_km(geometry, protected_area)
        if nearest_km is None or distance_km < nearest_km:
            nearest_name, nearest_km = area["name"], distance_km

    drivers = []
    if overlapping:
        level = 2
        drivers.append(f"slick overlaps {len(overlapping)} protected area(s)")
    elif nearest_km is not None and nearest_km <= NEARBY_KM:
        level = 1
        drivers.append(f"protected area {nearest_km:.1f} km away")
    else:
        level = 0
    if species and species["threatened_count"] >= THREATENED_ESCALATE:
        level += 1
        drivers.append(f"{species['threatened_count']} IUCN-threatened species recorded nearby")
    if fishing and fishing["fishing_hours"] >= FISHING_ESCALATE_HOURS:
        level += 1
        drivers.append(f"{fishing['fishing_hours']:.0f} fishing hours in the last year")

    return {
        "priority": LEVELS[min(level, 2)],
        "drivers": drivers,
        "nearest_protected_area": (
            {"name": nearest_name, "distance_km": round(nearest_km, 2)}
            if nearest_name is not None
            else None
        ),
        "overlapping_protected_areas": overlapping,
        "species": species,
        "fishing": fishing,
    }


def assess(geometry, cache_path: str, bbox=None, gfw_token: str | None = None) -> dict:
    """Query all three sources in parallel, cache successes, score, report gaps.

    Failed sources are not cached, so the next call retries only those.
    """

    geometry = _as_geometry(geometry)
    bbox = tuple(float(value) for value in bbox) if bbox else search_bbox(geometry)
    cached = {}
    if os.path.exists(cache_path):
        with open(cache_path) as file:
            cached = json.load(file)
        if cached.get("bbox") != list(bbox):
            cached = {}

    fetchers = {
        "protected_areas": lambda: fetch_protected_areas(bbox),
        "species": lambda: fetch_species(bbox),
        "fishing": lambda: fetch_fishing(box(*bbox), gfw_token),
    }
    missing = [name for name in SOURCES if name not in cached]
    gaps = []
    if missing:
        with ThreadPoolExecutor(max_workers=len(missing)) as pool:
            futures = {name: pool.submit(fetchers[name]) for name in missing}
            for name, future in futures.items():
                try:
                    cached[name] = future.result()
                except Exception as error:
                    gaps.append(f"{name}: {type(error).__name__}: {error}")
        os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
        with open(cache_path, "w") as file:
            json.dump({**cached, "bbox": list(bbox)}, file)

    result = priority_score(
        geometry, cached.get("protected_areas"), cached.get("species"), cached.get("fishing")
    )
    result["protected_areas"] = protected_area_overlay(
        cached.get("protected_areas"),
        geometry,
    )
    result["gaps"] = gaps
    result["sources"] = {
        "protected_areas": "OpenStreetMap (Overpass)",
        "species": "OBIS (IUCN red-list categories)",
        "fishing": "Global Fishing Watch apparent fishing effort (economic proxy)",
    }
    result["bbox"] = list(bbox)
    return result
