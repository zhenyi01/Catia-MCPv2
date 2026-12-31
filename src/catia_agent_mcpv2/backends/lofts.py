"""R31 surface Loft adapter. Getter signatures verified from installed type library."""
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
from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error

COUPLING = {"ratio": 1, "tangency": 2, "tangency_curvature": 3, "vertices": 4}
REF_OUT = (pythoncom.VT_DISPATCH | pythoncom.VT_BYREF, 2)
INT_OUT = (pythoncom.VT_I4 | pythoncom.VT_BYREF, 2)
INT_IN = (pythoncom.VT_I4, 1)


def outputs(obj: Any, member: str, signature: tuple[Any, ...], *args: Any) -> Any:
    dispatch = obj._oleobj_
    return dispatch.InvokeTypes(dispatch.GetIDsOfNames(member), 0, pythoncom.DISPATCH_METHOD,
                                (pythoncom.VT_EMPTY, 0), signature, *args)


def display(ref: Any) -> str | None:
    return str(dynamic(ref).DisplayName) if ref is not None else None


def section(feature: Any, index: int) -> dict[str, Any]:
    curve, orientation, point = outputs(feature, "GetSectionFromLoft", (INT_IN, REF_OUT, INT_OUT, REF_OUT), index)
    return {"index": index, "curve": display(curve), "orientation": int(orientation), "closing_point": display(point)}


def settings(feature: Any) -> dict[str, Any]:
    value = int(get_scalar(feature, "SectionCoupling"))
    return {"coupling": next((k for k, v in COUPLING.items() if v == value), f"unknown:{value}"),
            "canonical_detection": int(get_scalar(feature, "CanonicalDetection")),
            "context": int(get_scalar(feature, "Context"))}


def definition(feature: Any, indices: list[int]) -> dict[str, Any]:
    guides = []
    count = int(feature.GetNbOfGuides())
    if not 0 <= count <= 100:
        raise VerificationFailureError("Loft guide count exceeds inspection bound")
    for i in range(1, count + 1):
        curve, tangent = outputs(feature, "GetGuide", (INT_IN, REF_OUT, REF_OUT), i)
        guides.append({"curve": display(curve), "tangent_surface": display(tangent)})
    try:
        spine_type, spine = outputs(feature, "GetSpine", (INT_OUT, REF_OUT))
        spine_data = {"type": int(spine_type), "curve": display(spine)}
    except pythoncom.com_error as exc:
        # R31 can reject this getter when no user spine was supplied. Do not
        # fabricate an automatic-spine value. Explicit requested spines still
        # fail the exact postcondition below if this getter is unavailable.
        spine_data = {"type": None, "curve": None, "readback": "unavailable", "diagnostic": public_error(exc)}
    try:
        start, end = outputs(feature, "GetStartAndEndSectionTangent", (REF_OUT, REF_OUT))
        tangent_data = {"start_tangent": display(start), "end_tangent": display(end), "tangent_readback": "available"}
    except pythoncom.com_error as exc:
        tangent_data = {"start_tangent": None, "end_tangent": None, "tangent_readback": "unavailable", "tangent_diagnostic": public_error(exc)}
    return {"settings": settings(feature), "sections": [section(feature, i) for i in indices],
            "section_inventory": "explicitly_requested_indices_only", "guides": guides,
            "spine": spine_data, **tangent_data,
            "geometric_continuity_verified": False}


def verify_settings(observed: dict[str, Any], requested: dict[str, Any]) -> None:
    if observed != {**requested, "context": 0}:
        raise VerificationFailureError("Loft settings readback differs from request")


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    create = tool == "catia_create_loft"
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShapeLoft":
            raise PreMutationError("Requested feature is not a surface Loft")
        if tool == "catia_get_loft_definition":
            data = definition(feature, args["section_indices"])
            data.update(name=str(feature.Name), up_to_date=bool(part.IsUpToDate(feature)), inactive=bool(part.IsInactive(feature)))
            return BackendResult(data=data, checks=["loft_definition_read"])
        if backend.current_sketch is not None:
            raise PreMutationError("Close the active sketch before modifying a Loft")
        sections, guides, orientations = [], [], []

        def reference(spec: dict[str, Any] | None) -> Any:
            return resolve(backend, spec)[0] if spec else None

        if create:
            if any(str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, geoset.HybridShapes.Count + 1)):
                raise PreMutationError("Loft name already exists")
            for s in args["sections"]:
                sections.append((reference(s["curve"]), s["orientation"], reference(s.get("closing_point"))))
            if len({display(s[0]) for s in sections}) != len(sections):
                raise PreMutationError("Loft sections resolve to duplicate curves")
            for g in args.get("guides", []):
                guides.append((reference(g["curve"]), reference(g.get("tangent_surface"))))
            if len({display(g[0]) for g in guides}) != len(guides):
                raise PreMutationError("Loft guides resolve to duplicate curves")
        else:
            if settings(feature)["context"] != 0:
                raise PreMutationError("Volume Loft is outside the controlled surface contract")
            for s in args.get("orientations", []):
                curve = reference(s["curve"])
                current = section(feature, s["index"])
                if current["curve"] != display(curve):
                    raise PreMutationError("Section reference does not match requested native index")
                orientations.append((s["index"], curve, s["orientation"]))
        spine = reference(args.get("spine"))
        start = reference(args.get("start_tangent"))
        end = reference(args.get("end_tangent"))
    except (ValueError, VerificationFailureError, pythoncom.com_error, IndexError, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint: dict[str, Any] = {"name": args["name"], "geoset_name": args["geoset_name"], "persistent_file_checkpoint": False}
    indices = list(range(1, len(sections) + 1)) if create else [s[0] for s in orientations]
    if not create:
        checkpoint["previous_definition"] = definition(feature, indices)
    old_tip = part.InWorkObject
    try:
        if create:
            feature = dynamic(part.HybridShapeFactory.AddNewLoft())
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
            put_scalar(feature, "Context", 0)
            for curve, orientation, point in sections:
                feature.AddSectionToLoft(curve, orientation, point)
            for curve, tangent in guides:
                if tangent is None:
                    feature.AddGuide(curve)
                else:
                    feature.AddGuideWithTangent(curve, tangent)
            if spine is not None:
                feature.SetSpine(spine)
            if start is not None:
                feature.SetStartSectionTangent(start)
            if end is not None:
                feature.SetEndSectionTangent(end)
        requested = args["settings"]
        put_scalar(feature, "SectionCoupling", COUPLING[requested["coupling"]])
        put_scalar(feature, "CanonicalDetection", requested["canonical_detection"])
        for _, curve, orientation in orientations:
            feature.ModifySectionOrient(curve, orientation)
        verify_settings(settings(feature), requested)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature, indices)
        verify_settings(observed["settings"], requested)
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Loft feature is inactive or not up to date")
        if create:
            for row, (curve, orientation, point) in zip(observed["sections"], sections, strict=True):
                if row["curve"] != display(curve) or row["orientation"] != orientation or (point is not None and row["closing_point"] != display(point)):
                    raise VerificationFailureError("Loft section readback mismatch")
            expected_guides = [{"curve": display(c), "tangent_surface": display(t)} for c, t in guides]
            if observed["guides"] != expected_guides:
                raise VerificationFailureError("Loft guide readback mismatch")
            if spine is not None and observed["spine"] != {"type": 1, "curve": display(spine)}:
                raise VerificationFailureError("Loft spine readback mismatch")
            for key, requested_ref in (("start_tangent", start), ("end_tangent", end)):
                if requested_ref is not None and observed[key] != display(requested_ref):
                    raise VerificationFailureError("Loft tangent support readback mismatch")
        else:
            for row, (_, curve, orientation) in zip(observed["sections"], orientations, strict=True):
                if row["curve"] != display(curve) or row["orientation"] != orientation:
                    raise VerificationFailureError("Loft orientation readback mismatch")
        backend._refresh()
        return BackendResult(data={"name": str(feature.Name), **observed, "checkpoint": checkpoint},
                             checks=["loft_settings_readback", "loft_inputs_readback", "loft_updated"])
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError("Loft modification failed; inspect existing feature before retrying",
                                   {"checkpoint": checkpoint, "diagnostic": public_error(exc),
                                    "partial_mutation_possible": True, "retry_allowed": False}) from exc
