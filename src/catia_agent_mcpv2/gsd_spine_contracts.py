"""R31 GSD Spine contracts for explicit sections and optional guides."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class SpineLocation(Strict):
    geoset_name: Name
    name: Name


class SpineInput(SpineLocation):
    sections: list[ObjectRef] = Field(min_length=2, max_length=100)
    guides: list[ObjectRef] = Field(default_factory=list, max_length=20)
    start_point: ObjectRef | None = None
    orientation: Literal[-1, 1] = 1

    @model_validator(mode="after")
    def unique_references(self) -> SpineInput:
        sections = [item.model_dump_json() for item in self.sections]
        guides = [item.model_dump_json() for item in self.guides]
        if len(sections) != len(set(sections)):
            raise ValueError("sections must be unique")
        if len(guides) != len(set(guides)):
            raise ValueError("guides must be unique")
        return self


GSD_SPINE_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_spine": SpineInput,
    "catia_get_spine": SpineLocation,
}
GSD_SPINE_MUTATIONS = frozenset({"catia_create_spine"})
