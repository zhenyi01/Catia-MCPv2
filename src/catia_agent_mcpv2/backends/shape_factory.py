"""Documented Sketch-based ShapeFactory methods; execute only on the existing STA worker."""
from __future__ import annotations

import math
from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.shape_factory_tools import MUTATIONS, STATUS_TOOL


def unique_named(collection: Any, name: str) -> Any:
    matches = []
    for index in range(1, bounded_count(collection) + 1):
        item = collection.Item(index)
        if str(item.Name) == name:
            matches.append(item)
    if len(matches) != 1:
        raise VerificationFailureError(f"Expected one exact name {name!r}; found {len(matches)}. No search fallback.")
    return matches[0]


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    try:
        part = backend._active_part()
        body = unique_named(part.Bodies, args["body_name"])
        if tool == STATUS_TOOL:
            feature = unique_named(body.Shapes, args["feature_name"])
            return BackendResult(data={"body_name": str(body.Name), "feature_name": str(feature.Name),
                "is_up_to_date": bool(part.IsUpToDate(feature)), "is_inactive": bool(part.IsInactive(feature)),
                "geometric_compliance_verified": False}, checks=["exact_body_shape", "native_part_status_read"])
        if tool not in MUTATIONS:
            raise UnsupportedCapabilityError(f"Unknown ShapeFactory tool: {tool}")
        if backend.current_sketch is not None:
            raise VerificationFailureError("Close the active sketch edit session before creating a feature")
        if str(part.MainBody.Name) != args["body_name"]:
            raise UnsupportedCapabilityError("Experimental solid sweeps are restricted to explicit MainBody")
        selected = getattr(backend, "concept_working_body", None)
        if selected and selected[0] == backend._document_id() and selected[1] != args["body_name"]:
            raise VerificationFailureError("Concept working body differs from requested MainBody; refusing ambiguous measurement")
        count = bounded_count(body.Shapes)
        if any(str(body.Shapes.Item(i).Name) == args["name"] for i in range(1, count + 1)):
            raise ValueError("Feature name already exists in target body")
        profile = unique_named(body.Sketches, args["profile_sketch"])
        center = unique_named(body.Sketches, args["center_sketch"]) if tool != "catia_stiffener" else None
        before = backend._body_volume_mm3_best_effort() if count else 0.0
        if before is None or not math.isfinite(before) or before < 0:
            raise VerificationFailureError("Cannot measure the existing body; nothing was modified")
        if tool in {"catia_slot", "catia_stiffener"} and before <= 0:
            raise VerificationFailureError("Slot/Stiffener requires an existing solid")
    except (ValueError, VerificationFailureError) as exc:
        raise PreMutationError(str(exc)) from exc
    previous = part.InWorkObject
    checkpoint = {"body_name": args["body_name"], "requested_feature_name": args["name"],
                  "shape_count_before": count, "volume_before_mm3": before,
                  "persistent_file_checkpoint": False}
    try:
        part.InWorkObject = body.Shapes.Item(count) if count else body
        factory = part.ShapeFactory
        if tool == "catia_rib":
            feature = factory.AddNewRib(profile, center)
        elif tool == "catia_slot":
            feature = factory.AddNewSlot(profile, center)
        else:
            feature = factory.AddNewStiffener(profile)
        feature.Name = args["name"]
        checkpoint["created_feature_name"] = str(feature.Name)
        if tool == "catia_stiffener":
            feature.IsFromTop = False
            feature.IsSymmetric = args["symmetric"]
            # R31 From Side exposes total width even in symmetric mode.
            # The historical CAA half-width wording produced half-sized solids;
            # verify_p1_shape_factory and independent STEP prove this mapping.
            native_thickness = args["thickness_mm"]
            feature.Thickness.Value = native_thickness
            if bool(feature.IsFromTop) or bool(feature.IsSymmetric) != args["symmetric"] or not math.isclose(
                    float(feature.Thickness.Value), native_thickness, rel_tol=1e-9, abs_tol=1e-9):
                raise VerificationFailureError("Stiffener property readback mismatch")
        part.InWorkObject = feature
        part.UpdateObject(feature)
        if tool == "catia_stiffener" and (bool(feature.IsFromTop) or bool(feature.IsSymmetric) != args["symmetric"] or not math.isclose(
                float(feature.Thickness.Value), args["thickness_mm"], rel_tol=1e-9, abs_tol=1e-9)):
            raise VerificationFailureError("Updated Stiffener property readback mismatch")
        after = backend._body_volume_mm3_best_effort()
        if after is None or not math.isfinite(after) or after <= 0:
            raise VerificationFailureError("Result is not a measurable non-empty solid")
        delta = after - before
        tolerance = max(1e-6, abs(before) * 1e-9)
        if (tool == "catia_slot" and delta >= -tolerance) or (tool != "catia_slot" and delta <= tolerance):
            raise VerificationFailureError("Material change does not match requested operation")
        if int(body.Shapes.Count) != count + 1 or str(feature.Name) != args["name"]:
            raise VerificationFailureError("Feature tree postcondition failed")
        if not bool(part.IsUpToDate(feature)) or bool(part.IsInactive(feature)):
            raise VerificationFailureError("Created feature is inactive or not up to date")
        return BackendResult(data={"feature": str(feature.Name), "volume_before_mm3": before,
            "volume_after_mm3": after, "volume_delta_mm3": delta, "checkpoint": checkpoint,
            "parameter_refs": {"thickness": str(feature.Thickness.Name)} if tool == "catia_stiffener" else {},
            "native_r31_acceptance": "pending"}, warnings=["EXPERIMENTAL_CAPABILITY"],
            checks=["feature_count_increased", "native_feature_updated", "material_change_verified"])
    except Exception as exc:
        try:
            part.InWorkObject = previous
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(f"{tool} failed; inspect checkpoint before any new mutation",
                                   {"checkpoint": checkpoint, "diagnostic": public_error(exc),
                                    "retry_allowed": False, "partial_mutation_possible": True}) from exc
