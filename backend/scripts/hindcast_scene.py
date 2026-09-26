"""Hindcast replay for a demo scene: oil from the documented source into the SAR slick.

Uses the scene's documented source fix (``focus``) and release lead time
(``sourceArrivalHour`` before the SAR pass), and the incident registered under the
scene id (see register_real_case.py). Writes hindcast.json next to its artifacts.

    PYTHONPATH=. venv/bin/python backend/scripts/hindcast_scene.py ULYSSE-CSL-VIRGINIA-2018-10-07
"""

from __future__ import annotations

import argparse

from backend.config import INCIDENT_ROOT, METOCEAN_ROOT
from backend.pipeline.forecast.hindcast import run_incident
from backend.services.demo_scenes import _SCENES
from backend.services.incident_store import IncidentStore


def main(scene_id: str) -> dict:
    scene = next((s for s in _SCENES if s["id"] == scene_id), None)
    if scene is None:
        raise SystemExit(f"unknown scene {scene_id}")
    store = IncidentStore(INCIDENT_ROOT)
    record = next((r for r in store.list(limit=10_000) if r.get("label") == scene_id), None)
    if record is None:
        raise SystemExit(f"no incident registered for {scene_id}; run register_real_case.py first")
    incident_dir = store.incident_dir(record["incident_id"])
    result = run_incident(str(incident_dir), tuple(scene["focus"]), -scene["sourceArrivalHour"], str(METOCEAN_ROOT))
    _rebuild_evidence(incident_dir, store.root / "tracking.db")
    store.refresh_artifacts(record["incident_id"])
    return result


def _rebuild_evidence(incident_dir, tracking_db) -> None:
    """Re-render the evidence packet so it carries the replay section and its disclosures."""
    import json

    from backend.pipeline.evidence.pipeline import run as build_evidence

    previous = incident_dir / "evidence" / "evidence.json"
    categories = (
        {d["category"] for d in json.loads(previous.read_text())["uncertainty"]["disclosures"]}
        if previous.is_file()
        else set()
    )
    forecast_dir = incident_dir / "forecast"
    build_evidence(
        str(incident_dir),
        str(incident_dir / "evidence"),
        forecast_dir=str(forecast_dir) if forecast_dir.is_dir() else None,
        tracking_db=str(tracking_db) if tracking_db.is_file() else None,
        is_synthetic="synthetic_fixture" in categories,  # keep the packet's synthetic-AIS status
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scene_id")
    result = main(parser.parse_args().scene_id)
    print(f"{len(result['frames'])} frames, reconnection {result['reconnection']}")
