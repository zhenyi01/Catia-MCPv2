"""Module gap closure contracts; explicit names and bounded reads, no raw COM access."""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(min_length=1, max_length=256)]


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Named(Empty):
    name: Name


class TreeQuery(Empty):
    max_nodes: int = Field(default=2000, ge=1, le=10000)
    max_depth: int = Field(default=12, ge=1, le=32)


class DrawingQuery(Empty):
    sheet_name: Name


class DrawingTextQuery(DrawingQuery):
    view_name: Name


class FeatureQuery(Empty):
    body_name: Name
    feature_name: Name


class RenameFeature(FeatureQuery):
    new_name: Name


class FeatureActivity(FeatureQuery):
    active: bool


class RelationActivity(Named):
    active: bool


MODULE_MODELS: dict[str, type[BaseModel]] = {
    "catia_get_feature_tree": TreeQuery,
    "catia_get_parameter": Named,
    "catia_list_relations": Empty,
    "catia_list_design_tables": Empty,
    "catia_list_windows": Empty,
    "catia_drawing_list_sheets": Empty,
    "catia_drawing_list_views": DrawingQuery,
    "catia_drawing_list_texts": DrawingTextQuery,
    "catia_rename_feature": RenameFeature,
    "catia_set_feature_active": FeatureActivity,
    "catia_set_relation_active": RelationActivity,
    "catia_delete_relation": Named,
}
MODULE_MUTATIONS = frozenset({
    "catia_rename_feature",
    "catia_set_feature_active",
    "catia_set_relation_active",
    "catia_delete_relation",
})


def module_for(name: str) -> str:
    """Shared inventory taxonomy. Assembly constraints precede Sketcher matching."""
    name = name.lower()
    if name in {"catia_gsd_thick_surface", "catia_gsd_close_surface", "catia_concept_thicken"}:
        return "Part Design"
    groups = [
        (("analysis", "mesh_part", "compute_"), "Analysis"),
        (("sheet_metal", "flat_pattern", "flange", "bend", "joggle", "corner_relief", "hem", "create_wall"), "Sheet Metal"),
        (("drawing", "drafting", "annotation", "generative_view", "section_view", "add_gdt", "roughness", "create_sheet", "update_view", "create_view"), "Drafting"),
        (("product", "component", "assembly", "bom", "interference", "fix_constraint", "coincidence_constraint", "offset_constraint", "angle_constraint", "list_constraints"), "Assembly Design"),
        (("sketch", "constraint", "add_ellipse", "construction_line"), "Sketcher"),
        (("parameter", "formula", "relation", "design_table", "powercopy"), "Knowledgeware"),
        (("gsd", "surface", "geoset", "hybrid", "join", "loft", "blend", "sweep", "fill", "boundary", "helix", "spline", "extrapolat", "extract", "healing"), "GSD"),
        (("datum", "axis", "plane", "reference"), "Reference Geometry"),
        (("measure", "inertia", "bounding", "material", "clearance"), "SPA / Material"),
        (("export", "import", "screenshot", "capture", "view", "window", "fit_all", "mesh"), "View / Exchange"),
        (("body", "bodies", "feature", "boolean", "pad", "pocket", "hole", "fillet", "chamfer", "shaft", "groove", "rib", "slot", "stiffener", "pattern", "mirror", "shell", "draft", "thickness", "scaling", "affinity"), "Part Design"),
        (("document", "part", "connect", "save", "close", "update"), "Infrastructure / Document"),
    ]
    return next((module for words, module in groups if any(word in name for word in words)), "Infrastructure / Other")
