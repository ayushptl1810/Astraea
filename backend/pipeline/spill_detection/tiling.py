"""Slice a full SAR scene into overlapping tiles for inference."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Tile:
    array: np.ndarray  # (tile_size, tile_size, channels)
    y: int  # top-left origin in the (padded) scene
    x: int


def neutral_fill(img: np.ndarray, floor: float) -> tuple[np.ndarray, np.ndarray]:
    """Replace invalid pixels (NaN in any band) with each band's median valid value.

    A flat fill at the dB floor is indistinguishable from a huge oil slick to the
    model: on three real Sentinel-1 scenes 100% of detections sat on that fill
    boundary and all vanished with a typical-sea fill. Returns (filled, per-band fill).
    """
    valid = ~np.isnan(img).any(axis=2)
    fill = (
        np.median(img[valid], axis=0).astype(img.dtype)
        if valid.any()
        else np.full(img.shape[2], floor, dtype=img.dtype)
    )
    return np.where(valid[..., None], img, fill), fill


def tile_scene(
    img: np.ndarray, tile_size: int = 512, overlap: int = 64, pad_value: float | np.ndarray = 0.0
) -> tuple[list[Tile], tuple[int, int]]:
    """img: (H, W, C). Returns tiles plus the padded (H, W) they were cut from —
    stitch_tiles() needs that padded shape to place tiles back correctly.
    ``pad_value`` is a scalar or one value per channel."""
    stride = tile_size - overlap
    h, w = img.shape[:2]

    # pad so the last tile in each row/col is a full tile_size, not a ragged remainder
    pad_h = max(0, tile_size - h) or (stride - (h - tile_size) % stride) % stride
    pad_w = max(0, tile_size - w) or (stride - (w - tile_size) % stride) % stride
    padded = np.empty((h + pad_h, w + pad_w, img.shape[2]), dtype=img.dtype)
    padded[...] = pad_value
    padded[:h, :w] = img
    padded_h, padded_w = padded.shape[:2]

    tiles = [
        Tile(padded[y : y + tile_size, x : x + tile_size], y, x)
        for y in range(0, padded_h - tile_size + 1, stride)
        for x in range(0, padded_w - tile_size + 1, stride)
    ]
    return tiles, (padded_h, padded_w)
