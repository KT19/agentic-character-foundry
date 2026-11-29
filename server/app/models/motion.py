"""Shared mesh contact and motion inspection contracts for CLI, REST, and MCP."""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MeshPrefix = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class MaterialRegion(BaseModel):
    """An exact object and material name identifying a subset of its faces."""
    model_config = ConfigDict(extra="forbid")
    mesh: MeshPrefix
    material: MeshPrefix


class MeshContactCheck(BaseModel):
    """Inspect distinct meshes selected by two sets of name prefixes."""

    model_config = ConfigDict(extra="forbid")
    name: MeshPrefix
    first_prefixes: tuple[MeshPrefix, ...] = Field(default=(), max_length=32)
    first_material_region: MaterialRegion | None = None
    second_prefixes: tuple[MeshPrefix, ...] = Field(min_length=1, max_length=32)


    @model_validator(mode="after")
    def require_source(self):
        if not self.first_prefixes and self.first_material_region is None:
            raise ValueError("Select first_prefixes or first_material_region")
        return self


class MotionInspectionOptions(BaseModel):
    """Select a rig, action and mesh checks in an existing Blender file."""

    model_config = ConfigDict(extra="forbid")
    motion: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$"),
    ] = "walk"
    rig_name: str | None = None
    action_name: str | None = None
    frame_step: int = Field(1, ge=1, le=120)
    contacts: list[MeshContactCheck] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def unique_contact_names(self):
        if len({check.name for check in self.contacts}) != len(self.contacts):
            raise ValueError("Contact check names must be unique")
        return self
