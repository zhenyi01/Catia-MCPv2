"""Strict R31 Part Design face-operation contracts."""
from typing import Annotated

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict

PositiveLength = Annotated[float, Field(gt=0.0, le=1000000.0)]
BRepName = Annotated[str, Field(min_length=1, max_length=16384)]


class FaceFeatureLocation(Strict):
    body_name: Name
    name: Name


class FaceFilletInput(FaceFeatureLocation):
    first_face: BRepName
    second_face: BRepName
    radius_mm: PositiveLength


class FaceFilletSet(FaceFeatureLocation):
    radius_mm: PositiveLength


class TritangentFilletInput(FaceFeatureLocation):
    first_face: BRepName
    second_face: BRepName
    face_to_remove: BRepName


class RemoveFaceInput(FaceFeatureLocation):
    face_to_remove: BRepName


class VariableFilletSet(FaceFeatureLocation):
    first_radius_mm: PositiveLength
    second_radius_mm: PositiveLength


class VariableFilletInput(VariableFilletSet):
    """One convex edge, linear variation, native endpoint order, minimal propagation."""

    edge: BRepName


PART_DESIGN_FACE_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_face_fillet": FaceFilletInput,
    "catia_get_face_fillet": FaceFeatureLocation,
    "catia_set_face_fillet": FaceFilletSet,
    "catia_create_tritangent_fillet": TritangentFilletInput,
    "catia_create_remove_face": RemoveFaceInput,
    "catia_create_variable_fillet": VariableFilletInput,
    "catia_get_variable_fillet": FaceFeatureLocation,
    "catia_set_variable_fillet": VariableFilletSet,
}
PART_DESIGN_FACE_MUTATIONS = {
    name for name in PART_DESIGN_FACE_MODELS if not name.startswith("catia_get_")
}
