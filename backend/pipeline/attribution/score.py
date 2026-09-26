"""Compare simulated particles with the observed slick using precision/recall F1."""

import numpy as np
import shapely
from affine import Affine
from pyproj import Transformer
from rasterio.features import rasterize
from scipy.ndimage import binary_dilation
from shapely.ops import transform as shapely_transform

from backend.pipeline.attribution.config import Config

ZERO = {"precision": 0.0, "recall": 0.0, "fit": 0.0, "observable_frac": 0.0}


class Scorer:
    def __init__(self, slick, footprint, cfg: Config):
        centroid = slick.centroid
        self._to_m = Transformer.from_crs(
            "EPSG:4326",
            f"+proj=aeqd +lat_0={centroid.y} +lon_0={centroid.x} +units=m",
            always_xy=True,
        ).transform
        slick_m = shapely_transform(self._to_m, slick)
        self._footprint_m = None
        if footprint is not None:
            self._footprint_m = shapely_transform(self._to_m, footprint)
            shapely.prepare(self._footprint_m)

        padding = cfg.tolerance_m + 2 * cfg.grid_m
        minx, miny, maxx, maxy = slick_m.bounds
        self._shape = (
            int(np.ceil((maxy - miny + 2 * padding) / cfg.grid_m)),
            int(np.ceil((maxx - minx + 2 * padding) / cfg.grid_m)),
        )
        self._transform = Affine(cfg.grid_m, 0, minx - padding, 0, -cfg.grid_m, maxy + padding)
        self._observed = rasterize(
            [slick_m],
            out_shape=self._shape,
            transform=self._transform,
            all_touched=True,
        ).astype(bool)
        radius = max(1, round(cfg.tolerance_m / cfg.grid_m))
        yy, xx = np.mgrid[-radius : radius + 1, -radius : radius + 1]
        self._disk = xx**2 + yy**2 <= radius * radius
        self._near_slick = binary_dilation(self._observed, self._disk)

    def score(self, lon: np.ndarray, lat: np.ndarray) -> dict[str, float]:
        total = len(lon)
        valid = ~np.isnan(lon)
        x, y = (np.asarray(value) for value in self._to_m(lon[valid], lat[valid]))
        if self._footprint_m is not None:
            observable = shapely.contains_xy(self._footprint_m, x, y)
            x, y = x[observable], y[observable]
        if len(x) == 0:
            return dict(ZERO)

        col = np.floor((x - self._transform.c) / self._transform.a).astype(int)
        row = np.floor((self._transform.f - y) / self._transform.a).astype(int)
        inside = (row >= 0) & (row < self._shape[0]) & (col >= 0) & (col < self._shape[1])
        row, col = row[inside], col[inside]
        # particles off-grid but observable are misses: they count in len(x), never in hits
        precision = float(self._near_slick[row, col].sum() / len(x))
        hit_cells = np.zeros(self._shape, dtype=bool)
        hit_cells[row, col] = True
        recall = float((binary_dilation(hit_cells, self._disk) & self._observed).sum() / self._observed.sum())
        fit = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
        return {
            "precision": precision,
            "recall": recall,
            "fit": fit,
            "observable_frac": len(x) / total,
        }
