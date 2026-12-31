from __future__ import annotations

import json
from dataclasses import replace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.config import PROJECT_ROOT
from catia_agent_mcpv2.contracts import CommandMeta, CoreCommand, CoreCommandName, ToolResult
from catia_agent_mcpv2.server import create_server, public_tool_names


def test_legacy54_names_and_input_schemas_are_exact(mock_settings) -> None:  # type: ignore[no-untyped-def]
    contract = json.loads((PROJECT_ROOT / "contracts" / "legacy54.json").read_text(encoding="utf-8"))
    server, service = create_server(mock_settings)
    try:
        expected = {item["name"]: item["inputSchema"] for item in contract["tools"]}
        assert len(expected) == 54
        for name, schema in expected.items():
            assert server._tool_manager.get_tool(name).parameters == schema
        assert set(expected).issubset(public_tool_names(server))
    finally:
        service.close()


def test_every_tool_has_public_result_schema(mock_settings) -> None:  # type: ignore[no-untyped-def]
    server, service = create_server(mock_settings)
    try:
        expected = ToolResult.model_json_schema()
        assert all(tool.output_schema == expected for tool in server._tool_manager.list_tools())
        assert len(public_tool_names(server)) == 72
    finally:
        service.close()


def test_core_command_schema_is_closed_and_requires_mutation_context() -> None:
    schema = CoreCommand.model_json_schema()
    enum_values = schema["$defs"]["CoreCommandName"]["enum"]
    assert "catia_pad" in enum_values
    assert "python" not in enum_values
    assert "shell" not in enum_values
    assert "raw_com" not in enum_values

    with pytest.raises(ValidationError, match="explicit context"):
        CoreCommand(meta=CommandMeta(), tool=CoreCommandName.PAD, arguments={"height": 10.0})

    command = CoreCommand(
        meta=CommandMeta(
            request_id="core-command-001",
            document_id="part-001",
            expected_state_version=0,
        ),
        tool=CoreCommandName.PAD,
        arguments={"height": 10.0},
    )
    assert command.tool == CoreCommandName.PAD


def test_surface_profile_adds_24_unique_contract_tools(mock_settings) -> None:  # type: ignore[no-untyped-def]
    settings = replace(mock_settings, profiles=("core", "legacy54", "surface"))
    server, service = create_server(settings)
    try:
        names = public_tool_names(server)
        surface_names = [name for name in names if name.startswith("catia_gsd_")]
        assert len(surface_names) == 24
        assert len(names) == len(set(names)) == 96
    finally:
        service.close()


def test_assembly_profile_adds_only_new_unique_tools(mock_settings) -> None:  # type: ignore[no-untyped-def]
    settings = replace(mock_settings, profiles=("core", "legacy54", "assembly"))
    server, service = create_server(settings)
    try:
        names = public_tool_names(server)
        assert {"catia_update_product", "catia_traverse_product", "catia_check_interference"}.issubset(names)
        assert len(names) == len(set(names)) == 75
    finally:
        service.close()


def test_drawing_profile_adds_only_typed_unique_tools(mock_settings) -> None:  # type: ignore[no-untyped-def]
    settings = replace(mock_settings, profiles=("core", "legacy54", "drawing"))
    server, service = create_server(settings)
    try:
        names = public_tool_names(server)
        assert {
            "catia_new_drawing",
            "catia_drawing_add_sheet",
            "catia_drawing_add_generative_view",
            "catia_drawing_add_section_view",
            "catia_drawing_add_dimension",
            "catia_drawing_add_annotation",
            "catia_drawing_export",
        }.issubset(names)
        assert len(names) == len(set(names)) == 79
    finally:
        service.close()
