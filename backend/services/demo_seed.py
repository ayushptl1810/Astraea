"""Seeds precomputed demo-incident artifacts into the incident store at startup.

Render's free tier has no persistent disk, so anything written to the incident
store is lost on every spin-down/redeploy. The full pipeline output is too
large to commit (multi-GB raw SAR imagery), but the small result JSONs the
frontend actually reads (~1.5 MB per scene) are bundled under backend/seed_data
and re-registered here on every boot, matching backend/scripts/register_real_case.py.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from backend.services.incident_store import STAGES, IncidentStore

SEED_ROOT = Path(__file__).resolve().parent.parent / "seed_data"
ARTIFACTS = (
    "stage1.geojson",
    "hindcast.json",
    "attribution.json",
    "priority.json",
    "tactics.json",
    "forecast",
    "evidence",
)


def seed_demo_incidents(store: IncidentStore) -> None:
    if not SEED_ROOT.is_dir():
        return
    existing_labels = {record.get("label") for record in store.list(limit=10_000)}
    for seed_dir in SEED_ROOT.iterdir():
        if not seed_dir.is_dir() or seed_dir.name in existing_labels:
            continue
        record = store.create()
        target = store.incident_dir(record["incident_id"])
        for name in ARTIFACTS:
            source = seed_dir / name
            if not source.exists():
                continue
            destination = target / name
            (shutil.copytree if source.is_dir() else shutil.copy2)(source, destination)
        store.refresh_artifacts(record["incident_id"])
        store.update(
            record["incident_id"],
            label=seed_dir.name,
            source=f"seed_data/{seed_dir.name}",
            status="completed",
            stages={stage: "completed" for stage in STAGES},
        )
