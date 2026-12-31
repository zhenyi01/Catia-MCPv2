"""Offset contracts, exact input replacement and native failure boundaries."""
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import offsets
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.offset_contracts import OFFSET_MUTATIONS, CreateOffset


def ref(name):
    return {"kind": "path", "path": [{"collection": "HybridShapes", "name": name}]}


def args():
    return CreateOffset.model_validate(dict(name="Offset", geoset_name="Surfaces", surface=ref("Source"), settings={"distance_mm": 2})).model_dump()


@pytest.mark.parametrize("value", [0, -2, float("inf"), float("nan")])
def test_distance_is_positive_finite(value):
    with pytest.raises(ValidationError):
        CreateOffset.model_validate({**args(), "settings": {"distance_mm": value}})


def test_obsolete_precision_and_suppression_not_exposed():
    for key in ("precision", "suppress_mode"):
        with pytest.raises(ValidationError):
            CreateOffset.model_validate({**args(), key: 1})


@pytest.mark.parametrize("tool", sorted(OFFSET_MUTATIONS))
def test_modification_requires_state(mock_service, tool):
    result = mock_service.call(tool, {}, {"request_id": "offset-state", "document_id": "active"})
    assert result.error_code == ErrorCode.INVALID_ARGUMENT


def test_mock_not_certified(mock_service):
    result = mock_service.call("catia_create_surface_offset", args(), {"request_id": "offset-mock", "document_id": "P", "expected_state_version": 0})
    assert result.error_code == ErrorCode.UNSUPPORTED_CAPABILITY


@pytest.fixture
def scene(monkeypatch):
    class Collection:
        def __init__(self, rows):
            self.rows = rows
        @property
        def Count(self):
            return len(self.rows)
        def Item(self, i):
            return self.rows[i-1]
    rows, calls = [], []
    feature = NS(Name="Offset", values={"OffsetDirection": False, "SuppressMode": False}, refs={})
    feature.SetOffsetValue = lambda v: feature.refs.update(OffsetValue=NS(Value=v))
    def create(s, d, reverse, precision):
        calls.append((s, d, reverse, precision))
        feature.refs.update(OffsetedObject=s)
        feature.SetOffsetValue(d)
        return feature
    geoset = NS(Name="Surfaces", HybridShapes=Collection(rows), AppendHybridShape=rows.append)
    tip = object()
    part = NS(HybridBodies=Collection([geoset]), InWorkObject=tip,
              HybridShapeFactory=NS(AddNewOffset=create), UpdateObject=lambda f: None,
              IsUpToDate=lambda f: True, IsInactive=lambda f: False)
    backend = NS(_active_part=lambda: part, _refresh=lambda: None, current_sketch=None)
    monkeypatch.setattr(offsets, "dynamic", lambda o: o)
    monkeypatch.setattr(offsets, "kind", lambda o: "HybridShapeOffset")
    monkeypatch.setattr(offsets, "resolve", lambda b, r: (r["path"][-1]["name"], {}))
    monkeypatch.setattr(offsets, "display", lambda r: r)
    monkeypatch.setattr(offsets, "get_scalar", lambda f, k: f.values[k])
    monkeypatch.setattr(offsets, "put_scalar", lambda f, k, v: f.values.update({k: v}))
    monkeypatch.setattr(offsets, "get_object", lambda f, k: f.refs[k])
    monkeypatch.setattr(offsets, "put_object", lambda f, k, v: f.refs.update({k: v}))
    return NS(part=part, feature=feature, backend=backend, tip=tip, rows=rows, calls=calls)


def test_distance_direction_and_surface_replacement(scene):
    created = offsets.execute(scene.backend, "catia_create_surface_offset", args())
    assert scene.calls == [("Source", 2, False, 0.01)]
    assert not created.data["geometric_distance_verified"]
    changed = offsets.execute(scene.backend, "catia_set_surface_offset", {**args(), "surface": ref("Other"), "settings": {"distance_mm": 3, "reverse": True}})
    assert changed.data["surface"] == "Other" and changed.data["settings"] == {"distance_mm": 3, "reverse": True}
    assert changed.data["checkpoint"]["previous_definition"]["surface"] == "Source"
    assert scene.part.InWorkObject is scene.feature


@pytest.mark.parametrize("failure", ["update", "surface", "distance", "direction", "suppress", "inactive"])
def test_native_failure_retains_feature_and_checkpoint(scene, failure):
    def update(f):
        if failure == "update":
            raise RuntimeError("native failure")
        if failure == "surface":
            f.refs["OffsetedObject"] = "Wrong"
        if failure == "distance":
            f.SetOffsetValue(99)
        if failure == "direction":
            f.values["OffsetDirection"] = True
        if failure == "suppress":
            f.values["SuppressMode"] = True
    scene.part.UpdateObject = update
    scene.part.IsInactive = lambda f: failure == "inactive"
    with pytest.raises(PartialMutationError) as exc:
        offsets.execute(scene.backend, "catia_create_surface_offset", args())
    assert scene.rows == [scene.feature] and scene.part.InWorkObject is scene.tip
    assert exc.value.data["checkpoint"]["created_feature"] == "Offset" and not exc.value.data["retry_allowed"]


def test_suppressed_existing_offset_not_taken_over(scene):
    offsets.execute(scene.backend, "catia_create_surface_offset", args())
    scene.feature.values["SuppressMode"] = True
    with pytest.raises(PreMutationError):
        offsets.execute(scene.backend, "catia_set_surface_offset", args())
    assert scene.feature.values["SuppressMode"]
