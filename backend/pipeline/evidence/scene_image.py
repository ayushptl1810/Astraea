"""Real Sentinel-1 quicklook crop with the detected-slick polygon overlaid.

Sentinel-1 .SAFE products ship a low-res browse image
(``preview/quick-look.png``) plus a ``preview/map-overlay.kml`` giving the
four ground-corner coordinates of that image (a ``gx:LatLonQuad``, in
lower-left / lower-right / upper-right / upper-left order per the SAFE
preview spec). This crops that real image around the detected slick and
draws the polygon on it, so the evidence PDF embeds an actual acquisition
frame, not a synthetic map.
"""

from __future__ import annotations

import io
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image, ImageDraw

MIN_CROP_FRACTION = 0.18  # keep enough surrounding scene for context, not just the polygon's own bbox
UPSCALE_WIDTH = 900
NEWTON_ITERATIONS = 12


def _read_ground_corners(kml_path: Path) -> list[tuple[float, float]]:
    tree = ElementTree.parse(kml_path)
    ns = {"gx": "http://www.google.com/kml/ext/2.2"}
    text = tree.findtext(".//gx:LatLonQuad/coordinates", namespaces=ns)
    if not text:
        raise ValueError(f"no gx:LatLonQuad coordinates in {kml_path}")
    points = []
    for pair in text.strip().split():
        lon, lat = pair.split(",")[:2]
        points.append((float(lon), float(lat)))
    if len(points) != 4:
        raise ValueError(f"expected 4 quad corners, got {len(points)}")
    return points


def _lonlat_to_uv(corners: list[tuple[float, float]], lon: float, lat: float) -> tuple[float, float]:
    """Inverse bilinear map from a ground lon/lat point to (u, v) in [0, 1]^2
    over the quad, via Newton's method (the quad is near-parallelogram for a
    SAR swath, so this converges in a handful of iterations)."""
    c00, c10, c11, c01 = corners  # LL, LR, UR, UL
    ax, ay = c10[0] - c00[0], c10[1] - c00[1]
    bx, by = c01[0] - c00[0], c01[1] - c00[1]
    cx, cy = c00[0] - c10[0] - c01[0] + c11[0], c00[1] - c10[1] - c01[1] + c11[1]
    dx, dy = lon - c00[0], lat - c00[1]

    u, v = 0.5, 0.5
    for _ in range(NEWTON_ITERATIONS):
        rx = u * ax + v * bx + u * v * cx - dx
        ry = u * ay + v * by + u * v * cy - dy
        j00, j01 = ax + v * cx, bx + u * cx
        j10, j11 = ay + v * cy, by + u * cy
        det = j00 * j11 - j01 * j10
        if abs(det) < 1e-12:
            break
        du = (-rx * j11 + ry * j01) / det
        dv = (-ry * j00 + rx * j10) / det
        u, v = u + du, v + dv
        if abs(du) < 1e-9 and abs(dv) < 1e-9:
            break
    return u, v


def _uv_to_pixel(u: float, v: float, width: int, height: int) -> tuple[float, float]:
    return u * width, (1 - v) * height  # v=1 is the quad's upper edge; PIL rows grow downward


def render_detection_figure(
    safe_dir: Path, rings: list[list[list[float]]], *, min_crop_fraction: float = MIN_CROP_FRACTION
) -> tuple[bytes, int, int] | None:
    """JPEG bytes (+ width, height) of a real quicklook crop with the slick
    polygon(s) drawn on it, or None if the SAFE preview isn't on disk."""

    quicklook_path = safe_dir / "preview" / "quick-look.png"
    kml_path = safe_dir / "preview" / "map-overlay.kml"
    if not quicklook_path.is_file() or not kml_path.is_file() or not rings:
        return None

    corners = _read_ground_corners(kml_path)
    with Image.open(quicklook_path) as source:
        image = source.convert("RGB")
    width, height = image.size

    pixel_rings = []
    xs: list[float] = []
    ys: list[float] = []
    for ring in rings:
        pixel_ring = []
        for lon, lat in ring:
            u, v = _lonlat_to_uv(corners, lon, lat)
            px, py = _uv_to_pixel(u, v, width, height)
            pixel_ring.append((px, py))
            xs.append(px)
            ys.append(py)
        pixel_rings.append(pixel_ring)

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_span_x, min_span_y = width * min_crop_fraction, height * min_crop_fraction
    center_x, center_y = (min_x + max_x) / 2, (min_y + max_y) / 2
    half_x = max((max_x - min_x) * 0.9, min_span_x) / 2
    half_y = max((max_y - min_y) * 0.9, min_span_y) / 2
    crop_box = (
        max(0, int(center_x - half_x)),
        max(0, int(center_y - half_y)),
        min(width, int(center_x + half_x)),
        min(height, int(center_y + half_y)),
    )
    if crop_box[2] <= crop_box[0] or crop_box[3] <= crop_box[1]:
        crop_box = (0, 0, width, height)

    crop = image.crop(crop_box)
    scale = UPSCALE_WIDTH / crop.width if crop.width else 1
    scaled = crop.resize((max(1, round(crop.width * scale)), max(1, round(crop.height * scale))), Image.LANCZOS)

    draw = ImageDraw.Draw(scaled, "RGBA")
    for pixel_ring in pixel_rings:
        local = [
            ((px - crop_box[0]) * scale, (py - crop_box[1]) * scale)
            for px, py in pixel_ring
        ]
        if len(local) >= 3:
            draw.polygon(local, outline=(240, 90, 80, 255), fill=(240, 90, 80, 70), width=2)

    buffer = io.BytesIO()
    scaled.save(buffer, format="JPEG", quality=88)
    return buffer.getvalue(), scaled.width, scaled.height
