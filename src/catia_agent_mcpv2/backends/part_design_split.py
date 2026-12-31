"""R31 native Part Design Split adapter."""
from __future__ import annotations

import math
from typing import Any

import pythoncom

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind, resolve
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.parametric import get_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object, put_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.part_design_split_contracts import PART_DESIGN_SPLIT_MODELS


def definition(feature: Any) -> dict[str, Any]:
    return {
        "cutting_element": display(get_object(feature, "Surface")),
        "keep_positive_side": bool(get_scalar(feature, "SplittingSide")),
    }


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = PART_DESIGN_SPLIT_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_split_body"
    read = tool == "catia_get_split_body"
    part = backend._active_part()
    before_definition: dict[str, Any] = {}
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("Part Design Split is limited to the explicit MainBody")
        feature: Any = None if create else dynamic(unique_named(body.Shapes, args["name"]))
        if feature is not None and kind(feature) != "Split":
            raise PreMutationError("Requested feature is not a native Part Design Split")
        if read:
            return BackendResult(
                data={
                    "body_name": str(body.Name),
                    "name": str(feature.Name),
                    **definition(feature),
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                },
                checks=["native_part_design_split_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing a Split")
        if create and any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Body")
        if feature is not None:
            before_definition = definition(feature)
        cutter_ref, cutter_description = resolve(backend, args["cutting_element"])
        volume_before = backend._body_volume_mm3_best_effort()
        if volume_before is None or not math.isfinite(volume_before) or volume_before <= 0:
            raise PreMutationError("MainBody must contain a measurable solid before Split")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc

    checkpoint = {
        "body_name": args["body_name"],
        "name": args["name"],
        "previous_definition": before_definition,
        "volume_before_mm3": volume_before,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        if create:
            part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
            feature = dynamic(
                part.ShapeFactory.AddNewSplit(cutter_ref, 1 if args["keep_positive_side"] else 0)
            )
            feature.Name = args["name"]
            checkpoint["created_feature"] = str(feature.Name)
        else:
            put_object(feature, "Surface", cutter_ref)
            feature.SplittingSide = 1 if args["keep_positive_side"] else 0
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        if observed["cutting_element"] != display(cutter_ref):
            raise VerificationFailureError("Split cutting element readback differs from request")
        if observed["keep_positive_side"] != args["keep_positive_side"]:
            raise VerificationFailureError("Split side readback differs from request")
        volume_after = backend._body_volume_mm3_best_effort()
        if volume_after is None or not math.isfinite(volume_after) or volume_after <= 0:
            raise VerificationFailureError("Split produced no measurable solid")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Split is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                **observed,
                "input": cutter_description,
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "checkpoint": checkpoint,
            },
            checks=["r31_add_new_split_signature", "native_definition_readback",
                    "positive_material_volume", "native_feature_updated"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Part Design Split failed; inspect the retained feature before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
