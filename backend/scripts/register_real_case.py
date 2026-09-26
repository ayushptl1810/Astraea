"""Publish a completed real-case run as an API incident, linked to its demo scene.

Copies one incident's artifacts from data/real_cases/<case>/run/stage2/<incident>/
into the API incident store, so the existing /api/v1/incidents/{id}/... endpoints
(attribution, forecast, priority, tactics, evidence, tracking) serve it. Idempotent:
re-running replaces the incident carrying the same label.

    PYTHONPATH=. venv/bin/python backend/scripts/register_real_case.py \
        ulysse-csl-virginia ULYSSE-CSL-VIRGINIA-2018-10-07
"""

from __future__ import annotations

import argparse
import shutil

from backend.config import DATA_ROOT, INCIDENT_ROOT
from backend.pipeline.tracking.db import ingest
from backend.services.incident_store import STAGES, IncidentStore

ARTIFACTS = ("stage1.geojson", "attribution.json", "priority.json", "tactics.json", "forecast", "evidence")


def register(case: str, label: str, incident: str = "incident_01") -> str:
    source = DATA_ROOT / "real_cases" / case / "run" / "stage2" / incident
    if not (source / "evidence" / "evidence.json").is_file():
        raise SystemExit(f"{source} has no evidence packet; run backend/scripts/run_real_cases.py {case} first")
    store = IncidentStore(INCIDENT_ROOT)
    existing = next((r for r in store.list(limit=10_000) if r.get("label") == label), None)
    record = existing or store.create()
    incident_id = record["incident_id"]
    target = store.incident_dir(incident_id)
    for name in ARTIFACTS:
        src, dst = source / name, target / name
        if not src.exists():
            continue
        if dst.is_dir():
            shutil.rmtree(dst)
        (shutil.copytree if src.is_dir() else shutil.copy2)(src, dst)
    ingest(str(store.root / "tracking.db"), str(target / "attribution.json"))
    store.refresh_artifacts(incident_id)
    store.update(
        incident_id,
        label=label,
        source=f"real_cases/{case}/run/stage2/{incident}",
        status="completed",
        stages={stage: "completed" for stage in STAGES},
    )
    return incident_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case")
    parser.add_argument("label", help="demo scene id the incident belongs to")
    parser.add_argument("--incident", default="incident_01")
    args = parser.parse_args()
    print(register(args.case, args.label, args.incident))
