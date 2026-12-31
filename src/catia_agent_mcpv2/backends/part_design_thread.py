"""R31 native Part Design Thread adapter."""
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
from catia_agent_mcpv2.backends.datums import dynamic, kind
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.modifiers import face_references
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.part_design_thread_contracts import PART_DESIGN_THREAD_MODELS


def definition(feature: Any) -> dict[str, Any]:
    return {
        "lateral_face": display(get_object(feature, "LateralFaceElement")),
        "limit_face": display(get_object(feature, "LimitFaceElement")),
        "diameter_mm": float(feature.Diameter),
        "pitch_mm": float(feature.Pitch),
        "depth_mm": float(feature.Depth),
        "side": int(feature.Side),
    }


def _resolve_face(backend: Any, body: Any, name: str) -> Any:
    matches = [reference for label, reference in face_references(backend, body) if label == name]
    if len(matches) != 1:
        raise PreMutationError(
            "Thread face identity must match one current MainBody face; re-enumerate catia_list_faces"
        )
    return matches[0]


def _close(actual: float, expected: float) -> bool:
    return math.isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-7)


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = PART_DESIGN_THREAD_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_thread"
    read = tool == "catia_get_thread"
    part = backend._active_part()
    previous: dict[str, Any] = {}
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("Thread is limited to the explicit MainBody")
        feature: Any = None if create else dynamic(unique_named(body.Shapes, args["name"]))
        if feature is not None and kind(feature) != "Thread":
            raise PreMutationError("Requested feature is not a native Part Design Thread")
        if read:
            return BackendResult(
                data={
                    "body_name": str(body.Name),
                    "name": str(feature.Name),
                    **definition(feature),
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                    "boundary": "native thread definition; no modeled helical tooth geometry",
                },
                checks=["native_part_design_thread_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing a Thread")
        if create and any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Body")
        if int(body.Shapes.Count) == 0:
            raise PreMutationError("MainBody must contain a solid before Thread")
        lateral = _resolve_face(backend, body, args["lateral_face"]) if create else None
        limit = _resolve_face(backend, body, args["limit_face"]) if create else None
        if create and display(lateral) == display(limit):
            raise PreMutationError("Thread requires distinct lateral and limit faces")
        if feature is not None:
            previous = definition(feature)
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint = {
        "body_name": args["body_name"],
        "name": args["name"],
        "previous_definition": previous,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        if create:
            part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
            feature = dynamic(part.ShapeFactory.AddNewThreadWithRef(lateral, limit))
            feature.Name = args["name"]
            checkpoint["created_feature"] = str(feature.Name)
        feature.Diameter = args["diameter_mm"]
        feature.Pitch = args["pitch_mm"]
        feature.Depth = args["depth_mm"]
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        checkpoint["observed_definition"] = observed
        if not all(
            _close(observed[key], args[key])
            for key in ("diameter_mm", "pitch_mm", "depth_mm")
        ):
            raise VerificationFailureError("Thread parameter readback differs from request")
        if create and (
            not observed["lateral_face"]
            or not observed["limit_face"]
            or observed["lateral_face"] == observed["limit_face"]
        ):
            raise VerificationFailureError("Thread support readback is incomplete")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Thread is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                **observed,
                "input_faces": [display(lateral), display(limit)] if create else None,
                "checkpoint": checkpoint,
                "boundary": "native thread definition; STEP remains nominal cylinder",
            },
            checks=[
                "r31_add_new_thread_with_ref_signature",
                "native_definition_readback",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Part Design Thread failed; inspect the retained feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
