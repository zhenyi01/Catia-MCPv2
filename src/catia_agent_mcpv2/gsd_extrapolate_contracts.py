"""Length-limited GSD extrapolate operations; no until/continuity broad claims."""
from typing import Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class Location(Strict):
    geoset_name: Name
    name: Name


class ExtrapolateInput(Location):
    boundary: ObjectRef
    surface: ObjectRef
    length_mm: float = Field(gt=0, le=100000)
    mode: Literal["length"] = "length"


GSD_EXTRAPOLATE_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_extrapolate": ExtrapolateInput,
    "catia_get_extrapolate": Location,
    "catia_set_extrapolate": ExtrapolateInput,
}
GSD_EXTRAPOLATE_MUTATIONS = {name for name in GSD_EXTRAPOLATE_MODELS if not name.startswith("catia_get_")}
