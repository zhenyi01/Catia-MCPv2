"""Expose implemented typed routes without treating registration as certification."""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CommandMeta, CoreCommandName
from catia_agent_mcpv2.parametric_contracts import ARG_MODELS
from catia_agent_mcpv2.service import CatiaService


def register_supplemental_tools(server: MCPServer[Any], service: CatiaService) -> None:
    def register(name: str, model: type[BaseModel] | None, *, concept: bool, mutating: bool) -> None:
        if server._tool_manager.get_tool(name) is not None:
            return

        def invoke(arguments: Any, meta: CommandMeta) -> dict[str, Any]:
            values = (
                arguments.model_dump(exclude_none=True) if isinstance(arguments, BaseModel) else arguments
            )
            if concept:
                return service.call(name, values, meta, legacy=False).as_dict()
            return service.execute_core_command({"tool": name, "arguments": values, "meta": meta}).as_dict()

        # The SDK builds both its input schema and validator from this concrete type.
        invoke.__annotations__["arguments"] = model or dict[str, Any]
        invoke.__annotations__["meta"] = CommandMeta
        invoke.__annotations__["return"] = dict[str, Any]
        invoke.__name__ = name
        server.add_tool(
            invoke,
            name=name,
            structured_output=True,
            description=(
                f"{name.removeprefix('catia_').replace('_', ' ')}. "
                "Implemented supplemental route; native validation may be incomplete. "
                "Registration is not certification. Mutations require explicit request_id, "
                "document_id and expected_state_version in meta; license checks still apply."
            ),
            annotations=ToolAnnotations(
                read_only_hint=not mutating,
                destructive_hint=mutating,
                idempotent_hint=not mutating,
                open_world_hint=False,
            ),
        )

    for command in CoreCommandName:
        register(
            command.value,
            ARG_MODELS.get(command.value),
            concept=False,
            mutating=command in MUTATING_CORE_COMMANDS,
        )
    for name, model in CONCEPT_MODELS.items():
        register(name, model, concept=True, mutating=True)
