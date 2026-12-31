"""Strict R31 Part Design Split contracts."""
from pydantic import BaseModel

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class SplitLocation(Strict):
    body_name: Name
    name: Name


class SplitInput(SplitLocation):
    cutting_element: ObjectRef
    keep_positive_side: bool = True


PART_DESIGN_SPLIT_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_split_body": SplitInput,
    "catia_get_split_body": SplitLocation,
    "catia_set_split_body": SplitInput,
}
PART_DESIGN_SPLIT_MUTATIONS = {
    name for name in PART_DESIGN_SPLIT_MODELS if not name.startswith("catia_get_")
}
