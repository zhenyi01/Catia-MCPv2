"""Construction-line and bounded 3D-to-sketch projection contracts."""
from pydantic import BaseModel, model_validator

from catia_agent_mcpv2.datum_contracts import Name, ObjectRef, Strict

SUPPORTED_PROJECTION_TYPES = frozenset({
    "HybridShapePointCoord",
    "HybridShapeLinePtPt",
    "HybridShapeLineExplicit",
})


class ConstructionLine(Strict):
    sketch_name: Name
    x1_mm: float
    y1_mm: float
    x2_mm: float
    y2_mm: float
    name: Name | None = None

    @model_validator(mode="after")
    def nonzero(self) -> "ConstructionLine":
        if abs(self.x2_mm - self.x1_mm) + abs(self.y2_mm - self.y1_mm) < 1e-12:
            raise ValueError("construction line endpoints must differ")
        return self


class ProjectToSketch(Strict):
    sketch_name: Name
    source: ObjectRef
    name: Name | None = None

    @model_validator(mode="after")
    def simple_path_source(self) -> "ProjectToSketch":
        if self.source.kind != "path" or self.source.expected_type not in SUPPORTED_PROJECTION_TYPES:
            raise ValueError("projection source must be an exact path to a certified simple point or line type")
        return self


SKETCH_PROJECTION_MODELS: dict[str, type[BaseModel]] = {
    "catia_sketch_construction_line": ConstructionLine,
    "catia_project_to_sketch": ProjectToSketch,
}
SKETCH_PROJECTION_MUTATIONS = frozenset(SKETCH_PROJECTION_MODELS)
