"""Surface Offset distance and inversion; no hidden face suppression or precision claim."""
from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class OffsetLocation(Strict):
    geoset_name: Name
    name: Name


class OffsetSettings(Strict):
    distance_mm: float = Field(gt=0)
    reverse: bool = False


class CreateOffset(OffsetLocation):
    surface: ObjectRef
    settings: OffsetSettings


class SetOffset(OffsetLocation):
    surface: ObjectRef | None = None
    settings: OffsetSettings


OFFSET_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_surface_offset": CreateOffset,
    "catia_set_surface_offset": SetOffset,
    "catia_get_surface_offset": OffsetLocation,
}
OFFSET_MUTATIONS = {"catia_create_surface_offset", "catia_set_surface_offset"}
