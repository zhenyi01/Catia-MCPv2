"""Strict R31 Part Design Thread contracts."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict
from catia_agent_mcpv2.part_design_face_contracts import BRepName

PositiveLength = Annotated[float, Field(gt=0.0, le=1000000.0)]


class ThreadLocation(Strict):
    body_name: Name
    name: Name


class ThreadInput(ThreadLocation):
    lateral_face: BRepName
    limit_face: BRepName
    diameter_mm: PositiveLength
    pitch_mm: PositiveLength
    depth_mm: PositiveLength
    handedness: Literal["right"] = "right"


class ThreadSet(ThreadLocation):
    diameter_mm: PositiveLength
    pitch_mm: PositiveLength
    depth_mm: PositiveLength


PART_DESIGN_THREAD_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_thread": ThreadInput,
    "catia_get_thread": ThreadLocation,
    "catia_set_thread": ThreadSet,
}
PART_DESIGN_THREAD_MUTATIONS = {
    name for name in PART_DESIGN_THREAD_MODELS if not name.startswith("catia_get_")
}
