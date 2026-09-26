"""Small deployment-safe HTTP protections for the internal MVP API."""

from __future__ import annotations

import os
import secrets

from fastapi import Request
from fastapi.responses import JSONResponse


PUBLIC_PATHS = {"/health", "/docs", "/redoc", "/openapi.json"}


def configured_api_key() -> str | None:
    value = os.environ.get("API_KEY")
    return value if value else None


async def api_key_middleware(request: Request, call_next):
    expected = configured_api_key()
    if expected and request.method != "OPTIONS" and request.url.path not in PUBLIC_PATHS:
        supplied = request.headers.get("X-API-Key", "")
        if not secrets.compare_digest(supplied, expected):
            return JSONResponse(status_code=401, content={"detail": "invalid API key"})
    return await call_next(request)
