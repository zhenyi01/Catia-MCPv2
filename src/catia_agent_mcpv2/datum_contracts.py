"""Closed coordinate-frame and deterministic reference contracts for P1."""

from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Name = Annotated[str, Field(min_length=1, max_length=256)]
Vector = tuple[float, float, float]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class PathStep(Strict):
    collection: Literal[
        "Bodies",
        "HybridBodies",
        "OrderedGeometricalSets",
        "Shapes",
        "HybridShapes",
        "Sketches",
        "AxisSystems",
    ]
    name: Name


class ObjectRef(Strict):
    kind: Literal["origin_plane", "path", "publication"]
    name: Name | None = None
    path: list[PathStep] | None = Field(default=None, min_length=1, max_length=20)
    expected_type: Name | None = None

    @model_validator(mode="after")
    def choice(self) -> ObjectRef:
        if self.kind == "path":
            if not self.path or self.name is not None:
                raise ValueError("path reference requires path only")
        elif not self.name or self.path is not None:
            raise ValueError("origin_plane/publication reference requires name only")
        if self.kind == "origin_plane" and self.name not in {"xy", "yz", "zx"}:
            raise ValueError("origin plane must be xy, yz or zx")
        if self.kind == "publication" and self.expected_type is not None:
            raise ValueError("publication resolves a Reference; underlying object type is not asserted")
        return self


class Frame(Strict):
    origin_mm: Vector
    horizontal: Vector
    vertical: Vector

    @model_validator(mode="after")
    def orthonormal(self) -> Frame:
        for vector in (self.horizontal, self.vertical):
            if math.hypot(*vector) < 1e-12:
                raise ValueError("frame directions must be nonzero")
        h = tuple(v / math.hypot(*self.horizontal) for v in self.horizontal)
        v = tuple(x / math.hypot(*self.vertical) for x in self.vertical)
        if abs(sum(a * b for a, b in zip(h, v, strict=True))) > 1e-8:
            raise ValueError("horizontal and vertical must be perpendicular")
        self.horizontal, self.vertical = (h[0], h[1], h[2]), (v[0], v[1], v[2])
        return self


class AxisQuery(Strict):
    name: Name


class AxisArgs(AxisQuery):
    frame: Frame


class FrameInput(Strict):
    frame: Frame | None = None
    axis_system: Name | None = None

    @model_validator(mode="after")
    def exclusive(self) -> FrameInput:
        if (self.frame is None) == (self.axis_system is None):
            raise ValueError(
                "provide exactly one of frame or axis_system; axis input is a coordinate snapshot"
            )
        return self


class SketchQuery(Strict):
    body_name: Name
    sketch_name: Name


class CreateSketchFrame(FrameInput, SketchQuery):
    support: ObjectRef


class SetSketchFrame(FrameInput, SketchQuery):
    pass


class ResolveReference(Strict):
    reference: ObjectRef


class BodyPrism(Strict):
    body_name: Name
    sketch_name: Name
    name: Name
    length_mm: float = Field(gt=0, le=1000000)
    direction: Literal["normal", "reverse"] = "normal"


DATUM_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_axis_system": AxisArgs,
    "catia_set_axis_system": AxisArgs,
    "catia_get_axis_system": AxisQuery,
    "catia_create_sketch_frame": CreateSketchFrame,
    "catia_set_sketch_frame": SetSketchFrame,
    "catia_get_sketch_frame": SketchQuery,
    "catia_resolve_reference": ResolveReference,
    "catia_pad_in_body": BodyPrism,
    "catia_pocket_in_body": BodyPrism,
}
DATUM_READ = {"catia_get_axis_system", "catia_get_sketch_frame", "catia_resolve_reference"}
DATUM_MUTATIONS = set(DATUM_MODELS) - DATUM_READ
