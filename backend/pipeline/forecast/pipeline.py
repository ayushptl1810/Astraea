"""Turn one Stage 2 incident into a posterior-predictive drift forecast."""

import argparse
import json
import os
import time
from dataclasses import asdict

import numpy as np
import pandas as pd
import xarray as xr
from pyproj import Geod
from shapely.geometry import shape
from shapely.ops import unary_union

from backend.config import METOCEAN_ROOT
from backend.pipeline.attribution import metocean
from backend.pipeline.forecast.config import ForecastConfig
from backend.pipeline.forecast.density import DensityGrid
from backend.pipeline.forecast.seed import build_mixture, load_vessel_particles
from backend.pipeline.forecast.simulate import run_forward


CALIBRATION = "heuristic: inherits Stage 2's uncalibrated posteriors"


def _utc(value) -> pd.Timestamp:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        return timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def run_incident(
    incident_dir,
    out_dir,
    readers=None,
    metocean_label=None,
    mode="auto",
    cfg=ForecastConfig(),
) -> dict:
    """Read a Stage 2 incident and write ``forecast.json`` plus its density NetCDF."""

    started = time.monotonic()
    with open(os.path.join(incident_dir, "stage1.geojson")) as file:
        stage1 = json.load(file)
    with open(os.path.join(incident_dir, "attribution.json")) as file:
        attribution = json.load(file)

    detection_time = _utc(attribution["detection_time"])
    disclosures: list[str] = []
    if mode not in {"auto", "forecast", "reanalysis-backtest"}:
        raise ValueError("mode must be 'auto', 'forecast', or 'reanalysis-backtest'")
    effective_mode = _select_mode(mode, detection_time, cfg, disclosures)
    if mode == "forecast" and effective_mode != "forecast":
        disclosures.append(
            "Requested forecast mode is outside the configured live window; "
            "using reanalysis-backtest mode."
        )
    output = {
        "incident_id": os.path.basename(os.path.normpath(incident_dir)),
        "detection_time": detection_time.isoformat(),
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "mode": effective_mode,
        "metocean": metocean_label,
        "calibration": CALIBRATION,
        "config": asdict(cfg),
        "components": {"vessels": [], "null_weight": 1.0},
        "horizons": [],
        "disclosures": disclosures,
    }

    polygons = [
        shape(feature["geometry"])
        for feature in stage1.get("features", [])
        if feature.get("geometry")
    ]
    if not polygons:
        disclosures.append("Stage 1 reported no slick for this incident; nothing to forecast.")
        return _finish(output, out_dir, None, None, started)
    slick = unary_union(polygons)
    if slick.is_empty:
        disclosures.append("Stage 1 reported an empty slick geometry; nothing to forecast.")
        return _finish(output, out_dir, None, None, started)

    particles_path = os.path.join(incident_dir, "particles_at_detection.nc")
    vessel_particles = load_vessel_particles(particles_path)
    source_null_weight = float(attribution.get("null_hypothesis", {}).get("posterior", 1.0))
    ranking = attribution.get("ranking", [])
    vessel_weights = {
        int(item["mmsi"]): float(item["posterior"])
        for item in ranking
        if int(item["mmsi"]) in vessel_particles
    }

    # Stage 2's absent particles file is its explicit no-candidate contract.
    # The observed slick is still real, so all mass belongs to the null seed.
    if not vessel_particles:
        null_weight = 1.0
        if source_null_weight != 1.0:
            disclosures.append(
                "No Stage 2 particles were present; forecasting uses a 100% null ensemble."
            )
    elif not vessel_weights:
        null_weight = 1.0
        disclosures.append(
            "No ranked vessel had usable Stage 2 particles; forecasting uses a 100% null ensemble."
        )
    else:
        null_weight = source_null_weight

    output["components"] = {
        "vessels": [
            {"mmsi": mmsi, "weight": weight}
            for mmsi, weight in vessel_weights.items()
        ]
        if null_weight != 1.0
        else [],
        "null_weight": null_weight,
    }

    if readers is None:
        readers, output["metocean"], effective_mode = _metocean(
            slick, detection_time, cfg, disclosures, mode=effective_mode
        )
        output["mode"] = effective_mode

    mixture = build_mixture(
        vessel_particles,
        vessel_weights if null_weight != 1.0 else {},
        slick,
        null_weight,
        cfg,
        np.random.default_rng(cfg.seed),
    )
    if len(mixture.lon) == 0:
        disclosures.append("The posterior mixture contained no particles; nothing to forecast.")
        return _finish(output, out_dir, None, None, started)

    per_horizon = run_forward(mixture, readers, detection_time, cfg)
    all_lon = np.concatenate([mixture.lon] + [frame["lon"] for frame in per_horizon.values()])
    all_lat = np.concatenate([mixture.lat] + [frame["lat"] for frame in per_horizon.values()])
    grid = DensityGrid(cfg, all_lon, all_lat)

    density_frames = {}
    for hours in cfg.horizons_h:
        frame = per_horizon[hours]
        accumulated = grid.accumulate(frame["lon"], frame["lat"], mixture.weight)
        contours = grid.contours(accumulated, cfg.density_levels)
        weight_sum = float(mixture.weight.sum())
        centroid_x = (
            float(np.average(frame["lon"], weights=mixture.weight))
            if weight_sum > 0
            else float(np.nanmean(frame["lon"]))
        )
        centroid_y = (
            float(np.average(frame["lat"], weights=mixture.weight))
            if weight_sum > 0
            else float(np.nanmean(frame["lat"]))
        )
        beached_fraction = float(mixture.weight[frame["grounded"]].sum())
        output["horizons"].append(
            {
                "hours": hours,
                "time": (detection_time + pd.Timedelta(hours=hours)).isoformat(),
                "centroid": [centroid_x, centroid_y],
                "contours": contours,
                "spread_km2": _polygon_area_km2(contours.get(str(max(cfg.density_levels)))),
                "beached_fraction": beached_fraction,
            }
        )
        density_frames[hours] = accumulated

    return _finish(output, out_dir, density_frames, grid, started)


def _polygon_area_km2(geometry) -> float:
    if not geometry or not geometry.get("coordinates"):
        return 0.0
    geod = Geod(ellps="WGS84")
    return abs(geod.geometry_area_perimeter(shape(geometry))[0]) / 1e6


def _select_mode(mode, detection_time, cfg, disclosures) -> str:
    """Resolve explicit/automatic mode without attempting live data too early."""

    if mode == "reanalysis-backtest":
        return mode
    age = pd.Timestamp.now(tz="UTC") - detection_time
    within_window = pd.Timedelta(0) <= age <= pd.Timedelta(days=cfg.forecast_window_days)
    if mode == "forecast" and not within_window:
        return "reanalysis-backtest"
    return "forecast" if within_window else "reanalysis-backtest"


def _metocean(slick, detection_time, cfg, disclosures, mode="reanalysis-backtest"):
    """Load forecast metocean, falling back to the exact backtest path."""

    centroid = slick.centroid
    horizon_h = max(cfg.horizons_h)
    # sized by the farthest plausible drift; a fixed 0.5 deg pad let oil leave the
    # metocean grid and freeze at its edge. The horizon is in the cache name so a
    # larger request never reuses an older, smaller file.
    bounds = metocean.drift_bounds(slick, horizon_h)
    incident_id = (
        f"{detection_time:%Y%m%dT%H%M%S}_{centroid.y:.3f}_{centroid.x:.3f}_fwd{horizon_h:g}h"
    )
    end = detection_time + pd.Timedelta(hours=horizon_h)

    if mode == "forecast":
        try:
            from backend.pipeline.forecast import metocean as forecast_metocean

            readers = forecast_metocean.real_readers(
                bounds, detection_time, end, str(METOCEAN_ROOT), incident_id
            )
            return readers, "cmems-forecast+gfs", "forecast"
        except Exception as error:
            disclosures.append(
                f"Live forecast metocean failed ({type(error).__name__}: {error}); "
                "falling back to reanalysis-backtest."
            )

    try:
        from backend.pipeline.attribution.metocean import real_readers

        readers = real_readers(bounds, detection_time, end, str(METOCEAN_ROOT), incident_id)
        return readers, "cmems+era5", "reanalysis-backtest"
    except Exception as error:
        disclosures.append(
            f"Metocean download failed ({type(error).__name__}: {error}); zero wind/current used."
        )
        return metocean.constant_readers(), "constant-fallback", "reanalysis-backtest"


def _finish(output, out_dir, density_frames, grid, started) -> dict:
    output["runtime_s"] = round(time.monotonic() - started, 1)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "forecast.json"), "w") as file:
        json.dump(output, file, indent=2)
    if density_frames:
        hours = sorted(density_frames)
        stacked = np.stack([density_frames[horizon] for horizon in hours])
        xr.Dataset(
            {"density": (("hours", "y", "x"), stacked)},
            coords={"hours": hours},
            attrs={
                "transform": list(grid.transform)[:6],
                "note": "weighted probability mass per cell; sums to 1.0 per horizon",
            },
        ).to_netcdf(os.path.join(out_dir, "forecast_density.nc"))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("incident_dir")
    parser.add_argument("out_dir")
    parser.add_argument(
        "--mode",
        choices=("auto", "forecast", "reanalysis-backtest"),
        default="auto",
    )
    parser.add_argument("--constant-current", nargs=2, type=float, metavar=("U", "V"))
    parser.add_argument("--constant-wind", nargs=2, type=float, metavar=("U", "V"))
    args = parser.parse_args()
    readers = None
    if args.constant_current or args.constant_wind:
        readers = metocean.constant_readers(
            tuple(args.constant_current or (0.0, 0.0)),
            tuple(args.constant_wind or (0.0, 0.0)),
        )
    result = run_incident(
        args.incident_dir,
        args.out_dir,
        readers=readers,
        metocean_label="constant" if readers else None,
        mode=args.mode,
    )
    for horizon in result["horizons"]:
        print(
            f"{horizon['hours']}h centroid={horizon['centroid']} "
            f"spread90={horizon['spread_km2']:.1f}km2 "
            f"beached={horizon['beached_fraction']:.2f}"
        )
    print(f"-> {args.out_dir}/forecast.json")
