"""Windows path policy and safe export helpers."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4


class PathPolicyError(ValueError):
    """Raised when a path escapes configured roots or violates overwrite policy."""


def _resolved_candidate(path: Path, must_exist: bool) -> Path:
    if must_exist:
        return path.resolve(strict=True)
    cursor = path
    suffix: list[str] = []
    while not cursor.exists():
        if cursor.parent == cursor:
            raise PathPolicyError(f"no existing ancestor for path: {path}")
        suffix.append(cursor.name)
        cursor = cursor.parent
    resolved = cursor.resolve(strict=True)
    for item in reversed(suffix):
        resolved /= item
    return resolved.resolve(strict=False)


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        return os.path.commonpath((str(candidate).casefold(), str(root).casefold())) == str(root).casefold()
    except ValueError:
        return False


class PathPolicy:
    def __init__(
        self,
        read_roots: tuple[Path, ...],
        write_roots: tuple[Path, ...],
        *,
        allow_overwrite: bool,
    ) -> None:
        self.read_roots = tuple(root.resolve(strict=False) for root in read_roots)
        self.write_roots = tuple(root.resolve(strict=False) for root in write_roots)
        self.allow_overwrite = allow_overwrite

    def describe(self) -> dict[str, object]:
        """Return safe, serializable policy data for capability and denial diagnostics."""

        return {
            "read_roots": [str(root) for root in self.read_roots],
            "write_roots": [str(root) for root in self.write_roots],
            "allow_overwrite": self.allow_overwrite,
        }

    def resolve_read(self, value: str | Path, extensions: set[str] | None = None) -> Path:
        return self._resolve(value, self.read_roots, must_exist=True, extensions=extensions)

    def resolve_write(
        self,
        value: str | Path,
        extensions: set[str] | None = None,
        *,
        overwrite: bool = False,
    ) -> Path:
        target = self._resolve(value, self.write_roots, must_exist=False, extensions=extensions)
        if target.exists() and not (overwrite and self.allow_overwrite):
            raise FileExistsError(f"target exists and overwrite is disabled: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def temporary_sibling(self, target: Path) -> Path:
        return target.with_name(f".{target.stem}.{uuid4().hex}.tmp{target.suffix}")

    def resolve_write_directory(self, value: str | Path) -> Path:
        """Resolve and create an output directory inside an allowed write root."""

        target = self._resolve(value, self.write_roots, must_exist=False, extensions=None)
        if target.exists() and not target.is_dir():
            raise PathPolicyError(f"output directory is an existing file: {target}")
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _resolve(
        self,
        value: str | Path,
        roots: tuple[Path, ...],
        *,
        must_exist: bool,
        extensions: set[str] | None,
    ) -> Path:
        if "\x00" in str(value):
            raise PathPolicyError("path contains a null byte")
        if not roots:
            raise PathPolicyError("no allowed roots are configured")
        candidate = _resolved_candidate(Path(value).expanduser(), must_exist)
        if extensions and candidate.suffix.casefold() not in {item.casefold() for item in extensions}:
            raise PathPolicyError(f"unsupported extension: {candidate.suffix}")
        if not any(_is_within(candidate, root.resolve(strict=False)) for root in roots):
            configured = ", ".join(str(root) for root in roots)
            raise PathPolicyError(
                f"path is outside allowed roots: {candidate}; configured roots: [{configured}]"
            )
        return candidate
