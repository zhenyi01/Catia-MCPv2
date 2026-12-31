from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2 import gates
from catia_agent_mcpv2.backends.base import BackendResult, VerificationFailureError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.modifier_contracts import DraftArgs, ShellArgs, ThicknessArgs
from catia_agent_mcpv2.rate_limit import TokenBucket
from catia_agent_mcpv2.runtime import STAExecutor
from catia_agent_mcpv2.server import create_server
from catia_agent_mcpv2.state import StateStore


class ControlledBackend:
    kind = "mock"

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = []

    def execute(self, tool, arguments):
        self.calls.append(tool)
        if tool == "block":
            self.entered.set()
            assert self.release.wait(3)
        if tool == "partial":
            raise VerificationFailureError("Update failed after creation")
        arguments.pop("nested", None)
        return BackendResult(data={"tool": tool})

    def close(self):
        pass


def executor(tmp_path, backend):
    return STAExecutor(
        lambda: backend, StateStore(tmp_path / "s.sqlite3"), timeout_sec=4, queue_size=8, backend_kind="mock"
    )


def submit(worker, rid, tool, args=None, doc="d", version=0):
    return worker.submit(
        rid, tool, args or {}, document_id=doc, expected_state_version=version, mutating=True
    )


def test_replay_binds_parameters_document_and_version_and_copies_input(tmp_path):
    backend = ControlledBackend()
    worker = executor(tmp_path, backend)
    try:
        args = {"nested": {"x": [1, 2]}}
        assert submit(worker, "request-1", "ok", args).success
        assert "nested" in args
        assert submit(worker, "request-1", "ok", args).success
        for different in ({"args": {"nested": 9}}, {"doc": "different"}, {"version": 1}):
            kw = {"args": args, **different}
            assert submit(worker, "request-1", "ok", **kw).error_code == ErrorCode.STATE_CONFLICT
        assert backend.calls == ["ok"]
    finally:
        worker.shutdown()


def test_queued_mutation_rechecks_version(tmp_path):
    backend = ControlledBackend()
    worker = executor(tmp_path, backend)
    try:
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(submit, worker, "first-001", "block")
            assert backend.entered.wait(1)
            second = pool.submit(submit, worker, "second-001", "ok")
            for _ in range(100):
                if worker.status()["queued_requests"]:
                    break
                time.sleep(0.005)
            assert worker.status()["queued_requests"] == 1
            backend.release.set()
            assert first.result().success
            rejected = second.result()
            assert rejected.error_code == ErrorCode.STATE_CONFLICT
            assert not rejected.data["execution_started"]
            assert backend.calls == ["block"]
    finally:
        backend.release.set()
        worker.shutdown()


def test_partial_failure_invalidates_state_and_replays_without_reexecution(tmp_path):
    backend = ControlledBackend()
    worker = executor(tmp_path, backend)
    try:
        failed = submit(worker, "partial-001", "partial")
        assert failed.state_version == 1 and failed.data["partial_mutation_possible"]
        assert submit(worker, "partial-001", "partial").state_version == 1
        assert submit(worker, "stale-001", "ok").error_code == ErrorCode.STATE_CONFLICT
        assert backend.calls == ["partial"]
    finally:
        worker.shutdown()


def test_old_request_migration_preserves_result_but_rejects_unbound_replay(tmp_path):
    p = tmp_path / "s.sqlite3"
    with sqlite3.connect(p) as db:
        db.execute(
            "CREATE TABLE requests(request_id TEXT PRIMARY KEY, tool_name TEXT, status TEXT, result_json TEXT, updated_at TEXT)"
        )
        db.execute("INSERT INTO requests VALUES('old-id','ok','completed','{}','old')")
    worker = executor(tmp_path, ControlledBackend())
    try:
        assert submit(worker, "old-id", "ok").error_code == ErrorCode.STATE_CONFLICT
        assert worker.state.get_request("old-id").status == "completed"
    finally:
        worker.shutdown()


def test_timeout_cannot_overwrite_terminal_result(tmp_path):
    state = StateStore(tmp_path / "s.sqlite3")
    state.begin_request("x", "ok", "hash")
    state.set_status("x", "completed", {"success": True})
    state.set_status("x", "time_unknown", {"success": False})
    assert state.get_request("x").result == {"success": True}


def test_binding_gate_rejects_old_wrong_version_mock_and_latest_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(gates, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(gates, "implementation_fingerprint", lambda: "current")
    folder = tmp_path / "workspace/acceptance/core"
    folder.mkdir(parents=True)
    path = folder / "acceptance-report.json"
    required = sorted(gates.REQUIRED_TOOLS["core"])
    report = {
        "status": "passed",
        "binding": {
            "schema_version": 2,
            "profile": "core",
            "catia_release": "V5R31",
            "implementation_fingerprint": "current",
            "tools": required,
            "scenarios": sorted(gates.REQUIRED_SCENARIOS["core"]),
        },
        "scenario_results": [{"id": s, "passed": True} for s in gates.REQUIRED_SCENARIOS["core"]],
        "evidence": [{"tool": t, "scenario_id": "core.parameter_change_restore_reopen",
                      "result": {"success": True, "backend": "real"}} for t in required],
    }
    path.write_text(json.dumps({"status": "passed"}))
    assert not gates.acceptance_gate("core")["passed"]
    path.write_text(json.dumps(report))
    assert gates.acceptance_gate("core")["passed"]
    report["binding"]["implementation_fingerprint"] = "old"
    path.write_text(json.dumps(report))
    assert not gates.acceptance_gate("core")["passed"]
    report["binding"]["implementation_fingerprint"] = "current"
    report["evidence"][0]["result"]["backend"] = "mock"
    path.write_text(json.dumps(report))
    assert not gates.acceptance_gate("core")["passed"]
    report["evidence"][0]["result"]["backend"] = "real"
    path.write_text(json.dumps(report))
    latest = folder / "new/acceptance-report.json"
    latest.parent.mkdir()
    latest.write_text('{"status":"failed"}')
    os.utime(latest, (path.stat().st_mtime + 10,) * 2)
    assert not gates.acceptance_gate("core")["passed"]


def test_modifier_contracts_reject_ambiguous_geometry():
    base = {"body_name": "PartBody", "name": "M"}
    with pytest.raises(ValidationError):
        ShellArgs(**base, faces_to_remove=["f", "f"], internal_thickness=1)
    with pytest.raises(ValidationError):
        ThicknessArgs(**base, face_name="f", offset=0)
    with pytest.raises(ValidationError):
        DraftArgs(**base, face_name="f", neutral_face="n", pulling_vector=[0, 0, 0], angle=2)
    with pytest.raises(ValidationError):
        DraftArgs(**base, face_name="f", neutral_face="n", pulling_vector=[0, 0, 1], angle=float("nan"))


@pytest.mark.asyncio
async def test_rate_limit_preserves_recovery_and_does_not_execute(mock_settings):
    server, service = create_server(mock_settings)
    server.call_limiter = TokenBucket(rate=0, burst=1)
    try:
        assert not (await server.call_tool("catia_get_tool_catalog", {})).is_error
        rejected = await server.call_tool("catia_get_tool_catalog", {})
        assert rejected.is_error and rejected.structured_content["error_code"] == "RATE_LIMITED"
        assert not rejected.structured_content["data"]["execution_started"]
        assert not (await server.call_tool("catia_health_check", {})).is_error
        assert json.loads(rejected.content[0].text) == rejected.structured_content
    finally:
        service.close()


def test_legacy_modifier_rejects_without_guessed_faces(mock_service):
    for name, args in [
        ("catia_shell", {"thickness": 2}),
        ("catia_draft", {"angle": 3}),
        ("catia_thickness", {"offset": 1}),
    ]:
        r = mock_service.call_legacy(name, args)
        assert r.error_code == ErrorCode.INVALID_ARGUMENT
        assert "catia_execute_command" in r.data["message"]


def test_queue_full_is_definite_rejection(tmp_path, monkeypatch):
    import queue
    backend = ControlledBackend()
    worker = executor(tmp_path, backend)
    original_put = worker._queue.put
    def full(*args, **kwargs):
        raise queue.Full
    monkeypatch.setattr(worker._queue, "put", full)
    try:
        rejected = submit(worker, "full-001", "ok")
        assert rejected.error_code == ErrorCode.QUEUE_FULL
        assert not rejected.data["execution_started"]
        assert worker.state.get_request("full-001").status == "rejected"
        assert not backend.calls
    finally:
        monkeypatch.setattr(worker._queue, "put", original_put)
        worker.shutdown()


def test_request_claim_atomic_across_connections(tmp_path):
    stores = [StateStore(tmp_path / "shared.sqlite3") for _ in range(2)]
    barrier = threading.Barrier(2)
    def claim(store):
        barrier.wait()
        return store.begin_request("same-request", "tool", "fingerprint")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(claim, stores))
    assert sum(result is None for result in results) == 1


def test_export_replay_uses_original_arguments_not_random_temporary_path(mock_service, mock_settings):
    assert mock_service.call_legacy("catia_connect", {}).success
    assert mock_service.call_legacy("catia_new_part", {"name": "Replay"}).success
    target = mock_settings.write_roots[0] / "repeat.step"
    meta = {"request_id": "repeat-export", "document_id": "active"}
    args = {"file_path": str(target), "format": "step", "overwrite": False}
    first = mock_service.call("catia_export", args, meta)
    assert first.success and target.exists()
    before = target.stat().st_mtime_ns
    replay = mock_service.call("catia_export", args, meta)
    assert replay.success and "IDEMPOTENT_REPLAY" in replay.warnings
    assert target.stat().st_mtime_ns == before
    assert args["overwrite"] is False and "_temporary_path" not in args
    conflict = mock_service.call("catia_export", {**args, "overwrite": True}, meta)
    assert conflict.error_code == ErrorCode.STATE_CONFLICT


def test_public_validation_does_not_echo_input_secrets(mock_service):
    from catia_agent_mcpv2.error_text import safe_message
    result = mock_service.execute_core_command({"tool": "DO_NOT_ECHO_123", "arguments": {}})
    assert not result.success
    assert "DO_NOT_ECHO_123" not in str(result.as_dict())
    assert "abc123" not in safe_message("Authorization: Bearer abc123")
    assert "secret123" not in safe_message('password="secret123"')
    assert len(safe_message("x" * 3000)) == 2000


def test_native_document_inventory_allows_empty_session(mock_settings, monkeypatch):
    from types import SimpleNamespace

    from catia_agent_mcpv2.backends.real_com import RealComBackend
    backend = RealComBackend(mock_settings)
    backend.app = SimpleNamespace(Caption="CATIA", Documents=SimpleNamespace(Count=0))
    monkeypatch.setattr(backend, "_fingerprint", lambda: pytest.fail("No document to fingerprint"))
    result = backend.execute("catia_list_documents", {})
    assert result.data == {"documents": [], "active": None}


@pytest.mark.asyncio
async def test_invalid_output_is_structured_tool_error(mock_settings, monkeypatch):
    from mcp.server import MCPServer
    from mcp.types import CallToolResult
    server, service = create_server(mock_settings)
    async def invalid(*args, **kwargs):
        return CallToolResult(content=[], structured_content={"unexpected": "DO_NOT_ECHO"})
    monkeypatch.setattr(MCPServer, "call_tool", invalid)
    try:
        response = await server.call_tool("catia_get_tool_catalog", {})
        assert response.is_error
        assert response.structured_content["error_code"] == "INTERNAL_ERROR"
        assert "DO_NOT_ECHO" not in str(response.structured_content)
        assert json.loads(response.content[0].text) == response.structured_content
    finally:
        service.close()


def test_source_change_requires_fresh_service(mock_service, monkeypatch):
    import catia_agent_mcpv2.service as module
    monkeypatch.setattr(module, "implementation_fingerprint", lambda: "changed")
    result = mock_service.capabilities()
    assert result.data["runtime_implementation"]["reload_required"]
    assert result.data["runtime_implementation"]["startup_fingerprint"] != "changed"


def test_malformed_scenario_evidence_does_not_open_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(gates, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(gates, "implementation_fingerprint", lambda: "current")
    folder = tmp_path / "workspace/acceptance/core"
    folder.mkdir(parents=True)
    path = folder / "acceptance-report.json"
    path.write_text(json.dumps({"status": "passed", "evidence": [
        {"tool": "catia_pad", "scenario_id": [], "result": {"success": True, "backend": "real"}}]}))
    assert not gates.acceptance_gate("core")["passed"]


@pytest.mark.parametrize("tool", ["catia_thickness", "catia_shell", "catia_draft"])
@pytest.mark.parametrize("update_fails", [False, True])
def test_modifier_native_contract_and_tip_after_success_or_partial_failure(monkeypatch, tool, update_fails):
    from types import SimpleNamespace

    from catia_agent_mcpv2.backends import modifiers
    from catia_agent_mcpv2.backends.base import PartialMutationError
    class Parameter:
        Name = "FeatureParameter"
        Value = 0
        def ValuateFromString(self, value):
            self.Value = float(value.removesuffix("deg").removesuffix("mm"))
    old_tip = SimpleNamespace(Name="Pad")
    feature = SimpleNamespace(Name="New", Offset=Parameter(), InternalThickness=Parameter(),
                              ExternalThickness=Parameter(), DraftDomains=SimpleNamespace(
                                  Item=lambda n: SimpleNamespace(DraftAngle=Parameter())))
    shape_rows = [old_tip]
    class Shapes:
        @property
        def Count(self):
            return len(shape_rows)
        def Item(self, index):
            return shape_rows[index - 1]
    body = SimpleNamespace(Name="PartBody", Shapes=Shapes())
    class Factory:
        def AddNewThickness(self, face, offset):
            assert face == "f" and offset == 2
            shape_rows.append(feature)
            return feature
        def AddNewShell(self, face, internal, external):
            assert (face, internal, external) == ("f", 2, 0)
            shape_rows.append(feature)
            return feature
        def AddNewDraft(self, face, neutral, propagation, parting, x, y, z, mode, angle, multi):
            assert (face, neutral, propagation, parting, x, y, z, mode, angle, multi) == (
                "f", "n", 0, "empty_reference", 0, 0, 1, 0, 3, 0)
            shape_rows.append(feature)
            return feature
    def update():
        if update_fails:
            raise RuntimeError("simulated native Update failure")
    part = SimpleNamespace(MainBody=body, Bodies=None, ShapeFactory=Factory(), InWorkObject=old_tip,
                           CreateReferenceFromName=lambda name: "empty_reference", Update=update,
                           IsUpToDate=lambda f: True, IsInactive=lambda f: False)
    volumes = iter([24000, 26400 if tool == "catia_thickness" else 7152])
    backend = SimpleNamespace(_active_part=lambda: part, current_sketch=None,
                              _body_volume_mm3_best_effort=lambda: next(volumes), _refresh=lambda: None)
    monkeypatch.setattr(modifiers, "dynamic", lambda obj: obj)
    monkeypatch.setattr(modifiers, "unique_named", lambda collection, name: body)
    monkeypatch.setattr(modifiers, "face_references", lambda backend, body: [("f", "f"), ("n", "n")])
    args = {"body_name": "PartBody", "name": "Modifier", "face_name": "f", "offset": 2,
            "faces_to_remove": ["f"], "internal_thickness": 2, "external_thickness": 0,
            "neutral_face": "n", "pulling_vector": [0, 0, 2], "angle": 3}
    if update_fails:
        with pytest.raises(PartialMutationError) as failed:
            modifiers.execute(backend, tool, args)
        assert failed.value.data["checkpoint"]["created_feature"] == "Modifier"
        assert part.InWorkObject is old_tip
        assert len(shape_rows) == 2  # No unverified rollback of geometry.
    else:
        result = modifiers.execute(backend, tool, args)
        assert result.data["name"] == "Modifier"
        assert part.InWorkObject is feature  # Prevent stale screenshots/STL from the previous tip.
