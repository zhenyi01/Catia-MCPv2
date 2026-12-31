"""Bounded native implementations for capability-closure commands."""
from __future__ import annotations

import math
from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, resolve
from catia_agent_mcpv2.backends.module_ops import items
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.completion_contracts import COMPLETION_MODELS


def _position(component: Any) -> list[float]:
    values = [0.0] * 12
    returned = component.Position.GetComponents(values)
    if isinstance(returned, (list, tuple)) and len(returned) == 12:
        values = [float(value) for value in returned]
    if not any(abs(value) > 1e-12 for value in values[:9]):
        values[:9] = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    return values


def _drawing(backend: Any) -> Any:
    document = backend._active_document()
    if backend._document_kind(document) != "Drawing":
        raise UnsupportedCapabilityError("Requires an active CATDrawing")
    return document


def _product_properties(backend: Any) -> Any:
    document = backend._active_document()
    kind = backend._document_kind(document)
    if kind not in {"Part", "Product"}:
        raise UnsupportedCapabilityError("Document properties require CATPart or CATProduct")
    return dynamic(document.Product)


def _delete_selected(document: Any, target: Any) -> None:
    selection = document.Selection
    selection.Clear()
    try:
        selection.Add(target)
        selection.Delete()
    finally:
        selection.Clear()


def _unique_parameter(parameters: Any, name: str) -> Any:
    matches = []
    requested_leaf = name.rsplit("\\", 1)[-1]
    for parameter in items(parameters):
        actual = str(parameter.Name)
        if actual == name or actual.rsplit("\\", 1)[-1] == requested_leaf:
            matches.append(parameter)
    if len(matches) != 1:
        raise PreMutationError(f"Parameter must resolve exactly once; matches={len(matches)}")
    return dynamic(matches[0])


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    if tool not in COMPLETION_MODELS:
        raise UnsupportedCapabilityError("Unknown completion operation")
    args = COMPLETION_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)

    if tool == "catia_activate_document":
        document = dynamic(unique_named(backend.app.Documents, args["name"]))
        document.Activate()
        active = str(backend.app.ActiveDocument.Name)
        if active.casefold() != str(document.Name).casefold():
            raise VerificationFailureError("Activated document readback differs")
        return BackendResult(data={"active": active}, checks=["active_document_readback"])

    if tool == "catia_save_all":
        saved: list[str] = []
        skipped: list[dict[str, str]] = []
        for document in items(backend.app.Documents):
            name = str(document.Name)
            if name.casefold() in backend.settings.protected_documents:
                skipped.append({"document": name, "reason": "protected"})
                continue
            full_name = str(getattr(document, "FullName", "") or "")
            if not full_name:
                skipped.append({"document": name, "reason": "never_saved"})
                continue
            if bool(getattr(document, "Saved", False)):
                skipped.append({"document": name, "reason": "already_saved"})
                continue
            try:
                document.Save()
                saved.append(full_name)
            except Exception as exc:
                skipped.append({"document": name, "reason": type(exc).__name__})
        return BackendResult(data={"saved": saved, "skipped": skipped}, checks=["bounded_save_all"])

    if tool == "catia_set_document_properties":
        product = _product_properties(backend)
        before = {key: str(getattr(product, member, "")) for key, member in {
            "part_number": "PartNumber", "revision": "Revision", "definition": "Definition",
            "nomenclature": "Nomenclature",
        }.items()}
        try:
            for key, member in {"part_number": "PartNumber", "revision": "Revision",
                                "definition": "Definition", "nomenclature": "Nomenclature"}.items():
                if key in args:
                    setattr(product, member, args[key])
            after = {key: str(getattr(product, member, "")) for key, member in {
                "part_number": "PartNumber", "revision": "Revision", "definition": "Definition",
                "nomenclature": "Nomenclature",
            }.items()}
            for key, value in args.items():
                if after[key] != str(value):
                    raise VerificationFailureError(f"Property readback differs: {key}")
        except Exception as exc:
            raise PartialMutationError("Document property update failed", {"before": before, "requested": args}) from exc
        return BackendResult(data={"before": before, "after": after}, checks=["document_property_readback"])

    if tool == "catia_add_components":
        product = backend._active_product()
        component_count_before = int(product.Products.Count)
        product.Products.AddComponentsFromFiles(list(args["file_paths"]), "All")
        product.Update()
        component_count_after = int(product.Products.Count)
        if component_count_after - component_count_before != len(args["file_paths"]):
            raise VerificationFailureError("Inserted component count differs")
        return BackendResult(data={"added": args["file_paths"], "count": component_count_after}, checks=["component_count_readback"])

    if tool == "catia_add_product_component":
        product = backend._active_product()
        component = dynamic(product.Products.AddNewProduct(args["part_number"]))
        component.PartNumber = args["part_number"]
        product.Update()
        return BackendResult(data={"name": str(component.Name), "part_number": str(component.PartNumber)},
                             checks=["product_component_readback"])

    if tool == "catia_get_component_position":
        component = dynamic(unique_named(backend._active_product().Products, args["name"]))
        return BackendResult(data={"name": str(component.Name), "position_matrix": _position(component)},
                             checks=["position_readback"])

    if tool == "catia_remove_component":
        product = backend._active_product()
        component = dynamic(unique_named(product.Products, args["name"]))
        component_count_before = int(product.Products.Count)
        product.Products.Remove(component)
        product.Update()
        component_count_after = int(product.Products.Count)
        if component_count_after != component_count_before - 1:
            raise VerificationFailureError("Component removal count mismatch")
        return BackendResult(data={"removed": args["name"], "count": component_count_after}, checks=["component_removed"])

    if tool == "catia_delete_constraint":
        constraints = backend._constraints()
        target = dynamic(unique_named(constraints, args["name"]))
        constraint_count_before = int(constraints.Count)
        _delete_selected(backend._active_document(), target)
        backend._active_product().Update()
        if int(constraints.Count) != constraint_count_before - 1:
            raise VerificationFailureError("Constraint removal count mismatch")
        return BackendResult(data={"deleted": args["name"]}, checks=["constraint_removed"])

    if tool == "catia_create_assembly_constraint":
        kind = args["kind"]
        if kind == "fix":
            result: BackendResult = backend._op_fix_constraint({"component_name": args["component1"]})
        else:
            codes = {"coincidence": 2, "offset": 1, "angle": 6, "parallel": 8,
                     "perpendicular": 11, "contact": 4}
            payload = {"component1": args["component1"], "component2": args["component2"],
                       "element1": args["element1"], "element2": args["element2"]}
            if kind == "offset":
                payload["offset"] = args["value"]
            if kind == "angle":
                payload["angle"] = args["value"]
            result = backend._bi_constraint(payload, codes[kind], kind)
        if args.get("name"):
            constraint = dynamic(unique_named(backend._constraints(), result.data["name"]))
            constraint.Name = args["name"]
            result.data["name"] = str(constraint.Name)
        return result

    if tool.startswith("catia_drawing_"):
        document = _drawing(backend)
        if tool == "catia_drawing_update":
            document.Update()
            return BackendResult(data={"updated": True}, checks=["drawing_updated"])
        sheet = dynamic(unique_named(document.Sheets, args["sheet_name"]))
        view = dynamic(unique_named(sheet.Views, args["view_name"]))
        if tool == "catia_drawing_set_scale":
            scale_before = float(view.Scale)
            view.Scale = float(args["scale"])
            if not math.isclose(float(view.Scale), float(args["scale"]), rel_tol=1e-9):
                raise VerificationFailureError("Drawing scale readback differs")
            return BackendResult(data={"before": scale_before, "after": float(view.Scale)}, checks=["view_scale_readback"])
        if tool == "catia_drawing_delete_view":
            view_count_before = int(sheet.Views.Count)
            _delete_selected(document, view)
            if int(sheet.Views.Count) != view_count_before - 1:
                raise VerificationFailureError("Drawing view removal count mismatch")
            return BackendResult(data={"deleted": args["view_name"]}, checks=["view_removed"])
        collection = view.Dimensions if tool.endswith("dimensions") else view.GeometricElements
        drawing_rows = [{"name": str(item.Name)} for item in items(collection)]
        return BackendResult(data={"items": drawing_rows}, checks=["bounded_drawing_collection_read"])

    if tool == "catia_list_sketches":
        part = backend._active_part()
        sketch_rows: list[dict[str, str]] = []
        for body in items(part.Bodies):
            sketch_rows.extend({"name": str(sketch.Name), "container": str(body.Name)} for sketch in items(body.Sketches))
        for geoset in items(part.HybridBodies, optional=True):
            sketch_rows.extend({"name": str(sketch.Name), "container": str(geoset.Name)} for sketch in items(geoset.HybridSketches))
        return BackendResult(data={"sketches": sketch_rows}, checks=["bounded_sketch_read"])

    if tool == "catia_delete_sketch":
        if backend.current_sketch is not None:
            raise PreMutationError("Close the open sketch before deleting a sketch")
        part = backend._active_part()
        matches: list[Any] = []
        for body in items(part.Bodies):
            matches.extend(sketch for sketch in items(body.Sketches) if str(sketch.Name) == args["name"])
        for geoset in items(part.HybridBodies, optional=True):
            matches.extend(sketch for sketch in items(geoset.HybridSketches) if str(sketch.Name) == args["name"])
        if len(matches) != 1:
            raise PreMutationError(f"Sketch must resolve exactly once; matches={len(matches)}")
        _delete_selected(backend._active_document(), matches[0])
        part.Update()
        return BackendResult(data={"deleted": args["name"]}, checks=["sketch_deleted"])

    if tool == "catia_delete_parameter":
        part = backend._active_part()
        parameter = _unique_parameter(part.Parameters, args["name"])
        actual_name = str(parameter.Name)
        _delete_selected(backend._active_document(), parameter)
        part.Update()
        remaining = [str(item.Name) for item in items(part.Parameters)]
        if actual_name in remaining:
            raise VerificationFailureError("Parameter deletion readback failed")
        return BackendResult(data={"deleted": actual_name}, checks=["unique_parameter_deleted"])

    if tool in {"catia_set_background_color", "catia_set_render_style", "catia_zoom_view"}:
        viewer = backend.app.ActiveWindow.ActiveViewer
        if tool == "catia_set_background_color":
            viewer.PutBackgroundColor([args["red"] / 255, args["green"] / 255, args["blue"] / 255])
            return BackendResult(data=args, checks=["viewer_background_set"])
        if tool == "catia_set_render_style":
            style = {"wireframe": 0, "shading": 1, "shading_with_edges": 2}[args["style"]]
            viewer.RenderingMode = style
            return BackendResult(data={"style": args["style"], "native": int(viewer.RenderingMode)},
                                 checks=["render_mode_readback"])
        viewer.ZoomIn() if args["factor"] > 1 else viewer.ZoomOut()
        return BackendResult(data={"requested_factor": args["factor"], "bounded_step": True}, checks=["viewer_zoom_called"])

    if tool == "catia_measure_angle":
        first_ref, first_identity = resolve(backend, args["first"])
        second_ref, second_identity = resolve(backend, args["second"])
        angle = float(dynamic(backend._spa_workbench().GetMeasurable(first_ref)).GetAngleBetween(second_ref))
        return BackendResult(data={"first": first_identity, "second": second_identity, "angle_deg": angle},
                             checks=["spa_angle_measured"])

    if tool == "catia_list_export_formats":
        return BackendResult(data={"part_product": ["step", "stp", "iges", "igs", "stl"],
                                   "drawing": ["pdf", "dwg", "dxf"]}, checks=["closed_format_allowlist"])

    raise UnsupportedCapabilityError("Completion operation is not implemented")
