"""Closed A-pillar support commands. No caller-supplied COM members or code."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import jsonschema
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class InspectArgs(Args):
    max_nodes: int = Field(default=12000, ge=1, le=50000)
    include_parameters: bool = True
    include_health: bool = False
    include_templates: bool = False
    include_interfaces: bool = False
    max_depth: int = Field(default=12, ge=1, le=30)
    max_parameters: int = Field(default=1000, ge=1, le=20000)


class BodyArgs(Args):
    operation: Literal["create", "select"]
    name: str = Field(min_length=1, max_length=120)
    make_main: bool = False


class BooleanArgs(Args):
    operation: Literal["add", "remove", "assemble", "intersect"]
    target: str = Field(min_length=1)
    operand: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=120)


class PublicationArgs(Args):
    operation: Literal["list", "create", "update"] = "list"
    name: str | None = None
    object: str | None = None


class CopyArgs(Args):
    source_file: str = Field(min_length=1)
    objects: list[str] = Field(min_length=1, max_length=100)
    target_geoset: str = Field(min_length=1)
    mode: Literal["isolated", "linked"] = "isolated"


class MeasureArgs(Args):
    objects: list[str] = Field(min_length=1, max_length=100)


class VisibilityArgs(MeasureArgs):
    hidden: bool


class JoinArgs(Args):
    elements: list[str] = Field(min_length=2, max_length=100)
    target_geoset: str = Field(min_length=1)
    name: str = Field(min_length=1)
    tolerance_mm: float = Field(gt=0)


class ThickenArgs(Args):
    surface: str = Field(min_length=1)
    target_body: str = Field(min_length=1)
    name: str = Field(min_length=1)
    thickness_mm: float = Field(gt=0)
    material_side: Literal["first", "second"]


class PowerCopyArgs(Args):
    template_file: str = Field(min_length=1)
    reference_name: str = Field(min_length=1)
    function: Literal[
        "SELF_GUIDE",
        "SELF_HOOK",
        "FASTENER_BOSS",
        "STEEL_CLIP_BOSS",
        "SRS_CAP_BOSS",
        "SRS_CAP",
        "BEAD",
        "W_STRIP_GUIDE",
        "SIDE_SILL_BOSS",
    ]
    inputs: dict[str, str] = Field(min_length=1)
    parameters: dict[str, str] = Field(default_factory=dict)
    target_body: str = Field(min_length=1)
    contract_source: str = Field(min_length=1)


class GsdArgs(Args):
    operation: Literal[
        "create_geoset",
        "set_active_geoset",
        "point",
        "line",
        "plane_offset",
        "plane_3points",
        "spline",
        "circle",
        "project",
        "intersection",
        "multi_section_surface",
        "sweep",
        "extrude",
        "revolve",
        "offset_surface",
        "fill",
        "blend",
        "split",
        "trim",
        "symmetry",
    ]
    arguments: dict[str, Any]

    @model_validator(mode="after")
    def validate_surface_contract(self) -> GsdArgs:
        contract = json.loads(
            (Path(__file__).resolve().parents[2] / "contracts/upstream78.json").read_text(encoding="utf-8")
        )
        entry = next(t for t in contract["tools"] if t["name"] == "catia_gsd_" + self.operation)
        schema = dict(entry["inputSchema"])
        schema["additionalProperties"] = False
        try:
            json.dumps(self.arguments, allow_nan=False)
            jsonschema.validate(self.arguments, schema)
        except (ValueError, jsonschema.ValidationError) as exc:
            raise ValueError(str(exc)) from exc
        return self


CONCEPT_MODELS: dict[str, type[BaseModel]] = {
    "catia_concept_inspect": InspectArgs,
    "catia_concept_body": BodyArgs,
    "catia_concept_boolean": BooleanArgs,
    "catia_concept_publication": PublicationArgs,
    "catia_concept_copy_inputs": CopyArgs,
    "catia_concept_measure": MeasureArgs,
    "catia_concept_join": JoinArgs,
    "catia_concept_thicken": ThickenArgs,
    "catia_concept_gsd": GsdArgs,
    "catia_concept_visibility": VisibilityArgs,
    "catia_concept_powercopy": PowerCopyArgs,
}
CONCEPT_READ = {"catia_concept_inspect", "catia_concept_measure"}


def is_mutation(tool: str, args: dict[str, Any]) -> bool:
    return tool not in CONCEPT_READ and not (
        tool == "catia_concept_publication" and args.get("operation", "list") == "list"
    )
