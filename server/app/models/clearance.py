"""Pydantic v2 data contracts for general mesh-to-mesh quantitative surface clearance measurement."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.models.motion import MeshPrefix


class SurfaceClearanceRequest(BaseModel):
    """Measure signed surface distance (mm) from source meshes to target meshes in a saved Blend."""

    model_config = ConfigDict(extra="forbid")

    blend_path: str = Field(description="Path to an existing local .blend file.")
    source_prefixes: list[MeshPrefix] = Field(
        min_length=1, max_length=32,
        description="Name prefixes of meshes to measure from (e.g. ['Bang_', 'Hair_Crown']).",
    )
    target_prefixes: list[MeshPrefix] = Field(
        min_length=1, max_length=32,
        description="Name prefixes of reference target meshes (e.g. ['Head'] or ['Body']).",
    )
    motion: str | None = Field(
        default=None,
        description="Optional baked motion clip name (e.g. 'idle', 'walk') to evaluate before measuring.",
    )
    frame: int | None = Field(
        default=None, ge=1,
        description="Optional 1-based frame index within the scene/clip to evaluate before measuring.",
    )


class MeshClearanceMetrics(BaseModel):
    """Signed surface distance statistics (mm) for one mesh against target surfaces."""

    vertex_count: int
    penetrating_verts: int
    min_mm: float
    p05_mm: float
    mean_mm: float
    p95_mm: float
    max_mm: float
    top_mm: float
    mid_mm: float
    bottom_mm: float


class SurfaceClearanceResult(BaseModel):
    """Quantitative clearance report returned by `measure_surface_clearance`."""

    blend_path: str
    frame_evaluated: int
    target_meshes: list[str]
    missing_sources: list[str]
    missing_targets: list[str]
    meshes: dict[str, MeshClearanceMetrics]
