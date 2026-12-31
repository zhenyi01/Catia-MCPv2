"""Read-only discovery and inspection, implemented locally from public API concepts."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS
from catia_agent_mcpv2.config import PROJECT_ROOT
from catia_agent_mcpv2.contracts import CoreCommand, ErrorCode, ToolResult
from catia_agent_mcpv2.module_contracts import module_for
from catia_agent_mcpv2.parametric_contracts import ARG_MODELS
from catia_agent_mcpv2.service import CatiaService


def register_inspection_tools(server: MCPServer[Any], service: CatiaService, profiles: set[str]) -> None:
    def catia_get_tool_catalog(query: str = "", include_schemas: bool = False, module: str = "") -> dict[str, Any]:
        """Search this process's registered tools and routed subcommands, even while CATIA is disconnected.

        Counts describe registration, not CATIA workbench availability or live acceptance.
        """
        needle = query.strip().casefold()
        module_filter = module.strip().casefold()

        def matches(name: str, description: str = "") -> bool:
            return (not needle or needle in (name + " " + description).casefold()) and (
                not module_filter or module_filter == module_for(name).casefold())
        legacy = json.loads((PROJECT_ROOT / "contracts/legacy54.json").read_text(encoding="utf-8"))
        entries = []
        for tool in server._tool_manager.list_tools():
            if not matches(tool.name, tool.description):
                continue
            row: dict[str, Any] = {"name": tool.name, "description": tool.description, "module": module_for(tool.name)}
            if include_schemas:
                row.update(inputSchema=tool.parameters, outputSchema=ToolResult.model_json_schema())
            entries.append(row)
        routed: dict[str, Any] = {
            "catia_execute_command": {
                "tools": sorted(name for name in CoreCommand.model_json_schema()["$defs"]["CoreCommandName"]["enum"] if matches(name)),
                "specialized_argument_schemas": {name: model.model_json_schema() for name, model in ARG_MODELS.items() if matches(name)},
            },
            "catia_concept_command": {"tools": sorted(name for name in CONCEPT_MODELS if matches(name))},
        }
        if include_schemas:
            routed["catia_concept_command"]["argument_schemas"] = {
                name: model.model_json_schema() for name, model in CONCEPT_MODELS.items() if matches(name)
            }
        else:
            routed["catia_execute_command"].pop("specialized_argument_schemas")
        return ToolResult.ok(str(uuid4()), backend="system", data={
            "registered_count": len(server._tool_manager.list_tools()),
            "matched_count": len(entries), "tools": sorted(entries, key=lambda row: row["name"]),
            "legacy54_count": len(legacy["tools"]), "active_profiles": sorted(profiles),
            "routed_commands": routed,
            "module_filter": module,
            "routed_modules": {name: module_for(name) for route in routed.values() for name in route["tools"]},
            "availability_boundary": "Registration is not live availability; use catia_get_capabilities.",
        }).as_dict()

    def catia_search_knowledge(query: str, limit: int = 5) -> dict[str, Any]:
        """Search local manufacturing Markdown/YAML using literal terms; no external model or COM calls."""
        request_id = str(uuid4())
        try:
            if not 1 <= limit <= 20:
                raise ValueError("limit must be between 1 and 20")
            matches = service.knowledge.search(query, limit)
        except ValueError as exc:
            return ToolResult.fail(request_id, ErrorCode.INVALID_ARGUMENT, str(exc), backend="system").as_dict()
        return ToolResult.ok(request_id, backend="system", data={
            "query": query, "matches": matches,
            "source": "local_knowledge", "geometric_validation": "not_performed",
        }).as_dict()

    def catia_list_bodies(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """List Part bodies and their direct feature/sketch counts without selection or Update."""
        return service.call("catia_list_bodies", {}, meta).as_dict()

    def catia_list_hybrid_bodies(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """List nested geometrical sets and shape counts with bounded traversal; no selection changes."""
        return service.call("catia_list_hybrid_bodies", {}, meta).as_dict()

    def catia_list_axis_systems(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """List native axis-system names, types and current flags; no guessed coordinate vectors."""
        return service.call("catia_list_axis_systems", {}, meta).as_dict()

    def catia_list_publications(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """Read named publications and reference display names; unresolved references are reported."""
        return service.call("catia_list_publications", {}, meta).as_dict()

    def catia_get_bom(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """Count leaf instances by reference identity in the active Product, with bounded recursion.

        This is an instance BOM, not purchasing/release data; no file export or CATIA update.
        """
        return service.call("catia_get_bom", {}, meta).as_dict()

    functions: list[Callable[..., Any]] = [catia_get_tool_catalog, catia_search_knowledge, catia_list_bodies,
                 catia_list_hybrid_bodies, catia_list_axis_systems, catia_list_publications]
    # Historical assembly reports do not cover this new Product BOM implementation.
    if "assembly" in profiles and "inspection_bom_experimental" in profiles:
        functions.append(catia_get_bom)
    for function in functions:
        server.add_tool(function, structured_output=True, annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False,
        ))
