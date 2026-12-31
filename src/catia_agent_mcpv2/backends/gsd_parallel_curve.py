"""R31 planar constant-distance Parallel Curve adapter."""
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
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.parametric import get_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object, put_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.gsd_parallel_curve_contracts import GSD_PARALLEL_CURVE_MODELS


def definition(feature: Any) -> dict[str, Any]:
    return {
        "curve": display(get_object(feature, "CurveOffseted")),
        "support": display(get_object(feature, "Support")),
        "distance_mm": float(get_scalar(get_object(feature, "Offset"), "Value")),
        "invert_direction": bool(get_scalar(feature, "InvertDirection")),
        "geodesic": bool(get_scalar(feature, "Geodesic")),
        "law_type": int(get_scalar(feature, "LawType")),
        "curve_parallel_type": int(get_scalar(feature, "CurveParType")),
        "keep_both_sides": bool(get_scalar(feature, "KeepBothSides")),
    }


def check_scope(data: dict[str, Any]) -> None:
    if data["geodesic"]:
        raise PreMutationError("Only non-geodesic planar Parallel Curve features can be edited")
    if data["keep_both_sides"]:
        raise PreMutationError("Only single-side Parallel Curve features can be edited")


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = GSD_PARALLEL_CURVE_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_parallel_curve"
    read = tool == "catia_get_parallel_curve"
    part = backend._active_part()
    before: dict[str, Any] = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeCurvePar":
            raise PreMutationError("Requested feature type differs from the command")
        if read:
            data = definition(feature)
            check_scope(data)
            return BackendResult(data={"name": str(feature.Name), **data,
                                       "up_to_date": bool(part.IsUpToDate(feature)),
                                       "inactive": bool(part.IsInactive(feature))},
                                 checks=["native_parallel_curve_definition_read"])
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing Parallel Curve")
        if create and any(str(geoset.HybridShapes.Item(index).Name) == args["name"]
                          for index in range(1, bounded_count(geoset.HybridShapes) + 1)):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if feature is not None:
            before = definition(feature)
            check_scope(before)
        curve_ref, curve_description = resolve(backend, args["curve"])
        support_ref, support_description = resolve(backend, args["support"])
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc

    checkpoint = {"name": args["name"], "geoset_name": args["geoset_name"],
                  "previous_definition": before, "persistent_file_checkpoint": False}
    old_tip = part.InWorkObject
    try:
        if create:
            feature = dynamic(part.HybridShapeFactory.AddNewCurvePar(
                curve_ref, support_ref, float(args["distance_mm"]), bool(args["invert_direction"]), False,
            ))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        else:
            put_object(feature, "CurveOffseted", curve_ref)
            put_object(feature, "Support", support_ref)
            get_object(feature, "Offset").Value = float(args["distance_mm"])
            feature.InvertDirection = bool(args["invert_direction"])
            feature.Geodesic = False
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        check_scope(observed)
        if observed["curve"] != display(curve_ref) or observed["support"] != display(support_ref):
            raise VerificationFailureError("Parallel Curve native reference differs from request")
        if not math.isclose(observed["distance_mm"], args["distance_mm"], abs_tol=1e-6):
            raise VerificationFailureError("Parallel Curve distance readback differs")
        if observed["invert_direction"] != args["invert_direction"]:
            raise VerificationFailureError("Parallel Curve direction readback differs")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Parallel Curve is inactive or not up to date")
        backend._refresh()
        return BackendResult(data={"name": str(feature.Name), **observed,
                                   "inputs": {"curve": curve_description, "support": support_description},
                                   "checkpoint": checkpoint},
                             checks=["native_parallel_curve_reference_readback",
                                     "native_parallel_curve_distance_readback", "native_feature_updated"])
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Parallel Curve failed; inspect the retained native feature before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
