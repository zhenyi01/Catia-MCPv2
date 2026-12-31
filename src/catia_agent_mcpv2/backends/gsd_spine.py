"""R31 native GSD Spine adapter."""
from __future__ import annotations

from typing import Any

import pythoncom

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind, resolve
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.backends.lofts import INT_IN, REF_OUT, display, outputs
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.gsd_spine_contracts import GSD_SPINE_MODELS


def _out_reference(feature: Any, member: str, index: int) -> Any:
    value = outputs(feature, member, (INT_IN, REF_OUT), index)
    return value[0] if isinstance(value, tuple) else value


def definition(feature: Any) -> dict[str, Any]:
    section_count = int(feature.GetNumberOfSections())
    guide_count = int(feature.GetNumberOfGuides())
    if not 2 <= section_count <= 100 or not 0 <= guide_count <= 20:
        raise VerificationFailureError("Spine input count is outside the inspection bound")
    sections = [display(_out_reference(feature, "GetSection", index)) for index in range(1, section_count + 1)]
    guides = [display(_out_reference(feature, "GetGuide", index)) for index in range(1, guide_count + 1)]
    try:
        start_point = display(feature.StartPoint)
    except pythoncom.com_error:
        start_point = None
    return {
        "sections": sections,
        "guides": guides,
        "section_count": section_count,
        "guide_count": guide_count,
        "start_point": start_point,
        "orientation": int(feature.Orientation),
    }


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = GSD_SPINE_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    create = tool == "catia_create_spine"
    part = backend._active_part()
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeSpine":
            raise PreMutationError("Requested feature type differs from the command")
        if not create:
            data = definition(feature)
            return BackendResult(
                data={"name": str(feature.Name), **data, "up_to_date": bool(part.IsUpToDate(feature)),
                      "inactive": bool(part.IsInactive(feature))},
                checks=["native_spine_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before creating a Spine")
        if any(str(geoset.HybridShapes.Item(index).Name) == args["name"]
               for index in range(1, bounded_count(geoset.HybridShapes) + 1)):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        sections = [resolve(backend, value) for value in args["sections"]]
        guides = [resolve(backend, value) for value in args.get("guides", [])]
        start = resolve(backend, args["start_point"]) if args.get("start_point") else None
        section_names = [display(value[0]) for value in sections]
        guide_names = [display(value[0]) for value in guides]
        if len(section_names) != len(set(section_names)) or len(guide_names) != len(set(guide_names)):
            raise PreMutationError("Spine inputs must resolve to unique native references")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc

    checkpoint = {"name": args["name"], "geoset_name": args["geoset_name"],
                  "persistent_file_checkpoint": False}
    old_tip = part.InWorkObject
    try:
        feature = dynamic(part.HybridShapeFactory.AddNewSpine())
        feature.Name = args["name"]
        for reference, _description in sections:
            feature.AddSection(reference)
        for reference, _description in guides:
            feature.AddGuide(reference)
        if start is not None:
            feature.SetStartPoint(start[0])
        feature.Orientation = int(args["orientation"])
        geoset.AppendHybridShape(feature)
        checkpoint["created_feature"] = str(feature.Name)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        if observed["sections"] != section_names or observed["guides"] != guide_names:
            raise VerificationFailureError("Spine native input references differ from request")
        expected_start = display(start[0]) if start else None
        if observed["start_point"] != expected_start or observed["orientation"] != args["orientation"]:
            raise VerificationFailureError("Spine start point or orientation differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Spine is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={"name": str(feature.Name), **observed,
                  "inputs": {"sections": [value[1] for value in sections],
                             "guides": [value[1] for value in guides],
                             "start_point": start[1] if start else None},
                  "checkpoint": checkpoint},
            checks=["native_spine_reference_readback", "native_spine_updated"],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "Spine failed; inspect the retained native feature before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
