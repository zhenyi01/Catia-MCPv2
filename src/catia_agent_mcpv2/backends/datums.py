"""P1 coordinate control; all COM use remains within the STA executor.

Sketch frames are coordinates on a support, not unexposed native positioning constraints.
"""

from __future__ import annotations

import math
from typing import Any

import win32com.client

from catia_agent_mcpv2.backends.base import BackendResult, PartialMutationError, VerificationFailureError
from catia_agent_mcpv2.backends.parametric import array_output, get_scalar, put_scalar
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.datum_contracts import Frame
from catia_agent_mcpv2.error_text import public_error


def dynamic(obj: Any) -> Any:
    return win32com.client.dynamic.Dispatch(obj)


def kind(obj: Any) -> str:
    return str(obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0])


def cross(a: list[float], b: list[float]) -> list[float]:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def resolve(backend: Any, spec: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    part = backend._active_part()
    if spec["kind"] == "origin_plane":
        obj = dynamic(backend._origin_planes()[spec["name"]])
    elif spec["kind"] == "path":
        obj = part
        for step in spec["path"]:
            obj = dynamic(unique_named(getattr(obj, step["collection"]), step["name"]))
    else:
        publication = unique_named(backend._active_document().Product.Publications, spec["name"])
        ref = publication.Valuation
        if ref is None or not str(ref.DisplayName):
            raise VerificationFailureError("Publication has no resolved valuation")
        return ref, {
            "selector": spec,
            "type": "PublicationReference",
            "display_name": str(ref.DisplayName),
            "boundary": "Publication may be intentionally retargeted; not immutable identity",
        }
    actual = kind(obj)
    if spec.get("expected_type") and spec["expected_type"] != actual:
        raise VerificationFailureError(
            f"Reference type mismatch: expected {spec['expected_type']}, found {actual}"
        )
    ref = part.CreateReferenceFromObject(obj)
    return ref, {
        "selector": spec,
        "type": actual,
        "object_name": str(obj.Name),
        "display_name": str(ref.DisplayName),
        "boundary": "Exact container names; rename/replacement requires explicit re-resolution",
    }


def read_axis(axis: Any) -> dict[str, Any]:
    return {
        "origin_mm": array_output(axis, "GetOrigin", 3),
        "horizontal": array_output(axis, "GetXAxis", 3),
        "vertical": array_output(axis, "GetYAxis", 3),
    }


def frame_values(args: dict[str, Any], part: Any) -> tuple[list[float], dict[str, Any]]:
    data = args.get("frame")
    source = {"kind": "coordinates"}
    if args.get("axis_system"):
        data = read_axis(dynamic(unique_named(part.AxisSystems, args["axis_system"])))
        source = {
            "kind": "axis_coordinate_snapshot",
            "axis_system": args["axis_system"],
            "association": "Reapply frame explicitly after axis changes",
        }
    frame = Frame.model_validate(data)
    return list(frame.origin_mm + frame.horizontal + frame.vertical), source


def check_close(actual: list[float], expected: list[float], label: str) -> None:
    if len(actual) != len(expected) or not all(
        math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-6) for a, b in zip(actual, expected, strict=True)
    ):
        raise VerificationFailureError(f"{label} readback mismatch")


def check_plane(frame: list[float], plane: list[float]) -> None:
    normal = cross(plane[3:6], plane[6:9])
    scale = math.hypot(*normal)
    if scale < 1e-12:
        raise VerificationFailureError("Support plane has degenerate axes")
    normal = [v / scale for v in normal]
    offset = [a - b for a, b in zip(frame[:3], plane[:3], strict=True)]
    for vector in (offset, frame[3:6], frame[6:9]):
        if abs(sum(a * b for a, b in zip(vector, normal, strict=True))) > 1e-6:
            raise ValueError("Frame origin and directions must lie in the existing support plane")


def body_volume(backend: Any, body: Any) -> float:
    if int(body.Shapes.Count) == 0:
        return 0.0
    ref = backend._active_part().CreateReferenceFromObject(body)
    value = float(dynamic(backend._spa_workbench().GetMeasurable(ref)).Volume) * 1e9
    if not math.isfinite(value) or value <= 0:
        raise VerificationFailureError("Target body has no measurable positive solid volume")
    return value


def execute(backend: Any, tool: str, args: dict[str, Any]) -> BackendResult:
    part = backend._active_part()
    if tool == "catia_resolve_reference":
        _, description = resolve(backend, args["reference"])
        return BackendResult(data=description, checks=["exact_reference_resolved"])
    axis_operation = tool in {"catia_create_axis_system", "catia_set_axis_system", "catia_get_axis_system"}
    if tool == "catia_get_axis_system":
        axis = dynamic(unique_named(part.AxisSystems, args["name"]))
        return BackendResult(data={"name": str(axis.Name), "frame": read_axis(axis)})
    body: Any = None if axis_operation else dynamic(unique_named(part.Bodies, args["body_name"]))
    sketch: Any = (
        dynamic(unique_named(body.Sketches, args["sketch_name"]))
        if body is not None and tool != "catia_create_sketch_frame"
        else None
    )
    if tool == "catia_get_sketch_frame":
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "sketch_name": str(sketch.Name),
                "axis_data": array_output(sketch, "GetAbsoluteAxisData", 9),
                "up_to_date": bool(part.IsUpToDate(sketch)),
                "native_positioning_constraints_verified": False,
            }
        )
    if backend.current_sketch is not None:
        raise ValueError("Close the open sketch before changing a frame or creating a feature")
    previous = part.InWorkObject
    checkpoint: dict[str, Any] = {"tool": tool, "arguments": args, "persistent_file_checkpoint": False}
    # Resolve and check all known prerequisites before any COM mutation.
    ref, ref_info = None, None
    axis = None
    if axis_operation:
        if tool == "catia_set_axis_system":
            axis = dynamic(unique_named(part.AxisSystems, args["name"]))
            checkpoint["previous_frame"] = read_axis(axis)
            if (
                int(axis.Type) != 0
                or int(axis.OriginType) != 1
                or any(int(getattr(axis, n)) != 1 for n in ("XAxisType", "YAxisType", "ZAxisType"))
            ):
                raise ValueError("Only coordinate-defined standard axes can be edited by this operation")
        elif any(
            str(part.AxisSystems.Item(i).Name) == args["name"] for i in range(1, part.AxisSystems.Count + 1)
        ):
            raise ValueError("Axis name already exists")
    elif tool == "catia_create_sketch_frame":
        if any(
            str(body.Sketches.Item(i).Name) == args["sketch_name"] for i in range(1, body.Sketches.Count + 1)
        ):
            raise ValueError("Sketch name already exists in target Body")
        ref, ref_info = resolve(backend, args["support"])
    is_prism = tool in {"catia_pad_in_body", "catia_pocket_in_body"}
    if is_prism:
        count = int(body.Shapes.Count)
        if any(str(body.Shapes.Item(i).Name) == args["name"] for i in range(1, count + 1)):
            raise ValueError("Feature name already exists in target Body")
        before = body_volume(backend, body)
        if tool == "catia_pocket_in_body" and before <= 0:
            raise ValueError("Pocket needs an existing solid in the requested Body")
        checkpoint.update(volume_before_mm3=before, shape_count_before=count)
    else:
        values, source = frame_values(args, part)
        if not axis_operation:
            if ref is not None:
                measurable = dynamic(backend._spa_workbench().GetMeasurable(ref))
                plane = array_output(measurable, "GetPlane", 9)
            else:
                plane = array_output(sketch, "GetAbsoluteAxisData", 9)
                checkpoint["previous_axis_data"] = plane
            check_plane(values, plane)
    started = False
    try:
        started = True
        if axis_operation:
            if axis is None:
                axis = dynamic(part.AxisSystems.Add())
                axis.Name = args["name"]
            axis.Type = 0
            axis.OriginType = 1
            axis.XAxisType = axis.YAxisType = axis.ZAxisType = 1
            axis.PutOrigin(tuple(values[:3]))
            axis.PutVectors(tuple(values[3:6]), tuple(values[6:9]))
            axis.PutZAxis(tuple(cross(values[3:6], values[6:9])))
            part.Update()
            measured = read_axis(axis)
            check_close(
                [v for key in ("origin_mm", "horizontal", "vertical") for v in measured[key]], values, "Axis"
            )
            return BackendResult(
                data={"name": str(axis.Name), "frame": measured, "checkpoint": checkpoint},
                checks=["axis_frame_readback", "part_updated"],
            )
        if is_prism:
            part.InWorkObject = body.Shapes.Item(count) if count else body
            factory = dynamic(part.ShapeFactory)
            feature = dynamic(
                factory.AddNewPad(sketch, args["length_mm"])
                if tool == "catia_pad_in_body"
                else factory.AddNewPocket(sketch, args["length_mm"])
            )
            feature.Name = args["name"]
            checkpoint["created_feature"] = str(feature.Name)
            part.InWorkObject = feature
            part.UpdateObject(feature)
            orientation = 0 if args["direction"] == "normal" else 1
            put_scalar(feature, "DirectionOrientation", orientation)
            part.Update()
            if int(get_scalar(feature, "DirectionOrientation")) != orientation:
                raise VerificationFailureError("Prism direction readback mismatch")
            after = body_volume(backend, body)
            delta = after - before
            if delta >= -1e-6 if tool == "catia_pocket_in_body" else delta <= 1e-6:
                raise VerificationFailureError("Target Body material change disagrees with prism operation")
            check_close([float(feature.FirstLimit.Dimension.Value)], [args["length_mm"]], "Prism length")
            if (
                not part.IsUpToDate(feature)
                or part.IsInactive(feature)
                or int(body.Shapes.Count) != count + 1
            ):
                raise VerificationFailureError("Target Body feature state/count mismatch")
            backend._refresh()
            return BackendResult(
                data={
                    "name": str(feature.Name),
                    "body_name": str(body.Name),
                    "volume_before_mm3": before,
                    "volume_after_mm3": after,
                    "volume_delta_mm3": delta,
                    "parameter_refs": {"first_limit": str(feature.FirstLimit.Dimension.Name)},
                    "checkpoint": checkpoint,
                },
                checks=["explicit_target_body", "parameter_readback", "material_change", "feature_updated"],
            )
        if sketch is None:
            part.InWorkObject = body
            sketch = dynamic(body.Sketches.Add(ref))
            sketch.Name = args["sketch_name"]
            checkpoint["created_sketch"] = str(sketch.Name)
        sketch.SetAbsoluteAxisData(tuple(values))
        part.Update()
        measured_values = array_output(sketch, "GetAbsoluteAxisData", 9)
        check_close(measured_values, values, "Sketch axis")
        if tool == "catia_create_sketch_frame":
            backend.current_factory = dynamic(sketch.OpenEdition())
            backend.current_sketch = sketch
            backend.last_sketch_name = str(sketch.Name)
        else:
            # Keep final body feature current so screenshots/STL reflect its updated geometry.
            part.InWorkObject = body.Shapes.Item(body.Shapes.Count) if body.Shapes.Count else body
        return BackendResult(
            data={
                "body_name": str(body.Name),
                "sketch_name": str(sketch.Name),
                "axis_data": measured_values,
                "frame_source": source,
                "support": ref_info,
                "open": tool == "catia_create_sketch_frame",
                "native_positioning_constraints_verified": False,
                "checkpoint": checkpoint,
            },
            checks=["explicit_target_body", "sketch_frame_readback", "part_updated"],
        )
    except Exception as exc:
        if started:
            try:
                part.InWorkObject = previous
            except Exception:
                checkpoint["cursor_restore_failed"] = True
            raise PartialMutationError(
                "Datum operation partially failed; inspect before retrying",
                {
                    "checkpoint": checkpoint,
                    "diagnostic": public_error(exc),
                    "partial_mutation_possible": True,
                    "retry_allowed": False,
                },
            ) from exc
        raise
