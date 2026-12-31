"""R31 native Part Design face-operation adapter."""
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
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.modifiers import face_references
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.part_design_face_contracts import PART_DESIGN_FACE_MODELS


def face_fillet_radius(part: Any, feature: Any) -> Any:
    try:
        return dynamic(feature.Radius)
    except AttributeError:
        parameters = dynamic(part.Parameters.SubList(feature, True))
        lengths = [
            dynamic(parameters.Item(index))
            for index in range(1, int(parameters.Count) + 1)
            if kind(dynamic(parameters.Item(index))) == "Length"
        ]
        if len(lengths) != 1:
            raise PreMutationError(
                "FaceFillet must expose exactly one native radius parameter"
            ) from None
        return lengths[0]


def face_fillet_definition(part: Any, feature: Any) -> dict[str, Any]:
    try:
        first_face = display(get_object(feature, "FirstFace"))
        second_face = display(get_object(feature, "SecondFace"))
        support_readback = "native_face_fillet_interface"
    except pythoncom.com_error:
        first_face = None
        second_face = None
        support_readback = "unavailable_after_body_shapes_reacquisition"
    return {
        "first_face": first_face,
        "second_face": second_face,
        "radius_mm": float(face_fillet_radius(part, feature).Value),
        "support_readback": support_readback,
    }


def _resolve_face(backend: Any, body: Any, name: str) -> Any:
    matches = [reference for label, reference in face_references(backend, body) if label == name]
    if len(matches) != 1:
        raise PreMutationError(
            "Face identity must match one current MainBody face; re-enumerate catia_list_faces"
        )
    return matches[0]


def tritangent_definition(feature: Any) -> dict[str, Any]:
    return {
        "first_face": display(get_object(feature, "FirstFace")),
        "second_face": display(get_object(feature, "SecondFace")),
        "face_to_remove": display(get_object(feature, "FaceToRemove")),
    }


def create_tritangent(backend: Any, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("TritangentFillet is limited to the explicit MainBody")
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before creating a TritangentFillet")
        if int(body.Shapes.Count) == 0 or any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("A solid and a new unique feature name are required")
        faces = [
            _resolve_face(backend, body, args[key])
            for key in ("first_face", "second_face", "face_to_remove")
        ]
        if len({display(reference) for reference in faces}) != 3:
            raise PreMutationError("TritangentFillet requires three distinct current faces")
        volume_before = backend._body_volume_mm3_best_effort()
        if volume_before is None or not math.isfinite(volume_before) or volume_before <= 0:
            raise PreMutationError("MainBody must contain a measurable solid")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint = {
        "body_name": args["body_name"],
        "name": args["name"],
        "volume_before_mm3": volume_before,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
        feature = dynamic(part.ShapeFactory.AddNewTritangentFillet(*faces))
        feature.Name = args["name"]
        checkpoint["created_feature"] = str(feature.Name)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = tritangent_definition(feature)
        checkpoint["observed_definition"] = observed
        if len({observed[key] for key in observed}) != 3 or any(
            not observed[key] for key in observed
        ):
            raise VerificationFailureError("TritangentFillet support readback is incomplete")
        volume_after = backend._body_volume_mm3_best_effort()
        if (
            volume_after is None
            or volume_after <= 0
            or math.isclose(volume_after, volume_before, rel_tol=1e-9, abs_tol=1e-7)
        ):
            raise VerificationFailureError("TritangentFillet produced no measurable material change")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("TritangentFillet is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                **observed,
                "input_faces": [display(reference) for reference in faces],
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "checkpoint": checkpoint,
            },
            checks=[
                "r31_add_new_tritangent_fillet_signature",
                "native_definition_readback",
                "measurable_material_change",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Part Design TritangentFillet failed; inspect the retained feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc


def create_remove_face(backend: Any, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("RemoveFace is limited to the explicit MainBody")
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before creating a RemoveFace")
        if int(body.Shapes.Count) == 0 or any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("A solid and a new unique feature name are required")
        remove_face = _resolve_face(backend, body, args["face_to_remove"])
        volume_before = backend._body_volume_mm3_best_effort()
        if volume_before is None or not math.isfinite(volume_before) or volume_before <= 0:
            raise PreMutationError("MainBody must contain a measurable solid")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint = {
        "body_name": args["body_name"],
        "name": args["name"],
        "volume_before_mm3": volume_before,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
        feature = dynamic(
            part.ShapeFactory.AddNewRemoveFace(
                part.CreateReferenceFromName(""), remove_face
            )
        )
        feature.Name = args["name"]
        checkpoint["created_feature"] = str(feature.Name)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        volume_after = backend._body_volume_mm3_best_effort()
        if (
            volume_after is None
            or volume_after <= 0
            or math.isclose(volume_after, volume_before, rel_tol=1e-9, abs_tol=1e-7)
        ):
            raise VerificationFailureError("RemoveFace produced no measurable material change")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("RemoveFace is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                "input_face_to_remove": display(remove_face),
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "checkpoint": checkpoint,
                "boundary": "single remove face; no keep-face or propagation editing",
            },
            checks=[
                "r31_add_new_remove_face_signature",
                "exact_input_face",
                "measurable_material_change",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Part Design RemoveFace failed; inspect the retained feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = PART_DESIGN_FACE_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    if tool in {"catia_create_variable_fillet", "catia_get_variable_fillet", "catia_set_variable_fillet"}:
        from catia_agent_mcpv2.backends.variable_fillet import execute as execute_variable
        return execute_variable(backend, tool, args)
    if tool == "catia_create_tritangent_fillet":
        return create_tritangent(backend, args)
    if tool == "catia_create_remove_face":
        return create_remove_face(backend, args)
    create = tool == "catia_create_face_fillet"
    read = tool == "catia_get_face_fillet"
    part = backend._active_part()
    previous: dict[str, Any] = {}
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("Part Design face operation is limited to the explicit MainBody")
        feature: Any = None if create else dynamic(unique_named(body.Shapes, args["name"]))
        if feature is not None and kind(feature) not in {"FaceFillet", "HybridShape"}:
            raise PreMutationError("Requested feature is not a native Part Design FaceFillet")
        if feature is not None:
            face_fillet_radius(part, feature)
        if read:
            return BackendResult(
                data={
                    "body_name": str(body.Name),
                    "name": str(feature.Name),
                    **face_fillet_definition(part, feature),
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                },
                checks=["native_part_design_face_fillet_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing a FaceFillet")
        if create and any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Body")
        if int(body.Shapes.Count) == 0:
            raise PreMutationError("MainBody must contain a solid before FaceFillet")
        if feature is not None:
            previous = face_fillet_definition(part, feature)
        first_face = _resolve_face(backend, body, args["first_face"]) if create else None
        second_face = _resolve_face(backend, body, args["second_face"]) if create else None
        if create and display(first_face) == display(second_face):
            raise PreMutationError("FaceFillet requires two distinct faces")
        volume_before = backend._body_volume_mm3_best_effort()
        if volume_before is None or not math.isfinite(volume_before) or volume_before <= 0:
            raise PreMutationError("MainBody must contain a measurable solid before FaceFillet")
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
                part.ShapeFactory.AddNewFaceFillet(first_face, second_face, args["radius_mm"])
            )
            feature.Name = args["name"]
            checkpoint["created_feature"] = str(feature.Name)
        else:
            face_fillet_radius(part, feature).Value = args["radius_mm"]
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = face_fillet_definition(part, feature)
        checkpoint["observed_definition"] = observed
        if not math.isclose(
            observed["radius_mm"], args["radius_mm"], rel_tol=1e-8, abs_tol=1e-7
        ):
            raise VerificationFailureError("FaceFillet radius readback differs from request")
        if create and (
            not observed["first_face"]
            or not observed["second_face"]
            or observed["first_face"] == observed["second_face"]
        ):
            raise VerificationFailureError("FaceFillet native support readback is incomplete")
        volume_after = backend._body_volume_mm3_best_effort()
        if (
            volume_after is None
            or volume_after <= 0
            or math.isclose(volume_after, volume_before, rel_tol=1e-9, abs_tol=1e-7)
        ):
            raise VerificationFailureError("FaceFillet produced no measurable material change")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("FaceFillet is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                **observed,
                "input_faces": (
                    [display(first_face), display(second_face)] if create else None
                ),
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "checkpoint": checkpoint,
            },
            checks=[
                "r31_add_new_face_fillet_signature",
                "native_definition_readback",
                "measurable_material_change",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Part Design FaceFillet failed; inspect the retained feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
