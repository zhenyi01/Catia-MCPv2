"""Deterministic local FeaturePlan drafting and validation."""

from __future__ import annotations

import re
from typing import Any
from uuid import uuid4

from catia_agent_mcpv2.contracts import FeaturePlan, PlanStep

SUPPORTED_PLAN_TOOLS = {
    "catia_new_part",
    "catia_create_sketch",
    "catia_sketch_centered_rectangle",
    "catia_sketch_circle",
    "catia_close_sketch",
    "catia_pad",
    "catia_pocket",
    "catia_hole",
    "catia_fillet",
    "catia_update_part",
    "catia_export",
}


def plan_from_text(text: str, title: str | None = None) -> FeaturePlan:
    numbers = [float(value) for value in re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?", text)]
    clarifications: list[str] = []
    if len(numbers) < 3:
        clarifications.append("需要至少给出长、宽、高三个明确尺寸。")
    length, width, height = (numbers + [0.0, 0.0, 0.0])[:3]
    steps = [
        PlanStep(id="new", tool="catia_new_part", arguments={"name": "PlannedPart"}, checkpoint=True),
        PlanStep(id="sketch", tool="catia_create_sketch", arguments={"plane": "xy"}, requires=["new"]),
        PlanStep(
            id="profile",
            tool="catia_sketch_centered_rectangle",
            arguments={"width": length, "height": width, "cx": 0.0, "cy": 0.0},
            requires=["sketch"],
            acceptance=["closed rectangular profile"],
        ),
        PlanStep(id="close", tool="catia_close_sketch", requires=["profile"]),
        PlanStep(
            id="pad",
            tool="catia_pad",
            arguments={"height": height, "direction": "normal", "symmetric": False},
            requires=["close"],
            checkpoint=True,
            acceptance=["solid body exists"],
        ),
        PlanStep(id="update", tool="catia_update_part", requires=["pad"]),
    ]
    return FeaturePlan(
        title=title or "Local deterministic feature plan",
        manufacturing_rules=["All dimensions are positive", "Use origin planes as stable datums"],
        clarifications=clarifications,
        steps=steps,
        final_acceptance=["CATIA update succeeds", "Feature tree contains Sketch and Pad"],
    )


def validate_plan(plan: FeaturePlan) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    ids: set[str] = set()
    closed_sketch_seen = False
    for index, step in enumerate(plan.steps):
        if step.id in ids:
            errors.append(f"duplicate step id: {step.id}")
        if step.tool not in SUPPORTED_PLAN_TOOLS:
            errors.append(f"unsupported planning tool: {step.tool}")
        missing = [required for required in step.requires if required not in ids]
        if missing:
            errors.append(f"step {step.id} has unresolved prerequisites: {missing}")
        if step.tool == "catia_close_sketch":
            closed_sketch_seen = True
        if step.tool in {"catia_pad", "catia_pocket"} and not closed_sketch_seen:
            errors.append(f"step {step.id} requires a previously closed sketch")
        for key, value in step.arguments.items():
            if (
                key in {"height", "width", "depth", "radius"}
                and isinstance(value, (int, float))
                and value <= 0
            ):
                errors.append(f"step {step.id} has non-positive {key}")
        ids.add(step.id)
        if index and not step.requires:
            warnings.append(f"step {step.id} has no explicit dependency")
    if plan.clarifications:
        errors.append("plan has unresolved clarifications")
    return {"valid": not errors, "errors": errors, "warnings": warnings, "step_count": len(plan.steps)}


def child_request_id(parent_request_id: str, step_id: str) -> str:
    return f"{parent_request_id}:{step_id}:{uuid4().hex[:8]}"
