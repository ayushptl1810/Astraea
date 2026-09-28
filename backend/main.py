"""FastAPI entry point for the spill-intelligence pipeline."""

from __future__ import annotations

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

# Support both `uvicorn backend.main:app` from the repository root and
# `uvicorn main:app` when the shell is already inside backend/.
REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from backend.api.routes import demo_scenes, health, incidents, response, results
from backend.api.security import api_key_middleware
from backend.config import INCIDENT_ROOT
from backend.services.demo_seed import seed_demo_incidents
from backend.services.incident_store import IncidentStore
from backend.services.pipeline_runner import PipelineOrchestrator


def create_app(storage_root: str | Path | None = None) -> FastAPI:
    root = Path(storage_root or INCIDENT_ROOT)
    store = IncidentStore(root)
    if storage_root is None:
        # Only the real default store gets seeded — tests always pass an
        # explicit tmp_path and expect a clean, unregistered store.
        seed_demo_incidents(store)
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
    allowed_origins = [
        origin.strip()
        for origin in os.environ.get(
            "FRONTEND_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["*"],
    )
    app.middleware("http")(api_key_middleware)
    # The scene catalog is ~0.9 MB of JSON; gzip cuts it several-fold on the wire.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    app.include_router(health.router)
    app.include_router(demo_scenes.router)
    app.include_router(incidents.router)
    app.include_router(results.router)
    app.include_router(response.router)

    return app


app = create_app()
