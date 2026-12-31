"""Native feature administration using exact tree paths only."""
from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.admin_contracts import ADMIN_MODELS
from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.error_text import public_error


def resolve_object(part: Any, target: dict[str, Any]) -> tuple[Any, Any, str]:
    parent = part
    collection = None
    for step in target["path"]:
        collection = getattr(parent, step["collection"])
        parent = dynamic(unique_named(collection, step["name"]))
    actual_type = kind(parent)
    if target.get("expected_type") and target["expected_type"] != actual_type:
        raise PreMutationError(
            f"Feature type mismatch: expected {target['expected_type']}, found {actual_type}"
        )
    return parent, collection, actual_type


def _select(document: Any, target: Any) -> tuple[Any, Any]:
    selection = document.Selection
    selection.Clear()
    selection.Add(target)
    return selection, selection.VisProperties


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = ADMIN_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    if backend.current_sketch is not None:
        raise PreMutationError("Close the sketch editor before feature administration")
    document = backend._active_document()
    part = backend._active_part()
    target, collection, actual_type = resolve_object(part, args["target"])
    name = str(target.Name)
    checkpoint = {"target_name": name, "target_type": actual_type, "path": args["target"]["path"]}
    selection = None
    try:
        if tool == "catia_delete_feature":
            before = int(collection.Count)
            selection, _ = _select(document, target)
            selection.Delete()
            selection.Clear()
            part.Update()
            names = [str(collection.Item(index).Name) for index in range(1, int(collection.Count) + 1)]
            if int(collection.Count) != before - 1 or name in names:
                raise VerificationFailureError("Feature deletion readback failed")
            backend._refresh()
            return BackendResult(data={"deleted": name, "type": actual_type, "checkpoint": checkpoint},
                                 checks=["exact_path_feature_deleted", "native_collection_count_decremented"])

        selection, properties = _select(document, target)
        requested = {key: value for key, value in args.items() if key != "target"}
        if "color_rgb" in args:
            properties.SetRealColor(*args["color_rgb"], 1)
        if "opacity" in args:
            properties.SetRealOpacity(args["opacity"], 1)
        if "line_width" in args:
            properties.SetRealWidth(args["line_width"], 1)
        if "layer" in args:
            properties.SetLayer(0, args["layer"])
        if "hidden" in args:
            properties.SetShow(1 if args["hidden"] else 0)

        observed: dict[str, Any] = {}
        if "color_rgb" in args:
            color = properties.GetRealColor(0, 0, 0)
            observed["color_rgb"] = tuple(int(value) for value in color[-3:])
        if "opacity" in args:
            observed["opacity"] = int(properties.GetRealOpacity(0)[-1])
        if "line_width" in args:
            observed["line_width"] = int(properties.GetRealWidth(0)[-1])
        if "layer" in args:
            observed["layer"] = int(properties.GetLayer(0, 0)[-1])
        if "hidden" in args:
            show = properties.GetShow()
            observed["hidden"] = int(show[-1] if isinstance(show, tuple) else show) == 1
        if observed != requested:
            raise VerificationFailureError(f"Graphic property readback differs: {observed!r}")
        selection.Clear()
        backend._refresh()
        return BackendResult(data={"name": name, "type": actual_type, "properties": observed,
                                   "checkpoint": checkpoint},
                             checks=["exact_path_selected", "native_graphic_property_readback"])
    except Exception as exc:
        if selection is not None:
            try:
                selection.Clear()
            except Exception:
                pass
        raise PartialMutationError(
            "Feature administration failed; inspect the retained native state before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
