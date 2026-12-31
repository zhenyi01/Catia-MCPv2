from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import materials
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.material_contracts import MATERIAL_MODELS, MATERIAL_MUTATIONS
from catia_agent_mcpv2.service import MUTATING_TOOLS


class Collection:
    def __init__(self, *values):
        self.values = list(values)

    @property
    def Count(self):
        return len(self.values)

    def Item(self, index):
        if isinstance(index, str):
            matches = [value for value in self.values if value.Name == index]
            if len(matches) != 1:
                raise KeyError(index)
            return matches[0]
        return self.values[index - 1]


@pytest.mark.parametrize("tool", sorted(MATERIAL_MODELS))
def test_material_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        MATERIAL_MODELS[tool].model_validate({"raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(MATERIAL_MUTATIONS))
def test_material_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code in {"INVALID_ARGUMENT", "UNSUPPORTED_CAPABILITY"}


def test_list_material_catalog(monkeypatch):
    monkeypatch.setattr(materials, "dynamic", lambda value: value)
    from catia_agent_mcpv2.backends import module_ops
    monkeypatch.setattr(module_ops, "dynamic", lambda value: value)
    closed = []
    family = NS(Name="Metal", Materials=Collection(NS(Name="Steel"), NS(Name="Aluminium")))
    catalog = NS(Families=Collection(family), Close=lambda: closed.append(True))
    documents = Collection()
    documents.Open = lambda path: catalog
    backend = NS(app=NS(Documents=documents))
    result = materials.execute(backend, "catia_list_materials", {
        "catalog_path": "D:/Catalog.CATMaterial", "family_name": "Metal", "limit": 1,
    })
    assert result.data["materials"] == [{"family": "Metal", "material": "Steel"}]
    assert closed == [True]


def test_apply_and_remove_material_readback(monkeypatch):
    monkeypatch.setattr(materials, "dynamic", lambda value: value)
    part = NS(Name="Part1", Bodies=Collection(), Update=lambda: None)
    backend = NS(_active_part=lambda: part, _refresh=lambda: None)
    manager = NS(ApplyMaterialOnPart=lambda target, material, mode: None)
    monkeypatch.setattr(materials, "_manager", lambda _part: manager)
    steel = NS(Name="Steel", Parent=NS(Name="Metal"))
    catalog = NS(Close=lambda: None)
    monkeypatch.setattr(materials, "_catalog_material", lambda *args: (catalog, steel, set()))
    monkeypatch.setattr(materials, "_close_new_catalog_documents", lambda *args: None)
    observed = iter((None, steel))
    monkeypatch.setattr(materials, "_get_material", lambda *args: next(observed))
    applied = materials.execute(backend, "catia_apply_material", {
        "catalog_path": "D:/Catalog.CATMaterial", "family_name": "Metal", "material_name": "Steel",
    })
    assert applied.data["after"]["name"] == "Steel"
    observed = iter((steel, None))
    monkeypatch.setattr(materials, "_get_material", lambda *args: next(observed))
    removed = materials.execute(backend, "catia_remove_material", {})
    assert removed.data["after"]["assigned"] is False


def test_unassigned_material_properties_are_explicit(monkeypatch):
    part = NS(Name="Part1", Bodies=Collection())
    backend = NS(_active_part=lambda: part)
    monkeypatch.setattr(materials, "_manager", lambda _part: object())
    monkeypatch.setattr(materials, "_get_material", lambda *args: None)
    result = materials.execute(backend, "catia_get_material_properties", {})
    assert result.data["assigned"] is False
    assert result.data["unavailable_labels"] == ["Density", "YoungModulus", "PoissonRatio"]
