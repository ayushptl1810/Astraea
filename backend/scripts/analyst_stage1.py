"""Turn an analyst-digitised slick outline into a Stage 1 GeoJSON.

For scenes where the automatic detector does not accept a slick that is visible
and documented (e.g. a faint sheen), an analyst outline can stand in for Stage 1.
The output is marked ``detector: "analyst"`` so every downstream artifact (evidence
disclosures, frontend labels) states that the geometry was not auto-detected.

    PYTHONPATH=. venv/bin/python backend/scripts/analyst_stage1.py \
        backend/data/real_cases/grande-america/analyst_slick.geojson \
        backend/data/real_cases/grande-america/run/stage1.geojson \
        --detection-time 2019-03-13T18:12:47Z
"""

from __future__ import annotations

import argparse
import json

import pandas as pd
from pyproj import Geod
from shapely.geometry import mapping, shape

_GEOD = Geod(ellps="WGS84")


def convert(analyst_path: str, out_path: str, detection_time: str) -> dict:
    with open(analyst_path) as file:
        source = json.load(file)
    timestamp = pd.Timestamp(detection_time)
    timestamp = timestamp.tz_localize("UTC") if timestamp.tzinfo is None else timestamp.tz_convert("UTC")
    features = []
    for feature in source["features"]:
        geometry = shape(feature["geometry"])
        area, perimeter = _GEOD.geometry_area_perimeter(geometry)
        features.append({
            "type": "Feature",
            "geometry": mapping(geometry),
            "properties": {
                "area_m2": abs(area),
                "perimeter_m": perimeter,
                "centroid_lat": geometry.centroid.y,
                "centroid_lon": geometry.centroid.x,
                "detector": "analyst",
                "provenance": (feature.get("properties") or {}).get("source"),
            },
        })
    out = {
        "type": "FeatureCollection",
        "detection_time": timestamp.isoformat(),
        "source": analyst_path,
        "quality": {
            "status": "ok",
            "detector": "analyst",
            "reasons": [],
            "note": (source["features"][0].get("properties") or {}).get("reason"),
        },
        "features": features,
    }
    with open(out_path, "w") as file:
        json.dump(out, file, indent=1)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("analyst_geojson")
    parser.add_argument("out_path")
    parser.add_argument("--detection-time", required=True, help="SAR acquisition time, ISO UTC")
    args = parser.parse_args()
    result = convert(args.analyst_geojson, args.out_path, args.detection_time)
    print(f"{len(result['features'])} analyst feature(s) -> {args.out_path}")
