from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from catia_agent_mcpv2.config import load_settings
from catia_agent_mcpv2.service import CatiaService


@pytest.fixture
def mock_settings(tmp_path: Path):  # type: ignore[no-untyped-def]
    base = load_settings()
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    return replace(
        base,
        backend="mock",
        profiles=("core", "legacy54"),
        read_roots=(allowed,),
        write_roots=(allowed,),
        runtime_root=tmp_path / "runtime",
        operation_timeout_sec=2.0,
    )


@pytest.fixture
def mock_service(mock_settings):  # type: ignore[no-untyped-def]
    service = CatiaService(mock_settings)
    try:
        yield service
    finally:
        service.close()
