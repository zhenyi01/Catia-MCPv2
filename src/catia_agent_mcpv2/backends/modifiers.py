"""R31 face references, explicit solid modifiers and property/material readback."""
from __future__ import annotations

import math
from typing import Any

import win32com.client

from catia_agent_mcpv2.backends.base import BackendResult, PartialMutationError, VerificationFailureError
from catia_agent_mcpv2.backends.parametric import array_output
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import safe_message


def dynamic(value: Any) -> Any:
    return win32com.client.dynamic.Dispatch(value)


def face_references(backend: Any, body: Any) -> list[tuple[str, Any]]:
    selection = backend._active_document().Selection
    saved = [selection.Item2(i).Value for i in range(1, selection.Count2 + 1)]
    try:
        for query in ("Topology.CGMFace,sel", "Topology.Face,sel"):
            selection.Clear()
            selection.Add(body)
            try:
                selection.Search(query)
            except Exception:
                continue
            if selection.Count2:
                if selection.Count2 > 10000:
                    raise VerificationFailureError("Face inventory exceeds 10000 faces")
                refs = [selection.Item2(i).Reference for i in range(1, selection.Count2 + 1)]
                return [(str(ref.DisplayName), ref) for ref in refs]
        raise VerificationFailureError("No native faces in the requested body")
    finally:
        selection.Clear()
        for value in saved:
            selection.Add(value)


def list_faces(backend: Any, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    body = unique_named(part.Bodies, args["body_name"])
    rows = []
    for name, ref in face_references(backend, body):
        row: dict[str, Any] = {"face_name": name}
        try:
            measurable = dynamic(backend._spa_workbench().GetMeasurable(ref))
            row["area_mm2"] = float(measurable.Area) * 1e6
            # R31 GetCOG coordinates are model millimetres; Area is square metres.
            row["center_mm"] = list(array_output(measurable, "GetCOG", 3))
        except Exception:
            row["measurement_available"] = False
        rows.append(row)
    return BackendResult(data={"body_name": str(body.Name), "faces": rows,
        "reference_lifetime": "Re-enumerate after any topology change; serialized face identities are not publications"},
        checks=["body_scoped_native_face_inventory", "selection_restored"])


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    body = unique_named(part.Bodies, args["body_name"])
    if str(part.MainBody.Name) != str(body.Name):
        raise ValueError("P0 modifiers require an explicit MainBody")
    if backend.current_sketch is not None:
        raise ValueError("Close the sketch edit session first")
    count = int(body.Shapes.Count)
    if not count or any(str(body.Shapes.Item(i).Name) == args["name"] for i in range(1, count + 1)):
        raise ValueError("A solid and a new unique feature name are required")
    refs = face_references(backend, body)

    def resolve(name: str) -> Any:
        matches = [ref for label, ref in refs if label == name]
        if len(matches) != 1:
            raise ValueError("Face identity must exactly match one current body face; re-enumerate catia_list_faces")
        return matches[0]

    faces = [resolve(s) for s in args["faces_to_remove"]] if tool == "catia_shell" else [resolve(args["face_name"])]
    neutral = resolve(args["neutral_face"]) if tool == "catia_draft" else None
    before = backend._body_volume_mm3_best_effort()
    if before is None or not math.isfinite(before) or before <= 0:
        raise VerificationFailureError("Input solid cannot be measured; no feature created")
    previous = part.InWorkObject
    checkpoint: dict[str, Any] = {"body_name": args["body_name"], "name": args["name"],
        "volume_before_mm3": before, "shape_count_before": count, "persistent_file_checkpoint": False}
    completed = False
    try:
        part.InWorkObject = body.Shapes.Item(count)
        factory = dynamic(part.ShapeFactory)
        if tool == "catia_shell":
            feature = dynamic(factory.AddNewShell(faces[0], args["internal_thickness"], args["external_thickness"]))
            for face in faces[1:]:
                feature.AddFaceToRemove(face)
            parameters = {"internal_thickness": feature.InternalThickness,
                          "external_thickness": feature.ExternalThickness}
        elif tool == "catia_thickness":
            feature = dynamic(factory.AddNewThickness(faces[0], args["offset"]))
            parameters = {"offset": feature.Offset}
        elif tool == "catia_draft":
            direction = args["pulling_vector"]
            scale = math.hypot(*direction)
            direction = [v / scale for v in direction]
            # R31: face, neutral, neutral propagation, parting, x/y/z, mode, angle, multiselection.
            feature = dynamic(factory.AddNewDraft(faces[0], neutral, 0, part.CreateReferenceFromName(""),
                                                 *direction, 0, args["angle"], 0))
            domain = dynamic(feature.DraftDomains.Item(1))
            parameters = {"angle": domain.DraftAngle}
        else:
            raise ValueError("Unknown modifier")
        feature.Name = args["name"]
        part.InWorkObject = feature
        checkpoint["created_feature"] = str(feature.Name)
        # Explicit unit assignment avoids ambiguous Automation scalar angle conversions.
        for key, parameter in parameters.items():
            parameter.ValuateFromString(f"{args[key]:.15g}{'deg' if key == 'angle' else 'mm'}")
        part.Update()
        measured = {key: float(parameter.Value) for key, parameter in parameters.items()}
        if any(not math.isclose(value, args[key], rel_tol=1e-8, abs_tol=1e-7) for key, value in measured.items()):
            raise VerificationFailureError("Modifier parameter readback differs from requested values")
        if not bool(part.IsUpToDate(feature)) or bool(part.IsInactive(feature)) or int(body.Shapes.Count) != count + 1:
            raise VerificationFailureError("Modifier feature state/count mismatch")
        after = backend._body_volume_mm3_best_effort()
        if after is None or not math.isfinite(after) or after <= 0 or math.isclose(after, before, rel_tol=1e-9):
            raise VerificationFailureError("Modifier did not produce a measurable material change")
        if tool == "catia_thickness" and (after - before) * args["offset"] <= 0:
            raise VerificationFailureError("Thickness material direction differs from requested offset")
        if tool == "catia_shell" and args["external_thickness"] == 0 and after >= before:
            raise VerificationFailureError("Internal shell must remove material")
        backend._refresh()
        completed = True
        return BackendResult(data={"name": str(feature.Name), "parameters": measured,
            "parameter_refs": {key: str(value.Name) for key, value in parameters.items()},
            "volume_before_mm3": before, "volume_after_mm3": after, "volume_delta_mm3": after-before,
            "checkpoint": checkpoint}, checks=["r31_modifier_signature", "parameter_readback", "feature_updated",
                                               "material_change", "not_a_full_geometry_acceptance"])
    except Exception as exc:
        raise PartialMutationError("Native modifier failed; inspect checkpoint before retrying", {
            "checkpoint": checkpoint, "partial_mutation_possible": True, "retry_allowed": False,
            "diagnostic": safe_message(str(exc)), "exception_type": type(exc).__name__}) from exc
    finally:
        try:
            # On success keep the new tip current: R31 display/STL otherwise exports the old tip.
            if not completed:
                part.InWorkObject = previous
        except Exception as exc:
            raise PartialMutationError("Failed to restore insertion cursor", {
                "checkpoint": checkpoint, "partial_mutation_possible": True, "retry_allowed": False}) from exc
