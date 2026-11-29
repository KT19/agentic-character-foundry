"""Pydantic v2 data contracts for quantitative mesh topology smoothness, chattering, and teleportation diagnostics."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.models.motion import MeshPrefix


class MotionQualityRequest(BaseModel):
    """Quantitatively audit cloth/hair waviness (dihedral angles), temporal chattering, teleportation, and X-symmetry."""

    model_config = ConfigDict(extra="forbid")

    blend_path: str = Field(description="Path to an existing local .blend file.")
    mesh_prefixes: list[MeshPrefix] = Field(
        min_length=1,
        max_length=32,
        description="Name prefixes of meshes to audit; use * for all render-visible meshes (e.g. ['Skirt_', 'Overdress_'] or ['Back', 'SideLock_']).",
    )
    motion: str | None = Field(
        default=None,
        description="Optional baked motion clip name (e.g. 'idle', 'walk', 'run', 'attack', 'spin') to resolve frame range.",
    )
    frame_start: int | None = Field(
        default=None, ge=1,
        description="Optional explicit start frame (overrides motion clip start).",
    )
    frame_end: int | None = Field(
        default=None, ge=1,
        description="Optional explicit end frame (overrides motion clip end).",
    )
    chatter_step_threshold_mm: float = Field(
        default=1.8, ge=0.2, le=50.0,
        description="Minimum frame-to-frame vertex displacement (mm) counted toward oscillatory chattering reversals.",
    )
    reference_bone: MeshPrefix | None = Field(default=None, description="Measure all vertices relative to this pose bone.")
    crown_reference_prefix: MeshPrefix | None = Field(
        default=None,
        description="Optional crown/cap mesh prefix (e.g. 'Hair_Crown') to measure upward spike protrusions (mm).",
    )


class AuthoringTopology(BaseModel):
    faces: int
    ngons: int
    zero_area_faces: int
    valence_six_or_more: int
    vertices_over_four_influences: int
    uv_sets: int
    shape_keys_excluding_basis: int


class MeshMotionQualityMetrics(BaseModel):
    """Quantitative topology, surface smoothness, and temporal stability metrics for a single mesh."""

    authoring: AuthoringTopology
    vertex_count: int
    face_count: int
    quad_ratio: float
    edge_length_cv: float
    mean_dihedral_deg: float
    p95_dihedral_deg: float
    max_step_mm: float
    relative_max_step_mm: float | None = None
    relative_max_step_frame: int | None = None
    relative_max_acceleration_mm_per_frame2: float | None = None
    relative_max_acceleration_frame: int | None = None
    max_step_frame: int
    chatter_vertices: int
    chatter_ratio: float
    crown_protrusion_mm: float | None = None
    hem_radial_ripple_mm: float | None = None
    max_centerline_turn_deg: float | None = None


class SymmetryBandMetrics(BaseModel):
    """Horizontal X-axis balance across all audited meshes at frame_start."""

    min_x_mm: float
    max_x_mm: float
    sum_bias_mm: float
    mean_x_mm: float


class MotionQualityResult(BaseModel):
    """Quantitative report returned by `measure_motion_quality`."""

    blend_path: str
    frame_range: tuple[int, int]
    missing_prefixes: list[str]
    x_symmetry: SymmetryBandMetrics | None
    meshes: dict[str, MeshMotionQualityMetrics]
