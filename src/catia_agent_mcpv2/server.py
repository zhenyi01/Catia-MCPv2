"""MCP v2 server construction and public management tools."""

from __future__ import annotations

import hashlib
import importlib
import inspect
import json
from collections.abc import Callable
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from catia_agent_mcpv2.config import PROJECT_ROOT, Settings, load_settings
from catia_agent_mcpv2.contracts import CommandMeta, CoreCommand, ErrorCode, ToolResult
from catia_agent_mcpv2.gates import MANDATORY_FULL_PROFILES, acceptance_gates
from catia_agent_mcpv2.protocol import CatiaMCPServer
from catia_agent_mcpv2.service import CatiaService


def create_server(settings: Settings | None = None) -> tuple[MCPServer[Any], CatiaService]:
    active_settings = settings or load_settings()
    active_profiles = set(active_settings.profiles)
    if "all_tools" in active_profiles:
        active_profiles.update({"core", "legacy54", "surface", "assembly", "drawing",
                                "shape_factory_experimental", "inspection_bom_experimental"})
    elif active_settings.backend == "real":
        gates = acceptance_gates()
        for profile in {"surface", "assembly", "drawing"}:
            if not gates[profile]["passed"]:
                active_profiles.discard(profile)
        if "full" in active_profiles:
            if all(gates[profile]["passed"] for profile in MANDATORY_FULL_PROFILES):
                active_profiles.update(MANDATORY_FULL_PROFILES)
            else:
                active_profiles.discard("full")
    service = CatiaService(active_settings)
    server = CatiaMCPServer(
        name=active_settings.name,
        title="CATIA Unified MCP v2",
        description="Safety-gated CATIA V5 automation with legacy54 compatibility.",
        version="0.1.0",
        instructions=(
            "Use catia_health_check and catia_get_capabilities first. Modifying canonical calls require "
            "request_id, document_id, and expected_state_version. TIMEOUT_UNKNOWN is not failure: inspect "
            "request status before retrying. Never mutate, save, or close a protected document. Mock output "
            "is contract-test evidence only. Python, shell, CATScript, and raw COM execution are forbidden."
        ),
        log_level="WARNING",
    )
    server.configure_limits()
    if "legacy54" in active_profiles:
        _register_legacy54(server)
    if "surface" in active_profiles:
        _register_surface(server)
    if "assembly" in active_profiles:
        _register_assembly(server)
    if "drawing" in active_profiles:
        _register_drawing(server)
    def catia_concept_command(
        tool: Literal["catia_concept_inspect", "catia_concept_body", "catia_concept_boolean",
                      "catia_concept_publication", "catia_concept_copy_inputs",
                      "catia_concept_measure", "catia_concept_powercopy", "catia_concept_join", "catia_concept_thicken", "catia_concept_gsd", "catia_concept_visibility"],
        arguments: dict[str, Any], meta: dict[str, Any],
    ) -> dict[str, Any]:
        """Typed A-pillar support operations. Inspect capability argument_schemas first; no arbitrary code."""
        return service.call(tool, arguments, meta, legacy=False).as_dict()
    server.add_tool(catia_concept_command, name="catia_concept_command", structured_output=True,
                    annotations=ToolAnnotations(read_only_hint=False, destructive_hint=True,
                                                idempotent_hint=False, open_world_hint=False))
    _register_management_tools(server, service)
    from catia_agent_mcpv2.inspection_tools import register_inspection_tools

    register_inspection_tools(server, service, active_profiles)
    from catia_agent_mcpv2.shape_factory_tools import register as register_shape_factory

    register_shape_factory(server, service, active_profiles)
    if "all_tools" in active_profiles:
        from catia_agent_mcpv2.supplemental_tools import register_supplemental_tools

        register_supplemental_tools(server, service)
    _set_output_schemas(server)
    return server, service


def _register_legacy54(server: MCPServer[Any]) -> None:
    contract = json.loads((PROJECT_ROOT / "contracts" / "legacy54.json").read_text(encoding="utf-8"))
    module = importlib.import_module("catia_agent_mcpv2.legacy_wrappers")
    for entry in contract["tools"]:
        function = getattr(module, entry["name"])
        server.add_tool(
            function,
            name=entry["name"],
            description=entry.get("description", ""),
            annotations=ToolAnnotations(
                read_only_hint=entry["name"] not in _legacy_mutating_names(),
                destructive_hint=entry["name"] in _legacy_mutating_names(),
                idempotent_hint=entry["name"] not in _legacy_mutating_names(),
                open_world_hint=False,
            ),
            structured_output=True,
        )
        registered = server._tool_manager.get_tool(entry["name"])
        if registered is not None:
            registered.parameters = entry["inputSchema"]


def _register_surface(server: MCPServer[Any]) -> None:
    contract = json.loads((PROJECT_ROOT / "contracts" / "upstream78.json").read_text(encoding="utf-8"))
    module = importlib.import_module("catia_agent_mcpv2.surface_wrappers")
    entries = [entry for entry in contract["tools"] if entry["name"].startswith("catia_gsd_")]
    for entry in entries:
        if server._tool_manager.get_tool(entry["name"]) is not None:
            continue
        function = getattr(module, entry["name"])
        server.add_tool(
            function,
            name=entry["name"],
            description=entry.get("description", ""),
            annotations=ToolAnnotations(
                read_only_hint=entry["name"] == "catia_gsd_list_elements",
                destructive_hint=entry["name"] != "catia_gsd_list_elements",
                idempotent_hint=entry["name"] == "catia_gsd_list_elements",
                open_world_hint=False,
            ),
            structured_output=True,
        )
        registered = server._tool_manager.get_tool(entry["name"])
        if registered is not None:
            registered.parameters = entry["inputSchema"]


def _register_assembly(server: MCPServer[Any]) -> None:
    module = importlib.import_module("catia_agent_mcpv2.advanced_wrappers")
    for function in module.ASSEMBLY_WRAPPERS:
        if server._tool_manager.get_tool(function.__name__) is not None:
            continue
        read_only = function.__name__ == "catia_traverse_product"
        server.add_tool(
            function,
            annotations=ToolAnnotations(
                read_only_hint=read_only,
                destructive_hint=not read_only,
                idempotent_hint=read_only,
                open_world_hint=False,
            ),
            structured_output=True,
        )


def _register_drawing(server: MCPServer[Any]) -> None:
    module = importlib.import_module("catia_agent_mcpv2.drawing_wrappers")
    for function in module.DRAWING_WRAPPERS:
        if server._tool_manager.get_tool(function.__name__) is not None:
            continue
        server.add_tool(
            function,
            annotations=ToolAnnotations(
                read_only_hint=False,
                destructive_hint=True,
                idempotent_hint=False,
                open_world_hint=False,
            ),
            structured_output=True,
        )


def _register_management_tools(server: MCPServer[Any], service: CatiaService) -> None:
    def catia_health_check(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """Check the backend, STA worker, queue, and runtime storage without modifying CATIA."""
        return service.health_check(meta).as_dict()

    def catia_get_capabilities(meta: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return configured profiles and capabilities actually available on this backend."""
        return service.capabilities(meta).as_dict()

    def catia_get_request_status(request_id: str) -> dict[str, Any]:
        """Inspect a durable request after timeout or disconnect; do not blindly retry mutations."""
        return service.request_status(request_id).as_dict()

    def catia_verify_document(
        meta: dict[str, Any], expected_features: list[str] | None = None
    ) -> dict[str, Any]:
        """Verify active document identity and feature tree through read-only CATIA calls."""
        command = CommandMeta.model_validate(meta)
        info = service.call("catia_get_active_document_info", {}, command)
        if not info.success:
            return info.as_dict()
        features = service.call(
            "catia_list_features",
            {},
            CommandMeta(request_id=f"{command.request_id}:features", document_id=command.document_id),
        )
        names = [str(item.get("name", "")) for item in features.data.get("features", [])]
        missing = [item for item in (expected_features or []) if item not in names]
        if missing:
            return ToolResult.fail(
                command.request_id,
                ErrorCode.VERIFICATION_FAILED,
                "expected features are missing",
                backend=info.backend,
                data={"missing": missing, "features": names},
            ).as_dict()
        return ToolResult.ok(
            command.request_id,
            backend=info.backend,
            data={"document": info.data, "features": names},
            state_version=info.state_version,
        ).as_dict()

    def catia_verify_export(file_path: str, minimum_bytes: int = 64) -> dict[str, Any]:
        """Verify an export is inside the read roots, non-empty, and return its SHA-256 digest."""
        request_id = hashlib.sha256(file_path.encode()).hexdigest()[:16]
        try:
            path = service.paths.resolve_read(file_path)
        except Exception as exc:  # noqa: BLE001
            return ToolResult.fail(request_id, ErrorCode.PATH_DENIED, str(exc), backend="system").as_dict()
        size = path.stat().st_size
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if size < minimum_bytes:
            return ToolResult.fail(
                request_id,
                ErrorCode.VERIFICATION_FAILED,
                "export is smaller than expected",
                backend="system",
                data={"path": str(path), "bytes": size, "sha256": digest},
            ).as_dict()
        return ToolResult.ok(
            request_id,
            backend="system",
            data={"path": str(path), "bytes": size, "sha256": digest},
        ).as_dict()

    def catia_plan_from_text(text: str, title: str | None = None) -> dict[str, Any]:
        """Draft a deterministic local FeaturePlan; ambiguous dimensions remain clarifications."""
        return service.plan_from_text(text, title).as_dict()

    def catia_validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
        """Validate FeaturePlan schema, dependencies, dimensions, and supported tools without CATIA changes."""
        return service.validate_feature_plan(plan).as_dict()

    def catia_dry_run_plan(plan: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
        """Validate and expand a FeaturePlan without modifying CATIA."""
        return service.execute_feature_plan(plan, meta, dry_run=True).as_dict()

    def catia_execute_plan(plan: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
        """Execute a validated FeaturePlan serially, stopping at the first failed checkpoint."""
        return service.execute_feature_plan(plan, meta, dry_run=False).as_dict()

    def catia_execute_command(command: CoreCommand) -> dict[str, Any]:
        """Execute one typed core command from a closed allow-list; arbitrary code and raw COM are forbidden."""
        return service.execute_core_command(command).as_dict()

    tools: list[tuple[Callable[..., dict[str, Any]], bool]] = [
        (catia_health_check, True),
        (catia_get_capabilities, True),
        (catia_get_request_status, True),
        (catia_verify_document, True),
        (catia_verify_export, True),
        (catia_plan_from_text, True),
        (catia_validate_plan, True),
        (catia_dry_run_plan, True),
        (catia_execute_plan, False),
        (catia_execute_command, False),
    ]
    for function, read_only in tools:
        server.add_tool(
            function,
            annotations=ToolAnnotations(
                read_only_hint=read_only,
                destructive_hint=not read_only,
                idempotent_hint=read_only,
                open_world_hint=False,
            ),
            structured_output=True,
        )


def _set_output_schemas(server: MCPServer[Any]) -> None:
    output_schema = ToolResult.model_json_schema()
    for tool in server._tool_manager.list_tools():
        tool.fn_metadata.output_schema = output_schema
        tool.fn_metadata.output_model = dict
        tool.__dict__.pop("output_schema", None)


def _legacy_mutating_names() -> set[str]:
    from catia_agent_mcpv2.service import MUTATING_TOOLS

    return MUTATING_TOOLS


def public_tool_names(server: MCPServer[Any]) -> list[str]:
    return sorted(tool.name for tool in server._tool_manager.list_tools())


def tool_signature(server: MCPServer[Any], name: str) -> inspect.Signature:
    tool = server._tool_manager.get_tool(name)
    if tool is None:
        raise KeyError(name)
    return inspect.signature(tool.fn)
