"""R31 native GSD Connect Curve adapter."""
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
from catia_agent_mcpv2.gsd_connect_contracts import GSD_CONNECT_MODELS

CONTINUITY = {"g0": 0, "g1": 1, "g2": 2}


def definition(feature: Any) -> dict[str, Any]:
    reverse = {value: key for key, value in CONTINUITY.items()}
    first_continuity = int(get_scalar(feature, "FirstContinuity"))
    second_continuity = int(get_scalar(feature, "SecondContinuity"))
    if first_continuity not in reverse or second_continuity not in reverse:
        raise VerificationFailureError("Connect Curve has an unsupported continuity mode")
    return {
        "curve_1": display(get_object(feature, "FirstCurve")),
        "point_1": display(get_object(feature, "FirstPoint")),
        "curve_2": display(get_object(feature, "SecondCurve")),
        "point_2": display(get_object(feature, "SecondPoint")),
        "continuity_1": reverse[first_continuity],
        "continuity_2": reverse[second_continuity],
        "tension_1": float(get_scalar(get_object(feature, "FirstTension"), "Value")),
        "tension_2": float(get_scalar(get_object(feature, "SecondTension"), "Value")),
        "orientation_1": int(get_scalar(feature, "FirstOrientation")),
        "orientation_2": int(get_scalar(feature, "SecondOrientation")),
        "trim": bool(get_scalar(feature, "Trim")),
    }


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = GSD_CONNECT_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_connect_curve"
    read = tool == "catia_get_connect_curve"
    part = backend._active_part()
    before: dict[str, Any] = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeConnect":
            raise PreMutationError("Requested feature is not a native Connect Curve")
        if read:
            observed = definition(feature)
            return BackendResult(
                data={
                    "name": str(feature.Name),
                    **observed,
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                },
                checks=["native_connect_curve_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing a Connect Curve")
        if create and any(
            str(geoset.HybridShapes.Item(index).Name) == args["name"]
            for index in range(1, bounded_count(geoset.HybridShapes) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if feature is not None:
            before = definition(feature)
        refs = {}
        descriptions = {}
        for key in ("curve_1", "point_1", "curve_2", "point_2"):
            refs[key], descriptions[key] = resolve(backend, args[key])
        if len({display(reference) for reference in refs.values()}) != 4:
            raise PreMutationError("Connect Curve inputs must resolve to four distinct references")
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
            feature = dynamic(
                part.HybridShapeFactory.AddNewConnect(
                    refs["curve_1"],
                    refs["point_1"],
                    args["orientation_1"],
                    CONTINUITY[args["continuity_1"]],
                    args["tension_1"],
                    refs["curve_2"],
                    refs["point_2"],
                    args["orientation_2"],
                    CONTINUITY[args["continuity_2"]],
                    args["tension_2"],
                    args["trim"],
                )
            )
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        else:
            for key, member in (
                ("curve_1", "FirstCurve"),
                ("point_1", "FirstPoint"),
                ("curve_2", "SecondCurve"),
                ("point_2", "SecondPoint"),
            ):
                put_object(feature, member, refs[key])
            feature.FirstOrientation = args["orientation_1"]
            feature.SecondOrientation = args["orientation_2"]
            feature.FirstContinuity = CONTINUITY[args["continuity_1"]]
            feature.SecondContinuity = CONTINUITY[args["continuity_2"]]
            get_object(feature, "FirstTension").Value = args["tension_1"]
            get_object(feature, "SecondTension").Value = args["tension_2"]
            feature.Trim = args["trim"]
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        expected = {
            "curve_1": display(refs["curve_1"]),
            "point_1": display(refs["point_1"]),
            "curve_2": display(refs["curve_2"]),
            "point_2": display(refs["point_2"]),
            "continuity_1": args["continuity_1"],
            "continuity_2": args["continuity_2"],
            "tension_1": args["tension_1"],
            "tension_2": args["tension_2"],
            "orientation_1": args["orientation_1"],
            "orientation_2": args["orientation_2"],
            "trim": args["trim"],
        }
        for key, value in expected.items():
            matches = (
                math.isclose(observed[key], value, abs_tol=1e-8)
                if key.startswith("tension_")
                else observed[key] == value
            )
            if not matches:
                raise VerificationFailureError(f"Connect Curve {key} readback differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Connect Curve is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "name": str(feature.Name),
                **observed,
                "inputs": descriptions,
                "checkpoint": checkpoint,
            },
            checks=["r31_add_new_connect_signature", "native_definition_readback", "native_feature_updated"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Connect Curve failed; inspect the retained native feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
