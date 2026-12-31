"""Exact-path feature administration and graphic-property contracts."""
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

from catia_agent_mcpv2.datum_contracts import Name, PathStep, Strict

Channel = Annotated[int, Field(ge=0, le=255)]


class FeaturePath(Strict):
    path: list[PathStep] = Field(min_length=2, max_length=20)
    expected_type: Name | None = None

    @model_validator(mode="after")
    def feature_only(self) -> "FeaturePath":
        if self.path[-1].collection not in {"Shapes", "HybridShapes", "Sketches", "AxisSystems"}:
            raise ValueError("final path step must identify a feature, sketch, or axis system")
        return self


class DeleteFeature(Strict):
    target: FeaturePath


class GraphicProperties(Strict):
    target: FeaturePath
    color_rgb: tuple[Channel, Channel, Channel] | None = None
    opacity: int | None = Field(default=None, ge=0, le=255)
    line_width: int | None = Field(default=None, ge=1, le=63)
    layer: int | None = Field(default=None, ge=0, le=999)
    hidden: bool | None = None

    @model_validator(mode="after")
    def require_property(self) -> "GraphicProperties":
        if all(value is None for value in (self.color_rgb, self.opacity, self.line_width, self.layer, self.hidden)):
            raise ValueError("at least one graphic property is required")
        return self


ADMIN_MODELS: dict[str, type[BaseModel]] = {
    "catia_delete_feature": DeleteFeature,
    "catia_set_graphic_properties": GraphicProperties,
}
ADMIN_MUTATIONS = frozenset(ADMIN_MODELS)
