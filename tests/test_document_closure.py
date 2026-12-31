from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import document_closure as dc
from catia_agent_mcpv2.backends import module_ops
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.document_closure_contracts import (
    DOCUMENT_CLOSURE_MODELS,
    DOCUMENT_CLOSURE_MUTATIONS,
)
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


class Tables(Collection):
    def Add(self, x, y, rows, columns, row_height, column_width):
        values = [["" for _ in range(columns)] for _ in range(rows)]
        table = NS(Name=f"Table.{len(self.values) + 1}")
        table.SetCellString = lambda row, column, value: values[row - 1].__setitem__(column - 1, value)
        table.GetCellString = lambda row, column: values[row - 1][column - 1]
        self.values.append(table)
        return table


@pytest.mark.parametrize("tool", sorted(DOCUMENT_CLOSURE_MODELS))
def test_document_closure_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        DOCUMENT_CLOSURE_MODELS[tool].model_validate({"raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(DOCUMENT_CLOSURE_MUTATIONS))
def test_document_closure_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_drawing_table_requires_rectangular_cells():
    model = DOCUMENT_CLOSURE_MODELS["catia_drawing_create_table"]
    with pytest.raises(ValidationError):
        model.model_validate({
            "sheet_name": "Sheet.1", "view_name": "Main View", "name": "T",
            "cells": [["A"], ["B", "C"]],
        })


def test_drawing_table_and_check(monkeypatch):
    monkeypatch.setattr(dc, "dynamic", lambda value: value)
    monkeypatch.setattr(module_ops, "dynamic", lambda value: value)
    tables = Tables()
    view = NS(Name="Main View", Texts=Collection(), Dimensions=Collection(), Tables=tables,
              GeometricElements=Collection(), Scale=1.0)
    sheet = NS(Name="Sheet.1", Views=Collection(view), Scale=1.0, Update=lambda: None)
    document = NS(Sheets=Collection(sheet))
    backend = NS(_active_document=lambda: document, _document_kind=lambda doc: "Drawing")
    result = dc.execute(backend, "catia_drawing_create_table", {
        "sheet_name": "Sheet.1", "view_name": "Main View", "name": "BOM",
        "cells": [["Part", "Qty"], ["Bracket", "2"]],
    })
    assert result.data["cells"] == [["Part", "Qty"], ["Bracket", "2"]]
    checked = dc.execute(backend, "catia_drawing_check", {"sheet_name": "Sheet.1"})
    assert checked.data["sheets"][0]["views"][0]["tables"] == 1


def test_export_all_open_is_atomic_and_bounded(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(dc, "dynamic", lambda value: value)
    monkeypatch.setattr(module_ops, "dynamic", lambda value: value)

    def document(name, kind):
        def export(path, native):
            Path(path).write_text(f"{name}:{native}", encoding="ascii")
        return NS(Name=name, kind=kind, ExportData=export)

    documents = Collection(document("A.CATPart", "Part"), document("D.CATDrawing", "Drawing"))
    backend = NS(app=NS(Documents=documents), _document_kind=lambda doc: doc.kind)
    result = dc.execute(backend, "catia_export_all_open", {
        "directory": str(tmp_path), "format": "step", "document_names": ["A.CATPart", "D.CATDrawing"],
        "_overwrite_allowed": False,
    })
    assert result.data["exported"][0]["document"] == "A.CATPart"
    assert (tmp_path / "A.stp").read_text(encoding="ascii") == "A.CATPart:stp"
    assert result.data["skipped"] == [{"document": "D.CATDrawing", "reason": "Drawing is not supported for step"}]
