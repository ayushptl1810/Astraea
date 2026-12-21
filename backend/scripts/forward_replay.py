"""Forward particle replay for a demo scene whose release point is unpublished.

Writes hindcast.json (frames 0..48 h, no backtrack) into the registered incident, so the
globe shows drifting oil particles instead of only the 500 m forecast cells. Uses the same
metocean as the Stage 3 forecast so the particles and the cells agree.

    PYTHONPATH=. venv/bin/python backend/scripts/forward_replay.py HUNTINGTON-BEACH-2021-10-03

Pass --constant-current U V --constant-wind U V to match a forecast that used constants.
"""

from __future__ import annotations

import argparse

from backend.config import INCIDENT_ROOT
from backend.pipeline.attribution.metocean import constant_readers
from backend.pipeline.forecast.hindcast import run_forward_only
from backend.services.incident_store import IncidentStore


def _real_forward_readers(incident_dir, hours: float = 48):
    import json

    import pandas as pd
    from shapely.geometry import shape
    from shapely.ops import unary_union

    from backend.config import METOCEAN_ROOT
    from backend.pipeline.attribution.metocean import drift_bounds, real_readers

    attribution = json.loads((incident_dir / "attribution.json").read_text())
    features = json.loads((incident_dir / "stage1.geojson").read_text())["features"]
    slick = unary_union([shape(f["geometry"]) for f in features if f.get("geometry")])
    T = pd.Timestamp(attribution["detection_time"])
    return real_readers(
        drift_bounds(slick, hours), T, T + pd.Timedelta(hours=hours), str(METOCEAN_ROOT),
        f"{attribution['incident_id']}_fwd{hours:g}h",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scene_id")
    parser.add_argument("--constant-current", nargs=2, type=float, metavar=("U", "V"))
    parser.add_argument("--constant-wind", nargs=2, type=float, metavar=("U", "V"))
    args = parser.parse_args()
    store = IncidentStore(INCIDENT_ROOT)
    record = store.find_by_label(args.scene_id)
    if record is None:
        raise SystemExit(f"no incident registered as {args.scene_id}")
    incident_dir = store.incident_dir(record["incident_id"])
    if args.constant_current and args.constant_wind:
        readers = constant_readers(current=tuple(args.constant_current), wind=tuple(args.constant_wind))
    else:  # same CMEMS currents + ERA5 winds (and cache) Stage 3 used
        readers = _real_forward_readers(incident_dir)
    result = run_forward_only(str(incident_dir), readers)
    store.refresh_artifacts(record["incident_id"])
    print(f"{len(result['frames'])} frames")


if __name__ == "__main__":
    main()
