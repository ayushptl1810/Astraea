from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from backend.api.schemas import IncidentResponse, PipelineRunRequest
from backend.api.uploads import UploadError, read_upload, validate_ais_csv, validate_stage1_geojson
from backend.services.incident_store import IncidentConflict, IncidentNotFound
from backend.services.pipeline_runner import PipelineOptions

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])


def _response(record: dict) -> IncidentResponse:
    return IncidentResponse.model_validate(record)


def _store(request: Request):
    return request.app.state.incident_store


@router.post("", response_model=IncidentResponse, status_code=201)
async def create_incident(
    request: Request,
    sar_geotiff: UploadFile | None = File(default=None),
    stage1_geojson: UploadFile | None = File(default=None),
    ais_csv: UploadFile | None = File(default=None),
):
    if sar_geotiff is None and stage1_geojson is None:
        raise HTTPException(422, "provide stage1_geojson or sar_geotiff")
    store = _store(request)
    record = store.create()
    incident_id = record["incident_id"]
    try:
        if sar_geotiff is not None:
            data = await read_upload(
                sar_geotiff,
                allowed_suffixes={".tif", ".tiff"},
                max_bytes=100 * 1024 * 1024,
            )
            store.write_artifact(incident_id, "input.tif", data)
        if stage1_geojson is not None:
            data = await read_upload(
                stage1_geojson,
                allowed_suffixes={".geojson", ".json"},
                max_bytes=5 * 1024 * 1024,
            )
            validate_stage1_geojson(data)
            store.write_artifact(incident_id, "stage1.geojson", data)
        if ais_csv is not None:
            data = await read_upload(
                ais_csv,
                allowed_suffixes={".csv"},
                max_bytes=50 * 1024 * 1024,
            )
            validate_ais_csv(data)
            store.write_artifact(incident_id, "ais.csv", data)
    except UploadError as error:
        raise HTTPException(error.status_code, str(error)) from error
    return _response(store.get(incident_id))


@router.get("", response_model=list[IncidentResponse])
def list_incidents(request: Request, limit: int = 100):
    if not 1 <= limit <= 100:
        raise HTTPException(422, "limit must be between 1 and 100")
    return [_response(record) for record in _store(request).list(limit)]


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(incident_id: str, request: Request):
    try:
        return _response(_store(request).get(incident_id))
    except IncidentNotFound as error:
        raise HTTPException(404, "incident not found") from error


@router.post("/{incident_id}/run", response_model=IncidentResponse, status_code=202)
def run_incident(incident_id: str, payload: PipelineRunRequest, request: Request):
    store = _store(request)
    try:
        store.get(incident_id)
        options = PipelineOptions(**payload.model_dump())
        record = request.app.state.pipeline_orchestrator.start(incident_id, options)
    except IncidentNotFound as error:
        raise HTTPException(404, "incident not found") from error
    except (IncidentConflict, RuntimeError) as error:
        raise HTTPException(409, str(error)) from error
    return _response(record)
