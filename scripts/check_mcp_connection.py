"""Read-only end-to-end check of the configured Codex HTTP endpoint and CATIA."""

from __future__ import annotations

import asyncio
import json
import tomllib
from datetime import datetime
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import PaginatedRequestParams

from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS
from catia_agent_mcpv2.contracts import CoreCommandName
from catia_agent_mcpv2.gates import implementation_fingerprint

ROOT = Path(__file__).resolve().parents[1]


async def main() -> None:
    config = tomllib.loads((Path.home() / ".codex/config.toml").read_text(encoding="utf-8"))
    endpoint = config["mcp_servers"]["catia-v5"]["url"]
    report = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "endpoint": endpoint,
        "implementation_fingerprint": implementation_fingerprint(),
        "calls": {},
    }
    async with (
        streamable_http_client(endpoint) as streams,
        ClientSession(streams[0], streams[1], read_timeout_seconds=240) as session,
    ):
        initialized = await session.initialize()
        report["server"] = initialized.server_info.model_dump()
        names = []
        cursor = None
        while True:
            page = await session.list_tools(params=PaginatedRequestParams(cursor=cursor) if cursor else None)
            names.extend(tool.name for tool in page.tools)
            cursor = page.next_cursor
            if not cursor:
                break
        report["public_tools"] = sorted(names)
        report["public_count"] = len(names)
        expected = {item.value for item in CoreCommandName} | set(CONCEPT_MODELS)
        report["missing_implemented_routes"] = sorted(expected - set(names))
        for tool in ("catia_connect", "catia_health_check", "catia_get_capabilities", "catia_list_documents"):
            result = await session.call_tool(tool, {})
            payload = result.structured_content
            if not isinstance(payload, dict):
                payload = json.loads(result.content[0].text)
            if tool == "catia_get_capabilities":
                data = payload.get("data", {})
                payload = {
                    "success": payload.get("success"),
                    "backend": payload.get("backend"),
                    "data": {
                        key: data.get(key)
                        for key in (
                            "connected",
                            "catia_caption",
                            "profiles",
                            "configured_profiles",
                            "tool_exposure",
                            "runtime_implementation",
                        )
                    },
                }
            report["calls"][tool] = payload
            print(
                json.dumps(
                    {
                        "tool": tool,
                        "success": payload.get("success"),
                        "backend": payload.get("backend"),
                        "error": payload.get("error_code"),
                    }
                ),
                flush=True,
            )
    report["passed"] = (
        not report["missing_implemented_routes"]
        and len(names) == len(set(names))
        and all(item.get("success") and item.get("backend") == "real" for item in report["calls"].values())
        and report["calls"]["catia_get_capabilities"]["data"]["runtime_implementation"]["reload_required"] is False
        and report["calls"]["catia_get_capabilities"]["data"]["connected"] is True
    )
    (ROOT / "docs/CONNECTION_STATUS.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "passed": report["passed"],
                "public_count": len(names),
                "missing": report["missing_implemented_routes"],
            }
        )
    )
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
