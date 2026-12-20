"""Stage 2: Stage 1 GeoJSON + AIS CSV -> attribution and weighted particles.

python -m backend.pipeline.attribution.pipeline stage1.geojson ais.csv out_dir [--constant-current U V] [--constant-wind U V]
writes out_dir/scene.json plus out_dir/incident_NN/{stage1.geojson,attribution.json,particles_at_detection.nc}
"""

import argparse
import json
import os
import time
from dataclasses import asdict

import numpy as np
import pandas as pd
import xarray as xr
from pyproj import Transformer
from shapely.affinity import translate
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform
from shapely.ops import unary_union

from backend.config import METOCEAN_ROOT
from backend.pipeline.attribution import ais, candidates, metocean, posterior, simulate
from backend.pipeline.attribution.config import Config
from backend.pipeline.attribution.score import Scorer

NULL_LABEL = "none of the listed vessels: dark/unlisted vessel, pipeline, seep, or lookalike"
CALIBRATION = "heuristic: posteriors are scenario weights from an uncalibrated fit->likelihood mapping"


def run(
    stage1_path,
    ais_path,
    out_dir,
    readers=None,
    metocean_label=None,
    cfg=Config(),
    cache_dir=str(METOCEAN_ROOT),
    extra_disclosures=(),
) -> dict:
    """Attribute one incident: every feature in the file is treated as one slick."""
    started = time.monotonic()
    with open(stage1_path) as file:
        feature_collection = json.load(file)
    detection_time = _utc(feature_collection["detection_time"])
    disclosures: list[str] = list(extra_disclosures)
    output = {
        "incident_id": None,
        "detection_time": detection_time.isoformat(),
        "stage1_quality": feature_collection.get("quality"),
        "config": asdict(cfg),
        "metocean": metocean_label,
        "calibration": CALIBRATION,
        "candidates_considered": 0,
        "ranking": [],
        "null_hypothesis": {"posterior": 1.0, "label": NULL_LABEL},
        "disclosures": disclosures,
    }

    polygons = [shape(feature["geometry"]) for feature in feature_collection.get("features", [])]
    if not polygons:
        quality = feature_collection.get("quality", {})
        if quality.get("status") == "low_confidence":
            reasons = ", ".join(quality.get("reasons", [])) or "quality gate"
            disclosures.append(f"Stage 1 withheld low-confidence geometry ({reasons}); nothing to attribute.")
        else:
            disclosures.append("Stage 1 reported no slick; nothing to attribute.")
        return _finish(output, out_dir, None, started)

    slick = unary_union(polygons)
    centroid = slick.centroid
    output["incident_id"] = f"{detection_time:%Y%m%dT%H%M%S}_{centroid.y:.3f}_{centroid.x:.3f}"
    hull_lon, hull_lat = np.array(slick.convex_hull.exterior.coords).T
    slick_radius_m = float(ais.haversine_m(hull_lon, hull_lat, centroid.x, centroid.y).max())
    footprint = shape(feature_collection["scene_footprint"]) if feature_collection.get("scene_footprint") else None
    if footprint is None:
        disclosures.append("No scene footprint from Stage 1: every simulated particle counts as observable.")

    tracks = ais.prefilter(ais.load_ais(ais_path), centroid.x, centroid.y, slick_radius_m, detection_time, cfg)
    hypotheses = candidates.generate(tracks, detection_time, centroid.x, centroid.y, slick_radius_m, cfg)
    output["candidates_considered"] = len(hypotheses)
    if not hypotheses:
        disclosures.append(f"No AIS vessel could have reached the slick within {cfg.max_age_h:g} h.")
        return _finish(output, out_dir, None, started)

    particles_per_candidate = cfg.n_particles
    if len(hypotheses) * particles_per_candidate > cfg.max_elements:
        particles_per_candidate = max(cfg.min_particles, cfg.max_elements // len(hypotheses))
        disclosures.append(
            f"Dense traffic ({len(hypotheses)} candidates): particles per candidate cut to {particles_per_candidate}."
        )
    if readers is None:
        readers, output["metocean"] = _metocean(
            centroid.x,
            centroid.y,
            slick_radius_m,
            detection_time,
            cfg,
            cache_dir,
            output["incident_id"],
            disclosures,
        )

    seeds = candidates.make_seeds(
        hypotheses,
        tracks,
        detection_time,
        particles_per_candidate,
        cfg,
        np.random.default_rng(cfg.seed),
    )
    longitude, latitude = simulate.run(seeds, readers, detection_time, cfg)
    scorer = Scorer(slick, footprint, cfg)
    bounds = np.searchsorted(seeds.cid, np.arange(len(hypotheses) + 1))
    best: dict[int, dict] = {}
    for candidate in hypotheses:
        particle_slice = slice(int(bounds[candidate.cid]), int(bounds[candidate.cid + 1]))
        score = scorer.score(longitude[particle_slice], latitude[particle_slice])
        # keep each vessel's best window (profile over release time); summing would let many poor windows dilute one good one
        if candidate.mmsi not in best or score["fit"] > best[candidate.mmsi]["fit"]:
            best[candidate.mmsi] = {**score, "candidate": candidate, "slice": particle_slice}

    features = {mmsi: ais.behaviour_features(tracks[mmsi], cfg) for mmsi in best}
    chance_fit = _chance_fit(slick, footprint, bounds, len(hypotheses), longitude, latitude, cfg)
    ranking, null_posterior = posterior.rank(best, features, cfg, chance_fit)
    output["null_hypothesis"]["posterior"] = null_posterior
    output["null_hypothesis"]["chance_fit"] = chance_fit
    if chance_fit is not None and chance_fit > cfg.null_fit:
        disclosures.append(
            f"Dense traffic: some vessel reaches fit {chance_fit:.2f} against displaced copies of the slick by "
            "coincidence alone, so a good fit is weak evidence and the no-vessel hypothesis is scored against it."
        )
    output["ranking"] = [
        _vessel_record(item, best[item["mmsi"]], tracks[item["mmsi"]], cfg) for item in ranking
    ]
    for record in output["ranking"][:3]:
        for start, end in record["ais_gaps"]:
            disclosures.append(
                f"MMSI {record['mmsi']}: AIS silent {start} to {end}; track interpolated as a straight line."
            )
    return _finish(output, out_dir, _particles(ranking, best, seeds, longitude, latitude, detection_time), started)


def _chance_fit(slick, footprint, bounds, n_hypotheses, longitude, latitude, cfg) -> float | None:
    """Mean over displaced slick copies of the best fit any candidate reaches (the look-elsewhere null).

    Copies that land on land or outside the scene are skipped; returns None if none stay in open water.
    """
    centroid = slick.centroid
    projection = f"+proj=aeqd +lat_0={centroid.y} +lon_0={centroid.x} +units=m"
    forward = Transformer.from_crs("EPSG:4326", projection, always_xy=True).transform
    back = Transformer.from_crs(projection, "EPSG:4326", always_xy=True).transform
    slick_m = shapely_transform(forward, slick)
    rng = np.random.default_rng(cfg.seed + 1)
    fits: list[float] = []
    for _ in range(cfg.null_shifts * 5):
        distance = rng.uniform(cfg.null_shift_min_m, cfg.null_shift_max_m)
        angle = rng.uniform(0.0, 2 * np.pi)
        moved = shapely_transform(back, translate(slick_m, distance * np.cos(angle), distance * np.sin(angle)))
        if footprint is not None and not footprint.contains(moved):
            continue
        scorer = Scorer(moved, footprint, cfg)
        fits.append(
            max(
                scorer.score(longitude[int(bounds[i]) : int(bounds[i + 1])], latitude[int(bounds[i]) : int(bounds[i + 1])])["fit"]
                for i in range(n_hypotheses)
            )
        )
        if len(fits) == cfg.null_shifts:
            break
    return float(np.mean(fits)) if fits else None


def cluster_features(features: list[dict], gap_m: float) -> list[list[dict]]:
    """Group Stage 1 blobs closer than gap_m into incidents, largest total area first."""
    if not features:
        return []
    polygons = [shape(feature["geometry"]) for feature in features]
    centroid = unary_union(polygons).centroid
    to_m = Transformer.from_crs(
        "EPSG:4326", f"+proj=aeqd +lat_0={centroid.y} +lon_0={centroid.x} +units=m", always_xy=True
    ).transform
    metric = [shapely_transform(to_m, polygon) for polygon in polygons]
    grown = [polygon.buffer(gap_m / 2) for polygon in metric]
    merged = unary_union(grown)
    components = list(getattr(merged, "geoms", [merged]))
    groups: list[list[int]] = [[] for _ in components]
    for index, blob in enumerate(grown):
        # ponytail: O(blobs x clusters) scan; fine for hundreds of blobs, use STRtree if thousands
        groups[next(i for i, component in enumerate(components) if component.intersects(blob))].append(index)
    groups.sort(key=lambda members: -sum(metric[i].area for i in members))
    return [[features[i] for i in members] for members in groups]


def run_scene(
    stage1_path,
    ais_path,
    out_dir,
    readers=None,
    metocean_label=None,
    cfg=Config(),
    cache_dir=str(METOCEAN_ROOT),
) -> dict:
    """Split a Stage 1 scene into incidents and attribute each one; metocean is fetched once per scene."""
    with open(stage1_path) as file:
        feature_collection = json.load(file)
    detection_time = _utc(feature_collection["detection_time"])
    features = feature_collection.get("features", [])
    clusters = cluster_features(features, cfg.cluster_gap_m)
    scene = {
        "detection_time": detection_time.isoformat(),
        "source": feature_collection.get("source"),
        "stage1_quality": feature_collection.get("quality"),
        "cluster_gap_m": cfg.cluster_gap_m,
        "n_blobs": len(features),
        "metocean": metocean_label,
        "incidents": [],
        "disclosures": [],
    }
    if not clusters:
        quality = feature_collection.get("quality", {})
        if quality.get("status") == "low_confidence":
            reasons = ", ".join(quality.get("reasons", [])) or "quality gate"
            scene["disclosures"].append(
                f"Stage 1 withheld low-confidence geometry ({reasons}); nothing to attribute."
            )
        else:
            scene["disclosures"].append("Stage 1 reported no slick; nothing to attribute.")
        return _write_scene(scene, out_dir)
    if len(clusters) > 1:
        scene["disclosures"].append(
            f"{len(features)} detections grouped into {len(clusters)} incidents "
            f"(blobs within {cfg.cluster_gap_m / 1000:g} km = one slick); each is attributed separately."
        )
    if readers is None:
        whole = unary_union([shape(feature["geometry"]) for feature in features])
        centroid = whole.centroid
        hull_lon, hull_lat = np.array(whole.convex_hull.exterior.coords).T
        radius_m = float(ais.haversine_m(hull_lon, hull_lat, centroid.x, centroid.y).max())
        scene_id = f"{detection_time:%Y%m%dT%H%M%S}_{centroid.y:.3f}_{centroid.x:.3f}"
        readers, scene["metocean"] = _metocean(
            centroid.x, centroid.y, radius_m, detection_time, cfg, cache_dir, scene_id, scene["disclosures"]
        )

    for number, members in enumerate(clusters, start=1):
        name = f"incident_{number:02d}"
        incident_dir = os.path.join(out_dir, name)
        os.makedirs(incident_dir, exist_ok=True)
        incident_stage1 = os.path.join(incident_dir, "stage1.geojson")
        with open(incident_stage1, "w") as file:
            json.dump({**feature_collection, "features": members}, file)
        result = run(
            incident_stage1,
            ais_path,
            incident_dir,
            readers=readers,
            metocean_label=scene["metocean"],
            cfg=cfg,
            extra_disclosures=scene["disclosures"],
        )
        top = result["ranking"][0] if result["ranking"] else None
        centroid = unary_union([shape(feature["geometry"]) for feature in members]).centroid
        scene["incidents"].append(
            {
                "incident": name,
                "n_blobs": len(members),
                "area_km2": round(sum((f.get("properties") or {}).get("area_m2", 0.0) for f in members) / 1e6, 3),
                "centroid": [centroid.x, centroid.y],
                "top_vessel": None if top is None else {k: top[k] for k in ("mmsi", "name", "posterior", "label")},
                "null_posterior": result["null_hypothesis"]["posterior"],
                "attribution": f"{name}/attribution.json",
            }
        )
    return _write_scene(scene, out_dir)


def _write_scene(scene, out_dir) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "scene.json"), "w") as file:
        json.dump(scene, file, indent=2)
    return scene


def _utc(value) -> pd.Timestamp:
    """Naive timestamps are UTC."""
    timestamp = pd.Timestamp(value)
    return timestamp.tz_localize("UTC") if timestamp.tzinfo is None else timestamp.tz_convert("UTC")


def _metocean(lon, lat, slick_radius_m, detection_time, cfg, cache_dir, incident_id, disclosures):
    reach_deg = 1.2 * (cfg.max_age_h * 3600 * cfg.max_drift_speed_ms + slick_radius_m) / 111_000
    delta_lon = reach_deg / np.cos(np.radians(lat))
    bbox = (lon - delta_lon, lat - reach_deg, lon + delta_lon, lat + reach_deg)
    try:
        readers = metocean.real_readers(
            bbox,
            detection_time - pd.Timedelta(hours=cfg.max_age_h),
            detection_time,
            cache_dir,
            incident_id,
        )
        return readers, "cmems+era5"
    except Exception as error:  # surfaced in the report as a disclosure, never silent
        disclosures.append(
            f"Metocean download failed ({type(error).__name__}: {error}); zero wind/current used, drift is diffusion only."
        )
        return metocean.constant_readers(), "constant-fallback"


def _clean(value):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    return value.item() if hasattr(value, "item") else value


def _vessel_record(ranking_item, best_fit, track, cfg) -> dict:
    candidate = best_fit["candidate"]
    first = track.iloc[0]
    release_lon, release_lat = ais.position_at(
        track,
        pd.DatetimeIndex([candidate.t0 + (candidate.t1 - candidate.t0) / 2]),
    )
    nearby = track[
        (track["BaseDateTime"] >= candidate.t0 - pd.Timedelta(hours=1))
        & (track["BaseDateTime"] <= candidate.t1 + pd.Timedelta(hours=1))
    ]
    return {
        "mmsi": ranking_item["mmsi"],
        "imo": _clean(first["IMO"]),
        "name": _clean(first["VesselName"]),
        "vessel_type": _clean(first["VesselType"]),
        "posterior": ranking_item["posterior"],
        "label": "suspect" if ranking_item["posterior"] >= cfg.confident_posterior else "possible source",
        "best_release_window": [candidate.t0.isoformat(), candidate.t1.isoformat()],
        "best_release_point": [float(release_lon[0]), float(release_lat[0])],
        "evidence": {
            "fit": best_fit["fit"],
            "precision": best_fit["precision"],
            "recall": best_fit["recall"],
            "observable_frac": best_fit["observable_frac"],
            "physics_loglik": ranking_item["physics_loglik"],
            "prior_logodds": ranking_item["prior_logodds"],
            "prior_terms": ranking_item["prior_terms"],
        },
        "track_window": [
            [timestamp.isoformat(), float(lon), float(lat), _clean(sog)]
            for timestamp, lon, lat, sog in zip(
                nearby["BaseDateTime"], nearby["LON"], nearby["LAT"], nearby["SOG"]
            )
        ],
        "ais_gaps": ais.gaps(track, cfg),
    }


def _particles(ranking, best, seeds, longitude, latitude, detection_time) -> xr.Dataset:
    columns = {"lon": [], "lat": [], "wind_drift_factor": [], "mmsi": [], "weight": []}
    for item in ranking:
        particle_slice = best[item["mmsi"]]["slice"]
        valid = ~np.isnan(longitude[particle_slice])
        count = int(valid.sum())
        if count:
            columns["lon"].append(longitude[particle_slice][valid])
            columns["lat"].append(latitude[particle_slice][valid])
            columns["wind_drift_factor"].append(seeds.wind_drift_factor[particle_slice][valid])
            columns["mmsi"].append(np.full(count, item["mmsi"]))
            columns["weight"].append(np.full(count, item["posterior"] / count))
    data = {
        key: ("particle", np.concatenate(value) if value else np.empty(0)) for key, value in columns.items()
    }
    return xr.Dataset(
        data,
        attrs={"time": detection_time.isoformat(), "note": "weights sum to 1 - P(null); null has no particles"},
    )


def _finish(output, out_dir, particles, started) -> dict:
    output["runtime_s"] = round(time.monotonic() - started, 1)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "attribution.json"), "w") as file:
        json.dump(output, file, indent=2)
    if particles is not None:
        particles.to_netcdf(os.path.join(out_dir, "particles_at_detection.nc"))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage1_geojson")
    parser.add_argument("ais_csv")
    parser.add_argument("out_dir")
    parser.add_argument("--constant-current", nargs=2, type=float, metavar=("U", "V"))
    parser.add_argument("--constant-wind", nargs=2, type=float, metavar=("U", "V"))
    args = parser.parse_args()
    readers = None
    if args.constant_current or args.constant_wind:
        readers = metocean.constant_readers(
            tuple(args.constant_current or (0, 0)), tuple(args.constant_wind or (0, 0))
        )
    scene = run_scene(
        args.stage1_geojson,
        args.ais_csv,
        args.out_dir,
        readers=readers,
        metocean_label="constant" if readers else None,
    )
    print(f"{scene['n_blobs']} blobs -> {len(scene['incidents'])} incident(s), metocean={scene['metocean']}")
    for incident in scene["incidents"]:
        top = incident["top_vessel"]
        best = "no vessel" if top is None else f"{top['mmsi']} {top['name']} posterior={top['posterior']:.2f} ({top['label']})"
        print(
            f"{incident['incident']}  {incident['area_km2']:.2f} km2  {incident['n_blobs']} blobs  "
            f"top: {best}  null={incident['null_posterior']:.2f}"
        )
    print(f"-> {args.out_dir}/scene.json")
