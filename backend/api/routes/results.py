from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response

from backend.config import DATA_ROOT
from backend.pipeline.evidence.pdf import markdown_to_pdf
from backend.pipeline.response.ecological import protected_area_overlay
from backend.services.incident_store import IncidentNotFound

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


@router.get("/{incident_id}/priority")
def priority(incident_id: str, request: Request):
    payload = _json_artifact(request, incident_id, "priority.json")
    if "protected_areas" in payload:
        return payload

    # Real-case registrations historically copied the scored artifact but not
    # the ecology cache. Use the linked source run as a compatibility fallback
    # so older case files can still render the boundaries they were scored on.
    try:
        record = request.app.state.incident_store.get(incident_id)
        source = record.get("source")
        if not isinstance(source, str):
            return payload
        cache_path = (DATA_ROOT / source / "ecology_sources.json").resolve()
        if DATA_ROOT not in cache_path.parents or not cache_path.is_file():
            return payload
        with cache_path.open() as file:
            cached = json.load(file)
        payload["protected_areas"] = protected_area_overlay(
            cached.get("protected_areas"),
            overlapping_names=set(payload.get("overlapping_protected_areas", [])),
        )
    except (OSError, TypeError, ValueError, json.JSONDecodeError):
        # The priority score remains useful even when the legacy cache cannot
        # be recovered; its missing geometry is shown as a disclosed gap.
        payload["protected_areas"] = []
    return payload


@router.get("/{incident_id}/tactics")
def tactics(incident_id: str, request: Request):
    return _json_artifact(request, incident_id, "tactics.json")


@router.get("/{incident_id}/evidence")
def evidence(incident_id: str, request: Request):
    return _json_artifact(request, incident_id, "evidence/evidence.json")


@router.get("/{incident_id}/evidence/pdf")
def evidence_pdf(incident_id: str, request: Request):
    markdown = _artifact(request, incident_id, "evidence/evidence.md").decode("utf-8")
    return Response(
        content=markdown_to_pdf(markdown),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="evidence-{incident_id}.pdf"'},
    )


@router.get("/{incident_id}/evidence/markdown", response_class=PlainTextResponse)
def evidence_markdown(incident_id: str, request: Request):
    return _artifact(request, incident_id, "evidence/evidence.md").decode("utf-8")


@router.get("/{incident_id}/tracking")
def tracking(incident_id: str, request: Request, mmsi: int | None = Query(default=None, ge=1)):
    try:
        request.app.state.incident_store.get(incident_id)
    except IncidentNotFound as error:
        raise HTTPException(404, "incident not found") from error
    from backend.pipeline.tracking.db import history, repeat_offenders

    db_path = request.app.state.incident_store.root / "tracking.db"
    if mmsi is not None:
        return {"mmsi": mmsi, "history": history(str(db_path), mmsi)}
    return {"repeat_offenders": repeat_offenders(str(db_path)) if db_path.exists() else []}
