"""Explicit-profile surface Sweep; advanced positioning/laws are not inferred."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict, Vector


class SweepLocation(Strict):
    geoset_name: Name
    name: Name


class SweepSettings(Strict):
    solution_no: int = Field(default=1, ge=1, le=4)


class CreateSweep(SweepLocation):
    profile: ObjectRef
    guide: ObjectRef
    support_mode: Literal["reference_surface", "two_guides", "pulling_direction"]
    reference_surface: ObjectRef | None = None
    second_guide: ObjectRef | None = None
    pulling_direction: Vector | None = None
    spine: ObjectRef | None = None
    settings: SweepSettings = Field(default_factory=SweepSettings)

    @model_validator(mode="after")
    def mode_inputs(self) -> CreateSweep:
        supplied = (self.reference_surface is not None, self.second_guide is not None, self.pulling_direction is not None)
        required = {"reference_surface": (True, False, False), "two_guides": (False, True, False),
                    "pulling_direction": (False, False, True)}[self.support_mode]
        if supplied != required:
            raise ValueError("Provide exactly the support input required by support_mode")
        if self.guide == self.second_guide or self.profile == self.guide:
            raise ValueError("Profile and guide, and the two guides, must be distinct references")
        if self.pulling_direction is not None:
            size = math.hypot(*self.pulling_direction)
            if size < 1e-12:
                raise ValueError("Pulling direction must be nonzero")
            self.pulling_direction = tuple(v / size for v in self.pulling_direction)  # type: ignore[assignment]
        return self


class SetSweep(SweepLocation):
    settings: SweepSettings
    profile: ObjectRef | None = None
    guide: ObjectRef | None = None


SWEEP_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_sweep": CreateSweep,
    "catia_get_sweep_definition": SweepLocation,
    "catia_set_sweep_inputs": SetSweep,
}
SWEEP_MUTATIONS = {"catia_create_sweep", "catia_set_sweep_inputs"}
