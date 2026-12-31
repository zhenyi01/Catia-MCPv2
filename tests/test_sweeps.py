"""Explicit Sweep contracts and failure boundaries; no mock geometry certification."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import sweeps
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.sweep_contracts import SWEEP_MUTATIONS, CreateSweep


def ref(name):
    return {"kind": "path", "path": [{"collection": "HybridShapes", "name": name}]}


def args(mode="reference_surface"):
    support = {"reference_surface": {"reference_surface": ref("R")},
               "two_guides": {"second_guide": ref("G2")},
               "pulling_direction": {"pulling_direction": [0, 0, 1]}}[mode]
    return CreateSweep.model_validate(dict(name="Sweep", geoset_name="Surfaces", profile=ref("P"),
                                           guide=ref("G"), support_mode=mode, **support)).model_dump()


@pytest.mark.parametrize("mode", list(sweeps.SUBTYPES))
def test_each_subtype_requires_its_own_support(mode):
    data = args(mode)
    data.update(reference_surface=None, second_guide=None, pulling_direction=None)
    with pytest.raises(ValidationError):
        CreateSweep.model_validate(data)
    data.update(reference_surface=ref("R"), second_guide=ref("G2"), pulling_direction=[0, 0, 1])
    with pytest.raises(ValidationError):
        CreateSweep.model_validate(data)


@pytest.mark.parametrize("vector", [[0, 0, 0], [float("nan"), 0, 1], [0, float("inf"), 1]])
def test_invalid_pulling_vector(vector):
    with pytest.raises(ValidationError):
        CreateSweep.model_validate({**args("pulling_direction"), "pulling_direction": vector})


def test_normalize_direction_and_reject_duplicate_guides_and_unknown_control():
    data = CreateSweep.model_validate({**args("pulling_direction"), "pulling_direction": [0, 0, -5]})
    assert data.pulling_direction == (0, 0, -1)
    with pytest.raises(ValidationError):
        CreateSweep.model_validate({**args("two_guides"), "second_guide": ref("G")})
    with pytest.raises(ValidationError):
        CreateSweep.model_validate({**args(), "position_mode": 1})


@pytest.mark.parametrize("tool", sorted(SWEEP_MUTATIONS))
def test_explicit_context_required(mock_service, tool):
    result = mock_service.call(tool, {}, {"request_id": "sweep-context-test", "document_id": "active"})
    assert result.error_code == ErrorCode.INVALID_ARGUMENT


def test_mock_sweep_not_certified(mock_service):
    result = mock_service.call("catia_create_sweep", args(), {"request_id": "mock-sweep-test", "document_id": "P", "expected_state_version": 0})
    assert result.error_code == ErrorCode.UNSUPPORTED_CAPABILITY


@pytest.fixture
def scene(monkeypatch):
    class Collection:
        def __init__(self, rows):
            self.rows = rows
        @property
        def Count(self):
            return len(self.rows)
        def Item(self, index):
            return self.rows[index-1]
    rows, calls = [], []
    feature = SimpleNamespace(Name="Sweep", values={"Context": 0, "Mode": 1, "PositionMode": 0, "SubType": 1, "SolutionNo": 1}, refs={})
    geoset = SimpleNamespace(Name="Surfaces", HybridShapes=Collection(rows), AppendHybridShape=rows.append)
    def create(profile, guide):
        calls.append("create")
        feature.refs.update(Profile=profile, FirstGuideCrv=guide)
        return feature
    def direction(x, y, z):
        return SimpleNamespace(GetXVal=lambda: x, GetYVal=lambda: y, GetZVal=lambda: z)
    tip = object()
    part = SimpleNamespace(HybridBodies=Collection([geoset]), InWorkObject=tip,
        HybridShapeFactory=SimpleNamespace(AddNewSweepExplicit=create, AddNewDirectionByCoord=direction),
        UpdateObject=lambda f: calls.append("update"), IsUpToDate=lambda f: True, IsInactive=lambda f: False)
    backend = SimpleNamespace(_active_part=lambda: part, _refresh=lambda: None, current_sketch=None)
    monkeypatch.setattr(sweeps, "dynamic", lambda obj: obj)
    monkeypatch.setattr(sweeps, "kind", lambda obj: "HybridShapeSweepExplicit")
    monkeypatch.setattr(sweeps, "resolve", lambda b, r: (r["path"][-1]["name"], {}))
    monkeypatch.setattr(sweeps, "display", lambda r: r)
    monkeypatch.setattr(sweeps, "get_scalar", lambda f, k: f.values[k])
    monkeypatch.setattr(sweeps, "put_scalar", lambda f, k, v: f.values.update({k: v}))
    monkeypatch.setattr(sweeps, "get_object", lambda f, k: f.refs.get(k))
    monkeypatch.setattr(sweeps, "put_object", lambda f, k, v: f.refs.update({k: v}))
    monkeypatch.setattr(sweeps, "outputs", lambda f, m, sig: 2 if f.values["SubType"] == 2 else 1)
    return SimpleNamespace(feature=feature, part=part, backend=backend, rows=rows, tip=tip, calls=calls)


@pytest.mark.parametrize("mode", list(sweeps.SUBTYPES))
def test_subtype_inputs_readback_and_guide_replacement(scene, mode):
    created = sweeps.execute(scene.backend, "catia_create_sweep", args(mode))
    assert created.data["subtype"] == sweeps.SUBTYPES[mode]
    assert scene.part.InWorkObject is scene.feature
    changed = sweeps.execute(scene.backend, "catia_set_sweep_inputs",
        dict(name="Sweep", geoset_name="Surfaces", guide=ref("NewGuide"), settings={"solution_no": 1}))
    assert changed.data["guide"] == "NewGuide"
    assert changed.data["checkpoint"]["previous_definition"]["guide"] == "G"
    assert not changed.data["geometric_continuity_verified"]


@pytest.mark.parametrize("failure", ["setter", "update", "subtype", "reference", "inactive", "count"])
def test_partial_failure_preserves_created_feature(scene, monkeypatch, failure):
    if failure == "setter":
        def put(*args):
            raise RuntimeError("setter failed")
        monkeypatch.setattr(sweeps, "put_object", put)
    elif failure == "update":
        def update(f):
            raise RuntimeError("update failed")
        scene.part.UpdateObject = update
    elif failure == "subtype":
        scene.part.UpdateObject = lambda f: f.values.update(SubType=2)
    elif failure == "reference":
        scene.part.UpdateObject = lambda f: f.refs.update(Reference="wrong")
    elif failure == "inactive":
        scene.part.IsInactive = lambda f: True
    elif failure == "count":
        monkeypatch.setattr(sweeps, "outputs", lambda f, m, sig: 8)
    with pytest.raises(PartialMutationError) as error:
        sweeps.execute(scene.backend, "catia_create_sweep", args())
    assert error.value.data["checkpoint"]["created_feature"] == "Sweep"
    assert not error.value.data["retry_allowed"]
    assert scene.rows == [scene.feature] and scene.part.InWorkObject is scene.tip


def test_positioned_or_volume_sweep_not_silently_taken_over(scene):
    sweeps.execute(scene.backend, "catia_create_sweep", args())
    scene.feature.values["Mode"] = 2
    before = len(scene.calls)
    with pytest.raises(PreMutationError):
        sweeps.execute(scene.backend, "catia_set_sweep_inputs", dict(name="Sweep", geoset_name="Surfaces", settings={"solution_no": 1}))
    assert len(scene.calls) == before
