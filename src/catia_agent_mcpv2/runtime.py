"""Serialized STA execution with durable request state."""

from __future__ import annotations

import copy
import hashlib
import json
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future, TimeoutError
from dataclasses import dataclass
from typing import Any, Literal

from catia_agent_mcpv2.backends.base import (
    Backend,
    BackendResult,
    PartialMutationError,
    PreMutationError,
    PrePublicationError,
    ProtectedDocumentError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.contracts import ErrorCode, ToolResult, Verification
from catia_agent_mcpv2.path_policy import PathPolicyError
from catia_agent_mcpv2.session_lock import catia_session_lock
from catia_agent_mcpv2.state import StateStore


@dataclass
class _WorkItem:
    request_id: str
    tool_name: str
    arguments: dict[str, Any]
    document_id: str | None
    expected_state_version: int | None
    mutating: bool
    future: Future[ToolResult]


class STAExecutor:
    def __init__(
        self,
        backend_factory: Callable[[], Backend],
        state: StateStore,
        *,
        timeout_sec: float,
        queue_size: int,
        backend_kind: Literal["real", "mock"],
    ) -> None:
        self._backend_factory = backend_factory
        self.state = state
        self.timeout_sec = timeout_sec
        self.backend_kind = backend_kind
        self._queue: queue.Queue[_WorkItem | None] = queue.Queue(maxsize=queue_size)
        self._busy_request: str | None = None
        self._status_lock = threading.Lock()
        self._thread = threading.Thread(target=self._worker, name="catia-sta-worker", daemon=True)
        self._thread.start()

    def submit(
        self,
        request_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        *,
        document_id: str | None,
        expected_state_version: int | None,
        mutating: bool,
        warnings: list[str] | None = None,
        prepare: Callable[[dict[str, Any]], None] | None = None,
    ) -> ToolResult:
        arguments = copy.deepcopy(arguments)
        payload = json.dumps({"tool": tool_name, "arguments": arguments, "document_id": document_id,
                              "expected_state_version": expected_state_version, "mutating": mutating,
                              "backend": self.backend_kind}, sort_keys=True, allow_nan=False, separators=(",", ":"))
        fingerprint = hashlib.sha256(payload.encode()).hexdigest()
        existing = self.state.begin_request(request_id, tool_name, fingerprint)
        if existing:
            if existing.tool_name != tool_name or existing.request_fingerprint != fingerprint:
                return ToolResult.fail(
                    request_id,
                    ErrorCode.STATE_CONFLICT,
                    "request_id content differs or historical record has no fingerprint; inspect its status",
                    backend=self.backend_kind,
                )
            if existing.result:
                replay = ToolResult.model_validate(existing.result)
                replay.warnings.append("IDEMPOTENT_REPLAY")
                return replay
            return ToolResult.fail(
                request_id,
                ErrorCode.TIMEOUT_UNKNOWN,
                f"request is still {existing.status}; query catia_get_request_status before retrying",
                backend=self.backend_kind,
            )

        current_version = self.state.get_state_version(document_id)
        if mutating and expected_state_version is not None and expected_state_version != current_version:
            result = ToolResult.fail(
                request_id,
                ErrorCode.STATE_CONFLICT,
                "expected_state_version does not match current document state",
                backend=self.backend_kind,
                data={"expected": expected_state_version, "actual": current_version},
                state_version=current_version,
            )
            self.state.set_status(request_id, "failed", result.as_dict())
            return result

        if prepare is not None:
            try:
                prepare(arguments)
            except (FileExistsError, PathPolicyError, OSError) as exc:
                code = ErrorCode.ALREADY_EXISTS if isinstance(exc, FileExistsError) else ErrorCode.PATH_DENIED
                result = ToolResult.fail(request_id, code, str(exc), backend=self.backend_kind,
                    data={"execution_started": False, "partial_mutation_possible": False})
                self.state.set_status(request_id, "rejected", result.as_dict())
                return result

        future: Future[ToolResult] = Future()
        item = _WorkItem(request_id, tool_name, arguments, document_id, expected_state_version, mutating, future)
        try:
            self._queue.put(item, timeout=2.0)
        except queue.Full:
            result = ToolResult.fail(
                request_id,
                ErrorCode.QUEUE_FULL,
                "COM execution queue is full; request did not enter the queue",
                backend=self.backend_kind,
                data={"execution_started": False, "partial_mutation_possible": False},
            )
            self.state.set_status(request_id, "rejected", result.as_dict())
            return result

        try:
            result = future.result(timeout=self.timeout_sec)
        except TimeoutError:
            result = ToolResult.fail(
                request_id,
                ErrorCode.TIMEOUT_UNKNOWN,
                "COM call exceeded the client timeout and may still be running",
                backend=self.backend_kind,
                data={"retry_allowed": False},
                state_version=current_version,
            )
            self.state.set_status(request_id, "time_unknown", result.as_dict())
            return result
        if warnings:
            result.warnings.extend(warnings)
        return result

    def status(self) -> dict[str, Any]:
        with self._status_lock:
            busy = self._busy_request
        return {
            "thread_alive": self._thread.is_alive(),
            "busy_request_id": busy,
            "queued_requests": self._queue.qsize(),
            "retry_allowed": busy is None and self._queue.empty(),
            "thread_name": self._thread.name,
        }

    def shutdown(self) -> None:
        self._queue.put(None)
        self._thread.join(timeout=5.0)

    def _worker(self) -> None:
        pythoncom: Any | None = None
        if self.backend_kind == "real":
            import pythoncom as imported_pythoncom

            pythoncom = imported_pythoncom
            pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        backend = self._backend_factory()
        try:
            while True:
                item = self._queue.get()
                if item is None:
                    return
                with self._status_lock:
                    self._busy_request = item.request_id
                self.state.set_status(item.request_id, "running")
                execution_started = False
                guard = catia_session_lock(self.backend_kind == "real")
                lock_acquired = False
                try:
                    guard.__enter__()
                    lock_acquired = True
                    version = self.state.get_state_version(item.document_id)
                    if (item.mutating and item.expected_state_version is not None
                            and item.expected_state_version != version):
                        self._finish_failure(item, ErrorCode.STATE_CONFLICT,
                                             "Document state changed while the request was queued")
                        continue
                    execution_started = True
                    backend_result: BackendResult = backend.execute(item.tool_name, item.arguments)
                    version = self.state.get_state_version(item.document_id)
                    if item.mutating:
                        version = self.state.bump_state_version(item.document_id, backend_result.fingerprint)
                    result = ToolResult.ok(
                        item.request_id,
                        backend=self.backend_kind,
                        data=backend_result.data,
                        warnings=backend_result.warnings,
                        verification=Verification(
                            checks=backend_result.checks,
                            passed=True,
                            fingerprint=backend_result.fingerprint,
                        ),
                        state_version=version,
                    )
                    self.state.set_status(item.request_id, "completed", result.as_dict())
                    item.future.set_result(result)
                except FileExistsError as exc:
                    self._finish_failure(item, ErrorCode.ALREADY_EXISTS, str(exc))
                except PrePublicationError as exc:
                    self._finish_failure(item, ErrorCode.VERIFICATION_FAILED, str(exc))
                except PreMutationError as exc:
                    self._finish_failure(item, ErrorCode.INVALID_ARGUMENT, str(exc))
                except (ValueError, KeyError) as exc:
                    self._finish_failure(item, ErrorCode.INVALID_ARGUMENT, str(exc), possibly_mutated=execution_started)
                except UnsupportedCapabilityError as exc:
                    self._finish_failure(item, ErrorCode.UNSUPPORTED_CAPABILITY, str(exc))
                except ProtectedDocumentError as exc:
                    self._finish_failure(item, ErrorCode.STATE_CONFLICT, str(exc))
                except PartialMutationError as exc:
                    version = self.state.bump_state_version(item.document_id, None)
                    result = ToolResult.fail(item.request_id, ErrorCode.VERIFICATION_FAILED, str(exc),
                        backend=self.backend_kind, data=exc.data, state_version=version)
                    self.state.set_status(item.request_id, "failed", result.as_dict())
                    item.future.set_result(result)
                except VerificationFailureError as exc:
                    self._finish_failure(item, ErrorCode.VERIFICATION_FAILED, str(exc), possibly_mutated=execution_started)
                except RuntimeError as exc:
                    message = str(exc)
                    code = ErrorCode.NOT_CONNECTED if "connect" in message.casefold() else ErrorCode.COM_ERROR
                    self._finish_failure(item, code, message, possibly_mutated=execution_started)
                except Exception as exc:  # noqa: BLE001
                    kind = type(exc).__name__
                    code = ErrorCode.COM_ERROR if kind == "com_error" else ErrorCode.INTERNAL_ERROR
                    detail = str(exc).strip() or kind
                    self._finish_failure(item, code, f"{kind}: {detail}", possibly_mutated=execution_started)
                finally:
                    if lock_acquired:
                        guard.__exit__(None, None, None)
                    with self._status_lock:
                        self._busy_request = None
                    self._queue.task_done()
        finally:
            backend.close()
            if pythoncom is not None:
                pythoncom.CoUninitialize()

    def _finish_failure(self, item: _WorkItem, code: ErrorCode, message: str, *, possibly_mutated: bool = False) -> None:
        uncertain = item.mutating and possibly_mutated
        version = (self.state.bump_state_version(item.document_id, None) if uncertain
                   else self.state.get_state_version(item.document_id))
        result = ToolResult.fail(item.request_id, code, message, backend=self.backend_kind,
            state_version=version, data={"partial_mutation_possible": uncertain, "retry_allowed": False,
                                        "execution_started": possibly_mutated})
        self.state.set_status(item.request_id, "failed", result.as_dict())
        item.future.set_result(result)
