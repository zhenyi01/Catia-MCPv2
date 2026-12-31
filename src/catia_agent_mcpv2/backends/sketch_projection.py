"""Current-open-sketch construction line and simple 3D projection operations."""
from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind, resolve
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.sketch_projection_contracts import SKETCH_PROJECTION_MODELS


def _name_available(sketch: Any, name: str | None) -> None:
    if name is None:
        return
    if any(str(sketch.GeometricElements.Item(index).Name) == name
           for index in range(1, bounded_count(sketch.GeometricElements) + 1)):
        raise PreMutationError("Sketch geometry name already exists")


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = SKETCH_PROJECTION_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    sketch, factory = backend._require_sketch()
    if str(sketch.Name) != args["sketch_name"]:
        raise PreMutationError("Open sketch name differs from the requested sketch")
    _name_available(sketch, args.get("name"))
    before = bounded_count(sketch.GeometricElements)
    checkpoint = {"sketch_name": str(sketch.Name), "geometry_count_before": before}
    try:
        if tool == "catia_sketch_construction_line":
            geometry = dynamic(factory.CreateLine(
                float(args["x1_mm"]), float(args["y1_mm"]),
                float(args["x2_mm"]), float(args["y2_mm"]),
            ))
            geometry.Construction = True
            source_description = None
        else:
            source_ref, source_description = resolve(backend, args["source"])
            geometry = dynamic(factory.CreateProjection(source_ref))
        if args.get("name"):
            geometry.Name = args["name"]
        sketch.Evaluate()
        after = bounded_count(sketch.GeometricElements)
        if after <= before:
            raise VerificationFailureError("Sketch geometry count did not increase")
        if tool == "catia_sketch_construction_line" and not bool(geometry.Construction):
            raise VerificationFailureError("Construction flag readback differs")
        checkpoint["created_geometry"] = str(geometry.Name)
        backend._refresh()
        data = {"sketch": str(sketch.Name), "name": str(geometry.Name), "type": kind(geometry),
                "geometry_count_before": before, "geometry_count_after": after, "checkpoint": checkpoint}
        if tool == "catia_sketch_construction_line":
            data["construction"] = bool(geometry.Construction)
        else:
            data["source"] = source_description
            data["association_scope"] = "native projection created; update propagation not full-certified"
        return BackendResult(data=data, checks=["open_sketch_identity", "geometry_count_increased", "native_geometry_readback"])
    except Exception as exc:
        raise PartialMutationError(
            "Sketch operation failed; inspect the retained open sketch before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
