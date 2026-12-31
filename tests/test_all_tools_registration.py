from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from unittest.mock import patch

from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS
from catia_agent_mcpv2.config import PROJECT_ROOT
from catia_agent_mcpv2.contracts import CoreCommandName, ToolResult
from catia_agent_mcpv2.server import create_server, public_tool_names


def test_all_implemented_routes_register_without_acceptance(mock_settings):
    settings = replace(mock_settings, backend="real", auto_launch=False, profiles=("all_tools",))
    with patch(
        "catia_agent_mcpv2.server.acceptance_gates", side_effect=AssertionError("must not hide tools")
    ):
        server, service = create_server(settings)
    try:
        names = public_tool_names(server)
        assert {item.value for item in CoreCommandName} <= set(names)
        assert set(CONCEPT_MODELS) <= set(names)
        assert {"catia_rib", "catia_slot", "catia_stiffener", "catia_get_bom"} <= set(names)
        assert len(names) == len(set(names))
        assert all(
            t.output_schema == ToolResult.model_json_schema() for t in server._tool_manager.list_tools()
        )
        legacy = json.loads((PROJECT_ROOT / "contracts/legacy54.json").read_text(encoding="utf-8"))
        for tool in legacy["tools"]:
            assert server._tool_manager.get_tool(tool["name"]).parameters == tool["inputSchema"]
    finally:
        service.close()


def test_supplemental_invocation_validates_and_routes(mock_settings):
    server, service = create_server(replace(mock_settings, profiles=("all_tools",)))
    try:

        async def check():
            invalid = await server.call_tool("catia_create_healing", {"arguments": {}, "meta": {}})
            assert invalid.is_error
            assert invalid.structured_content["error_code"] == "INVALID_ARGUMENT"
            with patch.object(
                service,
                "execute_core_command",
                return_value=ToolResult.ok("route-read-001", backend="mock", data={"routed": True}),
            ) as execute:
                result = await server.call_tool(
                    "catia_get_healing",
                    {
                        "arguments": {"geoset_name": "Results", "name": "Healing.1"},
                        "meta": {"request_id": "route-read-001"},
                    },
                )
                assert not result.is_error, result
                assert execute.call_args.args[0]["tool"] == "catia_get_healing"
                assert execute.call_args.args[0]["arguments"]["name"] == "Healing.1"

        asyncio.run(check())
    finally:
        service.close()


def test_supplemental_mutation_requires_context(mock_settings):
    server, service = create_server(replace(mock_settings, profiles=("all_tools",)))
    try:
        result = asyncio.run(
            server.call_tool(
                "catia_create_healing",
                {
                    "arguments": {
                        "geoset_name": "Results",
                        "name": "Healing.1",
                        "body_to_heal": {"kind": "publication", "name": "Surface.1"},
                    },
                    "meta": {},
                },
            )
        )
        assert result.is_error
        assert result.structured_content["error_code"] == "INVALID_ARGUMENT"
    finally:
        service.close()
