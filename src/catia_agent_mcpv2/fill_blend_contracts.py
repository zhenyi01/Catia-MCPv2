"""Bounded Fill/Blend support and continuity contracts; no arbitrary API calls."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class Location(Strict):
    geoset_name: Name
    name: Name


class Boundary(Strict):
    curve: ObjectRef
    support: ObjectRef | None = None


class FillSettings(Strict):
    continuity: Literal[0, 1, 2] = 0
    plane_only: bool = False
    tolerant: bool = False
    maximum_deviation_mm: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def active_deviation(self) -> FillSettings:
        if self.tolerant != (self.maximum_deviation_mm is not None):
            raise ValueError("maximum_deviation_mm is required exactly when tolerant is true")
        return self


class CreateFill(Location):
    boundaries: list[Boundary] = Field(min_length=1, max_length=100)
    settings: FillSettings = Field(default_factory=FillSettings)

    @model_validator(mode="after")
    def boundary_rules(self) -> CreateFill:
        curves = [b.curve.model_dump_json() for b in self.boundaries]
        if len(set(curves)) != len(curves):
            raise ValueError("Fill boundaries must be distinct")
        if self.settings.continuity and any(b.support is None for b in self.boundaries):
            raise ValueError("Every boundary requires explicit support for tangent/curvature continuity")
        return self


class SetFill(Location):
    settings: FillSettings


class BoundaryUpdate(Strict):
    index: int = Field(ge=1, le=100)
    curve: ObjectRef
    support: ObjectRef | None = None


class SetFillBoundaries(Location):
    boundaries: list[BoundaryUpdate] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_indices(self) -> SetFillBoundaries:
        if len({row.index for row in self.boundaries}) != len(self.boundaries):
            raise ValueError("Fill boundary update indices must be unique")
        return self


class BlendLimit(Boundary):
    orientation: Literal[-1, 1] = 1
    transition: Literal[-1, 1] = 1
    continuity: Literal[0, 1, 2] = 0
    closed: Literal[False] = False

    @model_validator(mode="after")
    def support_required(self) -> BlendLimit:
        if self.continuity and self.support is None:
            raise ValueError("Tangent/curvature Blend limit requires explicit support")
        return self


class BlendSettings(Strict):
    coupling: Literal["ratio", "vertices"] = "ratio"


class CreateBlend(Location):
    limits: list[BlendLimit] = Field(min_length=2, max_length=2)
    settings: BlendSettings = Field(default_factory=BlendSettings)

    @model_validator(mode="after")
    def distinct_curves(self) -> CreateBlend:
        if self.limits[0].curve == self.limits[1].curve:
            raise ValueError("Blend curves must be distinct")
        return self


class LimitUpdate(Strict):
    index: Literal[1, 2]
    curve: ObjectRef
    continuity: Literal[0, 1, 2]
    orientation: Literal[-1, 1]
    transition: Literal[-1, 1]


class SetBlend(Location):
    settings: BlendSettings
    limits: list[LimitUpdate] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def unique_indices(self) -> SetBlend:
        if len({lim.index for lim in self.limits}) != len(self.limits):
            raise ValueError("Blend limit indices must be unique")
        return self


FILL_BLEND_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_fill": CreateFill,
    "catia_set_fill_settings": SetFill,
    "catia_set_fill_boundaries": SetFillBoundaries,
    "catia_get_fill_definition": Location,
    "catia_create_blend": CreateBlend,
    "catia_set_blend_settings": SetBlend,
    "catia_get_blend_definition": Location,
}
FILL_BLEND_MUTATIONS = {k for k in FILL_BLEND_MODELS if "_get_" not in k}
