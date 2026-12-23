"""Backend-owned catalog for the incident replay demo scenes.

The catalog deliberately reports the boundary between downloaded evidence and
pipeline artifacts.  The frontend consumes this response instead of carrying
its own copy of the scene data.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from shapely.geometry import shape

from backend.config import SCENE_ROOT

SEED_ROOT = Path(__file__).resolve().parent.parent / "seed_data"


def _vessel(
    vessel_id: str,
    mmsi: str,
    imo: str,
    vessel_type: str,
    path: list[list[float]],
    *,
    selected: bool = False,
) -> dict:
    return {
        "id": vessel_id,
        "mmsi": mmsi,
        "imo": imo,
        "type": vessel_type,
        "selected": selected,
        "posterior": 1 if selected else 0,
        "label": "documented incident vessel" if selected else "scene traffic context",
        "releasePoint": path[-1] if path else [0, 0],
        "releaseWindow": ["documented incident window"] if selected else None,
        "path": path,
    }


_grande_focus = [-5.784444, 46.068889]
_grande_vessel = _vessel(
    "GRANDE AMERICA",
    "247594000",
    "9130937",
    "Container / ro-ro carrier",
    [
        [-3.85, 45.18],
        [-4.25, 45.42],
        [-4.72, 45.69],
        [-5.15, 45.89],
        _grande_focus,
        [-5.788, 46.069],
    ],
    selected=True,
)
_grande_cleanup = _vessel(
    "CLEANUP TRAFFIC",
    "context-01",
    "not loaded",
    "Response vessel",
    [[-5.45, 46.28], [-5.42, 46.22], [-5.37, 46.17]],
)

_ulysse_focus = [9.478333, 43.248333]
_ulysse_vessel = _vessel(
    "ULYSSE",
    "672248000",
    "9142459",
    "Ro-ro cargo vessel",
    [
        [9.02, 43.03],
        [9.18, 43.10],
        [9.33, 43.17],
        [9.42, 43.22],
        _ulysse_focus,
        [9.47, 43.249],
        [9.46, 43.252],
    ],
    selected=True,
)
_virginia_vessel = _vessel(
    "CSL VIRGINIA",
    "636019009",
    "9289568",
    "Container ship",
    [_ulysse_focus, [9.477, 43.249], [9.475, 43.25]],
)


def _ais_vessel(vessel_id, mmsi, imo, vessel_type, path, posterior, label, *, selected=False):
    """A vessel drawn from real NOAA AIS; ``posterior`` is the attribution result, not an assumption."""
    return {
        "id": vessel_id,
        "mmsi": mmsi,
        "imo": imo,
        "type": vessel_type,
        "selected": selected,
        "posterior": posterior,
        "label": label,
        "releasePoint": path[-1] if path else [0, 0],
        "releaseWindow": None,
        "path": path,
    }


_hb_focus = [-117.981, 33.621]  # detected slick centroid; the pipeline break is not published as a point
_hb_rotterdam = _ais_vessel(
    "ROTTERDAM EXPRESS",
    "211335760",
    "9193317",
    "Container ship (boarded by USCG; at anchor)",
    [[-118.1158, 33.6552], [-118.115, 33.6534], [-118.1147, 33.6533], [-118.1151, 33.6528], [-118.1147, 33.654], [-118.115, 33.6529]],
    9.2e-08,
    "investigated by USCG; ranked 169 of 947",
    selected=True,
)
_hb_top = _ais_vessel(
    "MMSI 338347197",
    "338347197",
    "not reported",
    "Pleasure craft",
    [[-118.1876, 33.7582], [-118.0635, 33.69], [-118.0203, 33.6498], [-117.9942, 33.6356], [-118.0735, 33.6898], [-118.1876, 33.7582]],
    0.0020,
    "round trip to the slick; ranked 21 of 947",
)
_hb_makai = _ais_vessel(
    "MAKAI",
    "367548450",
    "not reported",
    "Pleasure craft",
    [[-117.8945, 33.601], [-117.9792, 33.6297], [-117.9902, 33.6329], [-117.934, 33.6039], [-117.8944, 33.601]],
    0.0030,
    "ranked 16 of 947",
)


_SCENES = [
    {
        "id": "ULYSSE-CSL-VIRGINIA-2018-10-07",
        "name": "Ulysse / CSL Virginia collision",
        "region": "North of Cap Corse / Mediterranean Sea",
        "source": "CleanSeaNet Sentinel-1 + vessel identifiers",
        "sourceLabel": "EMSA / CleanSeaNet",
        "sourceUrl": "https://emsa.europa.eu/publications/download/5911/3771/23.html",
        "sourceStatus": "EMSA / CLEANSEANET",
        "image": "/api/v1/demo-scenes/ULYSSE-CSL-VIRGINIA-2018-10-07/quicklook",
        "imageAlt": "Sentinel-1 GRD quick-look over the Ulysse and CSL Virginia incident area",
        "displayTime": "08 Oct 2018 · 17:21 UTC",
        "eventTime": "07 Oct 2018 · 07:02 UTC",
        "latitude": "43.2483° N",
        "longitude": "9.4783° E",
        "focus": _ulysse_focus,
        "sourceArrivalHour": -34.3,
        "slickPath": [_ulysse_focus, [9.40, 43.31], [9.27, 43.40]],
        "slickAreaKm2": 6.5,
        "extentMetric": "22 km first SAR extent",
        "footprintLabel": "documented first SAR slick",
        "productId": "S1B_IW_GRDH_1SDV_20181008T172145_20181008T172210_013064_01822C_B07F",
        "stage1Status": "scene geometry retained for review",
        "stage1Candidates": 26,
        "stage1Accepted": 0,
        "vesselCount": 2,
        "aisRecords": 0,
        "aisEvidenceLabel": "two published vessel IDs / validation route",
        "selectedVessel": _ulysse_vessel["id"],
        "mmsi": _ulysse_vessel["mmsi"],
        "imo": _ulysse_vessel["imo"],
        "vesselType": _ulysse_vessel["type"],
        "lastPing": "07:02 UTC collision fix",
        "context": "CleanSeaNet documented a Sentinel-1 response sequence after Ulysse struck the anchored CSL Virginia; the oil moved northwest from the collision fix.",
        "limitation": "The downloaded Sentinel-1 quick-look is paired here with published vessel identifiers and a validation route; raw historical AIS rows are not bundled.",
        "motionDisclosure": "Forward slick motion follows the documented northwest drift direction, not a forecast run.",
        "vessels": [_ulysse_vessel, _virginia_vessel],
        "selectedVesselData": _ulysse_vessel,
        "backend": {
            "sarProduct": "S1B_IW_GRDH_1SDV_20181008T172145_20181008T172210_013064_01822C_B07F.SAFE",
            "aisArtifact": None,
            "stage1Artifact": None,
            "forecastArtifact": None,
            "mode": "catalog-only",
            "boundary": "SAR SAFE is present; historical AIS and pipeline result artifacts are not bundled.",
        },
    },
    {
        "id": "GRANDE-AMERICA-2019-03-12",
        # its faint sheen is not auto-detected; the registered run uses an analyst-digitised outline
        "name": "Grande America sinking",
        "region": "Bay of Biscay / Atlantic Ocean",
        "source": "Copernicus Sentinel-1 + published vessel identity",
        "sourceLabel": "ESA / Copernicus Sentinel-1",
        "sourceUrl": "https://www.esa.int/ESA_Multimedia/Images/2019/03/Grande_America_oil_spill_imaged",
        "sourceStatus": "ESA / COPERNICUS",
        "image": "/api/v1/demo-scenes/GRANDE-AMERICA-2019-03-12/quicklook",
        "imageAlt": "Copernicus Sentinel-1 image of the Grande America oil slick",
        "displayTime": "13 Mar 2019 · 18:12 UTC",
        "eventTime": "12 Mar 2019 · 15:26 UTC",
        "latitude": "46.0689° N",
        "longitude": "5.7844° W",
        "focus": _grande_focus,
        "sourceArrivalHour": -26.8,
        "slickPath": [_grande_focus, [-5.34, 45.85], [-4.72, 45.63], [-4.283424, 45.439458]],
        "slickAreaKm2": 11,
        "extentMetric": "11 km² documented spill",
        "footprintLabel": "documented post-sinking slick",
        "productId": "S1A_IW_GRDH_1SDV_20190313T181247_20190313T181311_026323_02F163_550A",
        "stage1Status": "scene geometry retained for review",
        "stage1Candidates": 11,
        "stage1Accepted": 0,
        "vesselCount": 1,
        "aisRecords": 0,
        "aisEvidenceLabel": "MMSI + IMO / validation route",
        "selectedVessel": _grande_vessel["id"],
        "mmsi": _grande_vessel["mmsi"],
        "imo": _grande_vessel["imo"],
        "vesselType": _grande_vessel["type"],
        "lastPing": "11 Mar · AIS window",
        "context": "Sentinel-1 captured the slick after Grande America sank. The published case record ties the dark radar feature to the documented wreck position.",
        "limitation": "This demo uses the downloaded Sentinel-1 scene and a validation route anchored at the published MMSI/IMO and wreck fix; raw historical AIS rows are not bundled.",
        "motionDisclosure": "Forward slick motion follows the published post-event observation direction; it is not a live drift-model result.",
        "vessels": [_grande_vessel, _grande_cleanup],
        "selectedVesselData": _grande_vessel,
        "backend": {
            "sarProduct": "S1A_IW_GRDH_1SDV_20190313T181247_20190313T181311_026323_02F163_550A.SAFE",
            "aisArtifact": None,
            "stage1Artifact": None,
            "forecastArtifact": None,
            "mode": "catalog-only",
            "boundary": "SAR SAFE is present; historical AIS and pipeline result artifacts are not bundled.",
        },
    },
    {
        "id": "HUNTINGTON-BEACH-2021-10-03",
        "realAis": True,
        "name": "Huntington Beach pipeline spill",
        "region": "San Pedro Bay / Pacific Ocean, California",
        "source": "Copernicus Sentinel-1B + NOAA MarineCadastre AIS",
        "sourceLabel": "NOAA Incident News",
        "sourceUrl": "https://incidentnews.noaa.gov/incident/10361",
        "sourceStatus": "ESA / COPERNICUS · NOAA AIS",
        "image": "/api/v1/demo-scenes/HUNTINGTON-BEACH-2021-10-03/quicklook",
        "imageAlt": "Sentinel-1B quick-look over San Pedro Bay, California",
        "displayTime": "03 Oct 2021 · 01:49 UTC",
        "eventTime": "01 Oct 2021 · 23:10 UTC",
        "latitude": "33.6210° N",
        "longitude": "117.9810° W",
        "focus": _hb_focus,
        "sourceArrivalHour": -26.7,
        "slickPath": [_hb_focus],
        "slickAreaKm2": 0.3,
        "extentMetric": "0.3 km²",
        "footprintLabel": "detected slick (Stage 1 dark-spot)",
        "productId": "S1B_IW_GRDH_1SDV_20211003T014952_20211003T015017_028965_0374DA_22F7",
        "stage1Status": "slick feature(s) accepted",
        "stage1Candidates": 60,
        "stage1Accepted": 1,
        "vesselCount": 947,
        "aisRecords": 1261149,
        "aisEvidenceLabel": "real NOAA AIS, 1,239 vessels, 30 Sep to 3 Oct 2021",
        "selectedVessel": _hb_rotterdam["id"],
        "mmsi": _hb_rotterdam["mmsi"],
        "imo": _hb_rotterdam["imo"],
        "vesselType": _hb_rotterdam["type"],
        "lastPing": "at anchor, 13 km west of the slick",
        "context": "A subsea pipeline off Huntington Beach was displaced by earlier anchor strikes and leaked from about 4:10 p.m. PDT on 1 Oct 2021. Sentinel-1B imaged the slick at 01:49 UTC on 3 Oct.",
        "limitation": "Real AIS, but the cause was a pipeline displaced by earlier anchor drags, not a vessel discharge, so the correct answer is no listed vessel. The anchor-drag ships (MSC Danit, Beijing) are not in this AIS window. The slick is small and traffic is dense, so many vessels fit it by chance (chance fit 0.91): the no-vessel hypothesis takes 80% and the best vessel 3%. Harbour lookalikes are rejected by an OSM breakwater filter. Sea state at detection: wind 4.7 m/s (ERA5), waves 0.86 m (CMEMS), current 0.05 m/s.",
        "finding": {
            "headline": "No listed vessel is the source.",
            "cardLabel": "ATTRIBUTION RESULT",
            "cardName": "None of 947 listed vessels",
            "cardMeta": "no-vessel hypothesis 80% · best vessel 3%",
            "cardFoot": "Rotterdam Express (boarded by USCG) ranks 169th",
            "releaseLabel": "PIPELINE LEAK (APPROX. POSITION)",
            "story": "The leak alarm sounded about 27H before this SAR pass. The NTSB traced the rupture to anchor strikes on the pipeline by the container ships MSC Danit and Beijing in a January 2021 storm; the damaged line cracked slowly and burst about nine months later. No vessel was at the break in October, so none is traced to the release; the slick position stands in for it.",
        },
        "motionDisclosure": "The pipeline break location is not published as a point, so the oil is backtracked from the slick but not traced to a source.",
        "vessels": [_hb_rotterdam, _hb_top, _hb_makai],
        "selectedVesselData": _hb_rotterdam,
        "backend": {
            "sarProduct": "S1B_IW_GRDH_1SDV_20211003T014952_20211003T015017_028965_0374DA_22F7.SAFE",
            "aisArtifact": None,
            "stage1Artifact": None,
            "forecastArtifact": None,
            "mode": "catalog-only",
            "boundary": "SAR SAFE is present; historical AIS and pipeline result artifacts are not bundled.",
        },
    },
]


SIMPLIFY_DEG = 0.0003  # ~30 m: keeps polygon payloads small enough for the globe


def _rings(geometry: dict) -> list[list[list[float]]]:
    geom = shape(geometry).simplify(SIMPLIFY_DEG, preserve_topology=True)
    polygons = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
    return [
        [[round(x, 5), round(y, 5)] for x, y in polygon.exterior.coords]
        for polygon in polygons
        if polygon.geom_type == "Polygon" and not polygon.is_empty
    ]


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.is_file() else None


def _pipeline(scene_id: str, store) -> dict | None:
    """Pipeline outputs for the incident registered under this scene id, if any."""
    if store is None:
        return None
    record = store.find_by_label(scene_id)
    if record is None:
        return None
    root = store.incident_dir(record["incident_id"])
    stage1 = _read(root / "stage1.geojson") or {"features": []}
    forecast = _read(root / "forecast" / "forecast.json") or {"horizons": []}
    priority = _read(root / "priority.json") or {}
    tactics = _read(root / "tactics.json") or {}
    attribution = _read(root / "attribution.json") or {}
    features = [f for f in stage1.get("features", []) if f.get("geometry")]
    quality = stage1.get("quality") or {}
    hindcast = _read(root / "hindcast.json")
    return {
        "hindcast": (
            {k: hindcast.get(k) for k in ("method", "reconnection", "frames")} if hindcast else None
        ),
        "incidentId": record["incident_id"],
        "detector": quality.get("detector"),
        "detectionStatus": quality.get("status"),
        "candidatesConsidered": quality.get("candidates_considered", len(features)),
        "detection": {
            "polygons": [ring for f in features for ring in _rings(f["geometry"])],
            "areaKm2": round(sum((f.get("properties") or {}).get("area_m2", 0.0) for f in features) / 1e6, 1),
            "features": len(features),
        },
        "forecastMode": forecast.get("mode"),
        "forecast": [
            {
                "hours": h["hours"],
                "spreadKm2": round(h.get("spread_km2", 0.0), 1),
                # raw density-grid cells: smoothing them into one shape inflated the
                # 50% area ~7x, so the fragmented truth is shown instead
                "contour50": _rings(h["contours"]["0.5"]) if h.get("contours", {}).get("0.5") else [],
                "contour90": _rings(h["contours"]["0.9"]) if h.get("contours", {}).get("0.9") else [],
            }
            for h in forecast.get("horizons", [])
        ],
        "priority": priority.get("priority"),
        "priorityDrivers": priority.get("drivers", []),
        "priorityAreas": [
            {
                "name": area.get("name", "Unnamed protected area"),
                "protectClass": area.get("protect_class"),
                "overlaps": area.get("overlaps", area.get("name") in priority.get("overlapping_protected_areas", [])),
                "polygons": _rings(area["geometry"]),
            }
            for area in priority.get("protected_areas", [])
            if area.get("geometry")
        ],
        "viableTactics": [
            t["tactic"] for t in (tactics.get("tactics") or []) if t.get("confidence") != "not recommended"
        ],
        "topCandidates": [
            {k: item.get(k) for k in ("mmsi", "name", "posterior", "label")}
            for item in (attribution.get("ranking") or [])[:3]
        ],
        "nullPosterior": (attribution.get("null_hypothesis") or {}).get("posterior"),
    }


def _scene_with_status(scene: dict, store=None) -> dict:
    record = deepcopy(scene)
    record.pop("hidden", None)
    backend = record["backend"]
    sar_root = SCENE_ROOT / backend["sarProduct"]
    backend["sarProductAvailable"] = sar_root.is_dir()
    backend["quicklookAvailable"] = _quicklook_file(record) is not None
    backend["aisAvailable"] = bool(backend["aisArtifact"] and (SCENE_ROOT / backend["aisArtifact"]).is_file())
    pipeline = _pipeline(record["id"], store)
    record["pipeline"] = pipeline
    backend["pipelineReady"] = pipeline is not None
    if pipeline is not None:
        detection = pipeline["detection"]
        analyst = pipeline["detector"] == "analyst"
        record.update(
            slickAreaKm2=detection["areaKm2"],
            extentMetric=f"{detection['areaKm2']:g} km²",
            footprintLabel=(
                "analyst-digitised slick (not auto-detected)" if analyst else "detected slick (Stage 1 dark-spot)"
            ),
            stage1Status=(
                "analyst outline from the SAR image" if analyst else f"{detection['features']} slick feature(s) accepted"
            ),
            stage1Candidates=pipeline["candidatesConsidered"],
            stage1Accepted=detection["features"],
            motionDisclosure=(
                (
                    f"Before SAR: oil particles backtracked from the detected slick with CMEMS/ERA5 drift and "
                    f"bridged to the collision fix (median correction {pipeline['hindcast']['reconnection']['median_gap_km']:g} km). "
                    if pipeline["hindcast"] and pipeline["hindcast"]["reconnection"] else ""
                )
                + (
                    "Oil particles seeded in the detected slick, backtracked before the SAR pass and drifted forward after it (release point unpublished, so no source is traced). "
                    if pipeline["hindcast"] and not pipeline["hindcast"]["reconnection"] else ""
                )
                + "After SAR: Stage 3 forecast, 500 m cells holding 50% (solid) and 90% (faint) of particles."
            ),
        )
        backend.update(
            mode="pipeline",
            stage1Artifact="stage1.geojson",
            forecastArtifact="forecast/forecast.json" if pipeline["forecast"] else None,
            boundary=(
                "Slick, forecast, priority and tactics are pipeline outputs on the real SAR scene; vessel AIS is real NOAA data."
                if scene.get("realAis")
                else "Slick, forecast, priority and tactics are pipeline outputs on the real SAR scene; vessel AIS is a synthetic harness."
            ),
        )
    return record


def list_demo_scenes(store=None) -> list[dict]:
    return [_scene_with_status(scene, store) for scene in _SCENES if not scene.get("hidden")]


def get_demo_scene(scene_id: str, store=None) -> dict | None:
    scene = next((scene for scene in _SCENES if scene["id"] == scene_id and not scene.get("hidden")), None)
    return _scene_with_status(scene, store) if scene is not None else None


def _quicklook_file(scene: dict) -> Path | None:
    """Full local scene preview if downloaded, else the small copy bundled with the seed."""
    for candidate in (
        SCENE_ROOT / scene["backend"]["sarProduct"] / "preview" / "quick-look.png",
        SEED_ROOT / scene["id"] / "quicklook.png",
    ):
        if candidate.is_file():
            return candidate
    return None


def quicklook_path(scene_id: str) -> Path | None:
    scene = get_demo_scene(scene_id)
    return None if scene is None else _quicklook_file(scene)
