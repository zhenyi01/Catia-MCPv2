"""Bounded module operations executed only on the existing CATIA STA thread."""
from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.module_contracts import MODULE_MODELS, MODULE_MUTATIONS


def items(collection: Any, *, optional: bool = False) -> list[Any]:
    if collection is None:
        if optional:
            return []  # R31 can return a null optional HybridBodies collection.
        raise VerificationFailureError("Required native collection is null")
    return [dynamic(collection.Item(i)) for i in range(1, bounded_count(collection) + 1)]


def tree(part: Any, limit: int, depth_limit: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def visit(parent: Any, collections: tuple[str, ...], path: list[dict[str, str]], depth: int) -> None:
        for coll_name in collections:
            for obj in items(getattr(parent, coll_name), optional=coll_name == "HybridBodies"):
                if len(rows) >= limit or depth > depth_limit:
                    raise VerificationFailureError("Feature tree limit exceeded; no truncated success")
                current = [*path, {"collection": coll_name, "name": str(obj.Name)}]
                rows.append({"name": str(obj.Name), "type": kind(obj), "path": current})
                if coll_name == "Bodies":
                    visit(obj, ("Shapes", "Sketches", "HybridBodies"), current, depth + 1)
                elif coll_name == "HybridBodies":
                    visit(obj, ("HybridShapes", "HybridSketches", "HybridBodies"), current, depth + 1)
    visit(part, ("Bodies", "HybridBodies", "AxisSystems"), [], 1)
    return rows


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    if tool not in MODULE_MODELS:
        raise UnsupportedCapabilityError("Unknown module operation")
    args = MODULE_MODELS[tool].model_validate(args).model_dump()
    if tool == "catia_list_windows":
        return BackendResult(data={"windows": [{"caption": str(w.Caption)} for w in items(backend.app.Windows)]}, checks=["native_windows_read"])
    if tool.startswith("catia_drawing_list_"):
        doc = backend._active_document()
        if backend._document_kind(doc) != "Drawing":
            raise UnsupportedCapabilityError("Requires an active CATDrawing")
        if tool.endswith("sheets"):
            rows = [{"name": str(s.Name), "scale": float(s.Scale)} for s in items(doc.Sheets)]
        else:
            sheet = dynamic(unique_named(doc.Sheets, args["sheet_name"]))
            if tool.endswith("views"):
                rows = [{"name": str(v.Name), "scale": float(v.Scale), "x_mm": float(v.x), "y_mm": float(v.y)} for v in items(sheet.Views)]
            else:
                view = dynamic(unique_named(sheet.Views, args["view_name"]))
                rows = [{"name": str(t.Name), "text": str(t.Text), "x_mm": float(t.x), "y_mm": float(t.y)} for t in items(view.Texts)]
        return BackendResult(data={"items": rows}, checks=["bounded_drawing_read"])
    part = backend._active_part()
    if tool == "catia_get_feature_tree":
        return BackendResult(data={"nodes": tree(part, args["max_nodes"], args["max_depth"]),
            "scope": "Bodies, Shapes, Sketches, HybridBodies, HybridShapes, HybridSketches, AxisSystems; excludes OrderedGeometricalSets",
            "identity_boundary": "Names are readback paths; duplicate names must not be used as unique selectors"}, checks=["bounded_tree_read"])
    if tool == "catia_get_parameter":
        parameter = dynamic(unique_named(part.Parameters, args["name"]))
        return BackendResult(data={"name": str(parameter.Name), "display": str(parameter.ValueAsString()),
            "read_only": bool(parameter.ReadOnly)}, checks=["exact_parameter_read"])
    if tool in {"catia_list_relations", "catia_list_design_tables"}:
        rows = []
        for relation in items(part.Relations):
            actual_type = kind(relation)
            if tool == "catia_list_design_tables" and actual_type != "DesignTable":
                continue
            row: dict[str, Any] = {"name": str(relation.Name), "type": actual_type}
            if actual_type == "DesignTable":
                row.update(configuration=int(relation.Configuration), configurations=int(relation.ConfigurationsNb))
            rows.append(row)
        return BackendResult(data={"relations": rows}, checks=["bounded_relations_read"])
    if tool not in MODULE_MUTATIONS:
        raise UnsupportedCapabilityError("Unknown module mutation")
    if backend.current_sketch is not None:
        raise PreMutationError("Close the sketch editor before changing features or relations")
    if tool == "catia_delete_relation":
        obj = dynamic(unique_named(part.Relations, args["name"]))
        if kind(obj) != "Formula":
            raise PreMutationError("Only Formula deletion is supported; other relation types need separate validation")
        before_count = bounded_count(part.Relations)
        deleted_relation = {"name": str(obj.Name), "type": kind(obj), "active": bool(obj.Activated)}
        try:
            part.Relations.Remove(args["name"])
            part.Update()
            after_names = [str(relation.Name) for relation in items(part.Relations)]
            if args["name"] in after_names or bounded_count(part.Relations) != before_count - 1:
                raise VerificationFailureError("Native relation deletion readback failed")
        except Exception as exc:
            raise PartialMutationError("Relation deletion failed; inspect retained native state before retry", {
                "tool": tool, "before": deleted_relation,
            }) from exc
        return BackendResult(data={"deleted": deleted_relation, "remaining_relations": after_names},
                             checks=["exact_formula_deleted", "native_relation_count_decremented", "part_updated"])
    if tool == "catia_set_relation_active":
        obj = dynamic(unique_named(part.Relations, args["name"]))
        if kind(obj) != "Formula":
            raise PreMutationError("Only Formula activation is supported; other relation types need separate validation")
        before: Any = bool(obj.Activated)
        desired: Any = args["active"]
    else:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        obj = dynamic(unique_named(body.Shapes, args["feature_name"]))
        before = str(obj.Name) if tool == "catia_rename_feature" else not bool(part.IsInactive(obj))
        desired = args["new_name"] if tool == "catia_rename_feature" else args["active"]
        if tool == "catia_rename_feature" and before != desired and any(str(item.Name) == desired for item in items(body.Shapes)):
            raise PreMutationError("Target feature name already exists")
    if before == desired:
        return BackendResult(data={"before": before, "after": desired, "changed": False}, checks=["native_no_change"])
    try:
        after: Any
        if tool == "catia_rename_feature":
            obj.Name = desired
            after = str(obj.Name)
        elif tool == "catia_set_feature_active":
            if desired:
                part.Activate(obj)
            else:
                part.Inactivate(obj)
            part.Update()
            after = not bool(part.IsInactive(obj))
        else:
            if desired:
                obj.Activate()
            else:
                obj.Deactivate()
            part.Update()
            after = bool(obj.Activated)
        if after != desired:
            raise VerificationFailureError("Native mutation readback differs from requested value")
    except Exception as exc:
        raise PartialMutationError("Module mutation failed; inspect retained native state before retry", {"tool": tool, "before": before, "requested": desired}) from exc
    return BackendResult(data={"before": before, "after": after, "changed": True,
                               "geometric_compliance_verified": False}, checks=["native_mutation_readback"])
