from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import validate
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from catia_agent_mcpv2.contracts import ToolResult


@pytest.mark.asyncio
async def test_stdio_initialize_list_and_call() -> None:
    environment = os.environ.copy()
    environment["CATIA_MCP_BACKEND"] = "mock"
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "catia_agent_mcpv2"],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=environment,
    )
    async with (
        stdio_client(parameters) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        initialized = await session.initialize()
        assert initialized.server_info.name == "catia-v5-v2"
        listed = await session.list_tools()
        assert len({tool.name for tool in listed.tools}) == len(listed.tools) == 291
        result = await session.call_tool("catia_health_check", {})
        assert not result.is_error
        assert result.structured_content["backend"] == "mock"
        failed = await session.call_tool("catia_get_feature_status", {"body_name": "B", "feature_name": "F"})
        assert failed.is_error and failed.structured_content["error_code"] == "UNSUPPORTED_CAPABILITY"
        validate(failed.structured_content, ToolResult.model_json_schema())
        assert json.loads(failed.content[0].text) == failed.structured_content


@pytest.mark.asyncio
async def test_streamable_http_initialize_list_and_call(tmp_path: Path) -> None:
    with socket.socket() as candidate:
        candidate.bind(("127.0.0.1", 0))
        port = candidate.getsockname()[1]
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    config = tmp_path / "http.toml"
    config.write_text(
        f'''[server]
name = "catia-v5-v2-http-test"
backend = "mock"
profiles = ["core", "legacy54"]
operation_timeout_sec = 2.0
queue_size = 16

[filesystem]
read_roots = ["{allowed.as_posix()}"]
write_roots = ["{allowed.as_posix()}"]
allow_overwrite = false

[catia]
auto_launch = false
visible = false
protected_documents = ["ME_TEST19.CATPart"]

[http]
enabled = true
host = "127.0.0.1"
port = {port}
path = "/mcp"
''',
        encoding="utf-8",
    )
    environment = os.environ.copy()
    environment["CATIA_MCP_BACKEND"] = "mock"
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "catia_agent_mcpv2",
            "--config",
            str(config),
            "--transport",
            "streamable-http",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        last_error: Exception | None = None
        for _ in range(40):
            try:
                async with (
                    streamable_http_client(f"http://127.0.0.1:{port}/mcp") as streams,
                    ClientSession(streams[0], streams[1]) as session,
                ):
                    initialized = await session.initialize()
                    listed = await session.list_tools()
                    result = await session.call_tool("catia_get_capabilities", {})
                    assert initialized.server_info.name == "catia-v5-v2-http-test"
                    assert len(listed.tools) == 72
                    assert result.structured_content["backend"] == "mock"
                    failed = await session.call_tool("catia_search_knowledge", {"query": "Pad", "limit": 0})
                    assert failed.is_error and failed.structured_content["error_code"] == "INVALID_ARGUMENT"
                    validate(failed.structured_content, ToolResult.model_json_schema())
                    assert json.loads(failed.content[0].text) == failed.structured_content
                    return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                await asyncio.sleep(0.1)
        raise AssertionError(f"HTTP server did not become ready: {last_error}")
    finally:
        process.terminate()
        process.wait(timeout=10)
