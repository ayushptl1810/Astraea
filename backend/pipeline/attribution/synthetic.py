"""Synthetic AIS traffic and planted-culprit twin experiment."""

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import box

from backend.pipeline.attribution import candidates, metocean, pipeline, simulate
from backend.pipeline.attribution.config import Config

M_PER_DEG = 111_320.0
KN = 0.514444


def make_traffic(center_lon, center_lat, T, n_vessels, hours, rng, box_m=80_000, report_min=2) -> pd.DataFrame:
    """Create straight-line vessels with realistic speeds around a centre point."""
    times = pd.date_range(T - pd.Timedelta(hours=hours), T, freq=f"{report_min}min")
    elapsed_s = (times - times[0]).total_seconds().to_numpy()
    midpoint = len(elapsed_s) // 2
    frames = []
    for index in range(n_vessels):
        x0, y0 = rng.uniform(-box_m, box_m, 2)
        heading = rng.uniform(0, 360)
        sog_kn = rng.uniform(10, 15)
        x = x0 + sog_kn * KN * np.sin(np.radians(heading)) * (elapsed_s - elapsed_s[midpoint])
        y = y0 + sog_kn * KN * np.cos(np.radians(heading)) * (elapsed_s - elapsed_s[midpoint])
        frames.append(
            pd.DataFrame(
                {
                    "MMSI": 200_000_000 + index,
                    "BaseDateTime": times,
                    "LAT": center_lat + y / M_PER_DEG,
                    "LON": center_lon + x / (M_PER_DEG * np.cos(np.radians(center_lat))),
                    "SOG": sog_kn,
                    "COG": heading,
                    "Heading": heading,
                    "VesselName": f"SYN-{index:03d}",
                    "IMO": 9_000_000 + index,
                    "VesselType": int(rng.choice([30, 60, 70, 80])),
                    "Length": 150,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def plant_culprit(df, mmsi, t0, gap_h=1.0, slow_h=2.0) -> pd.DataFrame:
    """Slow a vessel around the release, hide it briefly, and mark it as a tanker."""
    frame = df.copy()
    mine = frame["MMSI"] == mmsi
    timestamps = frame["BaseDateTime"]
    slow = mine & (timestamps >= t0 - pd.Timedelta(hours=slow_h / 2)) & (
        timestamps <= t0 + pd.Timedelta(hours=slow_h / 2)
    )
    # only reported SOG changes, not positions: the drift physics must see the same track the pipeline interpolates
    frame.loc[slow, "SOG"] *= 0.3
    frame.loc[mine, "VesselType"] = 80
    dark = mine & (timestamps > t0) & (timestamps < t0 + pd.Timedelta(hours=gap_h))
    return frame[~dark].reset_index(drop=True)


CENTER = (71.0, 19.0)
T_TWIN = pd.Timestamp("2025-03-01T06:00Z")
NOMINAL_CURRENT, NOMINAL_WIND = (0.3, 0.1), (5.0, 2.0)
CULPRIT = 200_000_000


def twin(seed, out_dir, cfg=Config(), n_vessels=30, remove_culprit=False) -> dict:
    """Plant a release, simulate its slick, and check whether attribution recovers it."""
    rng = np.random.default_rng(seed)
    t0 = T_TWIN - pd.Timedelta(hours=float(rng.uniform(8, min(30, cfg.max_age_h - 1))))
    traffic = plant_culprit(
        make_traffic(*CENTER, T_TWIN, n_vessels, cfg.max_age_h, rng),
        CULPRIT,
        t0,
    )

    # truth drifts under +-10% perturbed metocean; the pipeline only knows nominal values (model error)
    perturbation = 1 + rng.normal(0, 0.1, 4)
    truth = metocean.constant_readers(
        (NOMINAL_CURRENT[0] * perturbation[0], NOMINAL_CURRENT[1] * perturbation[1]),
        (NOMINAL_WIND[0] * perturbation[2], NOMINAL_WIND[1] * perturbation[3]),
    )
    release = candidates.Candidate(
        0,
        CULPRIT,
        t0,
        t0 + pd.Timedelta(minutes=cfg.release_duration_min),
    )
    seeds = candidates.make_seeds(
        [release],
        {CULPRIT: traffic[traffic.MMSI == CULPRIT]},
        T_TWIN,
        200,
        cfg,
        rng,
    )
    longitude, latitude = simulate.run(seeds, truth, T_TWIN, cfg)
    valid = ~np.isnan(longitude)
    slick = shapely.union_all(shapely.buffer(shapely.points(longitude[valid], latitude[valid]), 0.003))

    os.makedirs(out_dir, exist_ok=True)
    stage1_path = os.path.join(out_dir, "stage1.geojson")
    ais_path = os.path.join(out_dir, "ais.csv")
    with open(stage1_path, "w") as file:
        json.dump(
            {
                "type": "FeatureCollection",
                "detection_time": T_TWIN.isoformat(),
                "source": f"synthetic-twin-{seed}",
                "scene_footprint": box(
                    CENTER[0] - 3, CENTER[1] - 3, CENTER[0] + 3, CENTER[1] + 3
                ).__geo_interface__,
                "features": [{"type": "Feature", "geometry": slick.__geo_interface__, "properties": {}}],
            },
            file,
        )
    (traffic[traffic.MMSI != CULPRIT] if remove_culprit else traffic).to_csv(ais_path, index=False)

    result = pipeline.run(
        stage1_path,
        ais_path,
        out_dir,
        cfg=cfg,
        metocean_label="constant (twin nominal)",
        readers=metocean.constant_readers(NOMINAL_CURRENT, NOMINAL_WIND),
    )
    top = result["ranking"][0] if result["ranking"] else None
    null_posterior = result["null_hypothesis"]["posterior"]
    found = top is not None and top["mmsi"] == CULPRIT
    return {
        "seed": seed,
        "culprit_rank1": bool(found and top["posterior"] > null_posterior),
        "t0_err_min": abs((pd.Timestamp(top["best_release_window"][0]) - t0).total_seconds()) / 60 if found else None,
        "null_posterior": null_posterior,
        "top_is_null": top is None or null_posterior > top["posterior"],
        "top_posterior": top["posterior"] if top else 0.0,
        "runtime_s": result["runtime_s"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=10)
    from backend.config import DATA_ROOT

    parser.add_argument("--out", default=str(DATA_ROOT / "twin"))
    args = parser.parse_args()
    config = Config()
    runs = [twin(seed, f"{args.out}/seed{seed}") for seed in range(args.seeds)]
    nulls = [twin(seed, f"{args.out}/seed{seed}_noculprit", remove_culprit=True) for seed in range(args.seeds)]
    a1 = sum(result["culprit_rank1"] for result in runs)
    a2 = sum(
        result["t0_err_min"] is not None
        and result["t0_err_min"] <= config.release_step_min + config.time_step_min
        for result in runs
    )
    a3 = sum(result["top_posterior"] < config.confident_posterior for result in nulls)
    a4 = max(result["runtime_s"] for result in runs + nulls)
    print(f"A1 culprit #1: {a1}/{args.seeds} | A2 release time found: {a2}/{args.seeds} | "
          f"A3 no false accusation: {a3}/{args.seeds} | A4 max runtime: {a4:.0f}s")
    required = 0.8 * args.seeds
    sys.exit(0 if min(a1, a2, a3) >= required and a4 <= 300 else 1)
