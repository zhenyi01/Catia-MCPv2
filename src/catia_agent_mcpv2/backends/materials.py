"""R31 native material catalog and assignment adapter."""
from __future__ import annotations

from typing import Any

import pythoncom

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic
from catia_agent_mcpv2.backends.module_ops import items
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.material_contracts import MATERIAL_MODELS

REF_IN = (pythoncom.VT_DISPATCH, 1)
REF_OUT = (pythoncom.VT_DISPATCH | pythoncom.VT_BYREF, 2)


def _document_key(document: Any) -> tuple[str, str]:
    return (str(getattr(document, "FullName", "") or "").casefold(), str(document.Name).casefold())


def _document_snapshot(backend: Any) -> set[tuple[str, str]]:
    return {_document_key(document) for document in items(backend.app.Documents)}


def _close_new_catalog_documents(backend: Any, before: set[tuple[str, str]]) -> None:
    for index in range(int(backend.app.Documents.Count), 0, -1):
        document = dynamic(backend.app.Documents.Item(index))
        full_name = str(getattr(document, "FullName", "") or "")
        if _document_key(document) not in before and full_name.casefold().endswith((".catmaterial", ".catfct")):
            document.Close()


def _manager(part: Any) -> Any:
    try:
        return dynamic(part.GetItem("CATMatManagerVBExt"))
    except Exception as exc:
        raise UnsupportedCapabilityError("CATIA material manager is unavailable") from exc


def _target(part: Any, body_name: str | None) -> tuple[Any, str, str]:
    if body_name:
        body = dynamic(unique_named(part.Bodies, body_name))
        return body, "body", str(body.Name)
    return part, "part", str(part.Name)


def _get_material(manager: Any, target: Any, target_kind: str) -> Any | None:
    member = "GetMaterialOnBody" if target_kind == "body" else "GetMaterialOnPart"
    dispatch = manager._oleobj_
    try:
        value = dispatch.InvokeTypes(
            dispatch.GetIDsOfNames(member), 0, pythoncom.DISPATCH_METHOD,
            (pythoncom.VT_EMPTY, 0), (REF_IN, REF_OUT), target,
        )
    except pythoncom.com_error:
        return None
    if isinstance(value, tuple):
        value = value[0]
    return dynamic(value) if value is not None else None


def _identity(material: Any | None) -> dict[str, Any]:
    if material is None:
        return {"assigned": False, "name": None, "family": None}
    parent = getattr(material, "Parent", None)
    return {"assigned": True, "name": str(material.Name),
            "family": str(parent.Name) if parent is not None and hasattr(parent, "Name") else None}


def _catalog_rows(backend: Any, args: dict[str, Any]) -> list[dict[str, str]]:
    before = _document_snapshot(backend)
    catalog = None
    rows: list[dict[str, str]] = []
    try:
        catalog = dynamic(backend.app.Documents.Open(args["catalog_path"]))
        for family in items(catalog.Families):
            family = dynamic(family)
            family_name = str(family.Name)
            if args.get("family_name") and family_name != args["family_name"]:
                continue
            for material in items(family.Materials):
                rows.append({"family": family_name, "material": str(material.Name)})
                if len(rows) >= args["limit"]:
                    return rows
        return rows
    finally:
        if catalog is not None:
            catalog.Close()
        _close_new_catalog_documents(backend, before)


def _catalog_material(
    backend: Any, path: str, family_name: str, material_name: str
) -> tuple[Any, Any, set[tuple[str, str]]]:
    before = _document_snapshot(backend)
    catalog = dynamic(backend.app.Documents.Open(path))
    try:
        family = dynamic(unique_named(catalog.Families, family_name))
        material = dynamic(unique_named(family.Materials, material_name))
        return catalog, material, before
    except Exception:
        catalog.Close()
        raise


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    if tool not in MATERIAL_MODELS:
        raise UnsupportedCapabilityError("Unknown material operation")
    args = MATERIAL_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    if tool == "catia_list_materials":
        rows = _catalog_rows(backend, args)
        return BackendResult(data={"catalog_path": args["catalog_path"], "materials": rows,
                                   "count": len(rows), "truncated": len(rows) == args["limit"]},
                             checks=["bounded_native_material_catalog_read"])

    part = backend._active_part()
    manager = _manager(part)
    target, target_kind, target_name = _target(part, args.get("body_name"))
    if tool in {"catia_get_material", "catia_get_material_properties"}:
        material = _get_material(manager, target, target_kind)
        data = {**_identity(material), "target_kind": target_kind, "target_name": target_name}
        if tool == "catia_get_material_properties":
            properties: dict[str, Any] = {}
            unavailable: list[str] = []
            if material is not None and bool(material.ExistAnalysisData()):
                analysis = dynamic(material.AnalysisMaterial)
                for label in args["labels"]:
                    try:
                        properties[label] = analysis.GetValue(label)
                    except pythoncom.com_error:
                        unavailable.append(label)
                data["analysis_type"] = str(analysis.GetType())
            else:
                unavailable = list(args["labels"])
                data["analysis_type"] = None
            data.update(properties=properties, unavailable_labels=unavailable)
        return BackendResult(data=data, checks=["native_material_assignment_read"])

    before = _identity(_get_material(manager, target, target_kind))
    checkpoint = {"target_kind": target_kind, "target_name": target_name,
                  "previous_material": before, "persistent_file_checkpoint": False}
    catalog = None
    catalog_documents_before: set[tuple[str, str]] | None = None
    try:
        member = "ApplyMaterialOnBody" if target_kind == "body" else "ApplyMaterialOnPart"
        if tool == "catia_apply_material":
            catalog, material, catalog_documents_before = _catalog_material(
                backend, args["catalog_path"], args["family_name"], args["material_name"]
            )
            getattr(manager, member)(target, material, int(args["link_mode"]))
            expected_name = args["material_name"]
        else:
            if not before["assigned"]:
                raise PreMutationError("No material is assigned to the requested target")
            getattr(manager, member)(target, None, int(args["link_mode"]))
            expected_name = None
        part.Update()
        after = _identity(_get_material(manager, target, target_kind))
        if after["name"] != expected_name:
            raise VerificationFailureError("Material assignment readback differs from request")
        backend._refresh()
        return BackendResult(data={"before": before, "after": after, "target_kind": target_kind,
                                   "target_name": target_name, "checkpoint": checkpoint},
                             checks=["native_material_assignment_readback", "part_updated"])
    except PreMutationError:
        raise
    except Exception as exc:
        raise PartialMutationError(
            "Material operation failed; inspect the retained native assignment before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
    finally:
        if catalog is not None:
            catalog.Close()
        if catalog_documents_before is not None:
            _close_new_catalog_documents(backend, catalog_documents_before)
