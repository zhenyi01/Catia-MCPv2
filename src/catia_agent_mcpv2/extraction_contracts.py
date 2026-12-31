"""Single-element extraction and complete surface boundaries; no propagation guesses."""
from typing import Literal

from pydantic import BaseModel

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class Location(Strict):
    geoset_name: Name
    name: Name


class ExtractInput(Location):
    element: ObjectRef
    propagation: Literal["none"] = "none"


class BoundaryInput(Location):
    surface: ObjectRef
    mode: Literal["complete_surface"] = "complete_surface"


EXTRACTION_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_extract": ExtractInput,
    "catia_get_extract": Location,
    "catia_set_extract": ExtractInput,
    "catia_create_boundary": BoundaryInput,
    "catia_get_boundary": Location,
    "catia_set_boundary": BoundaryInput,
}
EXTRACTION_MUTATIONS = {name for name in EXTRACTION_MODELS if not name.startswith("catia_get_")}
