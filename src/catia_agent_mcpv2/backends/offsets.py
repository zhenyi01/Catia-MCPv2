"""R31 surface Offset with exact references, native Length readback and no suppression."""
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
from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object, put_object
from catia_agent_mcpv2.error_text import public_error


def definition(feature: Any) -> dict[str, Any]:
    return {"surface": display(get_object(feature, "OffsetedObject")),
            "settings": {"distance_mm": float(get_object(feature, "OffsetValue").Value),
                         "reverse": bool(get_scalar(feature, "OffsetDirection"))},
            "suppress_mode": bool(get_scalar(feature, "SuppressMode")),
            "precision_parameter": "obsolete_factory_argument_not_a_tolerance_control",
            "geometric_distance_verified": False}


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    create = tool == "catia_create_surface_offset"
    before: dict[str, Any] = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeOffset":
            raise PreMutationError("Requested feature is not a surface Offset")
        if tool == "catia_get_surface_offset":
            data = definition(feature)
            data.update(name=str(feature.Name), up_to_date=bool(part.IsUpToDate(feature)), inactive=bool(part.IsInactive(feature)))
            return BackendResult(data=data, checks=["offset_definition_read"])
        if backend.current_sketch is not None:
            raise PreMutationError("Close the active sketch before changing Offset")
        surface = resolve(backend, args["surface"])[0] if args.get("surface") else None
        if create:
            if any(str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, geoset.HybridShapes.Count + 1)):
                raise PreMutationError("Offset name already exists")
        else:
            before = definition(feature)
            if before["suppress_mode"]:
                raise PreMutationError("Offsets with face suppression are outside this API")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint: dict[str, Any] = {"name": args["name"], "geoset_name": args["geoset_name"], "persistent_file_checkpoint": False}
    if not create:
        checkpoint["previous_definition"] = before
    old_tip = part.InWorkObject
    try:
        requested = args["settings"]
        if create:
            # CAA documents the fourth argument as obsolete, not a live tolerance.
            feature = dynamic(part.HybridShapeFactory.AddNewOffset(surface, requested["distance_mm"], requested["reverse"], 0.01))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
            put_scalar(feature, "SuppressMode", False)
        elif surface is not None:
            put_object(feature, "OffsetedObject", surface)
        feature.SetOffsetValue(requested["distance_mm"])
        put_scalar(feature, "OffsetDirection", requested["reverse"])
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        expected_surface = display(surface) if surface is not None else before["surface"]
        if observed["surface"] != expected_surface or observed["suppress_mode"]:
            raise VerificationFailureError("Offset surface reference or suppression changed unexpectedly")
        if observed["settings"]["reverse"] != requested["reverse"] or not math.isclose(observed["settings"]["distance_mm"], requested["distance_mm"], rel_tol=1e-9, abs_tol=1e-9):
            raise VerificationFailureError("Offset distance/direction readback mismatch")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Offset is inactive or not up to date")
        backend._refresh()
        return BackendResult(data={"name": str(feature.Name), **observed, "checkpoint": checkpoint},
                             checks=["offset_definition_readback", "offset_updated"])
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError("Offset failed; inspect existing feature before retrying",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc), "partial_mutation_possible": True, "retry_allowed": False}) from exc
