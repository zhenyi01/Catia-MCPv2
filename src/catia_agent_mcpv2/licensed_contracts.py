"""Closed contracts for workbenches unavailable to native acceptance."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class LicensedWorkbenchArgs(BaseModel):
    """No operational fields are accepted until the native workbench is certified."""

    model_config = ConfigDict(extra="forbid")


SHEET_METAL_COMMANDS = frozenset({
    "catia_sheet_metal_create_wall",
    "catia_sheet_metal_create_bend",
    "catia_sheet_metal_create_flat_pattern",
    "catia_sheet_metal_create_flange",
    "catia_sheet_metal_create_hem",
    "catia_sheet_metal_create_joggle",
    "catia_sheet_metal_create_corner_relief",
    "catia_sheet_metal_create_cutout",
})

ANALYSIS_COMMANDS = frozenset({
    "catia_add_analysis_case",
    "catia_add_analysis_entity",
    "catia_add_analysis_mesh_part",
    "catia_add_analysis_set",
    "catia_add_analysis_solution",
    "catia_analysis_catalog",
    "catia_bind_analysis_mesh_support",
    "catia_bind_analysis_support",
    "catia_build_analysis_report",
    "catia_compute_analysis",
    "catia_create_analysis_document",
    "catia_create_analysis_result_image",
    "catia_export_analysis_result_data",
    "catia_inspect_analysis",
    "catia_run_analysis_transition",
    "catia_set_analysis_entity_value",
    "catia_set_analysis_mesh_specification",
})

LICENSE_MODELS = {
    name: LicensedWorkbenchArgs for name in sorted(SHEET_METAL_COMMANDS | ANALYSIS_COMMANDS)
}

LICENSE_MUTATIONS = frozenset(
    (SHEET_METAL_COMMANDS | ANALYSIS_COMMANDS) - {"catia_analysis_catalog", "catia_inspect_analysis"}
)
