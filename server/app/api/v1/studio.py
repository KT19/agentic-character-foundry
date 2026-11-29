"""HTTP access to the shared character Studio workflow."""
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.models.character_studio import (
    StudioApplyRequest, StudioCharacter, StudioDeliverRequest, StudioDeliveryResult,
    StudioMedia, StudioPreview, StudioPreviewRequest, StudioProfile,
)
from app.models.artifact import ArtifactId
from app.workflows.character_studio import (
    StudioConflict, apply_studio_preview, build_studio_preview, deliver_studio_character,
    get_reference_image_path, get_studio_profile, list_studio_characters, render_studio_media,
)

router = APIRouter(prefix="/studio", tags=["studio"])


@contextmanager
def studio_errors():
    try:
        yield
    except StudioConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/characters")
def list_characters() -> list[StudioCharacter]:
    return list_studio_characters()


@router.get("/characters/{character_id}")
def profile(character_id: str) -> StudioProfile:
    with studio_errors():
        return get_studio_profile(character_id)


@router.post("/characters/{character_id}/preview")
async def preview(character_id: str, request: StudioPreviewRequest) -> StudioPreview:
    with studio_errors():
        return await build_studio_preview(character_id, request)


@router.post("/characters/{character_id}/apply")
async def apply(character_id: str, request: StudioApplyRequest) -> StudioProfile:
    with studio_errors():
        return apply_studio_preview(character_id, request.build_id)


@router.post("/characters/{character_id}/previews/{build_id}/media")
async def media(character_id: str, build_id: ArtifactId, frame: int | None = Query(default=None, ge=1)) -> StudioMedia:
    with studio_errors():
        return await render_studio_media(character_id, build_id, frame)


@router.get("/characters/{character_id}/references/{filename}")
def reference_image(character_id: str, filename: str) -> FileResponse:
    with studio_errors():
        return FileResponse(get_reference_image_path(character_id, filename))


@router.post("/characters/{character_id}/deliver")
async def deliver(character_id: str, request: StudioDeliverRequest) -> StudioDeliveryResult:
    with studio_errors():
        return await deliver_studio_character(character_id, request)
