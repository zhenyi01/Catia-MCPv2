from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import completion_ops as ops
from catia_agent_mcpv2.backends import module_ops
from catia_agent_mcpv2.backends.base import BackendResult, PreMutationError, UnsupportedCapabilityError
from catia_agent_mcpv2.completion_contracts import COMPLETION_MODELS, COMPLETION_MUTATIONS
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

    def Remove(self, value):
        self.values.remove(value)


@pytest.mark.parametrize("tool", sorted(COMPLETION_MODELS))
def test_completion_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        COMPLETION_MODELS[tool].model_validate({"raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(COMPLETION_MUTATIONS))
def test_completion_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS
    assert tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_assembly_constraint_schema_boundaries():
    model = COMPLETION_MODELS["catia_create_assembly_constraint"]
    model.model_validate({"kind": "fix", "component1": "A"})
    model.model_validate({"kind": "parallel", "component1": "A", "component2": "B"})
    with pytest.raises(ValidationError):
        model.model_validate({"kind": "parallel", "component1": "A"})
    with pytest.raises(ValidationError):
        model.model_validate({"kind": "fix", "component1": "A", "value": 1})


def test_component_position_and_remove(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda value: value)
    position = NS(GetComponents=lambda values: [1, 0, 0, 0, 1, 0, 0, 0, 1, 10, 20, 30])
    component = NS(Name="Wheel.1", Position=position)
    products = Collection(component)
    product = NS(Products=products, Update=lambda: None)
    backend = NS(_active_product=lambda: product)
    result = ops.execute(backend, "catia_get_component_position", {"name": "Wheel.1"})
    assert result.data["position_matrix"][9:] == [10.0, 20.0, 30.0]
    removed = ops.execute(backend, "catia_remove_component", {"name": "Wheel.1"})
    assert removed.data == {"removed": "Wheel.1", "count": 0}


def test_general_assembly_constraint_routes_existing_native_helpers(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda value: value)
    constraint = NS(Name="Constraint.1")
    constraints = Collection(constraint)
    backend = NS(
        _op_fix_constraint=lambda args: BackendResult(data={"name": "Constraint.1", "type": "fix"}),
        _bi_constraint=lambda args, code, kind: BackendResult(
            data={"name": "Constraint.1", "type": kind, "code": code}
        ),
        _constraints=lambda: constraints,
    )
    fixed = ops.execute(
        backend, "catia_create_assembly_constraint", {"kind": "fix", "component1": "Wheel.1"}
    )
    assert fixed.data["type"] == "fix"
    parallel = ops.execute(
        backend,
        "catia_create_assembly_constraint",
        {"kind": "parallel", "component1": "A", "component2": "B", "name": "Parallel.1"},
    )
    assert parallel.data == {"name": "Parallel.1", "type": "parallel", "code": 8}


def test_drawing_scale_lists_and_wrong_document(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda value: value)
    monkeypatch.setattr(module_ops, "dynamic", lambda value: value)
    view = NS(Name="Front", Scale=1.0, Dimensions=Collection(NS(Name="Dimension.1")),
              GeometricElements=Collection(NS(Name="Line.1")))
    sheet = NS(Name="Sheet.1", Views=Collection(view))
    document = NS(Sheets=Collection(sheet), Update=lambda: None)
    backend = NS(_active_document=lambda: document, _document_kind=lambda doc: "Drawing")
    result = ops.execute(
        backend, "catia_drawing_set_scale", {"sheet_name": "Sheet.1", "view_name": "Front", "scale": 2}
    )
    assert result.data == {"before": 1.0, "after": 2.0}
    dimensions = ops.execute(
        backend, "catia_drawing_list_dimensions", {"sheet_name": "Sheet.1", "view_name": "Front"}
    )
    assert dimensions.data["items"] == [{"name": "Dimension.1"}]
    backend._document_kind = lambda doc: "Part"
    with pytest.raises(UnsupportedCapabilityError):
        ops.execute(backend, "catia_drawing_update", {})


def test_delete_sketch_requires_closed_editor(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda value: value)
    sketch = NS(Name="Sketch.1")
    body = NS(Name="PartBody", Sketches=Collection(sketch))
    part = NS(Bodies=Collection(body), HybridBodies=Collection(), Update=lambda: None)
    backend = NS(current_sketch=object(), _active_part=lambda: part)
    with pytest.raises(PreMutationError):
        ops.execute(backend, "catia_delete_sketch", {"name": "Sketch.1"})


def test_parameter_resolution_accepts_only_unique_leaf_name(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda value: value)
    monkeypatch.setattr(module_ops, "dynamic", lambda value: value)
    first = NS(Name="Part1\\Driver")
    assert ops._unique_parameter(Collection(first), "Driver") is first
    assert ops._unique_parameter(Collection(first), "Part1\\Driver") is first
    assert ops._unique_parameter(Collection(first), "OldPartNumber\\Driver") is first
    with pytest.raises(PreMutationError):
        ops._unique_parameter(Collection(first, NS(Name="Body.1\\Driver")), "Driver")


def test_export_format_list_is_closed_allowlist():
    result = ops.execute(NS(), "catia_list_export_formats", {})
    assert result.data["part_product"] == ["step", "stp", "iges", "igs", "stl"]
    assert "pdf" in result.data["drawing"]
