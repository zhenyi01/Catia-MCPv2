from __future__ import annotations

from pathlib import Path

import pytest

from catia_agent_mcpv2.path_policy import PathPolicy, PathPolicyError


def test_path_escape_and_overwrite_are_denied(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.step"
    outside.write_text("x", encoding="utf-8")
    policy = PathPolicy((root,), (root,), allow_overwrite=False)
    with pytest.raises(PathPolicyError) as denial:
        policy.resolve_read(outside)
    assert "configured roots" in str(denial.value)
    assert policy.describe()["read_roots"] == [str(root.resolve())]
    target = root / "exists.step"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        policy.resolve_write(target)


@pytest.mark.skipif(not hasattr(Path, "is_junction"), reason="junction API unavailable")
def test_resolved_existing_path_is_checked(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    policy = PathPolicy((root,), (root,), allow_overwrite=False)
    nested = root / "nested.step"
    nested.write_text("ok", encoding="utf-8")
    assert policy.resolve_read(nested) == nested.resolve()


def test_write_directory_is_created_inside_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    policy = PathPolicy((root,), (root,), allow_overwrite=False)
    target = policy.resolve_write_directory(root / "exports")
    assert target.is_dir()
    with pytest.raises(PathPolicyError):
        policy.resolve_write_directory(tmp_path / "outside")
