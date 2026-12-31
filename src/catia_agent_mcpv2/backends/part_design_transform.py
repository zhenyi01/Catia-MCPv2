"""R31 native Part Design Scaling and Affinity adapter."""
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
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.backends.sweeps import get_object, put_object
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.part_design_transform_contracts import PART_DESIGN_TRANSFORM_MODELS


def scaling_definition(feature: Any) -> dict[str, Any]:
    return {
        "reference": display(get_object(feature, "ScalingReference")),
        "factor": float(dynamic(feature.Factor).Value),
    }


def affinity_definition(feature: Any) -> dict[str, Any]:
    hybrid = dynamic(feature.HybridShape)
    return {
        "x_ratio": float(dynamic(hybrid.XRatios).Value),
        "y_ratio": float(dynamic(hybrid.YRatios).Value),
        "z_ratio": float(dynamic(hybrid.ZRatios).Value),
        "volume_result": bool(hybrid.VolumeResult),
    }


def _close(actual: float, expected: float) -> bool:
    return math.isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-8)


def scaling_volume_power(reference_description: dict[str, Any]) -> int:
    selector = reference_description.get("selector", {})
    reference_type = str(reference_description.get("type", ""))
    if selector.get("kind") == "origin_plane" or "Plane" in reference_type:
        return 1
    if "Point" in reference_type:
        return 3
    raise PreMutationError("Scaling reference must resolve to a native point or plane")


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = PART_DESIGN_TRANSFORM_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    scaling = tool.endswith("part_scaling")
    create = tool.startswith("catia_create_")
    read = tool.startswith("catia_get_")
    expected_type = "Scaling" if scaling else "Affinity"
    part = backend._active_part()
    previous: dict[str, Any] = {}
    try:
        body = dynamic(unique_named(part.Bodies, args["body_name"]))
        if str(part.MainBody.Name) != str(body.Name):
            raise PreMutationError("Part Design transform is limited to the explicit MainBody")
        feature: Any = None if create else dynamic(unique_named(body.Shapes, args["name"]))
        if feature is not None and kind(feature) != expected_type:
            raise PreMutationError(f"Requested feature is not a native Part Design {expected_type}")
        definition = scaling_definition if scaling else affinity_definition
        if read:
            return BackendResult(
                data={
                    "body_name": str(body.Name),
                    "name": str(feature.Name),
                    **definition(feature),
                    "up_to_date": bool(part.IsUpToDate(feature)),
                    "inactive": bool(part.IsInactive(feature)),
                },
                checks=[f"native_part_design_{expected_type.lower()}_definition_read"],
            )
        if backend.current_sketch is not None:
            raise PreMutationError(f"Close the sketch before editing a {expected_type}")
        if create and any(
            str(body.Shapes.Item(index).Name) == args["name"]
            for index in range(1, int(body.Shapes.Count) + 1)
        ):
            raise PreMutationError("Feature name already exists in the target Body")
        if int(body.Shapes.Count) == 0:
            raise PreMutationError("MainBody must contain a solid before a Part Design transform")
        if feature is not None:
            previous = definition(feature)
        reference = None
        reference_description = None
        if scaling:
            reference, reference_description = resolve(backend, args["reference"])
            scaling_power = scaling_volume_power(reference_description)
        else:
            scaling_power = 0
        volume_before = backend._body_volume_mm3_best_effort()
        if volume_before is None or not math.isfinite(volume_before) or volume_before <= 0:
            raise PreMutationError("MainBody must contain a measurable solid before transform")
    except (ValueError, VerificationFailureError, pythoncom.com_error, TypeError) as exc:
        raise PreMutationError(str(exc)) from exc

    checkpoint = {
        "body_name": args["body_name"],
        "name": args["name"],
        "previous_definition": previous,
        "volume_before_mm3": volume_before,
        "persistent_file_checkpoint": False,
    }
    old_tip = part.InWorkObject
    try:
        if create:
            part.InWorkObject = body.Shapes.Item(body.Shapes.Count)
            if scaling:
                feature = dynamic(part.ShapeFactory.AddNewScaling(reference, args["factor"]))
            else:
                feature = dynamic(
                    part.ShapeFactory.AddNewAffinity2(
                        args["x_ratio"], args["y_ratio"], args["z_ratio"]
                    )
                )
            feature.Name = args["name"]
            checkpoint["created_feature"] = str(feature.Name)
        elif scaling:
            put_object(feature, "ScalingReference", reference)
            dynamic(feature.Factor).Value = args["factor"]
        else:
            hybrid = dynamic(feature.HybridShape)
            dynamic(hybrid.XRatios).Value = args["x_ratio"]
            dynamic(hybrid.YRatios).Value = args["y_ratio"]
            dynamic(hybrid.ZRatios).Value = args["z_ratio"]
        part.InWorkObject = feature
        part.UpdateObject(feature)
        observed = definition(feature)
        if scaling:
            if observed["reference"] != display(reference) or not _close(
                observed["factor"], args["factor"]
            ):
                raise VerificationFailureError("Scaling definition readback differs from request")
            old_multiplier = previous.get("factor", 1.0) ** scaling_power
            new_multiplier = args["factor"] ** scaling_power
        else:
            if not all(
                _close(observed[key], args[key])
                for key in ("x_ratio", "y_ratio", "z_ratio")
            ):
                raise VerificationFailureError("Affinity ratio readback differs from request")
            old_multiplier = math.prod(
                previous.get(key, 1.0) for key in ("x_ratio", "y_ratio", "z_ratio")
            )
            new_multiplier = args["x_ratio"] * args["y_ratio"] * args["z_ratio"]
        volume_after = backend._body_volume_mm3_best_effort()
        expected_volume = volume_before * new_multiplier / old_multiplier
        checkpoint["observed_volume_after_mm3"] = volume_after
        checkpoint["expected_volume_after_mm3"] = expected_volume
        if volume_after is None or not math.isclose(
            volume_after, expected_volume, rel_tol=1e-7, abs_tol=1e-5
        ):
            raise VerificationFailureError("Part Design transform volume readback differs from ratios")
        if not part.IsUpToDate(feature) or part.IsInactive(feature):
            raise VerificationFailureError(f"{expected_type} is inactive or not up to date")
        backend._refresh()
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "name": str(feature.Name),
                **observed,
                "reference_input": reference_description,
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "checkpoint": checkpoint,
            },
            checks=[
                f"r31_add_new_{expected_type.lower()}_signature",
                "native_definition_readback",
                "expected_volume_multiplier",
                "native_feature_updated",
            ],
        )
    except Exception as exc:
        try:
            part.InWorkObject = old_tip
        except Exception as restore_exc:
            checkpoint["cursor_restore_error"] = public_error(restore_exc)
        raise PartialMutationError(
            f"Part Design {expected_type} failed; inspect the retained feature before retry",
            {
                "checkpoint": checkpoint,
                "diagnostic": public_error(exc),
                "partial_mutation_possible": True,
                "retry_allowed": False,
            },
        ) from exc
