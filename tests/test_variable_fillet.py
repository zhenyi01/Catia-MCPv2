from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import part_design_face
from catia_agent_mcpv2.backends import variable_fillet as vf
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.part_design_face_contracts import PART_DESIGN_FACE_MODELS
from catia_agent_mcpv2.service import MUTATING_TOOLS

LOCATION = {"body_name": "PartBody", "name": "Variable.1"}
RADII = {"first_radius_mm": 1.0, "second_radius_mm": 3.0}
CREATE = {**LOCATION, **RADII, "edge": "Edge.1"}


def collection(items):
    return NS(Count=len(items), Item=lambda index: items[index - 1])


@pytest.fixture
def fixture(monkeypatch):
    radii = {"Vertex.1": NS(Value=1.0), "Vertex.2": NS(Value=3.0)}
    feature = NS(Name="Variable.1", type_name="VarRadEdgeFillet",
        ImposedVertices=collection(list(radii)), EdgesToFillet=collection(["Edge.1"]),
        FilletVariation=0, EdgePropagation=0, ImposedVertexRadius=lambda vertex: radii[vertex])
    pad = NS(Name="Pad.1")
    body = NS(Name="PartBody", Shapes=collection([pad]))
    created = []

    def create(*args):
        created.append(args)
        body.Shapes = collection([pad, feature])
        return feature

    part = NS(MainBody=body, Bodies=collection([body]),
        ShapeFactory=NS(AddNewEdgeFilletWithVaryingRadius=create),
        UpdateObject=lambda obj: None, IsUpToDate=lambda obj: True,
        IsInactive=lambda obj: False)
    volumes = iter([8000.0, 7950.0])
    backend = NS(_active_part=lambda: part, current_sketch=None,
        _body_volume_mm3_best_effort=lambda: next(volumes), _refresh=lambda: None)
    monkeypatch.setattr(vf, "dynamic", lambda obj: obj)
    monkeypatch.setattr(vf, "kind", lambda obj: obj.type_name)
    monkeypatch.setattr(vf, "display", str)
    monkeypatch.setattr(vf, "edge_reference", lambda *args: "Edge.1")
    return NS(backend=backend, part=part, body=body, feature=feature, created=created)


@pytest.mark.parametrize("action", ["create", "get", "set"])
def test_variable_fillet_registration_and_closed_schema(action):
    tool = f"catia_{action}_variable_fillet"
    args = CREATE if action == "create" else LOCATION if action == "get" else {**LOCATION, **RADII}
    assert tool in {item.value for item in CoreCommandName}
    assert PART_DESIGN_FACE_MODELS[tool].model_validate(args).model_dump() == args
    for unsupported in ("raw_com", "variation", "propagation", "vertices"):
        with pytest.raises(ValidationError):
            PART_DESIGN_FACE_MODELS[tool].model_validate({**args, unsupported: "x"})


@pytest.mark.parametrize("radius", [0.0, -1.0, float("nan"), float("inf"), 1000001.0])
def test_variable_fillet_radius_boundary(radius):
    with pytest.raises(ValidationError):
        PART_DESIGN_FACE_MODELS["catia_create_variable_fillet"].model_validate(
            {**CREATE, "first_radius_mm": radius})


@pytest.mark.parametrize("action", ["create", "set"])
def test_variable_fillet_mutation_context(action, mock_service):
    tool = f"catia_{action}_variable_fillet"
    assert tool in MUTATING_TOOLS
    assert tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": CREATE, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_variable_fillet_create_get_set(fixture):
    result = part_design_face.execute(fixture.backend, "catia_create_variable_fillet", CREATE)
    assert fixture.created == [("Edge.1", 0, 0, 1.0)]
    assert result.data["first_radius_mm"] == 1.0
    assert result.data["second_radius_mm"] == 3.0
    assert result.data["endpoints"] == ["Vertex.1", "Vertex.2"]
    assert result.data["checkpoint"]["created_feature"] == "Variable.1"
    result = part_design_face.execute(fixture.backend, "catia_get_variable_fillet", LOCATION)
    assert result.data["up_to_date"] and not result.data["inactive"]
    fixture.backend._body_volume_mm3_best_effort = lambda: 7900.0
    result = part_design_face.execute(fixture.backend, "catia_set_variable_fillet",
        {**LOCATION, "first_radius_mm": 2.0, "second_radius_mm": 4.0})
    assert result.data["first_radius_mm"] == 2.0
    assert result.data["second_radius_mm"] == 4.0
    assert result.data["checkpoint"]["previous_definition"]["first_radius_mm"] == 1.0


@pytest.mark.parametrize("case", ["open_sketch", "other_body", "duplicate", "bad_edge"])
def test_variable_fillet_preflight_no_write(fixture, monkeypatch, case):
    if case == "open_sketch":
        fixture.backend.current_sketch = object()
    elif case == "other_body":
        fixture.part.MainBody = NS(Name="Another")
    elif case == "duplicate":
        fixture.body.Shapes = collection([fixture.feature])
    else:
        def fail(*args):
            raise PreMutationError("Invalid edge")
        monkeypatch.setattr(vf, "edge_reference", fail)
    with pytest.raises(PreMutationError):
        vf.execute(fixture.backend, "catia_create_variable_fillet", CREATE)
    assert not fixture.created


@pytest.mark.parametrize("case", ["wrong_type", "multi_edge", "extra_vertex", "cubic", "tangent"])
def test_variable_fillet_rejects_unscoped_definition(fixture, case):
    feature = fixture.feature
    if case == "wrong_type":
        feature.type_name = "ConstRadEdgeFillet"
    elif case == "multi_edge":
        feature.EdgesToFillet = collection(["a", "b"])
    elif case == "extra_vertex":
        feature.ImposedVertices = collection(["a", "b", "c"])
    elif case == "cubic":
        feature.FilletVariation = 1
    else:
        feature.EdgePropagation = 1
    fixture.body.Shapes = collection([feature])
    with pytest.raises(PreMutationError):
        vf.execute(fixture.backend, "catia_set_variable_fillet", {**LOCATION, **RADII})


def test_variable_fillet_failed_update_retains_checkpoint_without_retry(fixture):
    updates = []

    def fail(feature):
        updates.append(feature)
        raise RuntimeError("native failure")

    fixture.part.UpdateObject = fail
    with pytest.raises(PartialMutationError) as error:
        vf.execute(fixture.backend, "catia_create_variable_fillet", CREATE)
    assert len(updates) == len(fixture.created) == 1
    assert error.value.data["checkpoint"]["created_feature"] == "Variable.1"
    assert error.value.data["retry_allowed"] is False
    assert error.value.data["partial_mutation_possible"] is True


def test_variable_fillet_failed_second_write_keeps_first_and_previous_definition(fixture):
    feature = fixture.feature
    fixture.body.Shapes = collection([feature])
    first = feature.ImposedVertexRadius("Vertex.1")

    class FailingRadius:
        @property
        def Value(self):
            return 3.0

        @Value.setter
        def Value(self, value):
            raise RuntimeError("write rejected")

    feature.ImposedVertexRadius = lambda ref: first if ref == "Vertex.1" else FailingRadius()
    with pytest.raises(PartialMutationError) as error:
        vf.execute(fixture.backend, "catia_set_variable_fillet",
            {**LOCATION, "first_radius_mm": 2.0, "second_radius_mm": 4.0})
    assert first.Value == 2.0
    assert error.value.data["checkpoint"]["previous_definition"]["first_radius_mm"] == 1.0


def test_edge_reference_preserves_selection(monkeypatch):
    selected = [NS(Value="user-selection")]
    restored = []

    class Selection:
        @property
        def Count2(self):
            return len(selected)

        def Item2(self, index):
            return selected[index - 1]

        def Clear(self):
            selected.clear()

        def Add(self, obj):
            restored.append(obj)

        def Search(self, query):
            assert query == "Topology.CGMEdge,sel"
            selected.extend([NS(Reference="duplicate"), NS(Reference="duplicate")])

    monkeypatch.setattr(vf, "display", str)
    backend = NS(_active_document=lambda: NS(Selection=Selection()))
    with pytest.raises(PreMutationError):
        vf.edge_reference(backend, "body", "duplicate")
    assert restored == ["body", "user-selection"]
