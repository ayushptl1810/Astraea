"""Threshold + clean the stitched probability map.

Kept deliberately light: the model was trained on lookalike/no-oil hard negatives, so
most lookalike rejection is already implicit in the learned weights, not a rule engine
bolted on here. This only removes speckle-scale noise and tiny false-positive blobs.
"""

import numpy as np
from scipy import ndimage


def clean_mask(prob_map: np.ndarray, threshold: float = 0.5, min_area_px: int = 50) -> np.ndarray:
    mask = prob_map > threshold
    mask = ndimage.binary_opening(mask, structure=np.ones((3, 3)))
    mask = ndimage.binary_closing(mask, structure=np.ones((3, 3)))

    labeled, n = ndimage.label(mask)
    if n == 0:
        return mask
    sizes = ndimage.sum(mask, labeled, index=range(1, n + 1))
    keep = {i + 1 for i, size in enumerate(sizes) if size >= min_area_px}
    return np.isin(labeled, list(keep))
