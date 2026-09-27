"""Orchestrate Stage 1–3 and USP artifacts without putting workflow logic in routes."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class PipelineOptions:
    run_stage1: bool | None = None
    run_stage2: bool = True
    run_stage3: bool = True
    run_usps: bool = True
    forecast_mode: str = "auto"
    device: str = "cpu"
    constant_current: tuple[float, float] | None = None
    constant_wind: tuple[float, float] | None = None
    is_synthetic: bool = False


class PipelineError(RuntimeError):
    pass


def _readers(options: PipelineOptions):
    if options.constant_current is None and options.constant_wind is None:
        return None, None
    from backend.pipeline.attribution.metocean import constant_readers

    readers = constant_readers(
        options.constant_current or (0.0, 0.0),
        options.constant_wind or (0.0, 0.0),
    )
    return readers, "constant"


def run_stage1(incident_dir: Path, device: str) -> None:
    from backend.pipeline.spill_detection.pipeline import run

    sar_path = incident_dir / "input.tif"
    if not sar_path.is_file():
        raise PipelineError("Stage 1 requires a preprocessed input.tif upload")
    run(str(sar_path), str(incident_dir / "stage1.geojson"), device=device)


def run_stage2(incident_dir: Path, options: PipelineOptions) -> None:
    ais_path = incident_dir / "ais.csv"
    stage1_path = incident_dir / "stage1.geojson"
    if not stage1_path.is_file():
        raise PipelineError("Stage 2 requires stage1.geojson")
    if not ais_path.is_file():
        raise PipelineError("Stage 2 requires ais.csv")
    from backend.pipeline.attribution.pipeline import run

    readers, label = _readers(options)
    run(
        str(stage1_path),
        str(ais_path),
        str(incident_dir),
        readers=readers,
        metocean_label=label,
    )


def run_stage3(incident_dir: Path, options: PipelineOptions) -> None:
    if not (incident_dir / "attribution.json").is_file():
        raise PipelineError("Stage 3 requires attribution.json")
    from backend.pipeline.forecast.pipeline import run_incident

    readers, label = _readers(options)
    run_incident(
        str(incident_dir),
        str(incident_dir / "forecast"),
        readers=readers,
        metocean_label=label,
        mode=options.forecast_mode,
    )


def run_tracking(incident_dir: Path, tracking_db: Path) -> None:
    attribution_path = incident_dir / "attribution.json"
    if not attribution_path.is_file():
        raise PipelineError("tracking requires attribution.json")
    from backend.pipeline.tracking.db import ingest

    with attribution_path.open() as file:
        attribution = json.load(file)
    if attribution.get("incident_id"):
        ingest(str(tracking_db), str(attribution_path))


def run_optical_confirm(incident_dir: Path) -> None:
    """USP 1: independent Sentinel-2 corroboration, never blocks the pipeline."""

    import pandas as pd

    from backend.pipeline.response.ecological import slick_geometry
    from backend.pipeline.spill_detection.optical_confirm import confirm

    try:
        slick_geometry(incident_dir / "stage1.geojson")
    except ValueError:
        return  # no slick detected, nothing to corroborate
    with (incident_dir / "attribution.json").open() as file:
        detection_time = pd.Timestamp(json.load(file)["detection_time"])
    result = confirm(str(incident_dir / "stage1.geojson"), detection_time)
    (incident_dir / "optical_confirmation.json").write_text(json.dumps(result, indent=2))


def run_priority(incident_dir: Path) -> None:
    from backend.pipeline.response.ecological import assess, slick_geometry

    try:
        geometry = slick_geometry(incident_dir / "stage1.geojson")
    except ValueError:
        return  # no slick detected, nothing to prioritise
    result = assess(geometry, str(incident_dir / "ecology_sources.json"))
    (incident_dir / "priority.json").write_text(json.dumps(result, indent=2))


def run_response(incident_dir: Path) -> None:
    if not (incident_dir / "attribution.json").is_file():
        raise PipelineError("response requires attribution.json")
    from backend.config import METOCEAN_ROOT
    from backend.pipeline.response.ecological import slick_geometry
    from backend.pipeline.response.pipeline import respond

    try:
        slick_geometry(incident_dir / "stage1.geojson")
    except ValueError:
        return  # no slick detected, nothing to respond to
    result = respond(str(incident_dir), str(METOCEAN_ROOT))
    (incident_dir / "tactics.json").write_text(json.dumps(result, indent=2))


def run_evidence(incident_dir: Path, tracking_db: Path, options: PipelineOptions) -> None:
    if not (incident_dir / "attribution.json").is_file():
        raise PipelineError("evidence requires attribution.json")
    from backend.pipeline.evidence.pipeline import run

    forecast_dir = incident_dir / "forecast"
    run(
        str(incident_dir),
        str(incident_dir / "evidence"),
        forecast_dir=str(forecast_dir) if forecast_dir.is_dir() else None,
        tracking_db=str(tracking_db) if tracking_db.is_file() else None,
        is_synthetic=options.is_synthetic,
    )


def run_pipeline(
    incident_dir: str | Path,
    tracking_db: str | Path,
    options: PipelineOptions,
    update_stage: Callable[[str, str], None] | None = None,
) -> dict:
    """Run selected stages in dependency order and return a compact job result."""

    incident_dir = Path(incident_dir)
    tracking_db = Path(tracking_db)

    def stage(stage_name: str, action: Callable[[], None]) -> None:
        if update_stage:
            update_stage(stage_name, "running")
        try:
            action()
        except Exception:
            if update_stage:
                update_stage(stage_name, "failed")
            raise
        if update_stage:
            update_stage(stage_name, "completed")

    run_stage1_now = options.run_stage1
    if run_stage1_now is None:
        run_stage1_now = (incident_dir / "input.tif").is_file() and not (incident_dir / "stage1.geojson").is_file()
    if run_stage1_now:
        stage("stage1", lambda: run_stage1(incident_dir, options.device))
    elif (incident_dir / "stage1.geojson").is_file() and update_stage:
        update_stage("stage1", "skipped")

    if options.run_stage2:
        stage("stage2", lambda: run_stage2(incident_dir, options))
    if options.run_stage3:
        stage("stage3", lambda: run_stage3(incident_dir, options))
    if options.run_usps:
        if (incident_dir / "stage1.geojson").is_file():
            stage("priority", lambda: run_priority(incident_dir))
            stage("response", lambda: run_response(incident_dir))
            stage("optical_confirm", lambda: run_optical_confirm(incident_dir))
        stage("tracking", lambda: run_tracking(incident_dir, tracking_db))
        stage("evidence", lambda: run_evidence(incident_dir, tracking_db, options))

    return {"status": "completed", "incident_dir": str(incident_dir)}


class PipelineOrchestrator:
    """Small process-local job runner for the first API deployment.

    Jobs are persisted as incident metadata, but the executor is intentionally
    process-local. A durable queue can replace this class without changing the
    routers or pipeline functions.
    """

    def __init__(self, store, max_workers: int = 2):
        from concurrent.futures import ThreadPoolExecutor

        self.store = store
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="spill-pipeline")

    def start(self, incident_id: str, options: PipelineOptions) -> dict:
        record = self.store.get(incident_id)
        if record["status"] in {"queued", "running"}:
            raise RuntimeError("incident pipeline is already running")
        self.store.update(incident_id, status="queued", error=None)
        self.executor.submit(self._execute, incident_id, options)
        return self.store.get(incident_id)

    def _execute(self, incident_id: str, options: PipelineOptions) -> None:
        self.store.update(incident_id, status="running")
        try:
            run_pipeline(
                self.store.incident_dir(incident_id),
                self.store.root / "tracking.db",
                options,
                update_stage=lambda stage, status: self.store.update_stage(incident_id, stage, status),
            )
        except Exception as error:
            self.store.update(
                incident_id,
                status="failed",
                error=f"{type(error).__name__}: pipeline execution failed",
            )
        else:
            self.store.refresh_artifacts(incident_id)
            self.store.update(incident_id, status="completed")

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
