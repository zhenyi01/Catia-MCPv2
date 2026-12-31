"""R31 GSD Extrapolate adapter scoped to AddNewExtrapolLength."""
from __future__ import annotations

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
from catia_agent_mcpv2.gsd_extrapolate_contracts import GSD_EXTRAPOLATE_MODELS


def _length_value(feature: Any) -> float:
    try:
        return float(get_scalar(feature.GetLength(1), "Value"))
    except Exception:
        return float(get_scalar(get_object(feature, "Length"), "Value"))


def _set_length(feature: Any, value: float) -> None:
    try:
        feature.SetLengthD(1, float(value))
        return
    except Exception:
        dimension = get_object(feature, "Length")
        dimension.Value = float(value)


def _boundary(feature: Any) -> Any:
    try:
        return feature.GetBoundary(1)
    except Exception:
        return get_object(feature, "Boundary")


def definition(feature: Any) -> dict[str, Any]:
    try:
        count = int(feature.GetNumberOfExtrapolations())
    except Exception:
        count = 1
    return {
        "boundary": display(_boundary(feature)),
        "surface": display(get_object(feature, "ElemToExtrapol")),
        "length_mm": _length_value(feature),
        "limit_type": int(get_scalar(feature, "LimitType")),
        "extrapolation_count": count,
        "geometric_extrapolation_verified": False,
    }


def check_scope(data: dict[str, Any]) -> None:
    if int(data["extrapolation_count"]) != 1:
        raise PreMutationError("Only single-boundary Extrapolate features can be edited")
    if int(data["limit_type"]) != 0:
        raise PreMutationError("Only length-limited Extrapolate features can be edited")


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    args = GSD_EXTRAPOLATE_MODELS[tool].model_validate(args).model_dump(exclude_none=True)
    create = tool == "catia_create_extrapolate"
    read = tool == "catia_get_extrapolate"
    part = backend._active_part()
    before = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeExtrapol":
            raise PreMutationError("Requested feature type differs from the command")
        if read:
            data = definition(feature)
            check_scope(data)
            return BackendResult(
                data={"name": str(feature.Name), **data, "up_to_date": bool(part.IsUpToDate(feature)),
                      "inactive": bool(part.IsInactive(feature))},
                checks=["native_extrapolate_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing Extrapolate")
        if create and any(
            str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, bounded_count(geoset.HybridShapes) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if feature is not None:
            before = definition(feature)
            check_scope(before)
        boundary_ref, boundary_description = resolve(backend, args["boundary"])
        surface_ref, surface_description = resolve(backend, args["surface"])
        if feature is not None:
            feature_ref = display(part.CreateReferenceFromObject(feature))
            if display(boundary_ref) == feature_ref or display(surface_ref) == feature_ref:
                raise PreMutationError("A feature cannot reference itself")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint = {
        "name": args["name"],
        "geoset_name": args["geoset_name"],
        "previous_definition": before,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        if create:
            feature = dynamic(part.HybridShapeFactory.AddNewExtrapolLength(boundary_ref, surface_ref, float(args["length_mm"])))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        else:
            put_object(feature, "ElemToExtrapol", surface_ref)
            try:
                feature.SetBoundary(1, boundary_ref)
            except Exception:
                put_object(feature, "Boundary", boundary_ref)
            _set_length(feature, float(args["length_mm"]))
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        check_scope(observed)
        if observed["boundary"] != display(boundary_ref) or observed["surface"] != display(surface_ref):
            raise VerificationFailureError("Extrapolate native reference differs from request")
        if abs(float(observed["length_mm"]) - float(args["length_mm"])) > 1e-6:
            raise VerificationFailureError("Extrapolate native length differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Extrapolate is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "name": str(feature.Name),
                **observed,
                "inputs": {"boundary": boundary_description, "surface": surface_description},
                "checkpoint": checkpoint,
            },
            checks=["native_extrapolate_reference_readback", "native_extrapolate_length_readback", "native_feature_updated"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Extrapolate failed; inspect the retained native feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
