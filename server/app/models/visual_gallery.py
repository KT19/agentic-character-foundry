"""Pydantic v2 data contracts for the reusable interactive Visual Candidate Gallery."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.catalog import DEFAULT_ASSEMBLY_PRESET
from app.models.character_assembly import RenderEngineMode
from app.models.artifact import ArtifactId

GalleryCameraPreset = Literal[
    "face_front",
    "face_3q",
    "face_profile",
    "bust_front",
    "bust_3q",
    "full_front",
    "full_3q",
    "full_back",
]
FaceExpressionName = Literal["neutral", "blink", "smile", "surprised", "serious"]
CandidateId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=48, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"),
]


class ReferenceCropSpec(BaseModel):
    """Reference image (optionally cropped) placed alongside rendered candidates for side-by-side comparison."""

    model_config = ConfigDict(extra="forbid")

    image_path: str = Field(
        description="Filename inside characters/<name>/references/ (e.g. 'mage.png') or a local file path.",
    )
    crop_box: tuple[float, float, float, float] | None = Field(
        default=None,
        description="Optional normalized (x, y, width, height) crop box in [0, 1] (e.g. face region).",
    )
    label: str = Field(default="REF", max_length=32)


class GalleryCandidateSpec(BaseModel):
    """One visual candidate variant defined by partial overrides over the character's saved recipe."""

    model_config = ConfigDict(extra="forbid")

    id: CandidateId = Field(description="Short candidate badge shown on the contact sheet (e.g. 'R1-1', 'A').")
    label: str | None = Field(default=None, max_length=64, description="Optional concise description shown under the tile.")
    face_parameters: dict[str, float | str] = Field(
        default_factory=dict,
        description="Partial AnimeFaceParameters overrides merged onto the saved recipe.",
    )
    body_parameters: dict[str, float] = Field(
        default_factory=dict,
        description="Partial BodyParameters overrides merged onto the saved recipe.",
    )
    component_settings: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Partial component parameter overrides merged onto the saved recipe.",
    )
    expression: FaceExpressionName = Field(
        default="neutral",
        description="Optional facial expression shape key to activate for this candidate.",
    )
    expression_weight: float = Field(default=1.0, ge=0.0, le=1.0)


class VisualGalleryRequest(BaseModel):
    """Request to batch-render labeled parameter candidates into an interactive comparison contact sheet."""

    model_config = ConfigDict(extra="forbid")

    character_id: str = Field(default=DEFAULT_ASSEMBLY_PRESET)
    gallery_id: ArtifactId = Field(description="Fresh directory ID under scratch/exports/modeling/galleries/<gallery_id>/.")
    title: str = Field(default="Visual Candidate Gallery", max_length=96)
    candidates: list[GalleryCandidateSpec] = Field(min_length=1, max_length=12)
    views: list[GalleryCameraPreset] = Field(
        default_factory=lambda: ["face_front"],
        min_length=1,
        max_length=4,
        description="Camera presets to render for each candidate.",
    )
    reference: ReferenceCropSpec | None = Field(
        default=None,
        description="Optional reference image crop shown as the first tile for direct visual comparison.",
    )
    samples: int = Field(default=12, ge=4, le=64)
    render_engine: RenderEngineMode = Field(default="eevee")
    resolution: int = Field(default=448, ge=192, le=1024)


class VisualGalleryResult(BaseModel):
    """Rendered comparison sheet, per-candidate images, and manifest for interactive selection."""

    gallery_id: str
    character_id: str
    directory: str
    sheet_path: str
    reference_crop_path: str | None = None
    candidate_renders: dict[str, dict[str, str]]
    manifest_path: str


class ApplyCandidateResult(BaseModel):
    """Summary of parameter changes saved to the character recipe from a selected gallery candidate."""

    character_id: str
    gallery_id: str
    candidate_id: str
    recipe_path: str
    applied_face_parameters: dict[str, float | str]
    applied_body_parameters: dict[str, float]
    applied_component_settings: dict[str, dict[str, float]]
