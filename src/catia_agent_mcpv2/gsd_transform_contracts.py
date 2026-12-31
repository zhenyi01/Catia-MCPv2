"""Strict R31 GSD transformation-copy contract."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class GSDTransform(Strict):
    geoset_name: Name
    name: Name
    element: ObjectRef
    operation: Literal["translate", "rotate", "symmetry", "scale"]
    reference: ObjectRef | None = None
    vector_mm: tuple[float, float, float] | None = None
    value: float | None = Field(default=None, ge=-360.0, le=1000.0)

    @model_validator(mode="after")
    def operation_arguments(self) -> GSDTransform:
        if self.operation == "translate":
            if self.vector_mm is None or self.reference is not None or self.value is not None:
                raise ValueError("translate requires only vector_mm")
            if math.sqrt(sum(component * component for component in self.vector_mm)) < 1e-9:
                raise ValueError("translation vector must be nonzero")
        elif self.operation == "rotate":
            if self.reference is None or self.value is None or self.vector_mm is not None:
                raise ValueError("rotate requires only reference and a nonzero angle value")
            if self.value == 0:
                raise ValueError("rotation angle must be nonzero")
        elif self.operation == "symmetry":
            if self.reference is None or self.vector_mm is not None or self.value is not None:
                raise ValueError("symmetry requires only reference")
        elif self.reference is None or self.value is None or self.vector_mm is not None:
            raise ValueError("scale requires only reference and a positive ratio value")
        elif self.value <= 0:
            raise ValueError("scale ratio must be positive")
        return self


GSD_TRANSFORM_MODELS: dict[str, type[BaseModel]] = {"catia_gsd_transform": GSDTransform}
GSD_TRANSFORM_MUTATIONS = set(GSD_TRANSFORM_MODELS)
