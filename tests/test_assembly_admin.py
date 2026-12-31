from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.assembly_admin_contracts import ASSEMBLY_ADMIN_MODELS, ASSEMBLY_ADMIN_MUTATIONS
from catia_agent_mcpv2.backends import assembly_admin as aa
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.service import MUTATING_TOOLS


class Products:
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

    def AddComponent(self, reference):
        value = component(f"{reference.PartNumber}.{len(self.values) + 1}", reference)
        self.values.append(value)
        return value


def component(name, reference=None):
    reference = reference or NS(PartNumber="Bracket", Name="Bracket", Parent=NS(FullName="D:/Bracket.CATPart"))
    value = NS(Name=name, PartNumber=reference.PartNumber, ReferenceProduct=reference, Products=Products())
    value.HasAMasterShapeRepresentation = lambda: True
    value.GetDefaultShapeName = lambda: "Default"
    value.GetActiveShapeName = lambda: getattr(value, "active_shape", "")
    value.ActivateDefaultShape = lambda: setattr(value, "active_shape", "Default")
    return value


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(aa, "dynamic", lambda value: value)
    source = component("Bracket.1")
    product = NS(Name="Root", Products=Products(source), Update=lambda: None)
    return NS(_active_product=lambda: product, _refresh=lambda: None)


@pytest.mark.parametrize("tool", sorted(ASSEMBLY_ADMIN_MODELS))
def test_assembly_admin_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        ASSEMBLY_ADMIN_MODELS[tool].model_validate({"raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(ASSEMBLY_ADMIN_MUTATIONS))
def test_assembly_admin_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_activate_and_duplicate_component_instance(backend):
    activated = aa.execute(backend, "catia_activate_component_shape", {"name": "Bracket.1"})
    assert activated.data["active_shape"] == "Default"
    duplicated = aa.execute(backend, "catia_duplicate_component", {
        "name": "Bracket.1", "new_name": "Bracket.Copy",
    })
    assert duplicated.data["name"] == "Bracket.Copy"
    assert duplicated.data["count"] == 2


def test_export_bom_csv(backend, tmp_path):
    path = tmp_path / "bom.csv"
    result = aa.execute(backend, "catia_export_bom_csv", {"file_path": str(path)})
    assert result.data["rows"] == 1
    assert result.data["leaf_instance_count"] == 1
    assert "Bracket" in path.read_text(encoding="utf-8-sig")
