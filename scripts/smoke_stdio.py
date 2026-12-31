"""Initialize the configured stdio server and perform bounded read-only smoke calls."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(config: Path) -> dict[str, object]:
    root = Path(__file__).resolve().parents[1]
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "catia_agent_mcpv2", "--config", str(config.resolve())],
        cwd=str(root),
    )
    async with (
        stdio_client(parameters) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        initialized = await session.initialize()
        tools = await session.list_tools()
        health = await session.call_tool("catia_health_check", {})
        connect = await session.call_tool("catia_connect", {})
        capabilities = await session.call_tool("catia_get_capabilities", {})
        documents = await session.call_tool("catia_list_documents", {})
        active = await session.call_tool("catia_get_active_document_info", {})
        return {
            "server": initialized.server_info.model_dump(mode="json"),
            "tool_count": len(tools.tools),
            "health": health.structured_content,
            "connect": connect.structured_content,
            "capabilities": capabilities.structured_content,
            "documents": documents.structured_content,
            "active_document": active.structured_content,
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(args.config)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
