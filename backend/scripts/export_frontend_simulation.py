"""Export one completed synthetic pipeline run for the Cesium workbench.

The workbench is a static Next.js surface, so this turns the backend's real
Stage 1/2/3 artifacts into a small, traceable browser payload. Re-run after
regenerating the twin or forecast:

    venv/bin/python backend/scripts/export_frontend_simulation.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from pyproj import Geod
from shapely.geometry import shape
from shapely.ops import unary_union

from backend.config import DATA_ROOT


VESSEL_TYPES = {
    30: "Cargo vessel",
    60: "Passenger vessel",
    70: "Cargo vessel",
    80: "Tanker",
}


def point(value) -> list[float]:
    return [round(float(value[0]), 6), round(float(value[1]), 6)]


def sample_path(path: list[list[float]], limit: int = 18) -> list[list[float]]:
    if len(path) <= limit:
        return path
    indexes = [round(index * (len(path) - 1) / (limit - 1)) for index in range(limit)]
    return [path[index] for index in indexes]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--incident-dir", default=str(DATA_ROOT / "twin" / "seed0"))
    parser.add_argument("--output", default="frontend/data/synthetic-twin.json")
    args = parser.parse_args()

    incident_dir = Path(args.incident_dir)
    stage1 = json.loads((incident_dir / "stage1.geojson").read_text())
    attribution = json.loads((incident_dir / "attribution.json").read_text())
    forecast = json.loads((incident_dir / "forecast/forecast.json").read_text())
    ais = pd.read_csv(incident_dir / "ais.csv")

    slick = unary_union([shape(feature["geometry"]) for feature in stage1["features"]])
    centroid = [slick.centroid.x, slick.centroid.y]
    area_km2 = abs(Geod(ellps="WGS84").geometry_area_perimeter(slick)[0]) / 1_000_000

    ranked = attribution.get("ranking", [])[:6]
    vessels = []
    for index, record in enumerate(ranked):
        mmsi = int(record["mmsi"])
        rows = ais[ais["MMSI"] == mmsi]
        track_window = record.get("track_window", [])
        path = [point([row[1], row[2]]) for row in track_window]
        if not path:
            path = [point([row.LON, row.LAT]) for row in rows.iloc[:: max(1, len(rows) // 18)].itertuples()]
        release_point = point(record["best_release_point"])
        if release_point not in path:
            path.insert(0, release_point)
        vessel_type = int(record.get("vessel_type") or rows.iloc[0].VesselType)
        vessels.append(
            {
                "id": record.get("name") or f"MMSI {mmsi}",
                "mmsi": str(mmsi),
                "imo": str(int(record["imo"])) if record.get("imo") else "",
                "type": VESSEL_TYPES.get(vessel_type, "Unknown vessel"),
                "selected": index == 0,
                "posterior": round(float(record["posterior"]), 6),
                "label": record.get("label", "possible source"),
                "releasePoint": release_point,
                "releaseWindow": record.get("best_release_window"),
                "path": sample_path(path),
            }
        )

    horizons = [
        {
            "hours": int(item["hours"]),
            "centroid": point(item["centroid"]),
            "spreadKm2": round(float(item["spread_km2"]), 2),
            "beachedFraction": round(float(item["beached_fraction"]), 4),
        }
        for item in forecast.get("horizons", [])
    ]

    contour = forecast["horizons"][-1]["contours"].get("0.9")
    response_zones: list[list[list[float]]] = []
    if contour:
        simplified = shape(contour).simplify(0.004, preserve_topology=True)
        polygons = list(getattr(simplified, "geoms", [simplified]))
        polygons.sort(key=lambda polygon: polygon.area, reverse=True)
        for polygon in polygons[:8]:
            response_zones.append([point(coordinate) for coordinate in polygon.exterior.coords])

    detection_time = pd.Timestamp(attribution["detection_time"])
    selected = vessels[0]
    payload = {
        "scenario": {
            "id": f"TWIN-{detection_time:%Y%m%d}-{centroid[1]:.3f}-{centroid[0]:.3f}",
            "region": "Open Arabian Sea / synthetic twin",
            "source": stage1.get("source", "synthetic-twin"),
            "detectionTime": attribution["detection_time"],
            "displayTime": detection_time.strftime("%d %b %Y · %H:%M UTC"),
            "shortTime": detection_time.strftime("%d %b · %H:%M UTC"),
            "latitude": f"{centroid[1]:.3f}° N",
            "longitude": f"{centroid[0]:.3f}° E",
            "detectionCentroid": point(centroid),
            "footprintKm2": round(area_km2, 2),
        },
        "pipeline": {
            "stage1": "synthetic slick geometry",
            "stage2": f"{attribution.get('candidates_considered', 0)} AIS hypotheses",
            "stage3": f"{len(horizons)} weighted drift horizons",
            "metocean": forecast.get("metocean") or attribution.get("metocean"),
        },
        "attribution": {
            "topPosterior": selected["posterior"],
            "nullPosterior": round(float(attribution["null_hypothesis"]["posterior"]), 6),
            "topCandidate": selected["id"],
            "releasePoint": selected["releasePoint"],
            "releaseWindow": selected["releaseWindow"],
        },
        "forecast": {
            "path": [point(centroid)] + [item["centroid"] for item in horizons],
            "horizons": horizons,
            "responseZones": response_zones,
        },
        "vessels": vessels,
    }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {output} from {incident_dir}")
    print(f"top candidate: {selected['id']} / {selected['posterior']:.1%}")
    for item in horizons:
        print(f"+{item['hours']}h centroid={item['centroid']} spread={item['spreadKm2']} km²")


if __name__ == "__main__":
    main()
