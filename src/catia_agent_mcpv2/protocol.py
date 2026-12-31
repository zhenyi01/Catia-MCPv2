"""Map the public ToolResult to MCP tools/call error semantics."""
from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from jsonschema import ValidationError as SchemaValidationError
from jsonschema import validate
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, InputRequiredResult, TextContent
from pydantic import ValidationError

from catia_agent_mcpv2.contracts import ErrorCode, ToolResult
from catia_agent_mcpv2.rate_limit import TokenBucket


class CatiaMCPServer(MCPServer[Any]):
    def configure_limits(self) -> None:
        self.call_limiter = TokenBucket()
        self.recovery_limiter = TokenBucket(rate=5, burst=10)

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
                        ) -> CallToolResult | InputRequiredResult:
        registered = self._tool_manager.get_tool(name)
        if registered is None:
            raise MCPError(code=-32602, message=f"Unknown tool: {name}")
        limiter = (self.recovery_limiter if name in {"catia_health_check", "catia_get_request_status"}
                   else self.call_limiter)
        if not limiter.take():
            payload = ToolResult.fail(str(uuid4()), ErrorCode.RATE_LIMITED,
                "Invocation rate exceeded; request was not executed", backend="system",
                data={"execution_started": False, "partial_mutation_possible": False}).as_dict()
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(payload))],
                                  structured_content=payload, is_error=True)
        try:
            validate(arguments, registered.parameters)
            result = await super().call_tool(name, arguments, context)
        except (SchemaValidationError, ToolError) as exc:
            invalid = isinstance(exc, SchemaValidationError) or isinstance(exc.__cause__, ValidationError)
            code = ErrorCode.INVALID_ARGUMENT if invalid else ErrorCode.INTERNAL_ERROR
            message = (f"Input at {exc.json_path} violates {exc.validator}" if isinstance(exc, SchemaValidationError)
                       else "Arguments rejected; check the tool input schema" if invalid else "Tool execution failed; inspect server logs")
            payload = ToolResult.fail(str(uuid4()), code, message, backend="system").as_dict()
            result = CallToolResult(content=[], structured_content=payload, is_error=True)
        if isinstance(result, CallToolResult) and isinstance(result.structured_content, dict):
            try:
                payload = ToolResult.model_validate(result.structured_content).as_dict()
                json.dumps(payload, allow_nan=False)
            except (ValidationError, ValueError):
                payload = ToolResult.fail(str(uuid4()), ErrorCode.INTERNAL_ERROR,
                                         "Tool produced an invalid public result", backend="system").as_dict()
            result.structured_content = payload
            if isinstance(payload.get("success"), bool):
                result.is_error = not payload["success"]
                # Preserve JSON TextContent for clients without structuredContent support.
                result.content = [TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))]
        return result
