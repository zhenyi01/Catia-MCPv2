"""Typed Drafting profile tools with explicit mutation context."""

from __future__ import annotations

from typing import Any, Literal

from catia_agent_mcpv2.contracts import CommandMeta
from catia_agent_mcpv2.service import dispatch_canonical


def catia_new_drawing(name: str, meta: CommandMeta) -> dict[str, Any]:
    """Create a new CATDrawing; never reuses or mutates the protected active Part."""
    return dispatch_canonical("catia_new_drawing", {"name": name}, meta)


def catia_drawing_add_sheet(
    name: str,
    meta: CommandMeta,
    scale: float = 1.0,
    orientation: Literal["portrait", "landscape"] = "landscape",
) -> dict[str, Any]:
    """Add and activate a drawing sheet."""
    return dispatch_canonical(
        "catia_drawing_add_sheet",
        {"name": name, "scale": scale, "orientation": orientation},
        meta,
    )


def catia_drawing_add_generative_view(
    source_file: str,
    name: str,
    orientation: Literal["front", "top", "right", "isometric"],
    meta: CommandMeta,
    sheet_name: str | None = None,
    x: float = 100.0,
    y: float = 100.0,
    scale: float = 1.0,
) -> dict[str, Any]:
    """Create an independently oriented generative view from an allowed CATPart or CATProduct."""
    return dispatch_canonical(
        "catia_drawing_add_generative_view",
        {
            "source_file": source_file,
            "name": name,
            "orientation": orientation,
            "sheet_name": sheet_name,
            "x": x,
            "y": y,
            "scale": scale,
        },
        meta,
    )


def catia_drawing_add_section_view(
    parent_view: str,
    profile_points: list[list[float]],
    name: str,
    meta: CommandMeta,
    sheet_name: str | None = None,
    x: float = 200.0,
    y: float = 100.0,
    side: int = 0,
) -> dict[str, Any]:
    """Create a native section view from a 2D cutting profile."""
    return dispatch_canonical(
        "catia_drawing_add_section_view",
        {
            "parent_view": parent_view,
            "profile_points": profile_points,
            "name": name,
            "sheet_name": sheet_name,
            "x": x,
            "y": y,
            "side": side,
        },
        meta,
    )


def catia_drawing_add_dimension(
    view_name: str,
    point1: list[float],
    point2: list[float],
    meta: CommandMeta,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    """Add a native linear DrawingDimension between two 2D points."""
    return dispatch_canonical(
        "catia_drawing_add_dimension",
        {"view_name": view_name, "point1": point1, "point2": point2, "sheet_name": sheet_name},
        meta,
    )


def catia_drawing_add_annotation(
    view_name: str,
    text: str,
    meta: CommandMeta,
    sheet_name: str | None = None,
    x: float = 0.0,
    y: float = 0.0,
) -> dict[str, Any]:
    """Add editable native drawing text to a view."""
    return dispatch_canonical(
        "catia_drawing_add_annotation",
        {"view_name": view_name, "text": text, "sheet_name": sheet_name, "x": x, "y": y},
        meta,
    )


def catia_drawing_export(
    file_path: str,
    format: Literal["pdf", "dwg"],
    meta: CommandMeta,
    sheet_name: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Export the active Drawing to PDF or DWG through a same-directory temporary file."""
    return dispatch_canonical(
        "catia_drawing_export",
        {"file_path": file_path, "format": format, "sheet_name": sheet_name, "overwrite": overwrite},
        meta,
    )


DRAWING_WRAPPERS = [
    catia_new_drawing,
    catia_drawing_add_sheet,
    catia_drawing_add_generative_view,
    catia_drawing_add_section_view,
    catia_drawing_add_dimension,
    catia_drawing_add_annotation,
    catia_drawing_export,
]
