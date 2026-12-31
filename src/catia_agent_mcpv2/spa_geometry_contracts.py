"""Strict SPA geometric interrogation contracts."""
from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import ObjectRef, Strict


class FacePlane(Strict):
    brep_name: str = Field(min_length=1, max_length=16384)


class SurfaceQuality(Strict):
    elements: list[ObjectRef] = Field(min_length=1, max_length=50)
    gap_pairs: list[tuple[int, int]] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def pair_indices(self) -> SurfaceQuality:
        normalized = []
        for first, second in self.gap_pairs:
            if first == second or min(first, second) < 1 or max(first, second) > len(self.elements):
                raise ValueError("gap pair indices must identify two distinct elements")
            normalized.append(tuple(sorted((first, second))))
        if len(set(normalized)) != len(normalized):
            raise ValueError("gap pairs must be unique")
        return self


SPA_GEOMETRY_MODELS: dict[str, type[BaseModel]] = {
    "catia_face_plane": FacePlane,
    "catia_check_surface_quality": SurfaceQuality,
}
