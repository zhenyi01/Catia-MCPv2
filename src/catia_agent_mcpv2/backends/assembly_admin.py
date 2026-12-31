"""R31 component instance management and bounded BOM CSV export."""
from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Any

from catia_agent_mcpv2.assembly_admin_contracts import ASSEMBLY_ADMIN_MODELS
from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic
from catia_agent_mcpv2.backends.inspection import bom
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    internal = dict(raw)
    temporary_name = internal.pop("_temporary_path", None)
    args = ASSEMBLY_ADMIN_MODELS[tool].model_validate(internal).model_dump(exclude_none=True)
    product = backend._active_product()

    if tool == "catia_export_bom_csv":
        rows = bom(product)
        target = Path(args["file_path"])
        temporary = Path(temporary_name) if temporary_name else target
        fieldnames = ["part_number", "reference_name", "source_file", "quantity", "instance_paths"]
        try:
            with temporary.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames)
                writer.writeheader()
                for row in rows:
                    writer.writerow({**row, "instance_paths": " | ".join(row["instance_paths"])})
            if temporary != target:
                os.replace(temporary, target)
        except Exception:
            if temporary != target and temporary.exists():
                temporary.unlink()
            raise
        if not target.is_file() or target.stat().st_size == 0:
            raise VerificationFailureError("BOM CSV was not created")
        return BackendResult(data={"file_path": str(target), "rows": len(rows), "bytes": target.stat().st_size,
                                   "leaf_instance_count": sum(row["quantity"] for row in rows)},
                             checks=["bounded_reference_identity_bom", "bom_csv_non_empty", "atomic_replace"])

    component = dynamic(unique_named(product.Products, args["name"]))
    checkpoint = {"source_instance": str(component.Name), "source_part_number": str(component.PartNumber)}
    try:
        if tool == "catia_activate_component_shape":
            if not bool(component.HasAMasterShapeRepresentation()):
                raise PreMutationError("Component has no master shape representation")
            component.ActivateDefaultShape()
            active = str(component.GetActiveShapeName())
            expected = str(component.GetDefaultShapeName())
            if active != expected:
                raise VerificationFailureError("Active component shape differs from its default shape")
            return BackendResult(data={"name": str(component.Name), "active_shape": active},
                                 checks=["default_shape_activated", "active_shape_readback"])

        if args.get("new_name") and any(
            str(product.Products.Item(index).Name) == args["new_name"]
            for index in range(1, int(product.Products.Count) + 1)
        ):
            raise PreMutationError("Requested duplicate instance name already exists")
        count_before = int(product.Products.Count)
        duplicate = dynamic(product.Products.AddComponent(component.ReferenceProduct))
        if args.get("new_name"):
            duplicate.Name = args["new_name"]
        product.Update()
        if int(product.Products.Count) != count_before + 1:
            raise VerificationFailureError("Component duplicate count readback failed")
        if str(duplicate.ReferenceProduct.PartNumber) != str(component.ReferenceProduct.PartNumber):
            raise VerificationFailureError("Duplicate does not share the source reference product")
        backend._refresh()
        return BackendResult(data={"source_name": str(component.Name), "name": str(duplicate.Name),
                                   "part_number": str(duplicate.PartNumber), "count": int(product.Products.Count),
                                   "checkpoint": checkpoint},
                             checks=["component_instance_count_incremented", "reference_product_identity_readback"])
    except PreMutationError:
        raise
    except Exception as exc:
        raise PartialMutationError(
            "Component administration failed; inspect the retained product before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
