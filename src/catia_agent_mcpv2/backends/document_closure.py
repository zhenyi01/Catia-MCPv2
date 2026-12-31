"""Native implementations for bounded drawing and multi-document operations."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic
from catia_agent_mcpv2.backends.module_ops import items
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.document_closure_contracts import DOCUMENT_CLOSURE_MODELS


def _drawing(backend: Any) -> Any:
    document = backend._active_document()
    if backend._document_kind(document) != "Drawing":
        raise UnsupportedCapabilityError("Requires an active CATDrawing")
    return document


def _drawing_check(backend: Any, sheet_name: str | None) -> BackendResult:
    document = _drawing(backend)
    sheets = [dynamic(unique_named(document.Sheets, sheet_name))] if sheet_name else [dynamic(x) for x in items(document.Sheets)]
    rows: list[dict[str, Any]] = []
    for sheet in sheets:
        views: list[dict[str, Any]] = []
        for view in items(sheet.Views):
            view = dynamic(view)
            views.append({
                "name": str(view.Name),
                "texts": int(view.Texts.Count),
                "dimensions": int(view.Dimensions.Count),
                "tables": int(view.Tables.Count),
                "geometry": int(view.GeometricElements.Count),
                "scale": float(view.Scale),
            })
        rows.append({"name": str(sheet.Name), "scale": float(sheet.Scale), "views": views})
    return BackendResult(data={"sheets": rows}, checks=["bounded_drawing_structure_read"])


def _create_table(backend: Any, args: dict[str, Any]) -> BackendResult:
    document = _drawing(backend)
    sheet = dynamic(unique_named(document.Sheets, args["sheet_name"]))
    view = dynamic(unique_named(sheet.Views, args["view_name"]))
    tables = dynamic(view.Tables)
    if any(str(table.Name) == args["name"] for table in items(tables)):
        raise PreMutationError(f"Drawing table already exists: {args['name']}")
    rows = len(args["cells"])
    columns = len(args["cells"][0])
    before = int(tables.Count)
    table: Any | None = None
    try:
        table = dynamic(tables.Add(
            float(args["x_mm"]),
            float(args["y_mm"]),
            rows,
            columns,
            float(args["row_height_mm"]),
            float(args["column_width_mm"]),
        ))
        table.Name = args["name"]
        for row_index, row in enumerate(args["cells"], start=1):
            for column_index, value in enumerate(row, start=1):
                table.SetCellString(row_index, column_index, value)
        sheet.Update()
        if int(tables.Count) != before + 1:
            raise VerificationFailureError("CATIA did not add exactly one DrawingTable")
        readback = [
            [str(table.GetCellString(row, column)) for column in range(1, columns + 1)]
            for row in range(1, rows + 1)
        ]
        if readback != args["cells"]:
            raise VerificationFailureError("Drawing table cell readback differs")
    except Exception as exc:
        raise PartialMutationError(
            "Drawing table creation failed",
            {"sheet": args["sheet_name"], "view": args["view_name"], "name": args["name"], "created": table is not None},
        ) from exc
    return BackendResult(
        data={"name": str(table.Name), "rows": rows, "columns": columns, "cells": readback},
        checks=["drawing_table_count", "drawing_table_cell_readback"],
    )


def _export_all(backend: Any, args: dict[str, Any]) -> BackendResult:
    directory = Path(args["directory"])
    key = args["format"]
    specs = {
        "step": ({"Part", "Product"}, ".stp", "stp"),
        "iges": ({"Part", "Product"}, ".igs", "igs"),
        "stl": ({"Part"}, ".stl", "stl"),
        "pdf": ({"Drawing"}, ".pdf", "pdf"),
        "dwg": ({"Drawing"}, ".dwg", "dwg"),
        "dxf": ({"Drawing"}, ".dxf", "dxf"),
    }
    kinds, suffix, native = specs[key]
    candidates: list[tuple[Any, Path]] = []
    skipped: list[dict[str, str]] = []
    seen: set[str] = set()
    for requested_name in args["document_names"]:
        document = dynamic(unique_named(backend.app.Documents, requested_name))
        name = str(document.Name)
        kind = backend._document_kind(document)
        if kind not in kinds:
            skipped.append({"document": name, "reason": f"{kind} is not supported for {key}"})
            continue
        stem = Path(name).stem or "document"
        target = directory / f"{stem}{suffix}"
        folded = str(target).casefold()
        if folded in seen:
            raise PreMutationError(f"Open documents resolve to the same export path: {target}")
        seen.add(folded)
        if target.exists() and not args.get("_overwrite_allowed", False):
            raise PreMutationError(f"Export target exists and overwrite is disabled: {target}")
        candidates.append((document, target))
    exported: list[dict[str, Any]] = []
    for document, target in candidates:
        temporary = target.with_name(f".{target.stem}.{uuid4().hex}.tmp{target.suffix}")
        try:
            document.ExportData(str(temporary), native)
            if not temporary.is_file() or temporary.stat().st_size == 0:
                raise VerificationFailureError("CATIA export did not create a non-empty file")
            os.replace(temporary, target)
            exported.append({"document": str(document.Name), "path": str(target), "bytes": target.stat().st_size})
        except Exception as exc:
            temporary.unlink(missing_ok=True)
            raise PartialMutationError(
                "Batch export stopped after a document failed",
                {"format": key, "completed": exported, "failed_document": str(document.Name)},
            ) from exc
    return BackendResult(data={"format": key, "exported": exported, "skipped": skipped}, checks=["atomic_non_empty_exports"])


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    if tool not in DOCUMENT_CLOSURE_MODELS:
        raise UnsupportedCapabilityError("Unknown document closure operation")
    internal = dict(raw)
    overwrite_allowed = bool(internal.pop("_overwrite_allowed", False))
    args = DOCUMENT_CLOSURE_MODELS[tool].model_validate(internal).model_dump(exclude_none=True)
    if tool == "catia_drawing_create_table":
        return _create_table(backend, args)
    if tool == "catia_drawing_check":
        return _drawing_check(backend, args.get("sheet_name"))
    if tool == "catia_export_all_open":
        args["_overwrite_allowed"] = overwrite_allowed
        return _export_all(backend, args)
    raise UnsupportedCapabilityError("Document closure operation is not implemented")
