"""Pydantic v2 data contracts for the hierarchical parametric-body + live-cloth character assembly pipeline."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

from app.catalog import DEFAULT_ASSEMBLY_PRESET, assembly_recipe
from app.models.body import BodyParameters
from app.models.character_components import ComponentSettings, component_definitions, resolve_component_settings
from app.models.face import AnimeFaceParameters

AssemblyMotion = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$"),
]
RenderEngineMode = Literal["cycles", "eevee"]
_component_settings = TypeAdapter(ComponentSettings)


def _default_profile_value(field: str) -> Any:
    return assembly_recipe(DEFAULT_ASSEMBLY_PRESET)["profile"][field]


class ClothLayerOverride(BaseModel):
    """Optional per-layer cloth tuning overrides keyed by cloth object name (e.g. Base_Skirt, Shoulder_Cape)."""

    model_config = ConfigDict(extra="forbid")

    flare_r: float | None = Field(default=None, ge=0.0, le=0.45, description="Additional radial A-line flare at hem (m).")
    z_bot: float | None = Field(default=None, ge=0.05, le=1.50, description="Bottom hem Z height in meters.")
    bending_stiffness: float | None = Field(
        default=None, ge=0.1, le=20.0, description="Bending stiffness in the layer's solver.",
    )
    bending_damping: float | None = Field(
        default=None, ge=0.0, le=10.0, description="Blender Cloth bending damping (resists sharp folds/flips).",
    )
    air_damping: float | None = Field(
        default=None, ge=0.0, le=10.0, description="Blender Cloth air viscosity damping.",
    )
    tension_stiffness: float | None = Field(default=None, ge=1.0, le=80.0, description="Blender Cloth tension/compression stiffness.")
    mass: float | None = Field(
        default=None, ge=0.05, le=2.0, description="Fabric mass (kg per cloth vertex or effective hanging panel mass).",
    )
    solidify_m: float | None = Field(default=None, ge=0.0005, le=0.006, description="Visual solidify thickness (m).")
    contact_gap_m: float | None = Field(
        default=None, ge=.002, le=.010,
        description="Local cloth clearance from the underlying surface (m).",
    )


class HierarchicalAssemblySpec(BaseModel):
    """Editable specification combining parametric body, anime face/hair, and hierarchical layered cloth."""

    model_config = ConfigDict(extra="forbid")

    preset: str = DEFAULT_ASSEMBLY_PRESET
    body_parameters: BodyParameters = Field(
        default_factory=lambda: BodyParameters.model_validate(_default_profile_value("body_parameters")),
    )
    face_parameters: AnimeFaceParameters = Field(
        default_factory=lambda: AnimeFaceParameters.model_validate(_default_profile_value("face_parameters")),
    )
    skirt_hem_z: float = Field(
        default_factory=lambda: _default_profile_value("skirt_hem_z"),
        ge=0.08, le=0.75, description="Base skirt hem height in meters.",
    )
    arm_offset_cm: float = Field(
        default_factory=lambda: _default_profile_value("arm_offset_cm"),
        ge=0.0, le=6.0, description="Outward clavicle offset per side in centimeters.",
    )
    layer_overrides: dict[str, ClothLayerOverride] = Field(
        default_factory=dict,
        description="Optional per-layer overrides keyed by the project's garment names.",
    )
    component_settings: ComponentSettings = Field(
        default_factory=dict,
        description="Numeric settings published by the character's components. Missing values come from its recipe.",
    )

    @model_validator(mode="before")
    @classmethod
    def use_project_defaults(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        preset = data.get("preset", DEFAULT_ASSEMBLY_PRESET)
        if not isinstance(preset, str):
            return data
        recipe = assembly_recipe(preset)
        profile = recipe["profile"]
        values = {**profile, **data}
        for field in ("body_parameters", "face_parameters"):
            changes = data.get(field)
            if isinstance(changes, dict):
                values[field] = {**profile[field], **changes}
        overrides = values.get("layer_overrides", {})
        if isinstance(overrides, dict):
            unknown = set(overrides).difference(recipe["layer_names"])
            if unknown:
                raise ValueError(f"Unknown garment layers for {preset}: {', '.join(sorted(map(str, unknown)))}")
        values["component_settings"] = resolve_component_settings(
            component_definitions(recipe), _component_settings.validate_python(values.get("component_settings", {})),
        )
        return values


class HierarchicalAssemblyOptions(BaseModel):
    """Execution options for build_hierarchical_character."""

    model_config = ConfigDict(extra="forbid")

    samples: int = Field(default=20, ge=4, le=128)
    render_walk: bool = Field(default=True, description="Render the baked Walk clip and encode motions/walk_physics.mp4.")
    walk_samples: int = Field(default=10, ge=4, le=64)
    bake_motions: tuple[AssemblyMotion, ...] = Field(
        default=(),
        description="Additional clips to bake for inspection and later rendering. Idle is always baked.",
    )
    export_glb: bool = Field(default=True, description="Export rigged character.glb alongside character.blend.")
    runtime_triangle_ratio: float | None = Field(
        default=None, gt=0, le=1, description="Simplify the exported GLB to this target triangle ratio.",
    )
    render_detail_views: bool = Field(default=False, description="Render component views for Studio comparison.")
    render_engine: RenderEngineMode = Field(
        default="eevee",
        description="Render engine for preview stills ('eevee' for fast iteration, 'cycles' for final quality).",
    )


class HierarchicalAssemblyResult(BaseModel):
    """Artifacts and QA metrics produced by build_hierarchical_character."""

    build_id: str
    directory: str
    blend_path: str
    glb_path: str | None = None
    spec_path: str
    report_path: str
    renders: dict[str, str]
    walk_video: str | None = None
    cloth_layers: dict[str, list[str]]
    rig: dict
    clips: dict[str, dict[str, int]]
    unused_overrides: dict[str, list[str]]
    penetration_audit_frame12: dict[str, dict[str, int]]
