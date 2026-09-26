"""Build the Stage 2 handoff object: detected slick(s) + metadata, as GeoJSON."""

from datetime import datetime
from typing import Any


def build_output(
    features: list[dict[str, Any]],
    detection_time: datetime,
    source: str,
    scene_footprint: dict[str, Any],
    quality: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "type": "FeatureCollection",
        "detection_time": detection_time.isoformat(),
        "source": source,
        "scene_footprint": scene_footprint,
        "quality": quality or {"status": "unvalidated"},
        "features": [
            {
                "type": "Feature",
                "geometry": f["polygon_wgs84"],
                # every measurement the detector produced (U-Net: confidence;
                # dark-spot: contrast/edge/elongation), minus the geometry itself
                "properties": {k: v for k, v in f.items() if k != "polygon_wgs84"},
            }
            for f in features
        ],
    }
