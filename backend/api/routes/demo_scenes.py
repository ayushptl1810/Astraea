from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from backend.services.demo_scenes import get_demo_scene, list_demo_scenes, quicklook_path


router = APIRouter(prefix="/api/v1/demo-scenes", tags=["demo-scenes"])


@router.get("")
def list_scenes(request: Request) -> dict[str, list[dict]]:
    return {"scenes": list_demo_scenes(request.app.state.incident_store)}


@router.get("/{scene_id}/quicklook")
def scene_quicklook(scene_id: str):
    if get_demo_scene(scene_id) is None:
        raise HTTPException(404, "demo scene not found")
    path = quicklook_path(scene_id)
    if path is None:
        raise HTTPException(404, "scene quick-look is not available")
    return FileResponse(path, media_type="image/png")
