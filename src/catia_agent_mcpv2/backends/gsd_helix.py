"""R31 native GSD Helix adapter, scoped to constant pitch and zero taper."""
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
from catia_agent_mcpv2.gsd_helix_contracts import GSD_HELIX_MODELS


def _parameter(feature: Any, name: str) -> float:
    return float(get_scalar(get_object(feature, name), "Value"))


def definition(feature: Any) -> dict[str, Any]:
    pitch = _parameter(feature, "Pitch")
    height = _parameter(feature, "Height")
    try:
        revolutions = _parameter(feature, "RevolNumber")
        revolution_source = "native"
    except Exception:
        revolutions = height / pitch
        revolution_source = "derived_height_over_pitch"
    return {
        "axis": display(get_object(feature, "Axis")),
        "starting_point": display(get_object(feature, "StartingPoint")),
        "pitch_mm": pitch,
        "height_mm": height,
        "revolution_count": revolutions,
        "revolution_count_source": revolution_source,
        "clockwise": bool(get_scalar(feature, "ClockwiseRevolution")),
        "invert_axis": bool(get_scalar(feature, "InvertAxis")),
        "starting_angle_deg": math.degrees(_parameter(feature, "StartingAngle")),
        "taper_angle_deg": math.degrees(_parameter(feature, "TaperAngle")),
        "taper_outward": bool(get_scalar(feature, "TaperOutward")),
        "pitch_law_type": int(get_scalar(feature, "PitchLawType")),
    }


def check_scope(data: dict[str, Any]) -> None:
    if int(data["pitch_law_type"]) != 0:
        raise PreMutationError("Only constant-pitch Helix features can be edited")
    if abs(float(data["taper_angle_deg"])) > 1e-7:
        raise PreMutationError("Only zero-taper Helix features can be edited")


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = GSD_HELIX_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_helix"
    read = tool == "catia_get_helix"
    part = backend._active_part()
    before: dict[str, Any] = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeHelix":
            raise PreMutationError("Requested feature type differs from the command")
        if read:
            data = definition(feature)
            check_scope(data)
            return BackendResult(
                data={"name": str(feature.Name), **data, "up_to_date": bool(part.IsUpToDate(feature)),
                      "inactive": bool(part.IsInactive(feature))},
                checks=["native_helix_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing Helix")
        if create and any(
            str(geoset.HybridShapes.Item(index).Name) == args["name"]
            for index in range(1, bounded_count(geoset.HybridShapes) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if feature is not None:
            before = definition(feature)
            check_scope(before)
        axis_ref, axis_description = resolve(backend, args["axis"])
        point_ref, point_description = resolve(backend, args["starting_point"])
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
            feature = dynamic(part.HybridShapeFactory.AddNewHelix(
                axis_ref,
                bool(args["invert_axis"]),
                point_ref,
                float(args["pitch_mm"]),
                float(args["height_mm"]),
                bool(args["clockwise"]),
                math.radians(float(args["starting_angle_deg"])),
                0.0,
                False,
            ))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        else:
            put_object(feature, "Axis", axis_ref)
            put_object(feature, "StartingPoint", point_ref)
            feature.InvertAxis = bool(args["invert_axis"])
            feature.ClockwiseRevolution = bool(args["clockwise"])
            feature.SetPitch(float(args["pitch_mm"]))
            feature.SetHeight(float(args["height_mm"]))
            feature.SetStartingAngle(math.radians(float(args["starting_angle_deg"])))
            feature.SetTaperAngle(0.0)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        check_scope(observed)
        if observed["axis"] != display(axis_ref) or observed["starting_point"] != display(point_ref):
            raise VerificationFailureError("Helix native reference differs from request")
        for key in ("pitch_mm", "height_mm", "starting_angle_deg"):
            if not math.isclose(float(observed[key]), float(args[key]), abs_tol=1e-6):
                raise VerificationFailureError(f"Helix native {key} differs from request")
        if observed["clockwise"] != args["clockwise"] or observed["invert_axis"] != args["invert_axis"]:
            raise VerificationFailureError("Helix native direction differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Helix is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={"name": str(feature.Name), **observed,
                  "inputs": {"axis": axis_description, "starting_point": point_description},
                  "checkpoint": checkpoint},
            checks=["native_helix_reference_readback", "native_helix_parameter_readback", "native_feature_updated"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Helix failed; inspect the retained native feature before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
