"""R31 native advanced Drafting adapter."""
from __future__ import annotations

from typing import Any

import pythoncom

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind
from catia_agent_mcpv2.drafting_advanced_contracts import DRAFTING_ADVANCED_MODELS
from catia_agent_mcpv2.error_text import public_error


def _unique_view(backend: Any, sheet_name: str, view_name: str) -> tuple[Any, Any]:
    sheet = dynamic(backend._drawing_sheet(sheet_name))
    matches = [
        dynamic(sheet.Views.Item(index))
        for index in range(1, int(sheet.Views.Count) + 1)
        if str(sheet.Views.Item(index).Name) == view_name
    ]
    if len(matches) != 1:
        raise PreMutationError("Drawing view must match exactly once on the requested sheet")
    return sheet, matches[0]


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = DRAFTING_ADVANCED_MODELS[tool].model_validate(raw).model_dump()
    try:
        drawing = dynamic(backend._active_drawing())
        sheet, view = _unique_view(backend, args["sheet_name"], args["view_name"])
        if tool == "catia_drawing_create_detail_view" and any(
            str(sheet.Views.Item(index).Name) == args["name"]
            for index in range(1, int(sheet.Views.Count) + 1)
        ):
            raise PreMutationError("Detail view name already exists on the requested sheet")
        behavior = dynamic(view.GenerativeBehavior)
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc

    checkpoint = {
        "sheet_name": args["sheet_name"],
        "view_name": args["view_name"],
        "tool": tool,
        "persistent_file_checkpoint": False,
    }
    try:
        if tool == "catia_drawing_create_detail_view":
            before = int(sheet.Views.Count)
            created = dynamic(sheet.Views.Add(args["name"]))
            checkpoint["created_view"] = str(created.Name)
            created.x = args["x"]
            created.y = args["y"]
            created.Scale = args["scale"]
            created_behavior = dynamic(created.GenerativeBehavior)
            created_behavior.DefineCircularDetailView(
                args["center_x"], args["center_y"], args["radius_mm"], behavior
            )
            created_behavior.Update()
            sheet.Update()
            if int(sheet.Views.Count) != before + 1 or kind(created) != "DrawingView":
                raise VerificationFailureError("CATIA did not create one native DrawingView")
            if not (
                abs(float(created.x) - args["x"]) < 1e-7
                and abs(float(created.y) - args["y"]) < 1e-7
                and abs(float(created.Scale) - args["scale"]) < 1e-9
            ):
                raise VerificationFailureError("Detail view position or scale readback differs")
            data = {
                "sheet_name": str(sheet.Name),
                "parent_view_name": str(view.Name),
                "name": str(created.Name),
                "x": float(created.x),
                "y": float(created.y),
                "scale": float(created.Scale),
                "radius_mm": args["radius_mm"],
                "checkpoint": checkpoint,
            }
            checks = [
                "r31_define_circular_detail_view_signature",
                "native_drawing_view_created",
                "position_scale_readback",
                "drawing_sheet_updated",
            ]
        elif tool == "catia_drawing_create_broken_view":
            first_line = [
                args["break_x1"],
                args["break_y1"],
                args["break_x2"],
                args["break_y2"],
            ]
            if args["orientation"] == "horizontal":
                second_line = [
                    args["break_x1"] + args["gap_mm"],
                    args["break_y1"],
                    args["break_x2"] + args["gap_mm"],
                    args["break_y2"],
                ]
                direction = (1.0, 0.0)
            else:
                second_line = [
                    args["break_x1"],
                    args["break_y1"] + args["gap_mm"],
                    args["break_x2"],
                    args["break_y2"] + args["gap_mm"],
                ]
                direction = (0.0, 1.0)
            lines = first_line + second_line
            behavior.DefineBrokenView(lines, *direction)
            behavior.Update()
            sheet.Update()
            data = {
                "sheet_name": str(sheet.Name),
                "view_name": str(view.Name),
                "break_extremities": lines,
                "gap_mm": args["gap_mm"],
                "orientation": args["orientation"],
                "checkpoint": checkpoint,
                "boundary": "R31 COM does not expose a stable broken-view definition readback",
            }
            checks = [
                "r31_define_broken_view_signature",
                "generative_behavior_update_succeeded",
                "drawing_sheet_updated",
            ]
        else:
            gdts = dynamic(view.GDTs)
            before = int(gdts.Count)
            gdt = dynamic(
                gdts.Add(
                    args["leader_x"],
                    args["leader_y"],
                    args["text_x"],
                    args["text_y"],
                    args["symbol"],
                    args["text"],
                )
            )
            after = int(gdts.Count)
            if after != before + 1 or kind(gdt) != "DrawingGDT":
                raise VerificationFailureError("CATIA did not create one native DrawingGDT")
            if int(gdt.GetToleranceType(1)) != args["symbol"]:
                raise VerificationFailureError("DrawingGDT symbol readback differs from request")
            drawing.Update()
            data = {
                "sheet_name": str(sheet.Name),
                "view_name": str(view.Name),
                "name": str(gdt.Name),
                "symbol": int(gdt.GetToleranceType(1)),
                "row_count": int(gdt.RowNumber),
                "count": after,
                "checkpoint": checkpoint,
            }
            checks = [
                "r31_drawing_gdts_add_signature",
                "native_drawing_gdt_created",
                "symbol_readback",
            ]
        backend._refresh()
        return BackendResult(data=data, checks=checks)
    except Exception as exc:
        raise PartialMutationError(
            "Advanced Drafting mutation failed; inspect the retained drawing before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
