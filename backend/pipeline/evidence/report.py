"""USP 1: package Stage 1-3 output into a traceable evidence model."""

import hashlib
import json
import os
from dataclasses import asdict

import pandas as pd

from backend.pipeline.evidence.disclosures import classify, detector_method, replay_disclosures, synthetic_fixture


SCOPE_DISCLAIMER = "Investigative evidence packet, not proof of liability."
CALIBRATION_NOTE = (
    "heuristic: posteriors are uncalibrated scenario weights, not measured probabilities"
)


def _read_json(path: str) -> dict:
    with open(path) as file:
        return json.load(file)


_PROVENANCE_FILES = (
    "stage1.geojson",
    "ais.csv",
    "input.tif",
    "attribution.json",
)


def _provenance(incident_dir: str) -> list[dict]:
    """SHA-256 of each source artifact, for chain-of-custody verification."""
    records = []
    for name in _PROVENANCE_FILES:
        path = os.path.join(incident_dir, name)
        if not os.path.exists(path):
            continue
        digest = hashlib.sha256()
        with open(path, "rb") as file:
            for chunk in iter(lambda: file.read(1 << 20), b""):
                digest.update(chunk)
        records.append({
            "file": name,
            "sha256": digest.hexdigest(),
            "bytes": os.path.getsize(path),
        })
    return records


def _detection_record(stage1: dict, attribution: dict) -> dict:
    features = stage1.get("features", [])
    properties = [feature.get("properties") or {} for feature in features]
    confidences = [value["confidence"] for value in properties if "confidence" in value]
    area_m2 = sum(float(value.get("area_m2", 0.0)) for value in properties)
    return {
        "detection_time": attribution["detection_time"],
        "n_blobs": len(features),
        "total_area_km2": round(area_m2 / 1e6, 3),
        "source_scene": stage1.get("source"),
        "satellite_pass_id": stage1.get("satellite_pass_id"),
        "confidence_range": [min(confidences), max(confidences)] if confidences else None,
    }


def _detection_map(stage1: dict, max_points: int = 60) -> dict | None:
    """Bbox + simplified exterior rings of every slick polygon, for a schematic
    figure in the PDF supporting the area-delineation evidence real claims want."""
    rings: list[list[list[float]]] = []
    lons: list[float] = []
    lats: list[float] = []
    for feature in stage1.get("features", []):
        geometry = feature.get("geometry") or {}
        geometry_type = geometry.get("type")
        coordinates = geometry.get("coordinates") or []
        polygons = coordinates if geometry_type == "MultiPolygon" else [coordinates] if geometry_type == "Polygon" else []
        for polygon in polygons:
            if not polygon:
                continue
            ring = polygon[0]
            if len(ring) > max_points:
                step = len(ring) / max_points
                ring = [ring[int(index * step)] for index in range(max_points)]
            rings.append(ring)
            lons.extend(point[0] for point in ring)
            lats.extend(point[1] for point in ring)
    if not rings:
        return None
    return {"bbox": [min(lons), min(lats), max(lons), max(lats)], "rings": rings}


def _timeline(attribution: dict) -> dict:
    return {
        "detection_time": attribution["detection_time"],
        "candidate_windows": [
            {
                "mmsi": item["mmsi"],
                "window": item.get("best_release_window"),
                "ais_gaps": item.get("ais_gaps", []),
            }
            for item in attribution.get("ranking", [])
        ],
    }


def build(
    incident_dir: str,
    forecast_dir: str | None = None,
    tracking_db: str | None = None,
    is_synthetic: bool = False,
) -> dict:
    """Build a plain-dict evidence model from an incident's existing artifacts."""

    stage1 = _read_json(os.path.join(incident_dir, "stage1.geojson"))
    attribution = _read_json(os.path.join(incident_dir, "attribution.json"))

    forecast = None
    if forecast_dir is not None:
        forecast_path = os.path.join(forecast_dir, "forecast.json")
        if os.path.exists(forecast_path):
            forecast = _read_json(forecast_path)

    response = {}
    for key, name in (("priority", "priority.json"), ("tactics", "tactics.json")):
        path = os.path.join(incident_dir, name)
        response[key] = _read_json(path) if os.path.exists(path) else None

    optical_path = os.path.join(incident_dir, "optical_confirmation.json")
    optical_confirmation = _read_json(optical_path) if os.path.exists(optical_path) else None

    raw_disclosures = list(attribution.get("disclosures", []))
    if forecast is not None:
        raw_disclosures.extend(forecast.get("disclosures", []))
    for result in response.values():
        for gap in (result or {}).get("gaps", []):
            raw_disclosures.append(f"Response data unavailable — {gap}")
    if optical_confirmation and optical_confirmation["status"] == "unavailable":
        raw_disclosures.append(f"Optical confirmation unavailable — {optical_confirmation.get('reason')}")
    disclosures = classify(raw_disclosures)
    method = detector_method((stage1.get("quality") or {}).get("detector"))
    if method is not None:
        disclosures.append(method)
    replay = None
    hindcast_path = os.path.join(incident_dir, "hindcast.json")
    if os.path.exists(hindcast_path):
        hindcast = _read_json(hindcast_path)
        disclosures.extend(replay_disclosures(hindcast))
        replay = {  # summary only; the particle frames stay in hindcast.json
            "method": hindcast.get("method"),
            "lead_hours": hindcast.get("leadHours"),
            "observed_from_hours": hindcast.get("observedFromHours"),
            "median_gap_km": (hindcast.get("reconnection") or {}).get("median_gap_km"),
            "within_5km": (hindcast.get("reconnection") or {}).get("within_5km"),
        }
    if is_synthetic:
        disclosures.append(synthetic_fixture())

    repeat_offender = None
    if tracking_db is not None:
        from backend.pipeline.tracking.db import history

        repeat_offender = {
            str(item["mmsi"]): history(tracking_db, int(item["mmsi"]))
            for item in attribution.get("ranking", [])
        }

    return {
        "incident_id": attribution.get("incident_id"),
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "scope_disclaimer": SCOPE_DISCLAIMER,
        "provenance": _provenance(incident_dir),
        "detection": _detection_record(stage1, attribution),
        "detection_map": _detection_map(stage1),
        "optical_confirmation": optical_confirmation,
        "attribution": {
            "ranking": attribution.get("ranking", []),
            "null_hypothesis": attribution.get("null_hypothesis"),
        },
        "timeline": _timeline(attribution),
        "forecast": forecast,
        "repeat_offender": repeat_offender,
        "response": response,
        "replay": replay,
        "uncertainty": {
            "calibration_note": CALIBRATION_NOTE,
            "disclosures": [asdict(item) for item in disclosures],
        },
    }
