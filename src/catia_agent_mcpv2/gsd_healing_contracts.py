"""Single-input GSD Healing operations; no freeze/keep-sharp list management."""
from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class Location(Strict):
    geoset_name: Name
    name: Name


class HealingInput(Location):
    body_to_heal: ObjectRef
    merging_distance_mm: float | None = Field(default=None, gt=0, le=100000)
    distance_objective_mm: float | None = Field(default=None, gt=0, le=100000)
    tangency_angle_deg: float | None = Field(default=None, ge=0, le=180)


GSD_HEALING_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_healing": HealingInput,
    "catia_get_healing": Location,
    "catia_set_healing": HealingInput,
}
GSD_HEALING_MUTATIONS = {name for name in GSD_HEALING_MODELS if not name.startswith("catia_get_")}
