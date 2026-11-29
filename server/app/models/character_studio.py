"""Shared API contracts for comparing and applying character builds."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.character_assembly import AssemblyMotion, RenderEngineMode
from app.models.character_components import ComponentSettings, EditableComponent
from app.models.artifact import ArtifactId

StudioMotion = Literal["idle"] | AssemblyMotion

class StudioCharacter(BaseModel):
    id: str
    name: str


class StudioPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: str
    component_settings: ComponentSettings
    motion: StudioMotion = "idle"
    frame: int | None = Field(default=None, ge=1)
    render_engine: RenderEngineMode = "eevee"


class StudioApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    build_id: ArtifactId


class StudioDeliverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_id: ArtifactId
    include_motions: bool = False


class StudioDeliveryResult(BaseModel):
    delivery_id: str
    directory: str
    glb_path: str
    blend_path: str
    renders: dict[str, str]
    motions: dict[str, str]


class StudioReferenceImage(BaseModel):
    name: str
    url: str


class StudioCheckIssue(BaseModel):
    name: str
    status: str
    frames: list[int]


class StudioClipReview(BaseModel):
    frames: int
    fps: float
    issues: list[StudioCheckIssue]
    report_url: str


class StudioPreview(BaseModel):
    build_id: ArtifactId
    character_id: str
    source_revision: str
    result_revision: str
    created_at: str | None = None
    render_engine: RenderEngineMode = "cycles"
    component_settings: ComponentSettings
    stills: dict[str, str]
    model_url: str
    motion: StudioMotion
    frame: int
    frame_url: str
    reviews: dict[str, StudioClipReview]
    jump_apex_cm: float | None = None
    jump_apex_frame: int | None = None


class StudioProfile(StudioCharacter):
    revision: str
    components: dict[str, EditableComponent]
    motions: list[StudioMotion]
    saved_previews: dict[StudioMotion, StudioPreview]
    recent_previews: list[StudioPreview] = Field(default_factory=list)
    reference_images: list[StudioReferenceImage] = Field(default_factory=list)
    existing_deliveries: list[str] = Field(default_factory=list)


class StudioMedia(BaseModel):
    url: str
