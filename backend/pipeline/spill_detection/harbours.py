"""Mapped harbour structures (OpenStreetMap) used to reject calm-water lookalikes next to ports.

Water in the lee of a breakwater or inside a port is dark in SAR without any oil. The land
mask (~1 km) cannot resolve those structures, so a candidate within BUFFER_M of a mapped
breakwater, pier, port or harbour area is rejected as ``near_harbour_structure``.

Overpass can be slow or down; results are cached on disk, and a failed fetch is reported
(``harbour_filter: unavailable``) instead of silently skipping the check.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import array_bounds
from shapely.geometry import LineString, Polygon
from shapely.ops import transform as shapely_transform
from shapely.ops import unary_union

from backend.config import DATA_ROOT

BUFFER_M = 500.0
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
USER_AGENT = "astraea-spill-detection/1.0 (harbour lookalike filter)"
CACHE_DIR = DATA_ROOT / "osm_cache"
ATTEMPTS = 3


def enabled() -> bool:
    return os.environ.get("SPILL_HARBOUR_FILTER", "1") != "0"


def _query(bbox: tuple[float, float, float, float]) -> str:
    west, south, east, north = bbox
    area = f"({south},{west},{north},{east})"
    clauses = "".join(
        f"{kind}{tag}{area};"
        for kind, tag in (
            ("way", '["man_made"~"^(breakwater|pier|groyne)$"]'),
            ("way", '["landuse"="port"]'),
            ("relation", '["landuse"="port"]'),
            ("way", '["harbour"="yes"]'),
            ("way", '["seamark:type"~"^(harbour|harbour_basin)$"]'),
        )
    )
    return f"[out:json][timeout:60];({clauses});out geom;"


def _geometry(element: dict):
    points = [(node["lon"], node["lat"]) for node in element.get("geometry", [])]
    tags = element.get("tags", {})
    if element["type"] == "way" and len(points) >= 2:
        closed_area = len(points) >= 4 and points[0] == points[-1] and tags.get("man_made") not in ("breakwater", "pier", "groyne")
        return Polygon(points) if closed_area else LineString(points)
    members = [
        LineString([(node["lon"], node["lat"]) for node in member["geometry"]])
        for member in element.get("members", [])
        if len(member.get("geometry", [])) >= 2
    ]
    return unary_union(members) if members else None


def fetch(bbox: tuple[float, float, float, float]) -> list:
    """Harbour structures (lon/lat geometries) inside bbox = (west, south, east, north)."""
    key = hashlib.sha1(json.dumps([round(v, 3) for v in bbox]).encode()).hexdigest()[:12]
    cache = CACHE_DIR / f"harbours_{key}.json"
    if cache.is_file():
        payload = json.loads(cache.read_text())
    else:
        body = urlencode({"data": _query(bbox)}).encode()
        payload, last_error = None, None
        for attempt in range(ATTEMPTS):
            for url in OVERPASS_URLS:
                try:
                    request = Request(url, data=body, headers={"User-Agent": USER_AGENT})
                    with urlopen(request, timeout=90) as response:
                        payload = json.load(response)
                    break
                except Exception as error:  # 502/429, HTML error page, timeout
                    last_error = error
            if payload is not None:
                break
            time.sleep(5 * (attempt + 1))
        if payload is None:
            raise RuntimeError(f"Overpass unavailable: {last_error}")
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(payload))
    geometries = [_geometry(element) for element in payload.get("elements", [])]
    return [g for g in geometries if g is not None and not g.is_empty]


def zone_mask(shape: tuple[int, int], transform, crs, structures: list | None = None) -> np.ndarray:
    """Boolean raster of pixels within BUFFER_M of a mapped harbour structure.

    ``structures`` (lon/lat) defaults to a fetch for the raster's bounds.
    """
    if structures is None:
        west, south, east, north = array_bounds(shape[0], shape[1], transform)
        to_lonlat = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
        lon, lat = to_lonlat([west, east], [south, north])
        structures = fetch((min(lon), min(lat), max(lon), max(lat)))
    if not structures:
        return np.zeros(shape, bool)
    to_raster = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    buffer = BUFFER_M / 111_320.0 if crs.is_geographic else BUFFER_M
    zones = [shapely_transform(to_raster, geometry).buffer(buffer) for geometry in structures]
    return rasterize(zones, out_shape=shape, transform=transform, all_touched=True).astype(bool)
