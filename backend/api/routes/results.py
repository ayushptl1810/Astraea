from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response

from backend.config import DATA_ROOT, SCENE_ROOT
from backend.pipeline.evidence.pdf import markdown_to_pdf
from backend.pipeline.evidence.scene_image import render_detection_figure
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


def _detection_photo(evidence_json: dict) -> tuple[bytes | None, tuple[int, int] | None]:
    detection_map = evidence_json.get("detection_map")
    pass_id = (evidence_json.get("detection") or {}).get("satellite_pass_id")
    if not detection_map or not pass_id:
        return None, None
    safe_dir = (SCENE_ROOT / f"{pass_id}.SAFE").resolve()
    if SCENE_ROOT not in safe_dir.parents or not safe_dir.is_dir():
        return None, None
    try:
        figure = render_detection_figure(safe_dir, detection_map.get("rings", []))
    except (OSError, ValueError):
        return None, None
    if figure is None:
        return None, None
    image_bytes, width, height = figure
    return image_bytes, (width, height)


PDF_TABLE_TOP_N = 8


def _pdf_tables(evidence_json: dict) -> tuple[list[dict], float | None, int, list[dict]]:
    """Top-N attribution rows (by posterior, already ranked) plus the matching
    timeline rows, joined by MMSI so both tables show the same vessels."""
    ranking = (evidence_json.get("attribution") or {}).get("ranking") or []
    top = ranking[:PDF_TABLE_TOP_N]
    null_posterior = ((evidence_json.get("attribution") or {}).get("null_hypothesis") or {}).get("posterior")

    windows_by_mmsi = {
        item.get("mmsi"): item
        for item in (evidence_json.get("timeline") or {}).get("candidate_windows") or []
    }
    timeline_rows = [
        {
            "name": item.get("name"),
            "mmsi": item.get("mmsi"),
            "window": (windows_by_mmsi.get(item.get("mmsi")) or {}).get("window"),
            "ais_gaps": (windows_by_mmsi.get(item.get("mmsi")) or {}).get("ais_gaps"),
        }
        for item in top
    ]
    return top, null_posterior, len(ranking), timeline_rows


def _repeat_offender_rows(evidence_json: dict) -> list[dict]:
    """Vessels with 2+ recorded sightings — a single sighting is just this
    incident, not a repeat-offender signal, so it's excluded rather than
    padding the table with noise."""
    repeat_offender = evidence_json.get("repeat_offender") or {}
    rows = []
    for mmsi, sightings in repeat_offender.items():
        if len(sightings) < 2:
            continue
        name = next((s.get("name") for s in sightings if s.get("name")), None)
        rows.append({
            "name": name,
            "mmsi": int(mmsi),
            "n_incidents": len(sightings),
            "cumulative_posterior": sum(s.get("posterior") or 0 for s in sightings),
        })
    rows.sort(key=lambda row: row["cumulative_posterior"], reverse=True)
    return rows[:PDF_TABLE_TOP_N]


@router.get("/{incident_id}/evidence/pdf")
def evidence_pdf(incident_id: str, request: Request):
    markdown = _artifact(request, incident_id, "evidence/evidence.md").decode("utf-8")
    # The figure/tables are enhancements layered on top of the markdown, which
    # remains the one hard requirement for this endpoint (evidence.json may not exist yet).
    try:
        evidence_json = _json_artifact(request, incident_id, "evidence/evidence.json")
    except HTTPException:
        evidence_json = {}
    image_bytes, image_size = _detection_photo(evidence_json)
    attribution_rows, null_posterior, total, timeline_rows = _pdf_tables(evidence_json)
    has_repeat_offender_data = evidence_json.get("repeat_offender") is not None
    uncertainty = evidence_json.get("uncertainty")
    return Response(
        content=markdown_to_pdf(
            markdown,
            doc_id=incident_id,
            detection_map=evidence_json.get("detection_map"),
            detection_image=image_bytes,
            detection_image_size=image_size,
            attribution_rows=attribution_rows or None,
            attribution_null_posterior=null_posterior,
            attribution_total=total,
            timeline_rows=timeline_rows or None,
            repeat_offender_rows=(_repeat_offender_rows(evidence_json) if has_repeat_offender_data else None),
            uncertainty_calibration_note=(uncertainty or {}).get("calibration_note"),
            uncertainty_disclosures=(uncertainty or {}).get("disclosures") if uncertainty is not None else None,
        ),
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
