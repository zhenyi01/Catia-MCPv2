"""Strict Join control contracts; do not alter the legacy snapshots."""

from __future__ import annotations

import json

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class JoinSettings(Strict):
    connex: bool
    manifold: bool
    simplify: bool
    tolerance_mm: float = Field(gt=0, allow_inf_nan=False)
    check_tangency: bool = False


class JoinLocation(Strict):
    geoset_name: Name
    name: Name


class CreateJoin(JoinLocation):
    elements: list[ObjectRef] = Field(min_length=2, max_length=100)
    settings: JoinSettings

    @model_validator(mode="after")
    def distinct(self) -> CreateJoin:
        keys = [json.dumps(e.model_dump(), sort_keys=True) for e in self.elements]
        if len(set(keys)) != len(keys):
            raise ValueError("Join inputs must be distinct references")
        return self


class SetJoin(JoinLocation):
    settings: JoinSettings


JOIN_MODELS: dict[str, type[BaseModel]] = {
    "catia_join_geometry": CreateJoin,
    "catia_set_join_settings": SetJoin,
    "catia_get_join_settings": JoinLocation,
}
JOIN_MUTATIONS = {"catia_join_geometry", "catia_set_join_settings"}
