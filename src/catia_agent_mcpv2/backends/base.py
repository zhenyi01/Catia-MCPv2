"""Backend protocol and backend-neutral results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class BackendResult:
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    fingerprint: str | None = None


class UnsupportedCapabilityError(RuntimeError):
    """The active CATIA installation or backend cannot perform the requested operation."""


class ProtectedDocumentError(RuntimeError):
    """The requested mutation targets a protected user document."""


class VerificationFailureError(RuntimeError):
    """A requested stable reference or postcondition could not be verified."""


class PreMutationError(ValueError):
    """An adapter rejected input before invoking any mutating native operation."""


class PrePublicationError(VerificationFailureError):
    """A file publication failed verification before its target was changed."""


class PartialMutationError(VerificationFailureError):
    """A mutation may have occurred; preserve its checkpoint and invalidate old state."""
    def __init__(self, message: str, data: dict[str, Any]) -> None:
        super().__init__(message)
        self.data = data


class Backend(Protocol):
    kind: str

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult: ...

    def capabilities(self) -> dict[str, Any]: ...

    def close(self) -> None: ...
