"""Planar constant-distance R31 GSD Parallel Curve contracts."""
from typing import Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict


class ParallelCurveLocation(Strict):
    geoset_name: Name
    name: Name


class ParallelCurveInput(ParallelCurveLocation):
    curve: ObjectRef
    support: ObjectRef
    distance_mm: float = Field(gt=0, le=100000)
    invert_direction: bool = False
    geodesic: Literal[False] = False
    distance_mode: Literal["constant"] = "constant"


GSD_PARALLEL_CURVE_MODELS: dict[str, type[BaseModel]] = {
    "catia_create_parallel_curve": ParallelCurveInput,
    "catia_get_parallel_curve": ParallelCurveLocation,
    "catia_set_parallel_curve": ParallelCurveInput,
}
GSD_PARALLEL_CURVE_MUTATIONS = {
    name for name in GSD_PARALLEL_CURVE_MODELS if not name.startswith("catia_get_")
}
