"""R31 Knowledgeware DesignTable adapter."""
from __future__ import annotations

from typing import Any

from catia_agent_mcpv2.backends.base import (
    BackendResult,
    PartialMutationError,
    PreMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.datums import dynamic, kind
from catia_agent_mcpv2.backends.inspection import bounded_count
from catia_agent_mcpv2.backends.shape_factory import unique_named
from catia_agent_mcpv2.design_table_contracts import DESIGN_TABLE_MODELS
from catia_agent_mcpv2.error_text import public_error


def definition(table: Any, *, cells: bool = True) -> dict[str, Any]:
    configurations = int(table.ConfigurationsNb)
    columns = int(table.ColumnsNb)
    data: dict[str, Any] = {
        "name": str(table.Name),
        "configuration": int(table.Configuration),
        "configurations": configurations,
        "columns": columns,
        "copy_mode": bool(table.CopyMode),
        "file_path": str(table.FilePath),
        "active": bool(table.Activated),
    }
    if cells:
        if configurations * columns > 1000:
            raise VerificationFailureError("Design table exceeds bounded 1000-cell readback")
        data["cells"] = [
            [str(table.CellAsString(row, column)) for column in range(1, columns + 1)]
            for row in range(1, configurations + 1)
        ]
    return data


def table_by_name(part: Any, name: str) -> Any:
    table = dynamic(unique_named(part.Relations, name))
    if kind(table) != "DesignTable":
        raise PreMutationError("Requested relation is not a DesignTable")
    return table


def execute(backend: Any, tool: str, raw: dict[str, Any]) -> BackendResult:
    args = DESIGN_TABLE_MODELS[tool].model_validate(raw).model_dump(exclude_none=True)
    part = backend._active_part()
    if tool == "catia_get_design_table":
        return BackendResult(data=definition(table_by_name(part, args["name"])),
                             checks=["native_design_table_readback"])
    if backend.current_sketch is not None:
        raise PreMutationError("Close the sketch editor before changing a DesignTable")
    checkpoint: dict[str, Any] = {"name": args["name"], "persistent_file_checkpoint": False}
    try:
        if tool == "catia_create_design_table":
            if any(str(part.Relations.Item(index).Name) == args["name"]
                   for index in range(1, bounded_count(part.Relations) + 1)):
                raise PreMutationError("Relation name already exists")
            method = part.Relations.CreateHorizontalDesignTable if args["horizontal"] else part.Relations.CreateDesignTable
            table = dynamic(method(args["name"], args["comment"], args["copy_mode"], args["file_path"]))
            checkpoint["created_relation"] = str(table.Name)
            for parameter_name, column_name in args["associations"].items():
                parameter = part.Parameters.Item(parameter_name)
                table.AddAssociation(parameter, column_name)
            part.Update()
        else:
            table = table_by_name(part, args["name"])
            checkpoint["previous_definition"] = definition(table, cells=False)
            if args["configuration"] > int(table.ConfigurationsNb):
                raise PreMutationError("Requested DesignTable configuration is out of range")
            table.Configuration = args["configuration"]
            part.Update()
        observed = definition(table)
        if tool == "catia_create_design_table" and observed["name"] != args["name"]:
            raise VerificationFailureError("DesignTable name readback differs")
        if tool == "catia_set_design_table_configuration" and observed["configuration"] != args["configuration"]:
            raise VerificationFailureError("DesignTable configuration readback differs")
        backend._refresh()
        return BackendResult(data={**observed, "checkpoint": checkpoint},
                             checks=["native_design_table_definition_readback", "part_updated"])
    except PreMutationError:
        raise
    except Exception as exc:
        raise PartialMutationError(
            "DesignTable update failed; inspect the retained native relation before retry",
            {"checkpoint": checkpoint, "diagnostic": public_error(exc),
             "partial_mutation_possible": True, "retry_allowed": False},
        ) from exc
