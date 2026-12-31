from __future__ import annotations

from catia_agent_mcpv2.planner import plan_from_text, validate_plan


def test_ambiguous_plan_requires_clarification() -> None:
    plan = plan_from_text("做一个支架，长度 80")
    result = validate_plan(plan)
    assert not result["valid"]
    assert plan.clarifications


def test_dimensioned_plan_dry_run(mock_service) -> None:  # type: ignore[no-untyped-def]
    planned = mock_service.plan_from_text("制作 80 x 50 x 10 mm 矩形板")
    plan = planned.data["plan"]
    validated = mock_service.validate_feature_plan(plan)
    assert validated.success
    dry = mock_service.execute_feature_plan(
        plan,
        {"request_id": "plan-dry-run-001", "document_id": "planned-part", "dry_run": True},
        dry_run=True,
    )
    assert dry.success and "DRY_RUN_NO_CATIA_MUTATION" in dry.warnings
