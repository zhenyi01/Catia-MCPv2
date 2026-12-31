from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.admin_contracts import ADMIN_MODELS, ADMIN_MUTATIONS
from catia_agent_mcpv2.backends import admin_ops
from catia_agent_mcpv2.backends.base import PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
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


class Properties:
    def __init__(self):
        self.color = (0, 0, 0)
        self.opacity = 255
        self.width = 1
        self.layer = 0
        self.show = 0

    def SetRealColor(self, red, green, blue, inheritance):
        self.color = (red, green, blue)

    def GetRealColor(self, red, green, blue):
        return (0, *self.color)

    def SetRealOpacity(self, value, inheritance):
        self.opacity = value

    def GetRealOpacity(self, value):
        return 0, self.opacity

    def SetRealWidth(self, value, inheritance):
        self.width = value

    def GetRealWidth(self, value):
        return 0, self.width

    def SetLayer(self, layer_type, value):
        self.layer = value

    def GetLayer(self, layer_type, value):
        return 0, 0, self.layer

    def SetShow(self, value):
        self.show = value

    def GetShow(self):
        return self.show


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(admin_ops, "dynamic", lambda value: value)
    monkeypatch.setattr(admin_ops, "kind", lambda value: value.native_type)
    feature = NS(Name="Disposable", native_type="HybridShapePointCoord")
    shapes = Collection(feature)
    geoset = NS(Name="Results", HybridShapes=shapes)
    part = NS(HybridBodies=Collection(geoset), Update=lambda: None)
    properties = Properties()
    selection = NS(VisProperties=properties)
    selection.Clear = lambda: None
    selection.Add = lambda target: setattr(selection, "target", target)
    selection.Delete = lambda: shapes.values.remove(selection.target)
    document = NS(Selection=selection)
    return NS(current_sketch=None, _active_document=lambda: document, _active_part=lambda: part,
              _refresh=lambda: None)


def target() -> dict:
    return {"path": [
        {"collection": "HybridBodies", "name": "Results"},
        {"collection": "HybridShapes", "name": "Disposable"},
    ], "expected_type": "HybridShapePointCoord"}


@pytest.mark.parametrize("tool", sorted(ADMIN_MODELS))
def test_admin_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        ADMIN_MODELS[tool].model_validate({"target": target(), "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(ADMIN_MUTATIONS))
def test_admin_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_graphic_property_roundtrip(backend):
    result = admin_ops.execute(backend, "catia_set_graphic_properties", {
        "target": target(), "color_rgb": [11, 22, 33], "opacity": 200,
        "line_width": 3, "layer": 7, "hidden": True,
    })
    assert result.data["properties"] == {
        "color_rgb": (11, 22, 33), "opacity": 200, "line_width": 3, "layer": 7, "hidden": True,
    }


def test_delete_exact_path_and_reject_wrong_type(backend):
    bad = target()
    bad["expected_type"] = "Pad"
    with pytest.raises(PreMutationError):
        admin_ops.execute(backend, "catia_delete_feature", {"target": bad})
    result = admin_ops.execute(backend, "catia_delete_feature", {"target": target()})
    assert result.data["deleted"] == "Disposable"
    assert backend._active_part().HybridBodies.Item(1).HybridShapes.Count == 0


def test_admin_rejects_open_sketch(backend):
    backend.current_sketch = object()
    with pytest.raises(PreMutationError):
        admin_ops.execute(backend, "catia_delete_feature", {"target": target()})
