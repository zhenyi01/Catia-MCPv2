from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import module_ops as ops
from catia_agent_mcpv2.backends.base import (
    PartialMutationError,
    PreMutationError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.module_contracts import MODULE_MODELS, MODULE_MUTATIONS, module_for
from catia_agent_mcpv2.server import create_server


class Collection:
    def __init__(self, *values):
        self.values = values
        self.Count = len(values)

    def Item(self, index):
        return self.values[index - 1]


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(ops, "dynamic", lambda x: x)
    monkeypatch.setattr(ops, "kind", lambda x: x.native_type)
    feature = NS(Name="Pad.1", native_type="Pad")
    body = NS(Name="PartBody", native_type="Body", Shapes=Collection(feature), Sketches=Collection(), HybridBodies=Collection())
    formula = NS(Name="Formula.1", native_type="Formula", Activated=True)
    formula.Activate = lambda: setattr(formula, "Activated", True)
    formula.Deactivate = lambda: setattr(formula, "Activated", False)
    part = NS(Bodies=Collection(body), HybridBodies=Collection(), AxisSystems=Collection(), Relations=Collection(formula),
              Parameters=Collection(NS(Name="Length", ValueAsString=lambda: "10mm", ReadOnly=False)),
              Update=lambda: None, IsInactive=lambda obj: False)
    return NS(_active_part=lambda: part, current_sketch=None, app=NS(Windows=Collection(NS(Caption="CATIA"))))


def test_mutations_have_context_and_closed_arguments():
    assert {x.value for x in MUTATING_CORE_COMMANDS} >= MODULE_MUTATIONS
    assert set(MODULE_MODELS) <= {x.value for x in CoreCommandName}
    for model in MODULE_MODELS.values():
        with pytest.raises(ValidationError):
            model.model_validate({"raw_com": "Quit"})
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": "catia_rename_feature", "arguments": {}, "meta": {}})


def test_tree_limits_fail_instead_of_partial_success(backend):
    backend._active_part().Bodies.Item(1).HybridBodies = None
    assert len(ops.execute(backend, "catia_get_feature_tree", {}).data["nodes"]) == 2
    for arguments in ({"max_nodes": 1}, {"max_depth": 1}):
        with pytest.raises(VerificationFailureError):
            ops.execute(backend, "catia_get_feature_tree", arguments)
    with pytest.raises(VerificationFailureError):
        ops.items(None)


def test_exact_parameter_and_duplicates(backend):
    assert ops.execute(backend, "catia_get_parameter", {"name": "Length"}).data["display"] == "10mm"
    part = backend._active_part()
    part.Parameters = Collection(part.Parameters.Item(1), part.Parameters.Item(1))
    with pytest.raises(VerificationFailureError):
        ops.execute(backend, "catia_get_parameter", {"name": "Length"})


def test_rename_collision_and_readback(backend):
    args = {"body_name": "PartBody", "feature_name": "Pad.1", "new_name": "Renamed"}
    assert ops.execute(backend, "catia_rename_feature", args).data["after"] == "Renamed"
    body = backend._active_part().Bodies.Item(1)
    body.Shapes = Collection(body.Shapes.Item(1), NS(Name="Taken"))
    with pytest.raises(PreMutationError):
        ops.execute(backend, "catia_rename_feature", {**args, "feature_name": "Renamed", "new_name": "Taken"})


def test_formula_restore_and_failure_retains_state(backend):
    assert ops.execute(backend, "catia_set_relation_active", {"name": "Formula.1", "active": False}).data["after"] is False
    part = backend._active_part()
    part.Update = lambda: (_ for _ in ()).throw(RuntimeError("update failed"))
    with pytest.raises(PartialMutationError) as error:
        ops.execute(backend, "catia_set_relation_active", {"name": "Formula.1", "active": True})
    assert error.value.data["before"] is False
    assert part.Relations.Item(1).Activated is True


def test_non_formula_activation_rejected(backend):
    backend._active_part().Relations.Item(1).native_type = "DesignTable"
    with pytest.raises(PreMutationError):
        ops.execute(backend, "catia_set_relation_active", {"name": "Formula.1", "active": False})


def test_delete_formula_relation_removes_exact_name(backend):
    part = backend._active_part()

    class RemovableCollection(Collection):
        def Remove(self, name):
            self.values = tuple(item for item in self.values if item.Name != name)
            self.Count = len(self.values)

    part.Relations = RemovableCollection(part.Relations.Item(1))
    result = ops.execute(backend, "catia_delete_relation", {"name": "Formula.1"})
    assert result.data["deleted"]["name"] == "Formula.1"
    assert result.data["remaining_relations"] == []
    assert part.Relations.Count == 0


def test_delete_non_formula_relation_rejected(backend):
    backend._active_part().Relations.Item(1).native_type = "DesignTable"
    with pytest.raises(PreMutationError):
        ops.execute(backend, "catia_delete_relation", {"name": "Formula.1"})


def test_drawing_queries_and_wrong_document(backend):
    backend._active_document = lambda: NS()
    backend._document_kind = lambda doc: "Part"
    with pytest.raises(UnsupportedCapabilityError):
        ops.execute(backend, "catia_drawing_list_sheets", {})
    text = NS(Name="Text.1", Text="Hello", x=1, y=2)
    view = NS(Name="View.1", Scale=1, x=0, y=0, Texts=Collection(text))
    sheet = NS(Name="Sheet.1", Scale=1, Views=Collection(view))
    backend._active_document = lambda: NS(Sheets=Collection(sheet))
    backend._document_kind = lambda doc: "Drawing"
    assert len(ops.execute(backend, "catia_drawing_list_sheets", {}).data["items"]) == 1
    assert len(ops.execute(backend, "catia_drawing_list_views", {"sheet_name": "Sheet.1"}).data["items"]) == 1
    assert ops.execute(backend, "catia_drawing_list_texts", {"sheet_name": "Sheet.1", "view_name": "View.1"}).data["items"][0]["text"] == "Hello"


def test_catalog_filters_canonical_as_well_as_public(mock_settings):
    server, service = create_server(mock_settings)
    try:
        fn = server._tool_manager.get_tool("catia_get_tool_catalog").fn
        data = fn(module="Knowledgeware", include_schemas=True)["data"]
        assert all(module_for(row["name"]) == "Knowledgeware" for row in data["tools"])
        canonical = data["routed_commands"]["catia_execute_command"]
        assert "catia_list_relations" in canonical["tools"]
        assert "catia_pad" not in canonical["tools"]
        assert "catia_pad" not in canonical["specialized_argument_schemas"]
        data = fn(query="catia_list_windows")["data"]
        assert data["routed_commands"]["catia_execute_command"]["tools"] == ["catia_list_windows"]
    finally:
        service.close()
