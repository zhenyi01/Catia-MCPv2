from __future__ import annotations

from uuid import uuid4

from catia_agent_mcpv2.contracts import CommandMeta, ErrorCode


def test_mock_is_explicit_and_legacy_warns(mock_service) -> None:  # type: ignore[no-untyped-def]
    connected = mock_service.call_legacy("catia_connect", {})
    assert connected.success and connected.backend == "mock"
    assert "IDEMPOTENCY_WEAKENED" in connected.warnings


def test_idempotent_replay_and_state_conflict(mock_service) -> None:  # type: ignore[no-untyped-def]
    request_id = str(uuid4())
    meta = CommandMeta(request_id=request_id, document_id="part-1", expected_state_version=0)
    first = mock_service.call("catia_new_part", {"name": "A"}, meta)
    replay = mock_service.call("catia_new_part", {"name": "A"}, meta)
    assert first.success and first.state_version == 1
    assert replay.success and "IDEMPOTENT_REPLAY" in replay.warnings
    conflict = mock_service.call(
        "catia_create_sketch",
        {"plane": "xy"},
        CommandMeta(request_id=str(uuid4()), document_id="part-1", expected_state_version=0),
    )
    assert conflict.error_code == ErrorCode.STATE_CONFLICT


def test_dry_run_never_mutates(mock_service) -> None:  # type: ignore[no-untyped-def]
    result = mock_service.call(
        "catia_new_part",
        {"name": "NoPart"},
        CommandMeta(request_id=str(uuid4()), document_id="dry", dry_run=True),
    )
    assert result.success and result.backend == "system"
    assert "DRY_RUN_NO_CATIA_MUTATION" in result.warnings


def test_typed_core_command_rejects_unlisted_tool(mock_service) -> None:  # type: ignore[no-untyped-def]
    result = mock_service.execute_core_command(
        {
            "meta": {"request_id": "typed-invalid-001"},
            "tool": "raw_com",
            "arguments": {"expression": "CATIA.ActiveDocument"},
        }
    )
    assert result.error_code == ErrorCode.INVALID_ARGUMENT
    assert result.backend == "system"


def test_legacy_fillet_without_edge_uses_visible_compatibility_warning(mock_service) -> None:  # type: ignore[no-untyped-def]
    assert mock_service.call_legacy("catia_connect", {}).success
    assert mock_service.call_legacy("catia_new_part", {"name": "FilletMock"}).success
    result = mock_service.call_legacy("catia_fillet", {"radius": 1.0})
    assert result.success
    assert "LEGACY_AUTOFILLET_FALLBACK" in result.warnings


def test_unlicensed_advanced_workbenches_are_never_mock_success(mock_service) -> None:  # type: ignore[no-untyped-def]
    sheet_metal = mock_service.call(
        "catia_sheet_metal_wall", {}, CommandMeta(request_id="sheet-metal-disabled")
    )
    analysis = mock_service.call("catia_analysis_solve", {}, CommandMeta(request_id="analysis-disabled"))
    assert sheet_metal.error_code == ErrorCode.UNSUPPORTED_CAPABILITY
    assert analysis.error_code == ErrorCode.UNSUPPORTED_CAPABILITY
