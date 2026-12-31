"""Cooperating real MCP processes must not execute on one CATIA session concurrently."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from catia_agent_mcpv2.backends.base import ProtectedDocumentError


@contextmanager
def catia_session_lock(real: bool) -> Iterator[None]:
    if not real:
        yield
        return
    import win32api  # type: ignore[import-untyped]
    import win32event  # type: ignore[import-untyped]

    handle = win32event.CreateMutex(None, False, r"Local\CatiaAgentMCPv2.STA")
    acquired = False
    try:
        code = win32event.WaitForSingleObject(handle, 0)
        acquired = code in (win32event.WAIT_OBJECT_0, win32event.WAIT_ABANDONED)
        if not acquired:
            raise ProtectedDocumentError("Another cooperating MCP process owns the CATIA session; no operation started")
        yield
    finally:
        if acquired:
            win32event.ReleaseMutex(handle)
        win32api.CloseHandle(handle)
