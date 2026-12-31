"""R31 Extract/Boundary adapters. Writes retain checkpoints and native readback."""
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
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object, put_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.extraction_contracts import EXTRACTION_MODELS

ACTIVITIES = ("AngularThresholdActivity", "CurvatureThresholdActivity", "DistanceThresholdActivity")


def definition(feature: Any, extract: bool) -> dict[str, Any]:
    if extract:
        return {"element": display(get_object(feature, "Elem")),
                "propagation_code": int(get_scalar(feature, "PropagationType")),
                "complementary": bool(get_scalar(feature, "ComplementaryExtract")),
                "federated": bool(get_scalar(feature, "IsFederated")),
                "threshold_activity": {member: bool(get_scalar(feature, member)) for member in ACTIVITIES},
                "geometric_equivalence_verified": False}
    # AddNewBoundaryOfSurface stores its surface in InitialElement on R31.
    # Support/From/To fail when absent; do not invent references for those fields.
    return {"surface": display(get_object(feature, "InitialElement")),
            "propagation_code": int(get_scalar(feature, "Propagation")),
            "geometric_boundary_verified": False}


def check_scope(data: dict[str, Any], extract: bool) -> None:
    if extract:
        if data["propagation_code"] != 3 or data["complementary"] or data["federated"] or any(data["threshold_activity"].values()):
            raise PreMutationError("Only non-propagating, non-complementary, non-federated Extract without thresholds can be edited")
    elif data["propagation_code"] != 4:
        raise PreMutationError("Only complete-surface Boundary can be edited; seeded/limited boundaries are excluded")


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    args = EXTRACTION_MODELS[tool].model_validate(args).model_dump(exclude_none=True)
    extract = tool.endswith("extract")
    create = tool.startswith("catia_create_")
    read = tool.startswith("catia_get_")
    part = backend._active_part()
    before = {}
    try:
        geoset = dynamic(unique_named(part.HybridBodies, args["geoset_name"]))
        feature: Any = None if create else dynamic(unique_named(geoset.HybridShapes, args["name"]))
        if feature is not None and kind(feature) != ("HybridShapeExtract" if extract else "HybridShapeBoundary"):
            raise PreMutationError("Requested feature type differs from the command")
        if read:
            return BackendResult(data={"name": str(feature.Name), **definition(feature, extract),
                "up_to_date": bool(part.IsUpToDate(feature)), "inactive": bool(part.IsInactive(feature))},
                checks=["native_extract_boundary_definition_read"])
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before editing Extract or Boundary")
        if create and any(str(geoset.HybridShapes.Item(i).Name) == args["name"] for i in range(1, bounded_count(geoset.HybridShapes) + 1)):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if feature is not None:
            before = definition(feature, extract)
            check_scope(before, extract)
        ref, description = resolve(backend, args["element" if extract else "surface"])
        if not create and display(ref) == display(part.CreateReferenceFromObject(feature)):
            raise PreMutationError("A feature cannot reference itself")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc
    checkpoint = {"name": args["name"], "geoset_name": args["geoset_name"],
                  "previous_definition": before, "persistent_file_checkpoint": False}
    old_tip = part.InWorkObject
    try:
        if create:
            factory = part.HybridShapeFactory
            feature = dynamic(factory.AddNewExtract(ref) if extract else factory.AddNewBoundaryOfSurface(ref))
            feature.Name = args["name"]
            geoset.AppendHybridShape(feature)
            checkpoint["created_feature"] = str(feature.Name)
        else:
            put_object(feature, "Elem" if extract else "InitialElement", ref)
        if extract:
            put_scalar(feature, "PropagationType", 3)
            put_scalar(feature, "ComplementaryExtract", False)
            put_scalar(feature, "IsFederated", False)
            for member in ACTIVITIES:
                put_scalar(feature, member, False)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature, extract)
        check_scope(observed, extract)
        if observed["element" if extract else "surface"] != display(ref):
            raise VerificationFailureError("Extract/Boundary native reference differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("Extract/Boundary is inactive or not up to date")
        backend._refresh()
        return BackendResult(data={"name": str(feature.Name), **observed, "input": description, "checkpoint": checkpoint},
                             checks=["native_extract_boundary_reference_readback", "native_feature_updated"])
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError("Extract/Boundary failed; inspect the retained native feature before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc), "partial_mutation_possible": True,
             "retry_allowed": False}) from exc
