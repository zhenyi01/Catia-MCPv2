"""Machine-local real CATIA acceptance evidence gates."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from catia_agent_mcpv2.config import PROJECT_ROOT
from catia_agent_mcpv2.contracts import CoreCommandName

MANDATORY_FULL_PROFILES = ("core", "assembly", "surface", "drawing")
_REPORT_NAMES = {
    "core": "acceptance-report.json",
    "assembly": "assembly-acceptance-report.json",
    "surface": "surface-acceptance-report.json",
    "drawing": "drawing-acceptance-report.json",
}
REQUIRED_TOOLS = {
    "core": {"catia_pad", "catia_pocket", "catia_hole", "catia_fillet", "catia_draft", "catia_shell", "catia_thickness"},
    "surface": {"catia_gsd_multi_section_surface", "catia_gsd_join", "catia_gsd_thick_surface", "catia_gsd_close_surface"},
    "assembly": {"catia_add_component", "catia_move_component", "catia_check_interference"},
    "drawing": {"catia_drawing_add_generative_view", "catia_drawing_add_dimension", "catia_drawing_export"},
}
# A profile may only certify its whole advertised set when every member has evidence.
REQUIRED_TOOLS["core"].update(t.value for t in CoreCommandName)
REQUIRED_TOOLS["surface"].update(t["name"] for t in json.loads(
    (PROJECT_ROOT / "contracts/upstream78.json").read_text(encoding="utf-8"))["tools"]
    if t["name"].startswith("catia_gsd_"))
REQUIRED_TOOLS["assembly"].update({"catia_update_product", "catia_traverse_product"})
REQUIRED_TOOLS["drawing"].update({"catia_new_drawing", "catia_drawing_add_sheet",
    "catia_drawing_add_section_view", "catia_drawing_add_annotation"})
REQUIRED_SCENARIOS = {
    "core": {"core.parameter_change_restore_reopen", "core.modifiers_material_and_exchange"},
    "surface": {"surface.direction_continuity", "surface.input_change_reopen"},
    "assembly": {"assembly.transform_constraint_interference"},
    "drawing": {"drawing.source_update_views_dimensions_export"},
}


def implementation_fingerprint() -> str:
    """Bind acceptance to shipped source, contracts and runtime dependencies, not dirty git HEAD."""
    paths = sorted((PROJECT_ROOT / "src" / "catia_agent_mcpv2").rglob("*.py"))
    paths += sorted((PROJECT_ROOT / "contracts").glob("*.json"))
    paths += [PROJECT_ROOT / "requirements.lock"]
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(PROJECT_ROOT).as_posix().encode())
        # Git worktrees may convert LF/CRLF without changing the shipped program.
        # Keep content changes binding while making Windows checkout form irrelevant.
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def acceptance_gate(profile: str) -> dict[str, Any]:
    root = PROJECT_ROOT / "workspace" / "acceptance" / profile
    report_name = _REPORT_NAMES.get(profile)
    if report_name is None:
        return {"profile": profile, "passed": False, "report": None}
    reports = sorted(root.rglob(report_name), key=lambda path: path.stat().st_mtime_ns, reverse=True)
    for report in reports[:1]:
        try:
            payload = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"profile": profile, "passed": False, "report": str(report), "reason": "invalid_latest_report"}
        if not isinstance(payload, dict):
            return {"profile": profile, "passed": False, "report": str(report), "reason": "invalid_report_object"}
        binding = payload.get("binding", {})
        matching = (isinstance(binding, dict) and binding.get("schema_version") == 2
                    and binding.get("profile") == profile
                    and binding.get("implementation_fingerprint") == implementation_fingerprint()
                    and binding.get("catia_release") == "V5R31"
                    and isinstance(binding.get("scenarios"), list) and bool(binding["scenarios"])
                    and all(isinstance(s, str) and s.strip() for s in binding["scenarios"])
                    and REQUIRED_SCENARIOS[profile] <= set(binding["scenarios"])
                    and isinstance(binding.get("tools"), list) and bool(binding["tools"])
                    and all(isinstance(s, str) for s in binding["tools"])
                    and REQUIRED_TOOLS[profile] <= set(binding["tools"]))
        evidence = payload.get("evidence", [])
        evidence = evidence if isinstance(evidence, list) else []
        scenarios = payload.get("scenario_results", [])
        scenarios = scenarios if isinstance(scenarios, list) else []
        passed_scenarios = {s["id"] for s in scenarios if isinstance(s, dict)
                            and isinstance(s.get("id"), str) and s.get("passed") is True}
        successful_tools = {item.get("tool") for item in evidence
                            if isinstance(item, dict) and isinstance(item.get("result"), dict)
                            and isinstance(item.get("tool"), str)
                            and isinstance(item.get("scenario_id"), str)
                            and item["scenario_id"] in passed_scenarios
                            and item["result"].get("success") is True and item["result"].get("backend") == "real"}
        if (matching and payload.get("status") == "passed" and set(binding["tools"]) <= successful_tools
                and set(binding["scenarios"]) <= passed_scenarios):
            return {
                "profile": profile,
                "passed": True,
                "report": str(report),
                "run_id": payload.get("run_id"),
                "tools": binding["tools"], "scenarios": binding["scenarios"],
            }
        return {"profile": profile, "passed": False, "report": str(report),
                "reason": "latest_report_failed_or_binding_mismatch", "historical_status": payload.get("status")}
    return {"profile": profile, "passed": False, "report": None}


def acceptance_gates() -> dict[str, dict[str, Any]]:
    return {profile: acceptance_gate(profile) for profile in MANDATORY_FULL_PROFILES}


def full_profile_passed() -> bool:
    return all(gate["passed"] for gate in acceptance_gates().values())
