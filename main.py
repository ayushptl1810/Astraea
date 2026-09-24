"""FastAPI entry point for the spill-intelligence pipeline."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from api.routes import health, incidents, response, results
from api.security import api_key_middleware
from services.incident_store import IncidentStore
from services.pipeline_runner import PipelineOrchestrator


def create_app(storage_root: str | Path | None = None) -> FastAPI:
    root = Path(storage_root or os.environ.get("INCIDENT_STORAGE_ROOT", "data/incidents"))
    store = IncidentStore(root)
    orchestrator = PipelineOrchestrator(store)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        orchestrator.shutdown()

    app = FastAPI(
        title="SIH26-147 Spill Intelligence API",
        version="0.1.0",
        description="Stage 1–3 spill analysis and USP artifact service.",
        lifespan=lifespan,
    )
    app.state.incident_store = store
    app.state.pipeline_orchestrator = orchestrator
    app.middleware("http")(api_key_middleware)

    app.include_router(health.router)
    app.include_router(incidents.router)
    app.include_router(results.router)
    app.include_router(response.router)

    return app


app = create_app()
