"""Strict R31 Part Design Scaling and Affinity contracts."""
from typing import Annotated

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict

Ratio = Annotated[float, Field(gt=0.0, le=1000.0)]


class TransformLocation(Strict):
    body_name: Name
    name: Name


class ScalingInput(TransformLocation):
    reference: ObjectRef
    factor: Ratio


class AffinityInput(TransformLocation):
    x_ratio: Ratio
    y_ratio: Ratio
    z_ratio: Ratio


PART_DESIGN_TRANSFORM_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_part_scaling": ScalingInput,
    "catia_get_part_scaling": TransformLocation,
    "catia_set_part_scaling": ScalingInput,
    "catia_create_part_affinity": AffinityInput,
    "catia_get_part_affinity": TransformLocation,
    "catia_set_part_affinity": AffinityInput,
}
PART_DESIGN_TRANSFORM_MUTATIONS = {
    name for name in PART_DESIGN_TRANSFORM_MODELS if not name.startswith("catia_get_")
}
