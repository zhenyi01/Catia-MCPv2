"""R31 GSD transformation-copy adapter."""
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
from catia_agent_mcpv2.backends.datums import dynamic, resolve
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.backends.lofts import display
from catia_agent_mcpv2.backends.parametric import get_scalar
from catia_agent_mcpv2.backends.sweeps import get_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.gsd_transform_contracts import GSD_TRANSFORM_MODELS


def _native_definition(feature: Any, operation: str) -> dict[str, Any]:
    if operation == "translate":
        data: dict[str, Any] = {
            "element": display(get_object(feature, "ElemToTranslate")),
            "distance_mm": float(get_scalar(get_object(feature, "Distance"), "Value")),
            "vector_type": int(get_scalar(feature, "VectorType")),
        }
        try:
            data["direction_components"] = [
                float(get_scalar(feature, member))
                for member in ("CoordXValue", "CoordYValue", "CoordZValue")
            ]
        except Exception:
            data["direction_components"] = None
        return data
    if operation == "rotate":
        return {
            "element": display(get_object(feature, "ElemToRotate")),
            "reference": display(get_object(feature, "Axis")),
            "angle_deg": float(get_scalar(get_object(feature, "Angle"), "Value")),
        }
    if operation == "symmetry":
        return {
            "element": display(get_object(feature, "ElemToSymmetry")),
            "reference": display(get_object(feature, "Reference")),
        }
    return {
        "element": display(get_object(feature, "ElemToScale")),
        "reference": display(get_object(feature, "Center")),
        "ratio": float(get_scalar(get_object(feature, "Ratio"), "Value")),
    }


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = GSD_TRANSFORM_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    part = backend._active_part()
    try:
        geoset = dynamic(part.HybridBodies.Item(args["geoset_name"]))
        if any(
            str(geoset.HybridShapes.Item(index).Name) == args["name"]
            for index in range(1, bounded_count(geoset.HybridShapes) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Geometrical Set")
        if backend.current_sketch is not None:
            raise PreMutationError("Close the sketch before creating a GSD transform")
        element_ref, element_description = resolve(backend, args["element"])
        reference_ref = None
        reference_description = None
        if "reference" in args:
            reference_ref, reference_description = resolve(backend, args["reference"])
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc

    checkpoint = {
        "name": args["name"],
        "geoset_name": args["geoset_name"],
        "operation": args["operation"],
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        factory = dynamic(part.HybridShapeFactory)
        operation = args["operation"]
        if operation == "translate":
            vector = args["vector_mm"]
            distance = math.sqrt(sum(component * component for component in vector))
            direction = dynamic(factory.AddNewDirectionByCoord(*vector))
            feature = dynamic(factory.AddNewTranslate(element_ref, direction, distance))
        elif operation == "rotate":
            feature = dynamic(factory.AddNewRotate(element_ref, reference_ref, float(args["value"])))
        elif operation == "symmetry":
            feature = dynamic(factory.AddNewSymmetry(element_ref, reference_ref))
        else:
            feature = dynamic(factory.AddNewHybridScaling(element_ref, reference_ref, float(args["value"])))
        feature.Name = args["name"]
        geoset.AppendHybridShape(feature)
        checkpoint["created_feature"] = str(feature.Name)
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = _native_definition(feature, operation)
        if observed["element"] != display(element_ref):
            raise VerificationFailureError("GSD transform target readback differs from request")
        if reference_ref is not None and observed["reference"] != display(reference_ref):
            raise VerificationFailureError("GSD transform reference readback differs from request")
        if operation == "translate":
            expected = math.sqrt(sum(component * component for component in args["vector_mm"]))
            if not math.isclose(observed["distance_mm"], expected, abs_tol=1e-6):
                raise VerificationFailureError("Translation distance readback differs from request")
        elif operation == "rotate" and not math.isclose(
            observed["angle_deg"], args["value"], abs_tol=1e-6
        ):
            raise VerificationFailureError("Rotation angle readback differs from request")
        elif operation == "scale" and not math.isclose(
            observed["ratio"], args["value"], abs_tol=1e-9
        ):
            raise VerificationFailureError("Scaling ratio readback differs from request")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError("GSD transform is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "name": str(feature.Name),
                "operation": operation,
                **observed,
                "inputs": {"element": element_description, "reference": reference_description},
                "checkpoint": checkpoint,
            },
            checks=[
                "r31_gsd_transform_signature",
                "native_reference_parameter_readback",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            "GSD transform failed; inspect the retained native feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
