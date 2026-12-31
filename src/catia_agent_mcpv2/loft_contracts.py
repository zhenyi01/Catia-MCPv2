"""Bounded surface Loft controls; no guessed smoothing units or volume licensing."""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class LoftSettings(Strict):
    coupling: Literal["ratio", "tangency", "tangency_curvature", "vertices"] = "ratio"
    canonical_detection: Literal[0, 1, 2] = 0


class LoftSection(Strict):
    curve: ObjectRef
    orientation: Literal[-1, 1]
    closed: bool = False
    closing_point: ObjectRef | None = None

    @model_validator(mode="after")
    def closing(self) -> LoftSection:
        if self.closed != (self.closing_point is not None):
            raise ValueError("Closed sections require an explicit closing point; open sections forbid it")
        return self


class LoftGuide(Strict):
    curve: ObjectRef
    tangent_surface: ObjectRef | None = None


class LoftLocation(Strict):
    geoset_name: Name
    name: Name


class CreateLoft(LoftLocation):
    sections: list[LoftSection] = Field(min_length=2, max_length=100)
    guides: list[LoftGuide] = Field(default_factory=list, max_length=20)
    spine: ObjectRef | None = None
    start_tangent: ObjectRef | None = None
    end_tangent: ObjectRef | None = None
    settings: LoftSettings = Field(default_factory=LoftSettings)

    @model_validator(mode="after")
    def distinct(self) -> CreateLoft:
        for items in (self.sections, self.guides):
            keys = [json.dumps(s.curve.model_dump(), sort_keys=True) for s in items]
            if len(keys) != len(set(keys)):
                raise ValueError("Sections and guides must each contain distinct curve references")
        if len({s.closed for s in self.sections}) != 1:
            raise ValueError("Mixing open and closed sections is outside this controlled Loft contract")
        return self


class GetLoft(LoftLocation):
    # R31 exposes indexed section retrieval, not a section-count getter.
    section_indices: list[int] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def indices(self) -> GetLoft:
        if any(i < 1 or i > 100 for i in self.section_indices) or len(set(self.section_indices)) != len(self.section_indices):
            raise ValueError("Section indices must be unique and between 1 and 100")
        return self


class LoftOrientation(Strict):
    index: int = Field(ge=1, le=100)
    curve: ObjectRef
    orientation: Literal[-1, 1]


class SetLoft(LoftLocation):
    settings: LoftSettings
    orientations: list[LoftOrientation] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def distinct(self) -> SetLoft:
        indices = [s.index for s in self.orientations]
        if len(indices) != len(set(indices)):
            raise ValueError("Duplicate section indices")
        return self


LOFT_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_loft": CreateLoft,
    "catia_get_loft_definition": GetLoft,
    "catia_set_loft_settings": SetLoft,
}
LOFT_MUTATIONS = {"catia_create_loft", "catia_set_loft_settings"}
