"""Weighted particle density grids and highest-density-region contours."""

import numpy as np
from affine import Affine
from pyproj import Transformer
from rasterio.features import shapes as raster_shapes
from shapely.geometry import GeometryCollection, shape
from shapely.ops import transform as shapely_transform
from shapely.ops import unary_union

from backend.pipeline.forecast.config import ForecastConfig


class DensityGrid:
    """A local metric grid sized from all particle components and horizons."""

    def __init__(self, cfg: ForecastConfig, all_lon: np.ndarray, all_lat: np.ndarray):
        longitude = np.asarray(all_lon, dtype=float)
        latitude = np.asarray(all_lat, dtype=float)
        if longitude.shape != latitude.shape:
            raise ValueError("longitude and latitude arrays must have the same shape")
        finite = np.isfinite(longitude) & np.isfinite(latitude)
        if not finite.any():
            raise ValueError("at least one finite particle position is required")
        if cfg.grid_m <= 0:
            raise ValueError("grid_m must be positive")

        longitude = longitude[finite]
        latitude = latitude[finite]
        center_lon = float(longitude.mean())
        center_lat = float(latitude.mean())
        projection = (
            f"+proj=aeqd +lat_0={center_lat} +lon_0={center_lon} +units=m +datum=WGS84"
        )
        self._to_m = Transformer.from_crs(
            "EPSG:4326", projection, always_xy=True
        ).transform
        self._to_deg = Transformer.from_crs(
            projection, "EPSG:4326", always_xy=True
        ).transform

        x, y = self._to_m(longitude, latitude)
        pad = cfg.grid_pad_cells * cfg.grid_m
        min_x, max_x = float(x.min()) - pad, float(x.max()) + pad
        min_y, max_y = float(y.min()) - pad, float(y.max()) + pad
        n_rows = max(1, int(np.ceil((max_y - min_y) / cfg.grid_m)))
        n_cols = max(1, int(np.ceil((max_x - min_x) / cfg.grid_m)))
        self.shape = (n_rows, n_cols)
        self.transform = Affine(cfg.grid_m, 0, min_x, 0, -cfg.grid_m, max_y)

    def to_cell(self, lon: np.ndarray, lat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        x, y = self._to_m(np.asarray(lon, dtype=float), np.asarray(lat, dtype=float))
        col = np.floor((x - self.transform.c) / self.transform.a).astype(int)
        row = np.floor((self.transform.f - y) / abs(self.transform.e)).astype(int)
        return col, row

    def accumulate(self, lon: np.ndarray, lat: np.ndarray, weight: np.ndarray) -> np.ndarray:
        longitude = np.asarray(lon, dtype=float)
        latitude = np.asarray(lat, dtype=float)
        weights = np.asarray(weight, dtype=float)
        if not (len(longitude) == len(latitude) == len(weights)):
            raise ValueError("longitude, latitude, and weight arrays must have the same length")
        grid = np.zeros(self.shape, dtype=float)
        if len(longitude) == 0:
            return grid
        finite = np.isfinite(longitude) & np.isfinite(latitude) & np.isfinite(weights)
        col, row = self.to_cell(longitude[finite], latitude[finite])
        inside = (
            (row >= 0)
            & (row < self.shape[0])
            & (col >= 0)
            & (col < self.shape[1])
        )
        np.add.at(grid, (row[inside], col[inside]), weights[finite][inside])
        return grid

    def contours(self, grid: np.ndarray, levels: tuple) -> dict[str, dict]:
        """Polygonize the smallest highest-density cells reaching each mass level."""

        values = np.asarray(grid, dtype=float)
        if values.shape != self.shape:
            raise ValueError("grid shape does not match this density grid")
        total = float(values[np.isfinite(values)].sum())
        if total <= 0:
            empty = GeometryCollection().__geo_interface__
            return {str(level): empty for level in levels}

        flat = np.nan_to_num(values, nan=0.0).ravel()
        order = np.argsort(flat, kind="stable")[::-1]
        cumulative = np.cumsum(flat[order])
        output = {}
        for level in levels:
            if not 0.0 < level <= 1.0:
                raise ValueError("density levels must be in the interval (0, 1]")
            target = level * total
            count = int(np.searchsorted(cumulative, target, side="left")) + 1
            selected = np.zeros_like(flat, dtype=np.uint8)
            selected[order[:count]] = 1
            selected = selected.reshape(values.shape)
            polygons = [
                shape(geometry)
                for geometry, value in raster_shapes(
                    selected,
                    mask=selected.astype(bool),
                    transform=self.transform,
                )
                if value == 1
            ]
            geometry = unary_union(polygons) if polygons else GeometryCollection()
            geometry = shapely_transform(self._to_deg, geometry)
            output[str(level)] = geometry.__geo_interface__
        return output
