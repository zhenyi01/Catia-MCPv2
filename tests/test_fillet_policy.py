from __future__ import annotations

from typing import Any

import pytest

from catia_agent_mcpv2.backends.base import VerificationFailureError
from catia_agent_mcpv2.backends.real_com import RealComBackend


class FakePart:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[tuple[str, Any]] = []

    def CreateReferenceFromBRepName(self, name: str, context: Any) -> str:
        self.calls.append((name, context))
        if self.fail:
            raise RuntimeError("unresolved")
        return f"reference:{name}"


def test_exact_brep_resolution_never_searches_selection(mock_settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    backend = RealComBackend(mock_settings)
    part = FakePart()
    shape = object()
    monkeypatch.setattr(backend, "_active_part", lambda: part)
    monkeypatch.setattr(backend, "_last_shape", lambda: shape)

    result = backend._exact_brep_reference("RSur:(Face:(Brp:(Pad.1;0:(Brp:(Sketch.1;1)))))")
    assert result.startswith("reference:")
    assert part.calls == [("RSur:(Face:(Brp:(Pad.1;0:(Brp:(Sketch.1;1)))))", shape)]


def test_unstable_exact_brep_is_verification_failure(mock_settings, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    backend = RealComBackend(mock_settings)
    part = FakePart(fail=True)
    monkeypatch.setattr(backend, "_active_part", lambda: part)
    monkeypatch.setattr(backend, "_last_shape", lambda: object())

    with pytest.raises(VerificationFailureError, match="could not be resolved"):
        backend._exact_brep_reference("Edge.1")
