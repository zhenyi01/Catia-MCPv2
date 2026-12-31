"""R31 native simple blind Hole-on-face adapter."""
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
from catia_agent_mcpv2.backends.modifiers import face_references
from catia_agent_mcpv2.backends.parametric import array_output
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.part_design_hole_contracts import PART_DESIGN_HOLE_MODELS


def definition(feature: Any) -> dict[str, Any]:
    return {
        "center_mm": array_output(feature, "GetOrigin", 3),
        "diameter_mm": float(dynamic(feature.Diameter).Value),
        "depth_mm": float(dynamic(feature.BottomLimit).Dimension.Value),
        "hole_type": int(feature.Type),
        "bottom_type": int(feature.BottomType),
        "threading_mode": int(feature.ThreadingMode),
    }


def _resolve_face(backend: Any, body: Any, name: str) -> Any:
    matches = [reference for label, reference in face_references(backend, body) if label == name]
    if len(matches) != 1:
        raise PreMutationError(
            "Support identity must match one current MainBody face; re-enumerate catia_list_faces"
        )
    return matches[0]


def _close(actual: float, expected: float) -> bool:
    return math.isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-7)


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = PART_DESIGN_HOLE_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_hole_on_face"
    read = tool == "catia_get_hole_on_face"
    part = backend._active_part()
    previous: dict[str, Any] = {}
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("Hole-on-face is limited to the explicit MainBody")
        feature: Any = None if create else dynamic(unique_named(body.Shapes, args["name"]))
        if feature is not None and kind(feature) != "Hole":
            raise PreMutationError("Requested feature is not a native Part Design Hole")
        if read:
            return BackendResult(
                data={
                    "body_name": str(body.Name),
                    "name": str(feature.Name),
                    **definition(feature),
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                    "boundary": "support face is immutable and not exposed by the R31 Hole interface",
                },
                checks=["native_part_design_hole_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing a Hole")
        if create and any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Body")
        if int(body.Shapes.Count) == 0:
            raise PreMutationError("MainBody must contain a solid before Hole")
        support = _resolve_face(backend, body, args["support_face"]) if create else None
        if feature is not None:
            previous = definition(feature)
        volume_before = backend._body_volume_mm3_best_effort()
        if volume_before is None or not math.isfinite(volume_before) or volume_before <= 0:
            raise PreMutationError("MainBody must contain a measurable solid")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint = {
        "body_name": args["body_name"],
        "name": args["name"],
        "previous_definition": previous,
        "volume_before_mm3": volume_before,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        if create:
            part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
            feature = dynamic(
                part.ShapeFactory.AddNewHoleFromPoint(
                    *args["center_mm"], support, args["depth_mm"]
                )
            )
            feature.Name = args["name"]
            feature.Type = 0
            feature.BottomType = 0
            feature.ThreadingMode = 0
            dynamic(feature.Diameter).Value = args["diameter_mm"]
            checkpoint["created_feature"] = str(feature.Name)
        else:
            dynamic(feature.Diameter).Value = args["diameter_mm"]
            dynamic(feature.BottomLimit).Dimension.Value = args["depth_mm"]
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        checkpoint["observed_definition"] = observed
        if create and not all(
            _close(actual, expected)
            for actual, expected in zip(observed["center_mm"], args["center_mm"], strict=True)
        ):
            raise VerificationFailureError("Hole origin readback differs from request")
        if not _close(observed["diameter_mm"], args["diameter_mm"]) or not _close(
            observed["depth_mm"], args["depth_mm"]
        ):
            raise VerificationFailureError("Hole diameter/depth readback differs from request")
        if observed["hole_type"] != 0 or observed["bottom_type"] != 0:
            raise VerificationFailureError("Hole is not the requested simple blind mode")
        volume_after = backend._body_volume_mm3_best_effort()
        if volume_after is None or volume_after <= 0:
            raise VerificationFailureError("Hole produced no measurable solid")
        if create and volume_after >= volume_before:
            raise VerificationFailureError("Hole produced no positive material removal")
        if not create and math.isclose(
            volume_after, volume_before, rel_tol=1e-9, abs_tol=1e-7
        ):
            raise VerificationFailureError("Hole parameter edit produced no material change")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Hole is inactive or not up to date")
        input_support_face = None
        if create:
            assert support is not None
            input_support_face = str(support.DisplayName)
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                **observed,
                "input_support_face": input_support_face,
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "checkpoint": checkpoint,
            },
            checks=[
                "r31_add_new_hole_from_point_signature",
                "native_parameter_readback",
                "positive_material_removal",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Part Design Hole-on-face failed; inspect the retained feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
