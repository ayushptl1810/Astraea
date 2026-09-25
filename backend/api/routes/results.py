from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from services.incident_store import IncidentNotFound

router = APIRouter(prefix="/api/v1/incidents", tags=["results"])


def _artifact(request: Request, incident_id: str, name: str) -> bytes:
    try:
        return request.app.state.incident_store.artifact_path(incident_id, name).read_bytes()
    except IncidentNotFound as error:
        raise HTTPException(404, "artifact not found") from error


def _json_artifact(request: Request, incident_id: str, name: str):
    try:
        return json.loads(_artifact(request, incident_id, name))
    except json.JSONDecodeError as error:
        raise HTTPException(500, "stored artifact is invalid JSON") from error


@router.get("/{incident_id}/attribution")
def attribution(incident_id: str, request: Request):
    return _json_artifact(request, incident_id, "attribution.json")


@router.get("/{incident_id}/forecast")
def forecast(incident_id: str, request: Request):
    try:
        data = request.app.state.incident_store.artifact_path(incident_id, "forecast/forecast.json").read_bytes()
    except IncidentNotFound as error:
        raise HTTPException(404, "forecast artifact not found") from error
    return json.loads(data)


@router.get("/{incident_id}/evidence")
def evidence(incident_id: str, request: Request):
    return _json_artifact(request, incident_id, "evidence/evidence.json")


@router.get("/{incident_id}/evidence/markdown", response_class=PlainTextResponse)
def evidence_markdown(incident_id: str, request: Request):
    return _artifact(request, incident_id, "evidence/evidence.md").decode("utf-8")


@router.get("/{incident_id}/tracking")
def tracking(incident_id: str, request: Request, mmsi: int | None = Query(default=None, ge=1)):
    try:
        request.app.state.incident_store.get(incident_id)
    except IncidentNotFound as error:
        raise HTTPException(404, "incident not found") from error
    from tracking.db import history, repeat_offenders

    db_path = request.app.state.incident_store.root / "tracking.db"
    if mmsi is not None:
        return {"mmsi": mmsi, "history": history(str(db_path), mmsi)}
    return {"repeat_offenders": repeat_offenders(str(db_path)) if db_path.exists() else []}
