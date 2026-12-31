"""Typed capability-closure operations shared across CATIA modules."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from catia_agent_mcpv2.datum_contracts import ObjectRef


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Empty(StrictArgs):
    pass


class Named(StrictArgs):
    name: str = Field(min_length=1, max_length=256)


class DocumentProperties(StrictArgs):
    part_number: str | None = Field(default=None, min_length=1, max_length=256)
    revision: str | None = Field(default=None, max_length=256)
    definition: str | None = Field(default=None, max_length=1000)
    nomenclature: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def require_change(self) -> DocumentProperties:
        if not self.model_fields_set:
            raise ValueError("at least one document property is required")
        return self


class AddComponents(StrictArgs):
    file_paths: list[str] = Field(min_length=1, max_length=100)


class NewProductComponent(StrictArgs):
    part_number: str = Field(min_length=1, max_length=256)


class AssemblyConstraint(StrictArgs):
    kind: Literal["fix", "coincidence", "offset", "angle", "parallel", "perpendicular", "contact"]
    component1: str = Field(min_length=1, max_length=256)
    element1: str = Field(default="xy plane", min_length=1, max_length=256)
    component2: str | None = Field(default=None, min_length=1, max_length=256)
    element2: str = Field(default="xy plane", min_length=1, max_length=256)
    value: float | None = None
    name: str | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def semantics(self) -> AssemblyConstraint:
        if self.kind == "fix":
            if self.component2 is not None or self.value is not None:
                raise ValueError("fix accepts one component and no value")
        elif self.component2 is None:
            raise ValueError(f"{self.kind} requires component2")
        if self.kind in {"offset", "angle"} and self.value is None:
            raise ValueError(f"{self.kind} requires value")
        if self.kind not in {"offset", "angle"} and self.value is not None:
            raise ValueError(f"{self.kind} does not accept value")
        return self


class DrawingSheet(StrictArgs):
    sheet_name: str = Field(min_length=1, max_length=256)


class DrawingView(DrawingSheet):
    view_name: str = Field(min_length=1, max_length=256)


class DrawingScale(DrawingView):
    scale: float = Field(gt=0, le=1000)


class ViewColor(StrictArgs):
    red: int = Field(ge=0, le=255)
    green: int = Field(ge=0, le=255)
    blue: int = Field(ge=0, le=255)


class RenderStyle(StrictArgs):
    style: Literal["wireframe", "shading", "shading_with_edges"]


class Zoom(StrictArgs):
    factor: float = Field(gt=0.05, le=20)


class MeasurePair(StrictArgs):
    first: ObjectRef
    second: ObjectRef


COMPLETION_MODELS: dict[str, type[BaseModel]] = {
    "catia_activate_document": Named,
    "catia_save_all": Empty,
    "catia_set_document_properties": DocumentProperties,
    "catia_add_components": AddComponents,
    "catia_add_product_component": NewProductComponent,
    "catia_get_component_position": Named,
    "catia_remove_component": Named,
    "catia_delete_constraint": Named,
    "catia_create_assembly_constraint": AssemblyConstraint,
    "catia_drawing_set_scale": DrawingScale,
    "catia_drawing_update": Empty,
    "catia_drawing_delete_view": DrawingView,
    "catia_drawing_list_dimensions": DrawingView,
    "catia_drawing_list_view_geometry": DrawingView,
    "catia_list_sketches": Empty,
    "catia_delete_sketch": Named,
    "catia_delete_parameter": Named,
    "catia_set_background_color": ViewColor,
    "catia_set_render_style": RenderStyle,
    "catia_zoom_view": Zoom,
    "catia_measure_angle": MeasurePair,
    "catia_list_export_formats": Empty,
}

COMPLETION_MUTATIONS = frozenset({
    "catia_activate_document",
    "catia_save_all",
    "catia_set_document_properties",
    "catia_add_components",
    "catia_add_product_component",
    "catia_remove_component",
    "catia_delete_constraint",
    "catia_create_assembly_constraint",
    "catia_drawing_set_scale",
    "catia_drawing_update",
    "catia_drawing_delete_view",
    "catia_delete_sketch",
    "catia_delete_parameter",
    "catia_set_background_color",
    "catia_set_render_style",
    "catia_zoom_view",
})
