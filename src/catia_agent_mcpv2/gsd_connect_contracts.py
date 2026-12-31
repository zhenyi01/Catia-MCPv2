"""Strict R31 GSD Connect Curve contracts."""
from typing import Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class ConnectLocation(Strict):
    geoset_name: Name
    name: Name


class ConnectInput(ConnectLocation):
    curve_1: ObjectRef
    point_1: ObjectRef
    curve_2: ObjectRef
    point_2: ObjectRef
    continuity_1: Literal["g0", "g1", "g2"] = "g1"
    continuity_2: Literal["g0", "g1", "g2"] = "g1"
    tension_1: float = Field(default=1.0, gt=0, le=1000)
    tension_2: float = Field(default=1.0, gt=0, le=1000)
    orientation_1: Literal[-1, 1] = 1
    orientation_2: Literal[-1, 1] = 1
    trim: bool = False


GSD_CONNECT_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_connect_curve": ConnectInput,
    "catia_get_connect_curve": ConnectLocation,
    "catia_set_connect_curve": ConnectInput,
}
GSD_CONNECT_MUTATIONS = {
    name for name in GSD_CONNECT_MODELS if not name.startswith("catia_get_")
}
