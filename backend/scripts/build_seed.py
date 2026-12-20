"""Bundle a registered incident into backend/seed_data/<label> (trimmed to the top candidates).

Render's free tier loses the incident store on every spin-down, so demo incidents
are re-seeded from these small JSON copies (see backend/services/demo_seed.py).
Full-ranking attribution and the density grid stay local; the UI only reads the top few.

    PYTHONPATH=. venv/bin/python backend/scripts/build_seed.py HUNTINGTON-BEACH-2021-10-03
"""

from __future__ import annotations

import argparse
import json
import shutil

from backend.config import INCIDENT_ROOT
from backend.services.demo_seed import SEED_ROOT
from backend.services.incident_store import IncidentStore

TOP = 25
PLAIN_FILES = ("stage1.geojson", "hindcast.json", "priority.json", "tactics.json")


def _write(path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, separators=(",", ":")))


def build(label: str) -> str:
    store = IncidentStore(INCIDENT_ROOT)
    record = store.find_by_label(label)
    if record is None:
        raise SystemExit(f"no incident registered as {label}; run register_real_case.py first")
    source = store.incident_dir(record["incident_id"])
    target = SEED_ROOT / label
    quicklook = target / "quicklook.png"  # hand-placed scene preview, not derived from the incident
    kept = quicklook.read_bytes() if quicklook.is_file() else None
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    if kept is not None:
        quicklook.write_bytes(kept)

    for name in PLAIN_FILES:
        if (source / name).is_file():
            shutil.copy2(source / name, target / name)
    if (source / "forecast" / "forecast.json").is_file():
        (target / "forecast").mkdir()
        shutil.copy2(source / "forecast" / "forecast.json", target / "forecast" / "forecast.json")

    attribution = json.loads((source / "attribution.json").read_text())
    attribution["ranking"] = attribution["ranking"][:TOP]
    _write(target / "attribution.json", attribution)
    keep = {str(item["mmsi"]) for item in attribution["ranking"]}

    evidence_dir = source / "evidence"
    if evidence_dir.is_dir():
        evidence = json.loads((evidence_dir / "evidence.json").read_text())
        evidence["attribution"]["ranking"] = evidence["attribution"]["ranking"][:TOP]
        windows = evidence.get("timeline", {}).get("candidate_windows")
        if isinstance(windows, list):
            evidence["timeline"]["candidate_windows"] = windows[:TOP]
        offenders = evidence.get("repeat_offender")
        if isinstance(offenders, dict):
            evidence["repeat_offender"] = {k: v for k, v in offenders.items() if str(k) in keep}
        _write(target / "evidence" / "evidence.json", evidence)
        if (evidence_dir / "evidence.md").is_file():
            shutil.copy2(evidence_dir / "evidence.md", target / "evidence" / "evidence.md")
    return str(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    print(build(parser.parse_args().label))
