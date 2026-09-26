"""Overlap-aware blending of per-tile predictions back into one scene-sized probability map.

Flat averaging double-counts overlap regions unevenly and leaves visible seams; weighting
each tile's contribution by a taper that fades to 0 at its edges (highest confidence at
tile center, where the model has full context) fixes that for free.
"""

import numpy as np

from backend.pipeline.spill_detection.tiling import Tile


def _taper_window(tile_size: int) -> np.ndarray:
    ramp = np.hanning(tile_size)  # 0 at edges, 1 at center
    ramp = np.clip(ramp, 1e-3, None)  # avoid an exact-zero weight at the border
    window = np.outer(ramp, ramp)
    return window[:, :, None]


def stitch_tiles(tile_probs: list[tuple[Tile, np.ndarray]], padded_shape: tuple[int, int], tile_size: int) -> np.ndarray:
    """tile_probs: (Tile, prob_map) pairs, prob_map shaped (tile_size, tile_size, 1)."""
    window = _taper_window(tile_size)
    acc = np.zeros((*padded_shape, 1), dtype=np.float32)
    weight_sum = np.zeros((*padded_shape, 1), dtype=np.float32)

    for tile, prob in tile_probs:
        acc[tile.y : tile.y + tile_size, tile.x : tile.x + tile_size] += prob * window
        weight_sum[tile.y : tile.y + tile_size, tile.x : tile.x + tile_size] += window

    return (acc / weight_sum)[..., 0]
