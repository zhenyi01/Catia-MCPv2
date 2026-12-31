"""Strict CATIA material catalog and assignment contracts."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from catia_agent_mcpv2.datum_contracts import Name, Strict

MaterialLabel = Literal[
    "Density",
    "YoungModulus",
    "PoissonRatio",
    "ThermalConductivity",
    "ThermalExpansion",
    "YieldStrength",
]


def default_labels() -> list[MaterialLabel]:
    return ["Density", "YoungModulus", "PoissonRatio"]


class MaterialCatalog(Strict):
    catalog_path: str = Field(min_length=1, max_length=4096)
    family_name: Name | None = None
    limit: int = Field(default=500, ge=1, le=2000)


class ApplyMaterial(Strict):
    catalog_path: str = Field(min_length=1, max_length=4096)
    family_name: Name
    material_name: Name
    body_name: Name | None = None
    link_mode: Literal[0, 1] = 1


class MaterialTarget(Strict):
    body_name: Name | None = None


class RemoveMaterial(MaterialTarget):
    link_mode: Literal[0, 1] = 1


class MaterialProperties(MaterialTarget):
    labels: list[MaterialLabel] = Field(default_factory=default_labels, max_length=6)


MATERIAL_MODELS: dict[str, type[BaseModel]] = {
    "catia_list_materials": MaterialCatalog,
    "catia_apply_material": ApplyMaterial,
    "catia_get_material": MaterialTarget,
    "catia_remove_material": RemoveMaterial,
    "catia_get_material_properties": MaterialProperties,
}
MATERIAL_MUTATIONS = frozenset({"catia_apply_material", "catia_remove_material"})
