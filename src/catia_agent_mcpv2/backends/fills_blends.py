"""Fixed R31 Fill/Blend support APIs with strict postconditions and failure state."""
from __future__ import annotations

import math
from typing import Any

import pythoncom

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind, resolve
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error

COUPLING = {"ratio": 1, "vertices": 4}


def support_at(feature: Any, index: int, fill: bool) -> dict[str, Any]:
    try:
        ref = feature.GetSupportAtPosition(index) if fill else feature.GetSupport(index)
        return {"support": display(ref), "support_readback": "available"}
    except pythoncom.com_error as exc:
        return {"support": None, "support_readback": "unavailable", "support_diagnostic": public_error(exc)}


def definition(feature: Any, fill: bool) -> dict[str, Any]:
    if fill:
        count = int(feature.GetBoundSize())
        if not 1 <= count <= 100:
            raise VerificationFailureError("Fill boundary count outside supported range")
        tolerant = bool(get_scalar(feature, "TolerantMode"))
        raw_deviation = float(get_scalar(feature, "MaximumDeviationValue")) * 1000
        settings = {"continuity": int(get_scalar(feature, "Continuity")),
                    "plane_only": bool(get_scalar(feature, "PlaneOnlyMode")),
                    "tolerant": tolerant,
                    "maximum_deviation_mm": raw_deviation if tolerant else None}
        rows = [{"index": i, "curve": display(feature.GetBoundAtPosition(i)),
                 "continuity": int(feature.GetBoundaryContinuity(i)), **support_at(feature, i, True)}
                for i in range(1, count + 1)]
        return {"settings": settings, "raw_maximum_deviation_mm": raw_deviation, "boundaries": rows, "boundary_count": count,
                "constraint_count": int(feature.GetConstraintsSize()), "geometric_continuity_verified": False}
    coupling = int(get_scalar(feature, "Coupling"))
    rows = [{"index": i, "curve": display(feature.GetCurve(i)), **support_at(feature, i, False),
             "continuity": int(feature.GetContinuity(i)), "orientation": int(feature.GetOrientation(i)),
             "transition": int(feature.GetTransition(i)), "trim_support_mode": int(feature.GetTrimSupport(i)),
             "border_mode": int(feature.GetBorderMode(i))} for i in (1, 2)]
    return {"settings": {"coupling": next((k for k, v in COUPLING.items() if v == coupling), f"unknown:{coupling}")},
            "limits": rows, "ruled_developable": bool(get_scalar(feature, "RuledDevelopableSurface")),
            "geometric_continuity_verified": False}


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    fill, create, read = "_fill" in tool, "_create_" in tool, "_get_" in tool
    replace = tool == "catia_set_fill_boundaries"
    label = "Fill" if fill else "Blend"
    part = backend._active_part()
    before: dict[str, Any] = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != "HybridShape" + label:
            raise PreMutationError(f"Requested feature is not a {label}")
        if read:
            data = definition(feature, fill)
            data.update(name=str(feature.Name), up_to_date=bool(part.IsUpToDate(feature)), inactive=bool(part.IsInactive(feature)))
            return BackendResult(data=data, checks=[label.lower() + "_definition_read"])
        if backend.current_sketch is not None:
            raise PreMutationError("Close the active sketch before surface modification")
        rows = []
        if create:
            if any(str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, geoset.HybridShapes.Count + 1)):
                raise PreMutationError("Surface name already exists")
            for i, row in enumerate(args["boundaries" if fill else "limits"], 1):
                rows.append({**row, "index": i, "curve_ref": resolve(backend, row["curve"])[0],
                             "support_ref": resolve(backend, row["support"])[0] if row.get("support") else None})
            if len({display(row["curve_ref"]) for row in rows}) != len(rows):
                raise PreMutationError("Surface inputs resolve to duplicate curves")
        elif replace:
            before = definition(feature, fill)
            count = before["boundary_count"]
            if any(row["continuity"] != before["settings"]["continuity"] for row in before["boundaries"]):
                raise PreMutationError("Mixed Fill boundary continuity is outside this API")
            for row in args["boundaries"]:
                index = row["index"]
                if not 1 <= index <= count:
                    raise PreMutationError("Fill boundary index is outside the current boundary count")
                previous = before["boundaries"][index - 1]
                curve_ref = resolve(backend, row["curve"])[0]
                support_ref = resolve(backend, row["support"])[0] if row.get("support") else None
                if (previous["support"] is not None or before["settings"]["continuity"]) and support_ref is None:
                    raise PreMutationError("Replaced Fill boundary must keep an explicit support reference")
                rows.append({**row, "curve_ref": curve_ref, "support_ref": support_ref})
            replacements = {row["index"]: display(row["curve_ref"]) for row in rows}
            final_curves = [replacements.get(row["index"], row["curve"]) for row in before["boundaries"]]
            if len(set(final_curves)) != count:
                raise PreMutationError("Fill replacement inputs resolve to duplicate curves")
        else:
            before = definition(feature, fill)
            if fill and args["settings"]["continuity"] and any(not row["support"] for row in before["boundaries"]):
                raise PreMutationError("Every Fill boundary must have readable support before enabling continuity")
            if not fill:
                if before["ruled_developable"]:
                    raise PreMutationError("Ruled/developable Blend settings are outside this API")
                for row in args["limits"]:
                    previous = before["limits"][row["index"] - 1]
                    curve = resolve(backend, row["curve"])[0]
                    if display(curve) != previous["curve"]:
                        raise PreMutationError("Blend limit index and curve identity mismatch")
                    if row["continuity"] and not previous["support"]:
                        raise PreMutationError("Blend limit must have readable support before enabling continuity")
                    rows.append({**row, "curve_ref": curve})
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError, IndexError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint: dict[str, Any] = {"name": args["name"], "geoset_name": args["geoset_name"], "persistent_file_checkpoint": False}
    if not create:
        checkpoint["previous_definition"] = before
    old_tip = part.InWorkObject
    try:
        if create:
            feature = dynamic(part.HybridShapeFactory.AddNewFill() if fill else part.HybridShapeFactory.AddNewBlend())
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
            for row in rows:
                if fill:
                    feature.AddBound(row["curve_ref"])
                    if row["support_ref"] is not None:
                        feature.AddSupportAtBound(row["curve_ref"], row["support_ref"])
                else:
                    feature.SetCurve(row["index"], row["curve_ref"])
                    if row["support_ref"] is not None:
                        feature.SetSupport(row["index"], row["support_ref"])
                    feature.SetTrimSupport(row["index"], 1)
                    feature.SetBorderMode(row["index"], 2)
            if not fill:
                put_scalar(feature, "RuledDevelopableSurface", False)
        if replace:
            for row in rows:
                previous = before["boundaries"][row["index"] - 1]
                if display(row["curve_ref"]) != previous["curve"]:
                    feature.ReplaceBoundAtPosition(row["curve_ref"], row["index"])
                if row["support_ref"] is not None:
                    # R31 may remove the attached support when replacing a curve.
                    # Choose the native setter from the current association, not
                    # the pre-mutation checkpoint; never retry a failed setter.
                    if support_at(feature, row["index"], True)["support"] is not None:
                        feature.ReplaceSupportAtPosition(row["support_ref"], row["index"])
                    else:
                        feature.AddSupportAtBound(row["curve_ref"], row["support_ref"])
        requested = before["settings"] if replace else args["settings"]
        if replace:
            for i in range(1, before["boundary_count"] + 1):
                feature.SetBoundaryContinuity(requested["continuity"], i)
        elif fill:
            put_scalar(feature, "Continuity", requested["continuity"])
            put_scalar(feature, "PlaneOnlyMode", requested["plane_only"])
            put_scalar(feature, "TolerantMode", requested["tolerant"])
            if requested["tolerant"]:
                put_scalar(feature, "MaximumDeviationValue", requested["maximum_deviation_mm"] / 1000)
            for i in range(1, (len(rows) if create else before["boundary_count"]) + 1):
                feature.SetBoundaryContinuity(requested["continuity"], i)
        else:
            put_scalar(feature, "Coupling", COUPLING[requested["coupling"]])
            for row in rows:
                feature.SetOrientation(row["index"], row["orientation"])
                feature.SetTransition(row["index"], row["transition"])
                feature.SetContinuity(row["index"], row["continuity"])
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature, fill)
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError(f"{label} is inactive or not up to date")
        if replace:
            actual_rows = observed["boundaries"]
            if observed["boundary_count"] != before["boundary_count"]:
                raise VerificationFailureError("Fill boundary count changed during replacement")
            if observed["settings"] != before["settings"]:
                raise VerificationFailureError("Fill settings changed during boundary replacement")
            if observed["raw_maximum_deviation_mm"] != before["raw_maximum_deviation_mm"]:
                raise VerificationFailureError("Fill inactive deviation changed during boundary replacement")
            if observed["constraint_count"] != before["constraint_count"]:
                raise VerificationFailureError("Fill constraint count changed during boundary replacement")
            touched = {row["index"] for row in rows}
            for row in rows:
                actual_row = actual_rows[row["index"] - 1]
                if actual_row["curve"] != display(row["curve_ref"]):
                    raise VerificationFailureError("Fill replacement curve readback mismatch")
                if row["support_ref"] is not None and actual_row["support"] != display(row["support_ref"]):
                    raise VerificationFailureError("Fill replacement support readback mismatch")
                if actual_row["continuity"] != before["settings"]["continuity"]:
                    raise VerificationFailureError("Fill replacement continuity mismatch")
            for index in range(1, observed["boundary_count"] + 1):
                if index in touched:
                    continue
                actual, previous = actual_rows[index - 1], before["boundaries"][index - 1]
                if any(actual[key] != previous[key] for key in ("curve", "support", "support_readback", "continuity")):
                    raise VerificationFailureError("Fill replacement changed an untouched boundary")
            backend._refresh()
            return BackendResult(
                data={"name": str(feature.Name), **observed, "replaced": sorted(touched), "checkpoint": checkpoint},
                checks=["fill_boundaries_replaced", "fill_definition_readback", "fill_updated"])
        for key, expected in requested.items():
            actual = observed["settings"][key]
            match = math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9) if key == "maximum_deviation_mm" and expected is not None else actual == expected
            if not match:
                raise VerificationFailureError(f"{label} {key} readback mismatch")
        actual_rows = observed["boundaries" if fill else "limits"]
        expected_count = len(rows) if create else len(before["boundaries" if fill else "limits"])
        if len(actual_rows) != expected_count:
            raise VerificationFailureError(f"{label} boundary count mismatch")
        if fill and any(row["continuity"] != requested["continuity"] for row in actual_rows):
            raise VerificationFailureError("Fill boundary continuity mismatch")
        for row in rows:
            actual_row = actual_rows[row["index"] - 1]
            if actual_row["curve"] != display(row["curve_ref"]):
                raise VerificationFailureError(f"{label} curve readback mismatch")
            if row.get("support_ref") is not None and actual_row["support"] != display(row["support_ref"]):
                raise VerificationFailureError(f"{label} support readback mismatch")
            if not fill and any(actual_row[key] != row[key] for key in ("continuity", "orientation", "transition")):
                raise VerificationFailureError("Blend limit setting mismatch")
        if not create:
            # A settings-only operation must preserve all references, including untouched limits.
            for actual, previous in zip(actual_rows, before["boundaries" if fill else "limits"], strict=True):
                if any(actual[key] != previous[key] for key in ("curve", "support", "support_readback")):
                    raise VerificationFailureError(f"{label} settings changed an input reference")
            if fill and observed["constraint_count"] != before["constraint_count"]:
                raise VerificationFailureError("Fill settings changed its constraint count")
            if not fill:
                updates = {row["index"]: row for row in rows}
                for actual, previous in zip(actual_rows, before["limits"], strict=True):
                    expected = {**previous, **updates.get(actual["index"], {})}
                    if any(actual[key] != expected[key] for key in ("continuity", "orientation", "transition", "trim_support_mode", "border_mode")):
                        raise VerificationFailureError("Blend settings changed an unrequested limit setting")
        if create and not fill and (observed["ruled_developable"] or any(r["trim_support_mode"] != 1 or r["border_mode"] != 2 for r in actual_rows)):
            raise VerificationFailureError("Blend construction mode mismatch")
        backend._refresh()
        return BackendResult(data={"name": str(feature.Name), **observed, "checkpoint": checkpoint},
                             checks=[label.lower() + "_definition_readback", label.lower() + "_updated"])
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(f"{label} modification failed; inspect existing feature before retrying",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc), "partial_mutation_possible": True, "retry_allowed": False}) from exc
