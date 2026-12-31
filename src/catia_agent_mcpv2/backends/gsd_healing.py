"""R31 GSD Healing adapter scoped to one input body."""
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
from catia_agent_mcpv2.backends.sweeps import get_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.gsd_healing_contracts import GSD_HEALING_MODELS


def _dimension_value(feature: Any, member: str) -> float:
    return float(get_scalar(get_object(feature, member), "Value"))


def _optional_dimension_value(feature: Any, member: str) -> float | None:
    try:
        return _dimension_value(feature, member)
    except Exception:
        return None


def _set_optional_parameters(feature: Any, args: dict[str, Any]) -> None:
    if "merging_distance_mm" in args:
        feature.SetMergingDistance(float(args["merging_distance_mm"]))
    if "distance_objective_mm" in args:
        feature.SetDistanceObjective(float(args["distance_objective_mm"]))
    if "tangency_angle_deg" in args:
        feature.SetTangencyAngle(math.radians(float(args["tangency_angle_deg"])))


def definition(feature: Any) -> dict[str, Any]:
    tangency_rad = _optional_dimension_value(feature, "TangencyAngle")
    return {
        "body_to_heal": display(feature.GetBodyToHeal(1)),
        "bodies_to_heal_count": int(get_scalar(feature, "NoOfBodiesToHeal")),
        "elements_to_freeze_count": int(get_scalar(feature, "NoOfElementsToFreeze")),
        "edges_to_keep_sharp_count": int(get_scalar(feature, "NoOfEdgesToKeepSharp")),
        "continuity": int(get_scalar(feature, "Continuity")),
        "canonic_free_mode": int(get_scalar(feature, "CanonicFreeMode")),
        "merging_distance_mm": _dimension_value(feature, "MergingDistance"),
        "distance_objective_mm": _dimension_value(feature, "DistanceObjective"),
        "tangency_angle_deg": None if tangency_rad is None else math.degrees(tangency_rad),
        "geometric_healing_verified": False,
    }


def check_scope(data: dict[str, Any]) -> None:
    if int(data["bodies_to_heal_count"]) != 1:
        raise PreMutationError("Only single-body Healing features can be edited")
    if int(data["elements_to_freeze_count"]) or int(data["edges_to_keep_sharp_count"]):
        raise PreMutationError("Healing features with freeze or keep-sharp lists are excluded")


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    args = GSD_HEALING_MODELS[tool].model_validate(args).model_dump(exclude_none=True)
    create = tool == "catia_create_healing"
    read = tool == "catia_get_healing"
    part = backend._active_part()
    before = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeHealing":
            raise PreMutationError("Requested feature type differs from the command")
        if read:
            data = definition(feature)
            check_scope(data)
            return BackendResult(
                data={
                    "name": str(feature.Name),
                    **data,
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                },
                checks=["native_healing_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing Healing")
        if create and any(
            str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, bounded_count(geoset.HybridShapes) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if feature is not None:
            before = definition(feature)
            check_scope(before)
        body_ref, body_description = resolve(backend, args["body_to_heal"])
        if feature is not None and display(body_ref) == display(part.CreateReferenceFromObject(feature)):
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
            feature = dynamic(part.HybridShapeFactory.AddNewHealing(body_ref))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        else:
            feature.ReplaceToHealElement(1, body_ref)
        _set_optional_parameters(feature, args)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        check_scope(observed)
        if observed["body_to_heal"] != display(body_ref):
            raise VerificationFailureError("Healing native body reference differs from request")
        if "merging_distance_mm" in args and abs(observed["merging_distance_mm"] - float(args["merging_distance_mm"])) > 1e-6:
            raise VerificationFailureError("Healing merging distance differs from request")
        if "distance_objective_mm" in args and abs(observed["distance_objective_mm"] - float(args["distance_objective_mm"])) > 1e-6:
            raise VerificationFailureError("Healing distance objective differs from request")
        if "tangency_angle_deg" in args and abs(observed["tangency_angle_deg"] - float(args["tangency_angle_deg"])) > 1e-6:
            raise VerificationFailureError("Healing tangency angle differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Healing is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "name": str(feature.Name),
                **observed,
                "input": body_description,
                "checkpoint": checkpoint,
            },
            checks=["native_healing_reference_readback", "native_healing_parameter_readback", "native_feature_updated"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Healing failed; inspect the retained native feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
