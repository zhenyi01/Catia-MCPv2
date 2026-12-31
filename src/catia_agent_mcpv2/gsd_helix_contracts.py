"""Constant-pitch, zero-taper R31 GSD Helix contracts."""
from typing import Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class HelixLocation(Strict):
    geoset_name: Name
    name: Name


class HelixInput(HelixLocation):
    axis: ObjectRef
    starting_point: ObjectRef
    pitch_mm: float = Field(gt=0, le=100000)
    height_mm: float = Field(gt=0, le=1000000)
    clockwise: bool = False
    invert_axis: bool = False
    starting_angle_deg: float = Field(default=0.0, ge=-360, le=360)
    taper_angle_deg: Literal[0] = 0
    pitch_mode: Literal["constant"] = "constant"


GSD_HELIX_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_helix": HelixInput,
    "catia_get_helix": HelixLocation,
    "catia_set_helix": HelixInput,
}
GSD_HELIX_MUTATIONS = {name for name in GSD_HELIX_MODELS if not name.startswith("catia_get_")}
