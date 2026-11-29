"""Pydantic v2 data contracts for quantitative portrait E-line, ear placement, and hair symmetry auditing."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from app.models.motion import MeshPrefix


class FaceProfileRequest(BaseModel):
    """Quantitatively audit sagittal face E-line, ear front/back balance, and front-view hair X-symmetry."""

    model_config = ConfigDict(extra="forbid")

    blend_path: str = Field(description="Path to an existing local .blend file.")
    head_prefix: MeshPrefix = Field(
        description="Name prefix of the head mesh object (e.g. 'Head' or 'CharacterHead').",
    )
    hair_prefixes: list[MeshPrefix] = Field(
        default_factory=list,
        max_length=32,
        description="Optional hair mesh name prefixes to audit for front-view left/right silhouette symmetry.",
    )
    ear_prefixes: list[MeshPrefix] = Field(
        default_factory=list,
        max_length=8,
        description="Optional ear mesh name prefixes to measure sagittal ear front/back placement ratio.",
    )
    frame: int | None = Field(
        default=None,
        ge=1,
        description="Optional 1-based frame index to evaluate (defaults to the scene's current frame).",
    )
    section_heights_mm: list[FiniteFloat] = Field(
        default_factory=list, max_length=128,
        description="Optional head-local Z heights in mm for midline rays through the chin and neck.",
    )
    underside_depths_mm: list[FiniteFloat] = Field(
        default_factory=list, max_length=128,
        description="Optional head-local Y depths in mm for upward rays through the underside of the chin.",
    )


class EarBalanceMetrics(BaseModel):
    """Sagittal placement of the ears relative to the head's anterior-posterior depth (mm, -Y forward)."""

    ear_y_mm: float
    ear_z_rel_mm: float
    head_front_y_mm: float
    head_back_y_mm: float
    ear_front_ratio: float


class HairSymmetryBand(BaseModel):
    """Horizontal X-axis balance (mm) for a vertical height band of hair in head-local coordinates."""

    min_x_mm: float
    max_x_mm: float
    width_bias_mm: float
    mean_x_mm: float


class FaceProfileResult(BaseModel):
    """Quantitative portrait balance report returned by `measure_face_profile`."""

    blend_path: str
    frame: int
    head_object: str
    missing_prefixes: list[str]
    eline_mm: dict[str, float | None]
    ear_balance: EarBalanceMetrics | None
    hair_symmetry: dict[str, HairSymmetryBand]
    section_y_mm: list[float | None] = Field(
        description="Head-local surface Y in mm at each requested height, in request order. Negative Y is forward.",
    )
    underside_z_mm: list[float | None] = Field(
        description="Lowest head-local Z in mm at each requested underside depth, in request order.",
    )
