"""Strict R31 advanced Drafting contracts."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict

Coordinate = Annotated[float, Field(ge=-1000000.0, le=1000000.0)]
Positive = Annotated[float, Field(gt=0.0, le=1000000.0)]


class DrawingTarget(Strict):
    sheet_name: Name
    view_name: Name


class CircularDetail(DrawingTarget):
    name: Name
    x: Coordinate
    y: Coordinate
    center_x: Coordinate
    center_y: Coordinate
    radius_mm: Positive
    scale: float = Field(gt=0.0, le=1000.0)


class BrokenView(DrawingTarget):
    break_x1: Coordinate
    break_y1: Coordinate
    break_x2: Coordinate
    break_y2: Coordinate
    gap_mm: Positive = 5.0
    orientation: Literal["horizontal", "vertical"] = "horizontal"


class DrawingGDT(DrawingTarget):
    leader_x: Coordinate
    leader_y: Coordinate
    text_x: Coordinate
    text_y: Coordinate
    symbol: int = Field(ge=0, le=255)
    text: str = Field(min_length=1, max_length=1024)


DRAFTING_ADVANCED_MODELS: dict[str, type[BaseModel]] = {
    "catia_drawing_create_detail_view": CircularDetail,
    "catia_drawing_create_broken_view": BrokenView,
    "catia_drawing_add_gdt": DrawingGDT,
}
DRAFTING_ADVANCED_MUTATIONS = set(DRAFTING_ADVANCED_MODELS)
