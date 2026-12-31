from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from catia_agent_mcpv2.backends.base import BackendResult, VerificationFailureError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.runtime import STAExecutor
from catia_agent_mcpv2.state import StateStore


class RecordingBackend:
    kind = "mock"

    def __init__(self, delay: float, record: list[tuple[str, int]]) -> None:
        self.delay = delay
        self.record = record

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult:
        self.record.append((tool_name, threading.get_ident()))
        time.sleep(self.delay)
        return BackendResult(data={"tool": tool_name})

    def capabilities(self) -> dict[str, Any]:
        return {"backend": "mock"}

    def close(self) -> None:
        return None


class RecoveringBackend(RecordingBackend):
    def execute(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult:
        self.record.append((tool_name, threading.get_ident()))
        if tool_name == "bad-reference":
            raise VerificationFailureError("exact BRepName was not resolved")
        return BackendResult(data={"tool": tool_name})


def test_sta_executor_serializes_calls_on_one_thread(tmp_path: Path) -> None:
    record: list[tuple[str, int]] = []
    state = StateStore(tmp_path / "serial.sqlite3")
    executor = STAExecutor(
        lambda: RecordingBackend(0.03, record),
        state,
        timeout_sec=1.0,
        queue_size=8,
        backend_kind="mock",
    )
    try:

        def submit(index: int):  # type: ignore[no-untyped-def]
            return executor.submit(
                f"serial-{index}",
                f"tool-{index}",
                {},
                document_id=None,
                expected_state_version=None,
                mutating=False,
            )

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(submit, range(3)))
        assert all(result.success for result in results)
        assert len({thread_id for _, thread_id in record}) == 1
        assert {name for name, _ in record} == {"tool-0", "tool-1", "tool-2"}
    finally:
        executor.shutdown()


def test_timeout_is_unknown_then_durable_completion(tmp_path: Path) -> None:
    record: list[tuple[str, int]] = []
    state = StateStore(tmp_path / "timeout.sqlite3")
    executor = STAExecutor(
        lambda: RecordingBackend(0.15, record),
        state,
        timeout_sec=0.02,
        queue_size=4,
        backend_kind="mock",
    )
    try:
        result = executor.submit(
            "timeout-001",
            "slow-mutation",
            {},
            document_id="doc",
            expected_state_version=0,
            mutating=True,
        )
        assert result.error_code == ErrorCode.TIMEOUT_UNKNOWN
        assert result.data["retry_allowed"] is False
        time.sleep(0.2)
        record_after = state.get_request("timeout-001")
        assert record_after is not None
        assert record_after.status == "completed"
        assert record_after.result is not None and record_after.result["success"] is True
    finally:
        executor.shutdown()


def test_verification_failure_does_not_poison_sta_queue(tmp_path: Path) -> None:
    record: list[tuple[str, int]] = []
    state = StateStore(tmp_path / "recover.sqlite3")
    executor = STAExecutor(
        lambda: RecoveringBackend(0.0, record),
        state,
        timeout_sec=1.0,
        queue_size=4,
        backend_kind="mock",
    )
    try:
        failed = executor.submit(
            "recover-001",
            "bad-reference",
            {},
            document_id="doc",
            expected_state_version=0,
            mutating=True,
        )
        recovered = executor.submit(
            "recover-002",
            "read-after-error",
            {},
            document_id="doc",
            expected_state_version=None,
            mutating=False,
        )
        assert failed.error_code == ErrorCode.VERIFICATION_FAILED
        assert recovered.success
        assert len({thread_id for _, thread_id in record}) == 1
        assert executor.status()["thread_alive"] is True
    finally:
        executor.shutdown()
