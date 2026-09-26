"""Extract polygon/area/centroid geometry from the cleaned mask.

Needs the source scene's affine transform + CRS to turn pixel coordinates into real
area (m^2) and lat/lon — Zenodo training tiles don't carry this (pre-cropped, no geo
metadata), so it only comes from a real Sentinel-1 product run through
preprocessing.py first. Skip that and this is only exercisable in pixel space;
see pipeline.py's warning if the input's CRS looks unset.
"""

from typing import Any

import numpy as np
import rasterio.features
from pyproj import Transformer
from rasterio.crs import CRS
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform, unary_union


def extract_features(mask: np.ndarray, prob_map: np.ndarray, transform, crs: CRS) -> list[dict[str, Any]]:
    to_wgs84 = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    # equal-area projection so polygon.area is real m^2, not degrees^2 or a projected-CRS distortion
    to_equal_area = Transformer.from_crs(crs, "ESRI:54009", always_xy=True).transform
    height, width = mask.shape

    features = []
    for geom, value in rasterio.features.shapes(mask.astype(np.uint8), mask=mask, transform=transform):
        if value != 1:
            continue
        poly = shape(geom)
        poly_wgs84 = shapely_transform(to_wgs84, poly)
        poly_equal_area = shapely_transform(to_equal_area, poly)
        centroid = poly_wgs84.centroid

        # rasterize against this polygon's own small bounding box, not the whole
        # scene — geometry_mask() at full scene size, once per feature, was O(features
        # x scene_size) and stalled for 10+ minutes on a real scene with many blobs
        min_x, min_y, max_x, max_y = poly.bounds
        row_start, col_start = rasterio.transform.rowcol(transform, min_x, max_y)
        row_stop, col_stop = rasterio.transform.rowcol(transform, max_x, min_y)
        row_start, row_stop = sorted((max(row_start, 0), min(row_stop + 1, height)))
        col_start, col_stop = sorted((max(col_start, 0), min(col_stop + 1, width)))
        window_transform = rasterio.transform.from_origin(
            *(transform * (col_start, row_start)), transform.a, -transform.e
        )
        window_shape = (row_stop - row_start, col_stop - col_start)
        pixel_mask = rasterio.features.geometry_mask([geom], window_shape, window_transform, invert=True)
        confidence = float(prob_map[row_start:row_stop, col_start:col_stop][pixel_mask].mean())

        features.append({
            "polygon_wgs84": poly_wgs84.__geo_interface__,
            "area_m2": poly_equal_area.area,
            "perimeter_m": poly_equal_area.length,
            "centroid_lat": centroid.y,
            "centroid_lon": centroid.x,
            "confidence": confidence,
        })
    return features


def footprint_wgs84(valid: np.ndarray, transform, crs: CRS, downsample_factor: int = 16) -> dict[str, Any]:
    """Return a WGS84 outline of pixels actually observed in the SAR scene.

    A real scene's valid/land boundary is fragmented into tens of thousands of tiny
    disconnected pixel-level polygons — unary_union() on that many raw (unsimplified)
    shapes stalled for 10+ minutes on a real product. A footprint only needs a rough
    outline, not pixel-exact precision, so the mask is block-downsampled (any valid
    pixel in a block keeps that block — favors slightly overstating coverage, never
    understating it) before vectorizing, which collapses the vast majority of those
    fragments before union ever sees them.
    """
    h, w = valid.shape
    h2, w2 = h // downsample_factor, w // downsample_factor
    trimmed = valid[: h2 * downsample_factor, : w2 * downsample_factor]
    coarse = trimmed.reshape(h2, downsample_factor, w2, downsample_factor).any(axis=(1, 3))
    coarse_transform = transform * transform.scale(downsample_factor)

    polys = [
        shape(geom)
        for geom, value in rasterio.features.shapes(
            coarse.astype(np.uint8), mask=coarse, transform=coarse_transform
        )
        if value == 1
    ]
    if not polys:
        raise ValueError("cannot build a scene footprint from an empty valid mask")
    outline = unary_union(polys).simplify(2 * abs(coarse_transform.a))
    to_wgs84 = Transformer.from_crs(crs, "EPSG:4326", always_xy=True).transform
    return shapely_transform(to_wgs84, outline).__geo_interface__
