"""R31 explicit-profile Sweep with subtype-specific inputs and exact readback."""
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
from catia_agent_mcpv2.backends.lofts import INT_OUT, display, outputs
from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error

SUBTYPES = {"reference_surface": 1, "two_guides": 2, "pulling_direction": 3}
REFS = {"profile": "Profile", "guide": "FirstGuideCrv", "second_guide": "SecondGuideCrv",
        "reference_surface": "Reference", "spine": "Spine"}


def get_object(obj: Any, member: str) -> Any:
    dispatch = obj._oleobj_
    value = dispatch.Invoke(dispatch.GetIDsOfNames(member), 0, pythoncom.DISPATCH_PROPERTYGET, 1)
    return dynamic(value) if value is not None else None


def put_object(obj: Any, member: str, value: Any) -> None:
    dispatch = obj._oleobj_
    dispatch.Invoke(dispatch.GetIDsOfNames(member), 0, pythoncom.DISPATCH_PROPERTYPUT, 0, value._oleobj_)


def definition(feature: Any) -> dict[str, Any]:
    subtype = int(get_scalar(feature, "SubType"))
    data: dict[str, Any] = {"subtype": subtype, "context": int(get_scalar(feature, "Context")),
        "mode": int(get_scalar(feature, "Mode")), "position_mode": int(get_scalar(feature, "PositionMode")),
        "settings": {"solution_no": int(get_scalar(feature, "SolutionNo"))},
        "guide_count": int(outputs(feature, "GetNbGuide", (INT_OUT,))),
        "geometric_continuity_verified": False, "unavailable": {}}
    required = {"profile", "guide"} | ({"reference_surface"} if subtype == 1 else {"second_guide"} if subtype == 2 else set())
    for key, member in REFS.items():
        try:
            data[key] = display(get_object(feature, member))
        except pythoncom.com_error as exc:
            if key in required:
                raise
            data[key] = None
            data["unavailable"][key] = public_error(exc)
    if subtype == 3:
        direction = get_object(feature, "PullingDirection")
        data["pulling_direction"] = [float(direction.GetXVal()), float(direction.GetYVal()), float(direction.GetZVal())]
    return data


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    create = tool == "catia_create_sweep"
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeSweepExplicit":
            raise PreMutationError("Requested feature is not an explicit-profile Sweep")
        if tool == "catia_get_sweep_definition":
            data = definition(feature)
            data.update(name=str(feature.Name), up_to_date=bool(part.IsUpToDate(feature)), inactive=bool(part.IsInactive(feature)))
            return BackendResult(data=data, checks=["sweep_definition_read"])
        if backend.current_sketch is not None:
            raise PreMutationError("Close the active sketch before modifying a Sweep")
        refs = {key: resolve(backend, args[key])[0] for key in REFS if args.get(key)}
        if create:
            if any(str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, geoset.HybridShapes.Count + 1)):
                raise PreMutationError("Sweep name already exists")
            if display(refs["profile"]) == display(refs["guide"]) or ("second_guide" in refs and display(refs["guide"]) == display(refs["second_guide"])):
                raise PreMutationError("Sweep inputs resolve to duplicate curves")
        else:
            before = definition(feature)
            if before["context"] != 0 or before["mode"] != 1:
                raise PreMutationError("Only surface Sweep with an already-positioned profile can be modified")
            if before["subtype"] not in SUBTYPES.values():
                raise PreMutationError("Unsupported explicit Sweep subtype")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint: dict[str, Any] = {"name": args["name"], "geoset_name": args["geoset_name"], "persistent_file_checkpoint": False}
    if not create:
        checkpoint["previous_definition"] = before
    old_tip = part.InWorkObject
    try:
        if create:
            feature = dynamic(part.HybridShapeFactory.AddNewSweepExplicit(refs["profile"], refs["guide"]))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
            put_scalar(feature, "Context", 0)
            put_scalar(feature, "SubType", SUBTYPES[args["support_mode"]])
            put_scalar(feature, "Mode", 1)
            if args.get("pulling_direction"):
                direction = dynamic(part.HybridShapeFactory.AddNewDirectionByCoord(*args["pulling_direction"]))
                put_object(feature, "PullingDirection", direction)
        for key, ref in refs.items():
            put_object(feature, REFS[key], ref)
        put_scalar(feature, "SolutionNo", args["settings"]["solution_no"])
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Sweep is inactive or not up to date")
        if observed["context"] != 0 or observed["mode"] != 1 or observed["settings"] != args["settings"]:
            raise VerificationFailureError("Sweep settings readback mismatch")
        expected_subtype = SUBTYPES[args["support_mode"]] if create else before["subtype"]
        if observed["subtype"] != expected_subtype or observed["guide_count"] != (2 if expected_subtype == 2 else 1):
            raise VerificationFailureError("Sweep subtype or guide count mismatch")
        for key, ref in refs.items():
            if observed[key] != display(ref):
                raise VerificationFailureError(f"Sweep {key} readback mismatch")
        if (create and args.get("pulling_direction") and not all(
            math.isclose(a, b, abs_tol=1e-9)
            for a, b in zip(observed["pulling_direction"], args["pulling_direction"], strict=True)
        )):
            raise VerificationFailureError("Sweep pulling direction readback mismatch")
        backend._refresh()
        return BackendResult(data={"name": str(feature.Name), **observed, "checkpoint": checkpoint},
                             checks=["sweep_definition_readback", "sweep_updated"])
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError("Sweep modification failed; inspect existing feature before retrying",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc), "partial_mutation_possible": True, "retry_allowed": False}) from exc
