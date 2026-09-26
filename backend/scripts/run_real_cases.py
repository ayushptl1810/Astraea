"""Run the full pipeline (Stage 2 scene mode -> Stage 3 -> USPs) on the real Sentinel-1 cases.

Stage 1 must already be at data/real_cases/<case>/run/stage1.geojson. AIS is the
synthetic harness (ais.synthetic.csv), so every evidence report carries the
synthetic-AIS disclosure. Re-runnable: metocean and ecology downloads are cached.

    set -a; . ./.env; set +a
    PYTHONPATH=. venv/bin/python backend/scripts/run_real_cases.py [case ...]
"""

from __future__ import annotations

import argparse
import json
import traceback

from backend.config import DATA_ROOT
from backend.pipeline.attribution.pipeline import run_scene
from backend.services.pipeline_runner import (
    PipelineOptions,
    run_evidence,
    run_priority,
    run_response,
    run_stage3,
    run_tracking,
)

CASES = ("grande-america", "felicity-ace", "ulysse-csl-virginia")
REAL_CASES = DATA_ROOT / "real_cases"
TRACKING_DB = REAL_CASES / "run_tracking.db"


def run_case(case: str) -> dict:
    case_dir = REAL_CASES / case
    run_dir = case_dir / "run"
    scene = run_scene(str(run_dir / "stage1.geojson"), str(case_dir / "ais.synthetic.csv"), str(run_dir / "stage2"))
    options = PipelineOptions(is_synthetic=True)
    summary = {"case": case, "metocean": scene["metocean"], "disclosures": scene["disclosures"], "incidents": []}
    for incident in scene["incidents"]:
        incident_dir = run_dir / "stage2" / incident["incident"]
        steps = {}
        for name, action in (
            ("stage3", lambda: run_stage3(incident_dir, options)),
            ("priority", lambda: run_priority(incident_dir)),
            ("response", lambda: run_response(incident_dir)),
            ("tracking", lambda: run_tracking(incident_dir, TRACKING_DB)),
            ("evidence", lambda: run_evidence(incident_dir, TRACKING_DB, options)),
        ):
            try:
                action()
                steps[name] = "ok"
            except Exception as error:  # keep going; one bad incident must not sink the case
                steps[name] = f"failed: {type(error).__name__}: {error}"
                traceback.print_exc()
            print(f"[{case}/{incident['incident']}] {name}: {steps[name]}", flush=True)
        summary["incidents"].append({"incident": incident["incident"], "steps": steps})
    (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("cases", nargs="*", default=list(CASES))
    for case in parser.parse_args().cases:
        run_case(case)


if __name__ == "__main__":
    main()
