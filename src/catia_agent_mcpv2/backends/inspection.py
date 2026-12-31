"""Bounded COM reads; called exclusively by RealComBackend on its STA thread."""
from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    UnsupportedCapabilityError,
    VerificationFailureError,
)

INSPECTION_NAMES = frozenset({"catia_list_bodies", "catia_list_hybrid_bodies",
                             "catia_list_axis_systems", "catia_list_publications", "catia_get_bom"})
MAX_NODES = 10000
MAX_DEPTH = 32


def bounded_count(collection: Any) -> int:
    count = int(collection.Count)
    if not 0 <= count <= MAX_NODES:
        raise VerificationFailureError("Collection exceeds inspection limit of 10000; no partial success")
    return count


def bom(product: Any) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    visited = 0

    def visit(obj: Any, path: str, depth: int, root: bool = False) -> None:
        nonlocal visited
        visited += 1
        if visited > MAX_NODES or depth > MAX_DEPTH:
            raise VerificationFailureError("BOM exceeds node/depth limit; no partial success")
        children = obj.Products
        count = bounded_count(children)
        if count:
            for i in range(1, count + 1):
                child = children.Item(i)
                visit(child, f"{path}/{i}:{child.Name}", depth + 1)
            return
        if root:
            return
        reference = obj.ReferenceProduct
        part_number, reference_name = str(reference.PartNumber), str(reference.Name)
        try:
            source = str(reference.Parent.FullName)
        except Exception as exc:
            raise VerificationFailureError("Cannot resolve BOM reference source; refusing ambiguous aggregation") from exc
        # Unsaved references without a durable source remain separate; same part number is not identity.
        key = (source.casefold() if source else path, reference_name, part_number)
        row = groups.setdefault(key, {"part_number": part_number, "reference_name": reference_name,
                                     "source_file": source or None, "quantity": 0, "instance_paths": []})
        row["quantity"] += 1
        row["instance_paths"].append(path)

    visit(product, str(product.Name), 0, root=True)
    return sorted(groups.values(), key=lambda row: (row["part_number"], row["source_file"] or "", row["reference_name"]))


def execute(backend: Any, name: str) -> BackendResult:
    if name not in INSPECTION_NAMES:
        raise UnsupportedCapabilityError(f"Unknown inspection: {name}")
    if name == "catia_get_bom":
        if backend._document_kind(backend._active_document()) != "Product":
            raise UnsupportedCapabilityError("BOM requires an active CATProduct document")
        rows = bom(backend._active_product())
        return BackendResult(data={"items": rows, "leaf_instance_count": sum(r["quantity"] for r in rows),
                                   "scope": "leaf_instances", "engineering_release_verified": False},
                             checks=["bounded_reference_identity_bom"])
    if name == "catia_list_publications":
        coll = backend._active_document().Product.Publications
        rows = []
        for i in range(1, bounded_count(coll) + 1):
            pub = coll.Item(i)
            row: dict[str, Any] = {"name": str(pub.Name)}
            try:
                row["reference_display_name"] = str(pub.Valuation.DisplayName)
                row["resolved"] = bool(row["reference_display_name"])
            except Exception:
                row.update(reference_display_name=None, resolved=False)
            rows.append(row)
        return BackendResult(data={"publications": rows}, checks=["publications_read"],
                             warnings=["UNRESOLVED_PUBLICATIONS"] if any(not r["resolved"] for r in rows) else [])
    part = backend._active_part()
    if name == "catia_list_bodies":
        bodies = part.Bodies
        rows = []
        for i in range(1, bounded_count(bodies) + 1):
            body = bodies.Item(i)
            rows.append({"index": i, "path": f"Bodies/{i}", "name": str(body.Name),
                         "feature_count": int(body.Shapes.Count), "sketch_count": int(body.Sketches.Count)})
        return BackendResult(data={"bodies": rows, "main_body": str(part.MainBody.Name)}, checks=["bodies_read"])
    if name == "catia_list_axis_systems":
        coll = part.AxisSystems
        rows = []
        for i in range(1, bounded_count(coll) + 1):
            axis = coll.Item(i)
            rows.append({"index": i, "name": str(axis.Name), "type": int(axis.Type), "is_current": bool(axis.IsCurrent)})
        return BackendResult(data={"axis_systems": rows, "coordinate_vectors": "not_requested"}, checks=["axis_systems_read"])
    rows = []

    def visit(collection: Any, path: str, depth: int) -> None:
        if depth > MAX_DEPTH:
            raise VerificationFailureError("Geometrical set depth exceeds limit")
        for i in range(1, bounded_count(collection) + 1):
            if len(rows) >= MAX_NODES:
                raise VerificationFailureError("Geometrical set count exceeds limit")
            item = collection.Item(i)
            item_path = f"{path}/HybridBodies/{i}".lstrip("/")
            rows.append({"path": item_path, "name": str(item.Name), "shape_count": int(item.HybridShapes.Count)})
            visit(item.HybridBodies, item_path, depth + 1)

    visit(part.HybridBodies, "", 0)
    return BackendResult(data={"hybrid_bodies": rows}, checks=["bounded_geometrical_sets_read"])
