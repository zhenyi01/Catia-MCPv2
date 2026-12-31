"""Shared Join property application and exact readback for all Join adapters."""

from __future__ import annotations

import math
from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind, resolve
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error

# Internal fixed member names only, not callable method strings from the client.
MEMBERS = {
    "connex": ("SetConnex", "GetConnex"),
    "manifold": ("SetManifold", "GetManifold"),
    "simplify": ("SetSimplify", "GetSimplify"),
    "tolerance_mm": ("SetDeviation", "GetDeviation"),
    "check_tangency": ("SetTangencyContinuity", "GetTangencyContinuity"),
}


def read_settings(feature: Any) -> dict[str, Any]:
    return {
        key: float(getattr(feature, getter)()) if key == "tolerance_mm" else bool(getattr(feature, getter)())
        for key, (_, getter) in MEMBERS.items()
    }


def configure(feature: Any, requested: dict[str, Any]) -> dict[str, Any]:
    unknown = set(requested) - set(MEMBERS)
    if unknown:
        raise ValueError("Unknown Join control")
    for key, value in requested.items():
        getattr(feature, MEMBERS[key][0])(value)
    observed = read_settings(feature)
    verify(observed, requested)
    return observed


def verify(observed: dict[str, Any], requested: dict[str, Any]) -> None:
    for key, value in requested.items():
        matches = (
            math.isclose(observed[key], value, rel_tol=1e-9, abs_tol=1e-9)
            if key == "tolerance_mm"
            else observed[key] == value
        )
        if not matches:
            raise VerificationFailureError(f"Join {key} readback differs from request")


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    create = tool == "catia_join_geometry"
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
    except (ValueError, VerificationFailureError) as exc:
        raise PreMutationError(str(exc)) from exc
    if feature is not None and kind(feature) != "HybridShapeAssemble":
        raise PreMutationError("Requested feature is not a Join")
    if tool == "catia_get_join_settings":
        return BackendResult(
            data={
                "name": str(feature.Name),
                "geoset_name": str(geoset.Name),
                "settings": read_settings(feature),
                "element_count": int(feature.GetElementsSize()),
                "up_to_date": bool(part.IsUpToDate(feature)),
                "inactive": bool(part.IsInactive(feature)),
                "geometric_continuity_verified": False,
            },
            checks=["join_properties_read"],
        )
    if backend.current_sketch is not None:
        raise PreMutationError("Close the active sketch before modifying a Join")
    refs = []
    inputs = []
    if create:
        if any(
            str(geoset.HybridShapes.Item(i).Name) == args["name"]
            for i in range(1, geoset.HybridShapes.Count + 1)
        ):
            raise PreMutationError("Join name already exists in target Geometrical Set")
        for spec in args["elements"]:
            try:
                ref, description = resolve(backend, spec)
            except (ValueError, VerificationFailureError) as exc:
                raise PreMutationError(str(exc)) from exc
            refs.append(ref)
            inputs.append(description)
        if len({str(ref.DisplayName) for ref in refs}) != len(refs):
            raise PreMutationError("Join inputs resolve to duplicate geometry")
    checkpoint = {
        "name": args["name"],
        "geoset_name": args["geoset_name"],
        "persistent_file_checkpoint": False,
    }
    if feature is not None:
        checkpoint["previous_settings"] = read_settings(feature)
    old_tip = part.InWorkObject
    try:
        if create:
            feature = dynamic(part.HybridShapeFactory.AddNewJoin(refs[0], refs[1]))
            for ref in refs[2:]:
                feature.AddElement(ref)
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        configure(feature, args["settings"])
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = read_settings(feature)
        verify(observed, args["settings"])
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Join feature is inactive or not up to date")
        if create and int(feature.GetElementsSize()) != len(refs):
            raise VerificationFailureError("Join input count mismatch")
        backend._refresh()
        return BackendResult(
            data={
                "name": str(feature.Name),
                "geoset_name": str(geoset.Name),
                "settings": observed,
                "element_count": int(feature.GetElementsSize()),
                "inputs": inputs,
                "checkpoint": checkpoint,
                "geometric_continuity_verified": False,
            },
            checks=["join_settings_readback", "join_updated", "exact_input_references"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Join modification failed; inspect existing feature before retrying",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
