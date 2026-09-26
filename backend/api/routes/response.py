from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from shapely.geometry import shape

from backend.api.schemas import PriorityRequest, TacticsRequest
from backend.services.incident_store import IncidentNotFound

router = APIRouter(prefix="/api/v1", tags=["response"])


@router.post("/response/tactics")
def tactics(payload: TacticsRequest):
    from backend.pipeline.response.tactics import recommend

    return recommend(**payload.model_dump())


@router.get("/response/icg-regions")
def icg_regions():
    from backend.pipeline.response.icg_stations import coordinating_regions

    return {"regions": coordinating_regions()}


@router.get("/tracking/repeat-offenders")
def repeat_offenders(
    request: Request,
    min_incidents: int = Query(default=2, ge=1),
    min_posterior: float = Query(default=0.3, ge=0.0, le=1.0),
):
    from backend.pipeline.tracking.db import repeat_offenders as find

    db_path = request.app.state.incident_store.root / "tracking.db"
    if not db_path.exists():
        return {"repeat_offenders": []}
    return {"repeat_offenders": find(str(db_path), min_incidents=min_incidents, min_posterior=min_posterior)}


@router.post("/incidents/{incident_id}/response/priority")
def priority(incident_id: str, payload: PriorityRequest, request: Request):
    store = request.app.state.incident_store
    try:
        incident_dir = store.incident_dir(incident_id)
    except IncidentNotFound as error:
        raise HTTPException(404, "incident not found") from error

    from backend.pipeline.response.ecological import assess, slick_geometry

    geometry = payload.geometry
    if geometry is None:
        stage1_path = incident_dir / "stage1.geojson"
        if not stage1_path.is_file():
            raise HTTPException(422, "provide geometry or upload stage1.geojson")
        try:
            geometry = slick_geometry(stage1_path)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    try:
        geometry_object = shape(geometry)
    except Exception as error:
        raise HTTPException(422, "geometry must be valid GeoJSON") from error

    return assess(geometry_object, str(incident_dir / "ecology_sources.json"), bbox=payload.bbox)
