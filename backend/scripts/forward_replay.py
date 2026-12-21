"""Forward particle replay for a demo scene whose release point is unpublished.

Writes hindcast.json (frames from --back-hours before to 48 h after the SAR pass, no bridge to a source) into the registered incident, so the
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


def _cached_stage2_id(T, slick, hours: float):
    """Id of a cached Stage 2 wind+current pair already covering the slick and the backtrack window.

    Avoids a fresh ERA5 request (the CDS queue can stall) when an earlier run of the same
    SAR pass cached a larger area.
    """
    import pandas as pd
    import xarray as xr

    from backend.config import METOCEAN_ROOT

    start = (T - pd.Timedelta(hours=hours + 2)).tz_localize(None)
    minx, miny, maxx, maxy = slick.bounds
    for wind in sorted(METOCEAN_ROOT.glob(f"{T:%Y%m%dT%H%M%S}_*_wind.nc")):
        current = wind.with_name(wind.name.replace("_wind.nc", "_cur.nc"))
        if not current.is_file():
            continue
        covered = True
        for path in (wind, current):
            with xr.open_dataset(path) as ds:
                covered &= (
                    float(ds.longitude.min()) <= minx and maxx <= float(ds.longitude.max())
                    and float(ds.latitude.min()) <= miny and maxy <= float(ds.latitude.max())
                    and pd.Timestamp(ds.time.min().values) <= start
                )
        if covered:
            return wind.name.removesuffix("_wind.nc")
    return None


def _real_readers_for(incident_dir, hours: float = 48, backward: bool = False):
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
    if backward:  # Stage 2's cache layout, as in hindcast.run_incident
        return real_readers(
            slick.buffer(0.5).bounds, T - pd.Timedelta(hours=hours + 2), T, str(METOCEAN_ROOT),
            _cached_stage2_id(T, slick, hours) or attribution["incident_id"],
        )
    return real_readers(
        drift_bounds(slick, hours), T, T + pd.Timedelta(hours=hours), str(METOCEAN_ROOT),
        f"{attribution['incident_id']}_fwd{hours:g}h",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scene_id")
    parser.add_argument("--constant-current", nargs=2, type=float, metavar=("U", "V"))
    parser.add_argument("--constant-wind", nargs=2, type=float, metavar=("U", "V"))
    parser.add_argument("--back-hours", type=float, default=0, help="backtrack this far before the SAR pass")
    args = parser.parse_args()
    store = IncidentStore(INCIDENT_ROOT)
    record = store.find_by_label(args.scene_id)
    if record is None:
        raise SystemExit(f"no incident registered as {args.scene_id}")
    incident_dir = store.incident_dir(record["incident_id"])
    if args.constant_current and args.constant_wind:
        readers = constant_readers(current=tuple(args.constant_current), wind=tuple(args.constant_wind))
    else:  # same CMEMS currents + ERA5 winds (and cache) Stage 3 used
        readers = _real_readers_for(incident_dir)
    back = _real_readers_for(incident_dir, args.back_hours, backward=True) if args.back_hours else None
    result = run_forward_only(str(incident_dir), readers, back_readers=back, back_hours=args.back_hours)
    store.refresh_artifacts(record["incident_id"])
    print(f"{len(result['frames'])} frames")


if __name__ == "__main__":
    main()
