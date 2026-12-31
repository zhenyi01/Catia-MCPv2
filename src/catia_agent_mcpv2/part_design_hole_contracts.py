"""Strict R31 face-supported Hole contracts."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict, Vector
from catia_agent_mcpv2.part_design_face_contracts import BRepName

PositiveLength = Annotated[float, Field(gt=0.0, le=1000000.0)]


class HoleLocation(Strict):
    body_name: Name
    name: Name


class HoleOnFaceInput(HoleLocation):
    support_face: BRepName
    center_mm: Vector
    diameter_mm: PositiveLength
    depth_mm: PositiveLength
    mode: Literal["simple_blind"] = "simple_blind"


class HoleOnFaceSet(HoleLocation):
    diameter_mm: PositiveLength
    depth_mm: PositiveLength


PART_DESIGN_HOLE_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_hole_on_face": HoleOnFaceInput,
    "catia_get_hole_on_face": HoleLocation,
    "catia_set_hole_on_face": HoleOnFaceSet,
}
PART_DESIGN_HOLE_MUTATIONS = {
    name for name in PART_DESIGN_HOLE_MODELS if not name.startswith("catia_get_")
}
