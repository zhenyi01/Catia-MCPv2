"""Configuration loading with explicit machine-local defaults."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    name: str
    backend: str
    profiles: tuple[str, ...]
    operation_timeout_sec: float
    queue_size: int
    read_roots: tuple[Path, ...]
    write_roots: tuple[Path, ...]
    allow_overwrite: bool
    auto_launch: bool
    visible: bool
    protected_documents: tuple[str, ...]
    runtime_root: Path
    http_enabled: bool
    http_host: str
    http_port: int
    http_path: str

    @property
    def database_path(self) -> Path:
        return self.runtime_root / "state.sqlite3"

    @property
    def log_path(self) -> Path:
        return self.runtime_root / "logs" / "catia_agent_mcpv2.log"


def _expand_path(value: str) -> Path:
    expanded = value.replace("{project_root}", str(PROJECT_ROOT))
    return Path(os.path.expandvars(expanded)).expanduser().resolve(strict=False)


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"configuration section [{name}] must be a table")
    return value


def load_settings(path: str | Path | None = None) -> Settings:
    config_path = Path(path) if path else PROJECT_ROOT / "config" / "catia-v5-v2.toml"
    with config_path.open("rb") as handle:
        data = tomllib.load(handle)

    server = _section(data, "server")
    filesystem = _section(data, "filesystem")
    catia = _section(data, "catia")
    http = _section(data, "http")
    local_app_data = Path(os.environ.get("LOCALAPPDATA", PROJECT_ROOT / "runtime"))
    runtime_root = local_app_data / "CatiaAgentMCPv2"
    runtime_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "logs").mkdir(parents=True, exist_ok=True)

    backend = os.environ.get("CATIA_MCP_BACKEND", str(server.get("backend", "real"))).lower()
    if backend not in {"real", "mock"}:
        raise ValueError("server.backend must be 'real' or 'mock'")

    return Settings(
        name=str(server.get("name", "catia-v5-v2")),
        backend=backend,
        profiles=tuple(str(item) for item in server.get("profiles", ["core", "legacy54"])),
        operation_timeout_sec=float(server.get("operation_timeout_sec", 60.0)),
        queue_size=int(server.get("queue_size", 128)),
        read_roots=tuple(_expand_path(str(item)) for item in filesystem.get("read_roots", [])),
        write_roots=tuple(_expand_path(str(item)) for item in filesystem.get("write_roots", [])),
        allow_overwrite=bool(filesystem.get("allow_overwrite", False)),
        auto_launch=bool(catia.get("auto_launch", False)),
        visible=bool(catia.get("visible", True)),
        protected_documents=tuple(str(item).casefold() for item in catia.get("protected_documents", [])),
        runtime_root=runtime_root.resolve(strict=False),
        http_enabled=bool(http.get("enabled", False)),
        http_host=str(http.get("host", "127.0.0.1")),
        http_port=int(http.get("port", 8765)),
        http_path=str(http.get("path", "/mcp")),
    )
