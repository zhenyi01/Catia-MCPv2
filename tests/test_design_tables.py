from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import design_tables as dt
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.design_table_contracts import DESIGN_TABLE_MODELS, DESIGN_TABLE_MUTATIONS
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


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(dt, "dynamic", lambda value: value)
    monkeypatch.setattr(dt, "kind", lambda value: value.native_type)
    relations = Collection()
    parameters = Collection(NS(Name="Driver"))

    def create(name, comment, copy_mode, path):
        table = NS(
            Name=name, native_type="DesignTable", Configuration=1, ConfigurationsNb=2,
            ColumnsNb=1, CopyMode=copy_mode, FilePath=path, Activated=True,
            associations=[],
        )
        table.CellAsString = lambda row, column: str((10, 20)[row - 1])
        table.AddAssociation = lambda parameter, column: table.associations.append((parameter.Name, column))
        relations.values.append(table)
        return table

    relations.CreateDesignTable = create
    relations.CreateHorizontalDesignTable = create
    part = NS(Relations=relations, Parameters=parameters, Update=lambda: None)
    return NS(_active_part=lambda: part, current_sketch=None, _refresh=lambda: None)


def create_args() -> dict:
    return {"name": "DriverTable", "file_path": "workspace/table.txt",
            "associations": {"Driver": "Driver"}}


@pytest.mark.parametrize("tool", sorted(DESIGN_TABLE_MODELS))
def test_design_table_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        DESIGN_TABLE_MODELS[tool].model_validate({"name": "Table", "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(DESIGN_TABLE_MUTATIONS))
def test_design_table_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_create_get_and_set_configuration(backend):
    created = dt.execute(backend, "catia_create_design_table", create_args())
    assert created.data["cells"] == [["10"], ["20"]]
    assert backend._active_part().Relations.Item(1).associations == [("Driver", "Driver")]
    changed = dt.execute(backend, "catia_set_design_table_configuration", {
        "name": "DriverTable", "configuration": 2,
    })
    assert changed.data["configuration"] == 2
    read = dt.execute(backend, "catia_get_design_table", {"name": "DriverTable"})
    assert read.data["configurations"] == 2
    with pytest.raises(PreMutationError):
        dt.execute(backend, "catia_set_design_table_configuration", {
            "name": "DriverTable", "configuration": 3,
        })


def test_create_failure_preserves_checkpoint(backend):
    backend._active_part().Update = lambda: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        dt.execute(backend, "catia_create_design_table", create_args())
    assert error.value.data["checkpoint"]["created_relation"] == "DriverTable"
