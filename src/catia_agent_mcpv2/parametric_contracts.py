"""Closed numeric parametric operations; no scripts, method paths or code evaluation."""
from __future__ import annotations

import ast
import math
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from catia_agent_mcpv2.admin_contracts import ADMIN_MODELS
from catia_agent_mcpv2.assembly_admin_contracts import ASSEMBLY_ADMIN_MODELS
from catia_agent_mcpv2.completion_contracts import COMPLETION_MODELS
from catia_agent_mcpv2.datum_contracts import DATUM_MODELS
from catia_agent_mcpv2.design_table_contracts import DESIGN_TABLE_MODELS
from catia_agent_mcpv2.document_closure_contracts import DOCUMENT_CLOSURE_MODELS
from catia_agent_mcpv2.drafting_advanced_contracts import DRAFTING_ADVANCED_MODELS
from catia_agent_mcpv2.extraction_contracts import EXTRACTION_MODELS
from catia_agent_mcpv2.fill_blend_contracts import FILL_BLEND_MODELS
from catia_agent_mcpv2.gsd_connect_contracts import GSD_CONNECT_MODELS
from catia_agent_mcpv2.gsd_extrapolate_contracts import GSD_EXTRAPOLATE_MODELS
from catia_agent_mcpv2.gsd_healing_contracts import GSD_HEALING_MODELS
from catia_agent_mcpv2.gsd_helix_contracts import GSD_HELIX_MODELS
from catia_agent_mcpv2.gsd_parallel_curve_contracts import GSD_PARALLEL_CURVE_MODELS
from catia_agent_mcpv2.gsd_spine_contracts import GSD_SPINE_MODELS
from catia_agent_mcpv2.gsd_transform_contracts import GSD_TRANSFORM_MODELS
from catia_agent_mcpv2.join_contracts import JOIN_MODELS
from catia_agent_mcpv2.licensed_contracts import LICENSE_MODELS
from catia_agent_mcpv2.loft_contracts import LOFT_MODELS
from catia_agent_mcpv2.material_contracts import MATERIAL_MODELS
from catia_agent_mcpv2.mesh_contracts import MESH_TOOL, PublishStepMesh
from catia_agent_mcpv2.modifier_contracts import MODIFIER_MODELS
from catia_agent_mcpv2.module_contracts import MODULE_MODELS
from catia_agent_mcpv2.offset_contracts import OFFSET_MODELS
from catia_agent_mcpv2.part_design_face_contracts import PART_DESIGN_FACE_MODELS
from catia_agent_mcpv2.part_design_hole_contracts import PART_DESIGN_HOLE_MODELS
from catia_agent_mcpv2.part_design_split_contracts import PART_DESIGN_SPLIT_MODELS
from catia_agent_mcpv2.part_design_thread_contracts import PART_DESIGN_THREAD_MODELS
from catia_agent_mcpv2.part_design_transform_contracts import PART_DESIGN_TRANSFORM_MODELS
from catia_agent_mcpv2.sketch_projection_contracts import SKETCH_PROJECTION_MODELS
from catia_agent_mcpv2.spa_geometry_contracts import SPA_GEOMETRY_MODELS
from catia_agent_mcpv2.sweep_contracts import SWEEP_MODELS

# Verified from the installed R31 MecModTypeLib.tlb, 2026-09-05.
CONSTRAINT_TYPES = {
    "fix": 0, "distance": 1, "coincidence": 2, "concentric": 3,
    "tangent": 4, "length": 5, "angle": 6, "parallel": 8,
    "horizontal": 10, "perpendicular": 11, "vertical": 13,
    "radius": 14, "symmetry": 15, "midpoint": 16,
}
CONSTRAINT_ARITIES = {
    "fix": (1,), "distance": (1, 2), "coincidence": (2,), "concentric": (2,),
    "tangent": (2,), "length": (1,), "angle": (2, 3), "parallel": (2,),
    "horizontal": (1, 2), "perpendicular": (2,), "vertical": (1, 2),
    "radius": (1,), "symmetry": (3,), "midpoint": (2,),
}
DIMENSIONAL = {"distance", "length", "radius", "angle"}


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class SketchRef(StrictArgs):
    element: str | int | None = None
    subelement: Literal["whole", "start", "end", "center"] = "whole"
    axis: Literal["h", "v", "origin"] | None = None

    @model_validator(mode="after")
    def exclusive(self) -> SketchRef:
        if (self.element is None) == (self.axis is None):
            raise ValueError("specify exactly one element or axis")
        if isinstance(self.element, int) and (isinstance(self.element, bool) or self.element < 1):
            raise ValueError("element index must be positive")
        if self.axis and self.subelement != "whole":
            raise ValueError("axis reference does not accept subelement")
        return self


class ConstraintArgs(StrictArgs):
    type: str
    references: list[SketchRef] | None = Field(default=None, min_length=1, max_length=3)
    geometry_index_1: int | None = Field(default=None, ge=1)
    geometry_index_2: int | None = Field(default=None, ge=1)
    value: float | None = None
    name: str | None = None
    dimension_name: str | None = None
    mode: Literal["driving", "reference"] = "driving"
    distance_direction: Literal[0, 1, 2] | None = None

    @model_validator(mode="after")
    def semantics(self) -> ConstraintArgs:
        if self.type not in CONSTRAINT_TYPES:
            raise ValueError("unsupported constraint type")
        if self.references and (self.geometry_index_1 or self.geometry_index_2):
            raise ValueError("references and legacy indices are mutually exclusive")
        if self.references and len(self.references) not in CONSTRAINT_ARITIES[self.type]:
            raise ValueError("incorrect constraint arity")
        if self.type not in DIMENSIONAL and (self.value is not None or self.dimension_name):
            raise ValueError("geometric constraints have no driving value")
        if self.mode == "reference" and self.value is not None:
            raise ValueError("a reference dimension cannot have a driving value")
        if self.type in DIMENSIONAL and self.mode == "driving" and self.value is None:
            raise ValueError("driving dimensions require a finite value")
        if self.type in {"radius", "length"} and self.value is not None and self.value <= 0:
            raise ValueError("radius and length must be positive")
        if self.distance_direction is not None and self.type != "distance":
            raise ValueError("distance_direction applies only to distance")
        return self


class ParameterArgs(StrictArgs):
    name: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,79}$")
    kind: Literal["length", "angle", "real", "integer", "boolean", "string"] = "length"
    value: float | bool | str
    governance: Literal["fixed", "variable", "derived"]
    source: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def kind_value(self) -> ParameterArgs:
        if self.kind in {"length", "angle", "real", "integer"}:
            if isinstance(self.value, bool) or not isinstance(self.value, int | float):
                raise ValueError(f"{self.kind} parameter requires a finite numeric value")
            value = float(self.value)
            if not math.isfinite(value):
                raise ValueError(f"{self.kind} parameter requires a finite numeric value")
            if self.kind == "integer" and not value.is_integer():
                raise ValueError("integer parameter requires an integral value")
        elif self.kind == "boolean" and not isinstance(self.value, bool):
            raise ValueError("boolean parameter requires a true/false value")
        elif self.kind == "string" and (not isinstance(self.value, str) or "\x00" in self.value):
            raise ValueError("string parameter requires text without NUL characters")
        if self.kind == "string" and len(str(self.value)) > 1000:
            raise ValueError("string parameter value must be at most 1000 characters")
        if self.kind == "integer" and not float(self.value).is_integer():
            raise ValueError("integer parameter requires an integral value")
        return self


def formula_symbols(expression: str) -> set[str]:
    """Accept arithmetic over named scalar inputs, never calls or object access."""
    if not expression.strip() or len(expression) > 1000:
        raise ValueError("formula must contain 1..1000 characters")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("invalid arithmetic formula") from exc
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult,
               ast.Div, ast.USub, ast.UAdd, ast.Name, ast.Load, ast.Constant)
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError("formula permits only + - * /, parentheses and named inputs")
        if isinstance(node, ast.Name) and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", node.id):
            raise ValueError("invalid input alias")
        if isinstance(node, ast.Constant) and (type(node.value) not in (int, float)
                or not math.isfinite(float(str(node.value)))):
            raise ValueError("formula literals must be finite numbers")
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


class FormulaArgs(StrictArgs):
    name: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,79}$")
    target: str = Field(min_length=1)
    expression: str
    inputs: dict[str, str] = Field(min_length=1)
    comment: str = ""

    @model_validator(mode="after")
    def safe_expression(self) -> FormulaArgs:
        if formula_symbols(self.expression) != set(self.inputs):
            raise ValueError("formula input map must exactly match expression symbols")
        if self.target in self.inputs.values():
            raise ValueError("formula cannot depend on its own target")
        return self


class AuditSketchArgs(StrictArgs):
    sketch_name: str | None = None
    require_healthy: bool = False


class AuditParametersArgs(StrictArgs):
    require_healthy: bool = False


class EditSketchArgs(StrictArgs):
    sketch_name: str = Field(min_length=1)


class RemoveConstraintArgs(StrictArgs):
    constraint_name: str = Field(min_length=1)


class RemoveSketchGeometryArgs(StrictArgs):
    geometry_name: str = Field(min_length=1, max_length=256)


class Point2D(StrictArgs):
    x: float
    y: float


class SketchEllipseArgs(StrictArgs):
    cx: float = 0.0
    cy: float = 0.0
    major_radius: float = Field(gt=0)
    minor_radius: float = Field(gt=0)
    angle: float = 0.0
    name: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def ordered_axes(self) -> SketchEllipseArgs:
        if self.minor_radius > self.major_radius:
            raise ValueError("minor_radius must be less than or equal to major_radius")
        return self


class SketchPolylineArgs(StrictArgs):
    points: list[Point2D] = Field(min_length=2, max_length=200)
    closed: bool = False
    name_prefix: str | None = Field(default=None, min_length=1, max_length=80)

    @model_validator(mode="after")
    def distinct_segments(self) -> SketchPolylineArgs:
        pairs = [(point.x, point.y) for point in self.points]
        for start, end in zip(pairs, pairs[1:], strict=False):
            if start == end:
                raise ValueError("polyline has a zero-length segment")
        if self.closed and len(pairs) < 3:
            raise ValueError("closed polyline requires at least three points")
        if self.closed and pairs[0] == pairs[-1]:
            raise ValueError("closed polyline should omit the repeated final point")
        return self


class SketchPolygonArgs(StrictArgs):
    cx: float = 0.0
    cy: float = 0.0
    radius: float = Field(gt=0)
    sides: int = Field(ge=3, le=64)
    angle: float = 0.0
    name_prefix: str | None = Field(default=None, min_length=1, max_length=80)


class SketchSlotArgs(StrictArgs):
    cx: float = 0.0
    cy: float = 0.0
    length: float = Field(gt=0)
    width: float = Field(gt=0)
    angle: float = 0.0
    name_prefix: str | None = Field(default=None, min_length=1, max_length=80)

    @model_validator(mode="after")
    def slot_geometry(self) -> SketchSlotArgs:
        if self.length <= self.width:
            raise ValueError("slot length must be greater than width")
        return self


ARG_MODELS: dict[str, type[BaseModel]] = {
    "catia_sketch_constraint": ConstraintArgs,
    "catia_sketch_ellipse": SketchEllipseArgs,
    "catia_sketch_polyline": SketchPolylineArgs,
    "catia_sketch_polygon": SketchPolygonArgs,
    "catia_sketch_slot": SketchSlotArgs,
    "catia_create_parameter": ParameterArgs,
    "catia_create_formula": FormulaArgs,
    "catia_audit_sketch": AuditSketchArgs,
    "catia_audit_parameters": AuditParametersArgs,
    "catia_edit_sketch": EditSketchArgs,
    "catia_remove_sketch_constraint": RemoveConstraintArgs,
    "catia_delete_sketch_geometry": RemoveSketchGeometryArgs,
}
ARG_MODELS.update(MODIFIER_MODELS)
ARG_MODELS.update(DATUM_MODELS)
ARG_MODELS.update(JOIN_MODELS)
ARG_MODELS.update(LOFT_MODELS)
ARG_MODELS.update(SWEEP_MODELS)


def validate_arguments(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    model = ARG_MODELS.get(tool)
    return model.model_validate(arguments).model_dump(exclude_none=True) if model else arguments

ARG_MODELS.update(FILL_BLEND_MODELS)

ARG_MODELS.update(OFFSET_MODELS)

ARG_MODELS[MESH_TOOL] = PublishStepMesh

ARG_MODELS.update(MODULE_MODELS)
ARG_MODELS.update(EXTRACTION_MODELS)
ARG_MODELS.update(GSD_EXTRAPOLATE_MODELS)
ARG_MODELS.update(GSD_CONNECT_MODELS)
ARG_MODELS.update(GSD_HEALING_MODELS)
ARG_MODELS.update(GSD_HELIX_MODELS)
ARG_MODELS.update(GSD_PARALLEL_CURVE_MODELS)
ARG_MODELS.update(COMPLETION_MODELS)
ARG_MODELS.update(LICENSE_MODELS)
ARG_MODELS.update(ADMIN_MODELS)
ARG_MODELS.update(DESIGN_TABLE_MODELS)
ARG_MODELS.update(DRAFTING_ADVANCED_MODELS)
ARG_MODELS.update(ASSEMBLY_ADMIN_MODELS)
ARG_MODELS.update(SKETCH_PROJECTION_MODELS)
ARG_MODELS.update(DOCUMENT_CLOSURE_MODELS)
ARG_MODELS.update(GSD_SPINE_MODELS)
ARG_MODELS.update(GSD_TRANSFORM_MODELS)
ARG_MODELS.update(MATERIAL_MODELS)
ARG_MODELS.update(SPA_GEOMETRY_MODELS)
ARG_MODELS.update(PART_DESIGN_SPLIT_MODELS)
ARG_MODELS.update(PART_DESIGN_FACE_MODELS)
ARG_MODELS.update(PART_DESIGN_HOLE_MODELS)
ARG_MODELS.update(PART_DESIGN_THREAD_MODELS)
ARG_MODELS.update(PART_DESIGN_TRANSFORM_MODELS)
