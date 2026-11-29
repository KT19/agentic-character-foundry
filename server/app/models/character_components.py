"""Editable numeric parameters declared by a character's components."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

ComponentSettings = dict[str, dict[str, Annotated[float, Field(allow_inf_nan=False)]]]


class ComponentParameter(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    label: str
    unit: str
    minimum: float
    maximum: float
    step: float = Field(gt=0)
    value: float

    @model_validator(mode="after")
    def validate_range(self) -> ComponentParameter:
        if self.minimum >= self.maximum or not self.minimum <= self.value <= self.maximum:
            raise ValueError("The saved value must be within the parameter range.")
        return self


class EditableComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    section: str = "Shape"
    review_view: str | None = None
    parameters: dict[str, ComponentParameter] = Field(min_length=1)


def component_definitions(recipe: Mapping) -> dict[str, EditableComponent]:
    return {
        name: EditableComponent.model_validate(component)
        for name, component in recipe.get("components", {}).items()
    }


def resolve_component_settings(
    components: dict[str, EditableComponent], overrides: ComponentSettings,
) -> ComponentSettings:
    """Merge sparse edits with recipe values and reject unknown or out-of-range inputs."""
    settings = {
        name: {key: parameter.value for key, parameter in component.parameters.items()}
        for name, component in components.items()
    }
    for name, changes in overrides.items():
        if name not in components:
            raise ValueError(f"Unknown component: {name}.")
        for key, value in changes.items():
            parameter = components[name].parameters.get(key)
            if parameter is None:
                raise ValueError(f"Unknown parameter: {name}.{key}.")
            if not parameter.minimum <= value <= parameter.maximum:
                raise ValueError(f"{parameter.label} must be between {parameter.minimum:g} and {parameter.maximum:g} {parameter.unit}.")
            settings[name][key] = value
    return settings
