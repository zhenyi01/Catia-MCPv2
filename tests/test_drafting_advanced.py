from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import drafting_advanced as ops
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.drafting_advanced_contracts import (
    DRAFTING_ADVANCED_MODELS,
    DRAFTING_ADVANCED_MUTATIONS,
)


@pytest.mark.parametrize("tool", sorted(DRAFTING_ADVANCED_MODELS))
def test_drafting_advanced_registered_and_mutating(tool):
    assert tool in {item.value for item in CoreCommandName}
    assert CoreCommandName(tool) in MUTATING_CORE_COMMANDS


@pytest.mark.parametrize("tool", sorted(DRAFTING_ADVANCED_MUTATIONS))
def test_drafting_advanced_requires_explicit_context(tool):
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})


def test_drafting_advanced_schemas_are_closed():
    with pytest.raises(ValidationError):
        DRAFTING_ADVANCED_MODELS["catia_drawing_create_detail_view"].model_validate(
            {
                "sheet_name": "Sheet.1",
                "view_name": "Front",
                "name": "Detail A",
                "x": 100,
                "y": 100,
                "center_x": 0,
                "center_y": 0,
                "radius_mm": 10,
                "scale": 2,
                "raw_com": "AddAnything",
            }
        )
    with pytest.raises(ValidationError):
        DRAFTING_ADVANCED_MODELS["catia_drawing_create_broken_view"].model_validate(
            {
                "sheet_name": "Sheet.1",
                "view_name": "Front",
                "break_x1": 0,
                "break_y1": 0,
                "break_x2": 10,
                "break_y2": 0,
                "orientation": "diagonal",
            }
        )


class Collection:
    def __init__(self, items):
        self.items = list(items)

    @property
    def Count(self):
        return len(self.items)

    def Item(self, key):
        if isinstance(key, int):
            return self.items[key - 1]
        return next(item for item in self.items if item.Name == key)


class Behavior:
    def __init__(self):
        self.detail = None
        self.broken = None
        self.updated = 0

    def DefineCircularDetailView(self, x, y, radius, parent):
        self.detail = [x, y, radius, parent]

    def DefineBrokenView(self, lines, x, y):
        self.broken = [list(lines), x, y]

    def Update(self):
        self.updated += 1


class GDT:
    def __init__(self, name, symbol):
        self.Name = name
        self.RowNumber = 1
        self.symbol = symbol

    def GetToleranceType(self, row):
        assert row == 1
        return self.symbol


class GDTs(Collection):
    def Add(self, leader_x, leader_y, text_x, text_y, symbol, text):
        item = GDT(f"GDT.{self.Count + 1}", symbol)
        item.payload = [leader_x, leader_y, text_x, text_y, text]
        self.items.append(item)
        return item


class View:
    def __init__(self, name):
        self.Name = name
        self.x = 0.0
        self.y = 0.0
        self.Scale = 1.0
        self.GenerativeBehavior = Behavior()
        self.GDTs = GDTs([])


class Views(Collection):
    def Add(self, name):
        item = View(name)
        self.items.append(item)
        return item


class Sheet:
    def __init__(self):
        self.Name = "Sheet.1"
        self.Views = Views([View("Front")])
        self.updated = 0

    def Update(self):
        self.updated += 1


class Backend:
    def __init__(self):
        self.sheet = Sheet()
        self.drawing = SimpleNamespace(updated=0)

        def update():
            self.drawing.updated += 1

        self.drawing.Update = update
        self.refreshed = 0

    def _active_drawing(self):
        return self.drawing

    def _drawing_sheet(self, name):
        assert name == "Sheet.1"
        return self.sheet

    def _refresh(self):
        self.refreshed += 1


@pytest.fixture(autouse=True)
def simple_com(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda value: value)
    monkeypatch.setattr(
        ops,
        "kind",
        lambda value: "DrawingGDT" if isinstance(value, GDT) else "DrawingView",
    )


def test_create_detail_view_native_branch():
    backend = Backend()
    result = ops.execute(
        backend,
        "catia_drawing_create_detail_view",
        {
            "sheet_name": "Sheet.1",
            "view_name": "Front",
            "name": "Detail A",
            "x": 120,
            "y": 80,
            "center_x": 5,
            "center_y": 6,
            "radius_mm": 12,
            "scale": 2,
        },
    )
    assert result.data["name"] == "Detail A"
    assert backend.sheet.Views.Item("Detail A").GenerativeBehavior.detail[0:3] == [5.0, 6.0, 12.0]


def test_create_broken_view_native_branch():
    backend = Backend()
    result = ops.execute(
        backend,
        "catia_drawing_create_broken_view",
        {
            "sheet_name": "Sheet.1",
            "view_name": "Front",
            "break_x1": 0,
            "break_y1": 1,
            "break_x2": 10,
            "break_y2": 1,
            "gap_mm": 5,
            "orientation": "vertical",
        },
    )
    assert result.data["orientation"] == "vertical"
    assert backend.sheet.Views.Item("Front").GenerativeBehavior.broken == [
        [0.0, 1.0, 10.0, 1.0, 0.0, 6.0, 10.0, 6.0],
        0.0,
        1.0,
    ]


def test_add_gdt_native_branch():
    backend = Backend()
    result = ops.execute(
        backend,
        "catia_drawing_add_gdt",
        {
            "sheet_name": "Sheet.1",
            "view_name": "Front",
            "leader_x": 1,
            "leader_y": 2,
            "text_x": 3,
            "text_y": 4,
            "symbol": 4,
            "text": "0.1 A",
        },
    )
    assert result.data["symbol"] == 4
    assert result.data["count"] == 1
