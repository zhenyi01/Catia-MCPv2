"""Native SPA geometric interrogation."""
from __future__ import annotations

import math
from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind, resolve
from catia_agent_mcpv2.backends.joins import read_settings
from catia_agent_mcpv2.backends.parametric import array_output
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.spa_geometry_contracts import SPA_GEOMETRY_MODELS


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    if tool not in SPA_GEOMETRY_MODELS:
        raise UnsupportedCapabilityError("Unknown SPA geometry operation")
    args = SPA_GEOMETRY_MODELS[tool].model_validate(raw).model_dump()
    if tool == "catia_check_surface_quality":
        return surface_quality(backend, args)
    reference = backend._exact_brep_reference(args["brep_name"])
    measurable = dynamic(backend._spa_workbench().GetMeasurable(reference))
    values = array_output(measurable, "GetPlane", 9)
    first = values[3:6]
    second = values[6:9]
    normal = [
        first[1] * second[2] - first[2] * second[1],
        first[2] * second[0] - first[0] * second[2],
        first[0] * second[1] - first[1] * second[0],
    ]
    magnitude = math.sqrt(sum(value * value for value in normal))
    if magnitude < 1e-12:
        raise VerificationFailureError("Face plane directions do not define a normal")
    normal = [value / magnitude for value in normal]
    return BackendResult(
        data={
            "brep_name": args["brep_name"],
            "origin_mm": values[:3],
            "direction_1": first,
            "direction_2": second,
            "normal": normal,
            "area_mm2": float(measurable.Area) * 1_000_000.0,
        },
        checks=["spa_plane_read", "spa_area_read", "unit_normal_verified"],
    )


def _path_object(part: Any, spec: dict[str, Any]) -> Any | None:
    if spec["kind"] != "path":
        return None
    obj = part
    for step in spec["path"]:
        obj = dynamic(unique_named(getattr(obj, step["collection"]), step["name"]))
    return obj


def surface_quality(backend: Any, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    workbench = backend._spa_workbench()
    references = []
    rows = []
    for index, spec in enumerate(args["elements"], start=1):
        reference, description = resolve(backend, spec)
        measurable = dynamic(workbench.GetMeasurable(reference))
        area = float(measurable.Area) * 1_000_000.0
        if not math.isfinite(area) or area <= 0:
            raise VerificationFailureError(f"Element {index} is not a measurable surface")
        obj = _path_object(part, spec)
        row: dict[str, Any] = {
            "index": index,
            "reference": description,
            "area_mm2": area,
            "center_mm": array_output(measurable, "GetCOG", 3),
            "up_to_date": bool(part.IsUpToDate(obj)) if obj is not None else None,
            "inactive": bool(part.IsInactive(obj)) if obj is not None else None,
        }
        if obj is not None and kind(obj) == "HybridShapeAssemble":
            row["join_settings"] = read_settings(obj)
        references.append(reference)
        rows.append(row)
    gaps = []
    for first, second in args["gap_pairs"]:
        measurable = dynamic(workbench.GetMeasurable(references[first - 1]))
        distance_mm = float(measurable.GetMinimumDistance(references[second - 1]))
        if not math.isfinite(distance_mm) or distance_mm < 0:
            raise VerificationFailureError("SPA returned an invalid minimum distance")
        gaps.append({"first": first, "second": second, "minimum_distance_mm": distance_mm})
    return BackendResult(
        data={
            "elements": rows,
            "gaps": gaps,
            "updated_by_command": False,
            "scope": "Current native state; this read-only command never calls UpdateObject",
        },
        checks=["spa_surface_area_read", "spa_requested_gap_pairs_read", "no_implicit_update"],
    )
