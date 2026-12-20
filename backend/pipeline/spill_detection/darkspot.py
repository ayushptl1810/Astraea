"""Classical SAR dark-spot detector — Stage 1's default on real Sentinel-1 scenes.

Why not the U-Net: on real scenes (Grande America, Ulysse/CSL Virginia) the checkpoint
scored ~0 on a clearly visible 25 km slick under every preprocessing variant tried, and
its remaining output was a tile-centre prior (blobs at every tile centre, which vanish
under shifted-grid consensus). This detector found 93% of the Ulysse slick at 88% pixel
precision with no training data.

Method (standard oil-spill dark-spot detection, e.g. Solberg/Brekke):
  1. smooth VV in linear power (~100 m) against speckle;
  2. anomaly = smoothed dB minus a robust ~4 km median background;
  3. dark candidates = anomaly below -K_DB;
  4. keep a candidate only if it damps strongly (mineral oil: several dB), has a sharp
     boundary (low-wind patches fade out gradually), is big enough, and does not touch
     land / swath edges (sheltered coastal lee and border noise look dark too).

Thresholds were set on Ulysse (strong slick) and checked against Grande America, where
the faint sheen (~2 dB, soft edge) is NOT detected — a known limit, disclosed rather
than tuned away.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import ndimage

from backend.pipeline.spill_detection.geometry import extract_features

K_DB = 3.0  # candidate: at least this far below local background
BG_KM = 4.0  # background median window
SMOOTH_M = 100.0  # speckle smoothing length
MIN_AREA_KM2 = 0.2
MIN_CONTRAST_DB = 4.0  # median damping inside the candidate
MIN_EDGE_DB = 1.5  # anomaly step across the boundary (sharpness)
SHELTER_M = 2000.0  # ring around a candidate inspected for land
MAX_SHELTER_FRAC = 0.15  # more land/no-data than this in the ring = sheltered water (harbours, lees), not a slick


def _anomaly(vv_db: np.ndarray, valid: np.ndarray, res_m: float) -> np.ndarray:
    f = np.where(valid, vv_db, np.median(vv_db[valid]))
    smooth_px = max(3, int(round(SMOOTH_M / res_m)))
    sm = 10 * np.log10(ndimage.uniform_filter(10 ** (f / 10), smooth_px))
    bg_px = max(3, int(BG_KM * 1000 / res_m))
    step = max(1, bg_px // 8)  # median on a coarse grid, then upsample: fast and robust
    coarse = ndimage.median_filter(sm[::step, ::step], size=max(3, bg_px // step))
    bg = ndimage.zoom(coarse, (sm.shape[0] / coarse.shape[0], sm.shape[1] / coarse.shape[1]), order=1)
    return sm - bg[: sm.shape[0], : sm.shape[1]]


def _shelter_fraction(labels: np.ndarray, valid: np.ndarray, core: tuple, label: int, res_m: float) -> float:
    """Share of the SHELTER_M ring around a candidate that is land or no-data.

    Calm, enclosed water (harbours behind breakwaters, coastal lees) is dark in SAR without any oil.
    An open-water slick, even a coastal one, is not enclosed, so its ring is mostly sea.
    """
    pad = max(1, int(SHELTER_M / res_m))
    window = tuple(slice(max(s.start - pad, 0), s.stop + pad) for s in core)
    blob = labels[window] == label
    ring = (ndimage.distance_transform_edt(~blob) <= pad) & ~blob
    return float((ring & ~valid[window]).sum() / max(int(ring.sum()), 1))


def detect(
    vv_db: np.ndarray, valid: np.ndarray, res_m: float, exclude: np.ndarray | None = None
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Return (accepted mask, every candidate with its measurements and verdict).

    ``exclude`` marks pixels next to mapped harbour structures (see harbours.py); a candidate
    touching it is rejected as ``near_harbour_structure``.
    """
    if not valid.any():
        return np.zeros(vv_db.shape, bool), []
    anomaly = _anomaly(vv_db, valid, res_m)
    dark = (anomaly < -K_DB) & valid
    dark = ndimage.binary_opening(dark, np.ones((3, 3)))
    dark = ndimage.binary_closing(dark, np.ones((5, 5))) & valid
    labels, _ = ndimage.label(dark)
    px_km2 = (res_m / 1000.0) ** 2
    accepted = np.zeros(vv_db.shape, bool)
    candidates = []
    for label, sl in enumerate(ndimage.find_objects(labels), start=1):
        if sl is None:
            continue
        core = sl
        sl = tuple(slice(max(s.start - 4, 0), s.stop + 4) for s in sl)  # room for boundary rings
        m = labels[sl] == label
        area = float(m.sum() * px_km2)
        if area < MIN_AREA_KM2:
            continue
        a, v = anomaly[sl], valid[sl]
        inner = m & ~ndimage.binary_erosion(m, iterations=2)
        outer = ndimage.binary_dilation(m, iterations=3) & ~m & v
        edge = float(np.median(a[outer]) - np.median(a[inner])) if outer.any() and inner.any() else 0.0
        ys, xs = np.nonzero(m)
        ev = np.linalg.eigvalsh(np.cov(np.vstack([ys, xs]))) if len(ys) > 2 else np.ones(2)
        reasons = []
        contrast = float(-np.median(a[m]))
        if contrast < MIN_CONTRAST_DB:
            reasons.append("weak_damping")
        if edge < MIN_EDGE_DB:
            reasons.append("soft_edge")
        if (ndimage.binary_dilation(m, iterations=2) & ~v).any():
            reasons.append("touches_no_data")
        shelter = _shelter_fraction(labels, valid, core, label, res_m)
        if shelter > MAX_SHELTER_FRAC:
            reasons.append("sheltered_by_land")
        if exclude is not None and (exclude[sl] & m).any():
            reasons.append("near_harbour_structure")
        candidates.append({
            "shelter_frac": round(shelter, 2),
            "seed": (int(ys[0] + sl[0].start), int(xs[0] + sl[1].start)),
            "area_km2": round(area, 3),
            "contrast_db": round(contrast, 2),
            "edge_db": round(edge, 2),
            "elongation": round(float(np.sqrt(ev[1] / max(ev[0], 1e-9))), 2),
            "accepted": not reasons,
            "rejected_because": reasons,
        })
        if not reasons:
            accepted[sl] |= m
    return accepted, candidates


def features(mask: np.ndarray, candidates: list[dict[str, Any]], transform, crs) -> list[dict[str, Any]]:
    """Stage 1 feature dicts for accepted candidates, carrying the measured evidence.

    No ``confidence`` key: a rule-based detector has no calibrated probability, and
    inventing one would be worse than leaving it out.
    """
    components, _ = ndimage.label(mask)
    out = []
    for cand in candidates:
        if not cand["accepted"]:
            continue
        component = components == components[cand["seed"]]
        for feature in extract_features(component, component.astype(np.float32), transform, crs):
            feature.pop("confidence", None)
            feature.update(detector="darkspot", contrast_db=cand["contrast_db"],
                           edge_db=cand["edge_db"], elongation=cand["elongation"])
            out.append(feature)
    return out
