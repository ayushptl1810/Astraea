"""USP 1: independent Sentinel-2 optical corroboration of a SAR slick detection.

Optical confirmation is a weak, cloud-dependent modality: a clear scene with
no visible anomaly does not prove there was no oil (thin sheens, sun-glint
angle, and sub-pixel slicks are all invisible to a coarse spectral check).
This module therefore only ever reports "confirmed" or "inconclusive", never
"contradicted" — absence of a visible anomaly stays disclosed as inconclusive
rather than treated as a rebuttal of the SAR detection.

Imagery comes from the public AWS Open Data Sentinel-2 COG archive via its
STAC API (https://earth-search.aws.element84.com/v1) — no account or API key
needed, unlike the Copernicus Data Space Ecosystem.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
import pystac_client
import rasterio
from pyproj import Transformer
from rasterio.mask import mask
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform
from shapely.ops import unary_union

STAC_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
SEARCH_WINDOW_DAYS = 2
SCENE_CLOUD_COVER_MAX = 40.0  # whole-scene metadata filter, a coarse first pass
AOI_CLOUD_FRACTION_MAX = 0.5  # SCL cloud/cirrus codes, checked over the slick itself
CLOUD_SCL_CODES = (8, 9, 10)  # cloud medium probability, cloud high probability, cirrus
ANOMALY_THRESHOLD = 0.15  # relative NIR/RED dip inside the slick vs. surrounding water


def _slick_geometry(stage1_path: str):
    with open(stage1_path) as file:
        document = json.load(file)
    polygons = [shape(f["geometry"]) for f in document.get("features", []) if f.get("geometry")]
    if not polygons:
        raise ValueError("stage1.geojson contains no slick geometry")
    return unary_union(polygons)


def _search_scene(bbox: tuple[float, float, float, float], detection_time: pd.Timestamp):
    catalog = pystac_client.Client.open(STAC_URL)
    start = detection_time - pd.Timedelta(days=SEARCH_WINDOW_DAYS)
    end = detection_time + pd.Timedelta(days=SEARCH_WINDOW_DAYS)
    search = catalog.search(
        collections=[COLLECTION],
        bbox=bbox,
        datetime=f"{start.isoformat()}/{end.isoformat()}",
        query={"eo:cloud_cover": {"lt": SCENE_CLOUD_COVER_MAX}},
        max_items=10,
    )
    items = list(search.items())
    if not items:
        return None
    target = detection_time.tz_convert("UTC") if detection_time.tzinfo else detection_time.tz_localize("UTC")
    items.sort(key=lambda item: abs((item.datetime - target.to_pydatetime()).total_seconds()))
    return items[0]


def _project(geometry, dataset_crs):
    transformer = Transformer.from_crs("EPSG:4326", dataset_crs, always_xy=True)
    return shapely_transform(lambda x, y: transformer.transform(x, y), geometry)


def _read_masked(dataset, geometry) -> np.ndarray:
    data, _ = mask(dataset, [geometry], crop=True, filled=True, nodata=np.nan)
    return data[0]


def _cloud_fraction(item, geometry_wgs84) -> float:
    with rasterio.open(item.assets["scl"].href) as dataset:
        scl = _read_masked(dataset, _project(geometry_wgs84, dataset.crs))
    valid = ~np.isnan(scl)
    if not valid.any():
        return 1.0
    cloudy = np.isin(scl[valid], CLOUD_SCL_CODES)
    return float(cloudy.mean())


def _spectral_anomaly(item, geometry_wgs84) -> dict[str, float]:
    """Mean NIR/RED ratio inside the slick vs. the surrounding water ring.

    Oil films dampen near-infrared reflectance relative to open water, so a
    materially lower NIR/RED ratio inside the polygon than in the ring around
    it is the anomaly this checks for.
    """

    with rasterio.open(item.assets["red"].href) as red_dataset:
        geometry_proj = _project(geometry_wgs84, red_dataset.crs)
        ring = geometry_proj.buffer(max(geometry_proj.length, 100.0)).difference(geometry_proj)
        interior_red = _read_masked(red_dataset, geometry_proj)
        ring_red = _read_masked(red_dataset, ring)
    with rasterio.open(item.assets["nir"].href) as nir_dataset:
        interior_nir = _read_masked(nir_dataset, geometry_proj)
        ring_nir = _read_masked(nir_dataset, ring)

    def _ratio(nir: np.ndarray, red: np.ndarray) -> float | None:
        valid = ~np.isnan(nir) & ~np.isnan(red) & (red > 0)
        if not valid.any():
            return None
        return float(np.mean(nir[valid] / red[valid]))

    interior_ratio = _ratio(interior_nir, interior_red)
    ring_ratio = _ratio(ring_nir, ring_red)
    return {"interior_nir_red": interior_ratio, "surrounding_nir_red": ring_ratio}


def confirm(stage1_path: str, detection_time: pd.Timestamp) -> dict[str, Any]:
    """Independent Sentinel-2 corroboration for one incident's slick.

    Returns a dict with ``status`` of ``confirmed``, ``inconclusive``, or
    ``unavailable`` (no usable Sentinel-2 pass), never ``contradicted``.
    """

    try:
        geometry = _slick_geometry(stage1_path)
    except ValueError:
        return {"status": "not_applicable", "reason": "no slick geometry in this incident"}

    bbox = geometry.bounds
    try:
        item = _search_scene(bbox, detection_time)
    except Exception as error:  # network/STAC failure never blocks the pipeline
        return {"status": "unavailable", "reason": f"Sentinel-2 search failed: {type(error).__name__}: {error}"}
    if item is None:
        return {
            "status": "unavailable",
            "reason": f"no Sentinel-2 pass with <{SCENE_CLOUD_COVER_MAX:g}% cloud cover within "
            f"±{SEARCH_WINDOW_DAYS}d of detection over this AOI",
        }

    base = {
        "scene_id": item.id,
        "scene_time": item.datetime.isoformat(),
        "scene_cloud_cover_pct": item.properties.get("eo:cloud_cover"),
        "source": "AWS Open Data Sentinel-2 COGs (earth-search.aws.element84.com)",
    }

    try:
        cloud_fraction = _cloud_fraction(item, geometry)
    except Exception as error:
        return {**base, "status": "unavailable", "reason": f"could not read SCL band: {type(error).__name__}: {error}"}
    if cloud_fraction > AOI_CLOUD_FRACTION_MAX:
        return {
            **base,
            "status": "unavailable",
            "reason": f"cloud cover over the slick AOI ({cloud_fraction:.0%}) blocked optical confirmation",
            "aoi_cloud_fraction": round(cloud_fraction, 3),
        }

    try:
        spectral = _spectral_anomaly(item, geometry)
    except Exception as error:
        return {**base, "status": "unavailable", "reason": f"could not read reflectance bands: {type(error).__name__}: {error}"}

    interior, surrounding = spectral["interior_nir_red"], spectral["surrounding_nir_red"]
    if interior is None or surrounding is None or surrounding == 0:
        return {**base, "status": "inconclusive", "reason": "no valid reflectance pixels over the AOI", **spectral}

    relative_dip = (surrounding - interior) / surrounding
    status = "confirmed" if relative_dip >= ANOMALY_THRESHOLD else "inconclusive"
    return {
        **base,
        "status": status,
        "aoi_cloud_fraction": round(cloud_fraction, 3),
        "relative_nir_red_dip": round(relative_dip, 3),
        **spectral,
    }
