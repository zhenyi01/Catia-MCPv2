"""Strict contracts for bounded drawing and multi-document operations."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class DrawingTable(StrictArgs):
    sheet_name: str = Field(min_length=1, max_length=256)
    view_name: str = Field(min_length=1, max_length=256)
    name: str = Field(min_length=1, max_length=256)
    cells: list[list[str]] = Field(min_length=1, max_length=200)
    x_mm: float = 20.0
    y_mm: float = 20.0
    row_height_mm: float = Field(default=8.0, gt=0, le=200)
    column_width_mm: float = Field(default=30.0, gt=0, le=500)

    @model_validator(mode="after")
    def rectangular_cells(self) -> DrawingTable:
        width = len(self.cells[0])
        if width < 1 or width > 50:
            raise ValueError("cells must contain between 1 and 50 columns")
        if any(len(row) != width for row in self.cells):
            raise ValueError("cells must form a rectangular matrix")
        if any("\x00" in value or len(value) > 2000 for row in self.cells for value in row):
            raise ValueError("cell text must be at most 2000 characters and contain no NUL")
        return self


class DrawingCheck(StrictArgs):
    sheet_name: str | None = Field(default=None, min_length=1, max_length=256)


class ExportAllOpen(StrictArgs):
    directory: str = Field(min_length=1, max_length=1024)
    format: Literal["step", "iges", "stl", "pdf", "dwg", "dxf"] = "step"
    document_names: list[str] = Field(min_length=1, max_length=100)
    overwrite: bool = False

    @model_validator(mode="after")
    def unique_documents(self) -> ExportAllOpen:
        folded = [name.casefold() for name in self.document_names]
        if len(folded) != len(set(folded)):
            raise ValueError("document_names must be unique")
        return self


DOCUMENT_CLOSURE_MODELS: dict[str, type[BaseModel]] = {
    "catia_drawing_create_table": DrawingTable,
    "catia_drawing_check": DrawingCheck,
    "catia_export_all_open": ExportAllOpen,
}

DOCUMENT_CLOSURE_MUTATIONS = frozenset({
    "catia_drawing_create_table",
    "catia_export_all_open",
})
