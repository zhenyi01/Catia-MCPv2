from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace as NS
from typing import Any

import pytest
from jsonschema import validate
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError

from catia_agent_mcpv2.backends.base import (
    PartialMutationError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.shape_factory import execute, unique_named
from catia_agent_mcpv2.contracts import CommandMeta, ToolResult
from catia_agent_mcpv2.runtime import STAExecutor
from catia_agent_mcpv2.server import create_server, public_tool_names
from catia_agent_mcpv2.shape_factory_tools import (
    MUTATIONS,
    PROFILE,
    StiffenerArgs,
    SweepArgs,
    require_context,
)
from catia_agent_mcpv2.state import StateStore


class Collection:
    def __init__(self, *items: Any):
        self.items = list(items)

    @property
    def Count(self) -> int:
        return len(self.items)

    def Item(self, index: int) -> Any:
        return self.items[index - 1]


def fake_backend(delta: float = 10, fail_update: bool = False) -> Any:
    body = NS(Name="MainBody", Shapes=Collection(NS(Name="Pad.1")),
              Sketches=Collection(NS(Name="Profile"), NS(Name="Path")))
    calls = []
    cursor = object()
    part = NS(Bodies=Collection(body), MainBody=body, InWorkObject=cursor,
              IsUpToDate=lambda obj: True, IsInactive=lambda obj: False)

    def make(*sketches: Any) -> Any:
        calls.append(sketches)
        feature = NS(Name="Created", IsFromTop=True, IsSymmetric=False, Thickness=NS(Value=1, Name="NativeThickness"))
        body.Shapes.items.append(feature)
        return feature

    def update(obj: Any) -> None:
        if fail_update:
            raise RuntimeError("fake UpdateObject failure")

    part.ShapeFactory = NS(AddNewRib=make, AddNewSlot=make, AddNewStiffener=make)
    part.UpdateObject = update
    return NS(_active_part=lambda: part, current_sketch=None, part=part, body=body, calls=calls, cursor=cursor,
              _body_volume_mm3_best_effort=lambda: 100 + (delta if body.Shapes.Count > 1 else 0))


def test_strict_shape_arguments_and_context() -> None:
    for kwargs in ({}, {"request_id": "request-1", "document_id": "active", "expected_state_version": 0}):
        with pytest.raises(ValueError):
            require_context(CommandMeta(**kwargs))
    require_context(CommandMeta(request_id="request-1", document_id="test.CATPart", expected_state_version=0))
    for thickness in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            StiffenerArgs(body_name="Body", profile_sketch="S", name="R", thickness_mm=thickness)
    with pytest.raises(ValidationError):
        SweepArgs(body_name="B", profile_sketch="S", center_sketch="S", name="R")


def test_unique_resolution_refuses_missing_or_ambiguous_name() -> None:
    with pytest.raises(VerificationFailureError):
        unique_named(Collection(NS(Name="X"), NS(Name="X")), "X")
    with pytest.raises(VerificationFailureError):
        unique_named(Collection(NS(Name="X")), "Y")


@pytest.mark.parametrize(("tool", "delta"), [("catia_rib", 10), ("catia_slot", -10), ("catia_stiffener", 10)])
def test_shape_native_signature_and_postconditions(tool: str, delta: float) -> None:
    backend = fake_backend(delta)
    args = {"body_name": "MainBody", "profile_sketch": "Profile", "center_sketch": "Path", "name": "Result",
            "thickness_mm": 4, "symmetric": True}
    result = execute(backend, tool, args)
    assert result.data["volume_delta_mm3"] == delta
    assert result.warnings == ["EXPERIMENTAL_CAPABILITY"]
    assert backend.part.InWorkObject is backend.body.Shapes.Item(2)
    assert len(backend.calls[0]) == (1 if tool == "catia_stiffener" else 2)
    if tool == "catia_stiffener":
        feature = backend.body.Shapes.Item(2)
        assert feature.Thickness.Value == 4 and not feature.IsFromTop and feature.IsSymmetric
        assert result.data["parameter_refs"]["thickness"] == "NativeThickness"


@pytest.mark.parametrize(("delta", "fail_update"), [(0, False), (-10, False), (10, True)])
def test_partial_failure_preserves_feature_checkpoint_and_cursor(delta: float, fail_update: bool) -> None:
    backend = fake_backend(delta, fail_update)
    with pytest.raises(PartialMutationError) as caught:
        execute(backend, "catia_rib", {"body_name": "MainBody", "profile_sketch": "Profile", "center_sketch": "Path", "name": "Result"})
    assert caught.value.data["retry_allowed"] is False
    assert caught.value.data["checkpoint"]["shape_count_before"] == 1
    assert backend.body.Shapes.Count == 2  # Never auto-delete a possibly meaningful feature.
    assert backend.part.InWorkObject is backend.cursor


def test_readonly_status_and_preflight_do_not_create_shapes() -> None:
    backend = fake_backend()
    result = execute(backend, "catia_get_feature_status", {"body_name": "MainBody", "feature_name": "Pad.1"})
    assert result.data["is_up_to_date"] and not result.data["geometric_compliance_verified"]
    with pytest.raises(ValueError, match="exists"):
        execute(backend, "catia_rib", {"body_name": "MainBody", "profile_sketch": "Profile", "center_sketch": "Path", "name": "Pad.1"})
    assert not backend.calls


def test_stiffener_thickness_reset_during_update_is_not_accepted() -> None:
    backend = fake_backend()
    backend.part.UpdateObject = lambda feature: setattr(feature.Thickness, "Value", 1)
    with pytest.raises(PartialMutationError):
        execute(backend, "catia_stiffener", {"body_name": "MainBody", "profile_sketch": "Profile",
            "name": "Result", "thickness_mm": 4, "symmetric": True})
    assert backend.part.InWorkObject is backend.cursor


def test_experimental_registration_and_service_guard(mock_settings: Any) -> None:
    server, service = create_server(mock_settings)
    try:
        assert not MUTATIONS.intersection(public_tool_names(server))
        assert service.call("catia_rib", {}, {}).error_code == "UNSUPPORTED_CAPABILITY"
    finally:
        service.close()
    server, service = create_server(replace(mock_settings, profiles=(*mock_settings.profiles, PROFILE)))
    try:
        assert MUTATIONS.issubset(public_tool_names(server))
        schema = server._tool_manager.get_tool("catia_rib").parameters
        assert set(schema["$defs"]["ShapeMutationMeta"]["required"]) == {"request_id", "document_id", "expected_state_version"}
        args = {"body_name": "B", "profile_sketch": "P", "center_sketch": "S", "name": "R"}
        assert service.call("catia_rib", args, {}).error_code == "INVALID_ARGUMENT"
        meta = {"request_id": "shape-test-request", "document_id": "explicit", "expected_state_version": 0}
        assert service.call("catia_rib", args, dict(meta, dry_run=True)).data["validated"]
        assert service.call("catia_rib", args, meta).error_code == "UNSUPPORTED_CAPABILITY"
    finally:
        service.close()


@pytest.mark.asyncio
async def test_mcp_error_flag_json_text_and_unknown_tool(mock_settings: Any) -> None:
    server, service = create_server(mock_settings)
    try:
        for name, args, error in (("catia_health_check", {}, False), ("catia_list_bodies", {}, True),
                                 ("catia_search_knowledge", {"query": "Pad", "limit": 0}, True),
                                 ("catia_get_feature_status", {}, True)):
            result = await server.call_tool(name, args)
            assert result.is_error == error
            validate(result.structured_content, ToolResult.model_json_schema())
            assert json.loads(result.content[0].text) == result.structured_content
        with pytest.raises(MCPError) as caught:
            await server.call_tool("catia_run_python", {})
        assert caught.value.error.code == -32602
    finally:
        service.close()


def test_partial_failure_invalidates_state_and_replay_does_not_execute(tmp_path: Any) -> None:
    class Backend:
        kind = "mock"
        calls = 0

        def execute(self, name: str, args: Any) -> Any:
            self.calls += 1
            raise PartialMutationError("test partial mutation", {"checkpoint": {"feature": "R"}, "retry_allowed": False})

        def close(self) -> None:
            pass

        def capabilities(self) -> dict:
            return {}

    backend = Backend()
    state = StateStore(tmp_path / "state.sqlite3")
    executor = STAExecutor(lambda: backend, state, timeout_sec=2, queue_size=4, backend_kind="mock")
    try:
        result = executor.submit("partial-001", "catia_rib", {}, document_id="P", expected_state_version=0, mutating=True)
        assert result.error_code == "VERIFICATION_FAILED" and result.state_version == 1
        assert result.data["checkpoint"]["feature"] == "R"
        replay = executor.submit("partial-001", "catia_rib", {}, document_id="P", expected_state_version=0, mutating=True)
        assert "IDEMPOTENT_REPLAY" in replay.warnings and backend.calls == 1
        conflict = executor.submit("partial-002", "catia_rib", {}, document_id="P", expected_state_version=0, mutating=True)
        assert conflict.error_code == "STATE_CONFLICT" and backend.calls == 1
    finally:
        executor.shutdown()
