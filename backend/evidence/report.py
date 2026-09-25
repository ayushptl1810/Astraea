"""USP 1: package Stage 1-3 output into a traceable evidence model."""

import json
import os
from dataclasses import asdict

import pandas as pd

from evidence.disclosures import classify, stage1_known_issue


SCOPE_DISCLAIMER = "Investigative evidence packet, not proof of liability."
CALIBRATION_NOTE = (
    "heuristic: posteriors are uncalibrated scenario weights, not measured probabilities"
)


def _read_json(path: str) -> dict:
    with open(path) as file:
        return json.load(file)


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
        "confidence_range": [min(confidences), max(confidences)] if confidences else None,
    }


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

    raw_disclosures = list(attribution.get("disclosures", []))
    if forecast is not None:
        raw_disclosures.extend(forecast.get("disclosures", []))
    disclosures = classify(raw_disclosures)
    if not is_synthetic:
        disclosures.append(stage1_known_issue())

    repeat_offender = None
    if tracking_db is not None:
        from tracking.db import history

        repeat_offender = {
            str(item["mmsi"]): history(tracking_db, int(item["mmsi"]))
            for item in attribution.get("ranking", [])
        }

    return {
        "incident_id": attribution.get("incident_id"),
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "scope_disclaimer": SCOPE_DISCLAIMER,
        "detection": _detection_record(stage1, attribution),
        "attribution": {
            "ranking": attribution.get("ranking", []),
            "null_hypothesis": attribution.get("null_hypothesis"),
        },
        "timeline": _timeline(attribution),
        "forecast": forecast,
        "repeat_offender": repeat_offender,
        "uncertainty": {
            "calibration_note": CALIBRATION_NOTE,
            "disclosures": [asdict(item) for item in disclosures],
        },
    }
