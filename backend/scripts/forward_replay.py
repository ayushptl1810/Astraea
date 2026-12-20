"""Forward particle replay for a demo scene whose release point is unpublished.

Writes hindcast.json (frames 0..48 h, no backtrack) into the registered incident, so the
globe shows drifting oil particles instead of only the 500 m forecast cells. Wind and
current must match what the forecast used (constant readers here).

    PYTHONPATH=. venv/bin/python backend/scripts/forward_replay.py HUNTINGTON-BEACH-2021-10-03 \
        --constant-current -0.03 0.02 --constant-wind 0.76 -0.92
"""

from __future__ import annotations

import argparse

from backend.config import INCIDENT_ROOT
from backend.pipeline.attribution.metocean import constant_readers
from backend.pipeline.forecast.hindcast import run_forward_only
from backend.services.incident_store import IncidentStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scene_id")
    parser.add_argument("--constant-current", nargs=2, type=float, required=True, metavar=("U", "V"))
    parser.add_argument("--constant-wind", nargs=2, type=float, required=True, metavar=("U", "V"))
    args = parser.parse_args()
    store = IncidentStore(INCIDENT_ROOT)
    record = store.find_by_label(args.scene_id)
    if record is None:
        raise SystemExit(f"no incident registered as {args.scene_id}")
    readers = constant_readers(current=tuple(args.constant_current), wind=tuple(args.constant_wind))
    result = run_forward_only(str(store.incident_dir(record["incident_id"])), readers)
    store.refresh_artifacts(record["incident_id"])
    print(f"{len(result['frames'])} frames")


if __name__ == "__main__":
    main()
