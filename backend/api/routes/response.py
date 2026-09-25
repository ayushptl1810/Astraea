from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from api.schemas import PriorityRequest, TacticsRequest
from services.incident_store import IncidentNotFound

router = APIRouter(prefix="/api/v1", tags=["response"])


@router.post("/response/tactics")
def tactics(payload: TacticsRequest):
    from response.tactics import recommend

    return recommend(**payload.model_dump())


@router.get("/response/icg-regions")
def icg_regions():
    from response.icg_stations import coordinating_regions

    return {"regions": coordinating_regions()}


@router.post("/incidents/{incident_id}/response/priority")
def priority(incident_id: str, payload: PriorityRequest, request: Request):
    store = request.app.state.incident_store
    try:
        incident_dir = store.incident_dir(incident_id)
    except IncidentNotFound as error:
        raise HTTPException(404, "incident not found") from error

    geometry = payload.geometry
    if geometry is None:
        stage1_path = incident_dir / "stage1.geojson"
        if not stage1_path.is_file():
            raise HTTPException(422, "provide geometry or upload stage1.geojson")
        document = json.loads(stage1_path.read_text())
        polygons = [shape(feature["geometry"]) for feature in document.get("features", []) if feature.get("geometry")]
        if not polygons:
            raise HTTPException(422, "stage1.geojson contains no slick geometry")
        geometry_object = unary_union(polygons)
        geometry = mapping(geometry_object)
    else:
        try:
            geometry_object = shape(geometry)
        except Exception as error:
            raise HTTPException(422, "geometry must be valid GeoJSON") from error

    bbox = payload.bbox or geometry_object.bounds
    from response.ecological import fetch_mpas, priority_score

    try:
        mpas = fetch_mpas(tuple(bbox), str(incident_dir / "mpas.json"))
    except RuntimeError as error:
        raise HTTPException(503, str(error)) from error
    return priority_score(geometry_object, mpas)
