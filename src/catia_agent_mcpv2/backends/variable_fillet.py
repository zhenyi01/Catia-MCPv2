"""Single-edge, linear R31 variable fillet with native endpoint readback."""
from __future__ import annotations

import math
from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error


def edge_reference(backend: Any, body: Any, name: str) -> Any:
    selection = backend._active_document().Selection
    saved = [selection.Item2(i).Value for i in range(1, int(selection.Count2) + 1)]
    try:
        selection.Clear()
        selection.Add(body)
        selection.Search("Topology.CGMEdge,sel")
        count = int(selection.Count2)
        if count > 10000:
            raise PreMutationError("Body edge inventory exceeds 10000")
        refs = [selection.Item2(i).Reference for i in range(1, count + 1)]
        matches = [ref for ref in refs if display(ref) == name]
        if len(matches) != 1:
            raise PreMutationError("Edge must identify exactly one current target Body edge")
        return matches[0]
    finally:
        selection.Clear()
        for value in saved:
            selection.Add(value)


def definition(feature: Any) -> dict[str, Any]:
    if kind(feature) != "VarRadEdgeFillet":
        raise PreMutationError("Feature is not a native VarRadEdgeFillet")
    vertices = dynamic(feature.ImposedVertices)
    edges = dynamic(feature.EdgesToFillet)
    if int(vertices.Count) != 2 or int(edges.Count) != 1:
        raise PreMutationError("Only one edge and two native endpoints are supported")
    if int(feature.FilletVariation) != 0 or int(feature.EdgePropagation) != 0:
        raise PreMutationError("Only linear variation without tangency propagation is supported")
    return {
        "edge": display(edges.Item(1)),
        "endpoints": [display(vertices.Item(i)) for i in (1, 2)],
        "first_radius_mm": float(feature.ImposedVertexRadius(vertices.Item(1)).Value),
        "second_radius_mm": float(feature.ImposedVertexRadius(vertices.Item(2)).Value),
        "variation": "linear",
        "propagation": "minimal",
        "endpoint_order": "CATIA ImposedVertices order; not a geometric start/end guarantee",
    }


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    create = tool == "catia_create_variable_fillet"
    read = tool == "catia_get_variable_fillet"
    part = backend._active_part()
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(body.Name) != str(part.MainBody.Name):
            raise PreMutationError("Variable fillet requires the explicit MainBody")
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before accessing a variable fillet")
        previous = {}
        feature: Any = None
        edge = None
        if create:
            count = int(body.Shapes.Count)
            if not count or any(str(body.Shapes.Item(i).Name) == args["name"] for i in range(1, count + 1)):
                raise PreMutationError("A solid and a unique feature name are required")
            edge = edge_reference(backend, body, args["edge"])
        else:
            feature = dynamic(unique_named(body.Shapes, args["name"]))
            previous = definition(feature)
        if read:
            return BackendResult(data={**previous, "name": str(feature.Name),
                "up_to_date": bool(part.IsUpToDate(feature)), "inactive": bool(part.IsInactive(feature))},
                checks=["native_variable_fillet_definition_read"])
        before = backend._body_volume_mm3_best_effort()
        if before is None or not math.isfinite(before) or before <= 0:
            raise PreMutationError("MainBody must be a measurable solid")
    except Exception as exc:
        if isinstance(exc, PreMutationError):
            raise
        raise PreMutationError(public_error(exc)) from exc
    checkpoint: dict[str, Any] = {"body_name": args["body_name"], "name": args["name"],
        "previous_definition": previous, "volume_before_mm3": before,
        "persistent_file_checkpoint": False}
    try:
        if create:
            part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
            feature = dynamic(part.ShapeFactory.AddNewEdgeFilletWithVaryingRadius(
                edge, 0, 0, min(args["first_radius_mm"], args["second_radius_mm"])))
            feature.Name = args["name"]
            checkpoint["created_feature"] = str(feature.Name)
            part.InWorkObject = feature
            part.UpdateObject(feature)
            definition(feature)
        vertices = dynamic(feature.ImposedVertices)
        for index, key in enumerate(("first_radius_mm", "second_radius_mm"), start=1):
            feature.ImposedVertexRadius(vertices.Item(index)).Value = args[key]
        part.UpdateObject(feature)
        observed = definition(feature)
        checkpoint["observed_definition"] = observed
        if not all(math.isclose(observed[key], args[key], rel_tol=1e-8, abs_tol=1e-7)
                   for key in ("first_radius_mm", "second_radius_mm")):
            raise VerificationFailureError("Variable fillet radius readback differs")
        after = backend._body_volume_mm3_best_effort()
        if after is None or not math.isfinite(after) or after <= 0:
            raise VerificationFailureError("Variable fillet did not retain a measurable solid")
        if create and after >= before - 1e-7:
            raise VerificationFailureError("Convex variable fillet must remove measurable material")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Variable fillet is inactive or not up to date")
        backend._refresh()
        return BackendResult(data={**observed, "name": str(feature.Name), "checkpoint": checkpoint,
            "volume_before_mm3": before, "volume_after_mm3": after},
            checks=["r31_varying_radius_signature", "native_endpoint_radius_readback",
                    "native_feature_updated", "measurable_solid"])
    except Exception as exc:
        raise PartialMutationError("Variable fillet failed; inspect the retained feature before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False}) from exc
