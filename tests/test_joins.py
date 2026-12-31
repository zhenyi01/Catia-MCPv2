"""Join contracts and failure boundaries; doubles are not native geometry evidence."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import concept, joins
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError, VerificationFailureError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.join_contracts import JOIN_MUTATIONS, CreateJoin, JoinSettings
from catia_agent_mcpv2.runtime import STAExecutor
from catia_agent_mcpv2.state import StateStore

SETTINGS = dict(connex=True, manifold=True, simplify=False, tolerance_mm=0.001, check_tangency=False)
ARGS = dict(geoset_name="Surfaces", name="Join", settings=SETTINGS,
            elements=[{"kind": "origin_plane", "name": "xy"}, {"kind": "origin_plane", "name": "yz"}])


def test_fingerprint_ignores_checkout_newlines_but_detects_source_changes(tmp_path, monkeypatch):
    from catia_agent_mcpv2 import gates
    folder = tmp_path / "src/catia_agent_mcpv2"
    folder.mkdir(parents=True)
    (tmp_path / "contracts").mkdir()
    (tmp_path / "requirements.lock").write_bytes(b"package==1\n")
    source = folder / "sample.py"
    source.write_bytes(b"x = 1\n")
    monkeypatch.setattr(gates, "PROJECT_ROOT", tmp_path)
    original = gates.implementation_fingerprint()
    source.write_bytes(b"x = 1\r\n")
    assert gates.implementation_fingerprint() == original
    source.write_bytes(b"x = 2\r\n")
    assert gates.implementation_fingerprint() != original


class Collection:
    def __init__(self, *rows):
        self.rows = list(rows)

    @property
    def Count(self):
        return len(self.rows)

    def Item(self, index):
        return self.rows[index - 1]


class JoinDouble:
    Name = "Join"

    def __init__(self):
        self.values = dict(SETTINGS, simplify=True)
        self.writes = []
        self.refs = []
        self.fail_key = None
        self.ignore_key = None

    def __getattr__(self, name):
        for key, (setter, getter) in joins.MEMBERS.items():
            if name == getter:
                return lambda key=key: self.values[key]
            if name == setter:
                def set_value(value, key=key):
                    self.writes.append(key)
                    if key == self.fail_key:
                        raise RuntimeError("native setter failed")
                    if key != self.ignore_key:
                        self.values[key] = value
                return set_value
        raise AttributeError(name)

    def AddElement(self, ref):
        self.refs.append(ref)

    def GetElementsSize(self):
        return len(self.refs)


@pytest.fixture
def scene(monkeypatch):
    feature = JoinDouble()
    shapes = Collection()
    geoset = SimpleNamespace(Name="Surfaces", HybridShapes=shapes, AppendHybridShape=shapes.rows.append)
    calls = []

    def create(a, b):
        calls.append("create")
        feature.refs = [a, b]
        return feature

    old_tip = object()
    part = SimpleNamespace(HybridBodies=Collection(geoset), InWorkObject=old_tip,
                           HybridShapeFactory=SimpleNamespace(AddNewJoin=create),
                           IsUpToDate=lambda f: True, IsInactive=lambda f: False,
                           UpdateObject=lambda f: calls.append("update"))
    backend = SimpleNamespace(_active_part=lambda: part, current_sketch=None, _refresh=lambda: None,
                              _active_document=lambda: object())
    monkeypatch.setattr(joins, "dynamic", lambda obj: obj)
    monkeypatch.setattr(joins, "kind", lambda obj: "HybridShapeAssemble")
    monkeypatch.setattr(joins, "resolve", lambda b, spec: (SimpleNamespace(DisplayName=spec["name"]), spec))
    return SimpleNamespace(feature=feature, shapes=shapes, geoset=geoset, part=part,
                           backend=backend, calls=calls, old_tip=old_tip)


@pytest.mark.parametrize("tolerance", [0, -1, float("nan"), float("inf"), -float("inf")])
def test_non_positive_or_non_finite_tolerance(tolerance):
    with pytest.raises(ValidationError):
        JoinSettings.model_validate({**SETTINGS, "tolerance_mm": tolerance})


def test_duplicate_structured_refs_and_unknown_setting_rejected():
    with pytest.raises(ValidationError):
        CreateJoin.model_validate({**ARGS, "elements": [ARGS["elements"][0]] * 2})
    with pytest.raises(ValidationError):
        JoinSettings.model_validate({**SETTINGS, "healing": True})
    feature = JoinDouble()
    with pytest.raises(ValueError, match="Unknown"):
        joins.configure(feature, {"connex": False, "execute": "anything"})
    assert not feature.writes


@pytest.mark.parametrize("tool", sorted(JOIN_MUTATIONS))
def test_mutations_require_context(mock_service, tool):
    result = mock_service.call(tool, ARGS, {"request_id": "missing-join-context", "document_id": "active"})
    assert result.error_code == ErrorCode.INVALID_ARGUMENT
    assert "Explicit" in result.data["message"]


def test_mock_join_cannot_certify_geometry(mock_service):
    result = mock_service.call("catia_join_geometry", ARGS,
                              {"request_id": "mock-join-test", "document_id": "part", "expected_state_version": 0})
    assert result.error_code == ErrorCode.UNSUPPORTED_CAPABILITY
    assert result.state_version == 0


def test_create_read_and_modify_keep_tip_and_disclose_boundary(scene):
    result = joins.execute(scene.backend, "catia_join_geometry", ARGS)
    assert result.data["settings"] == SETTINGS
    assert result.data["element_count"] == 2
    assert not result.data["geometric_continuity_verified"]
    assert scene.part.InWorkObject is scene.feature
    result = joins.execute(scene.backend, "catia_set_join_settings",
                           {**ARGS, "settings": {**SETTINGS, "tolerance_mm": 0.02}})
    assert result.data["checkpoint"]["previous_settings"] == SETTINGS
    read = joins.execute(scene.backend, "catia_get_join_settings", ARGS)
    assert read.data["settings"]["tolerance_mm"] == 0.02
    assert read.data["up_to_date"] and not read.data["inactive"]


def test_different_selectors_resolving_same_geometry_are_preflight_failure(scene, monkeypatch):
    monkeypatch.setattr(joins, "resolve", lambda b, spec: (SimpleNamespace(DisplayName="same"), spec))
    with pytest.raises(PreMutationError, match="duplicate"):
        joins.execute(scene.backend, "catia_join_geometry", ARGS)
    assert not scene.calls and not scene.feature.writes


@pytest.mark.parametrize("condition", ["wrong_type", "open_sketch", "duplicate_name", "bad_reference"])
def test_preflight_never_calls_factory(scene, monkeypatch, condition):
    tool = "catia_join_geometry"
    if condition in {"wrong_type", "duplicate_name"}:
        scene.shapes.rows.append(scene.feature)
    if condition == "wrong_type":
        tool = "catia_set_join_settings"
        monkeypatch.setattr(joins, "kind", lambda obj: "HybridShapePointCoord")
    elif condition == "open_sketch":
        scene.backend.current_sketch = object()
    elif condition == "bad_reference":
        def invalid(*args):
            raise VerificationFailureError("Reference type mismatch")
        monkeypatch.setattr(joins, "resolve", invalid)
    with pytest.raises(PreMutationError):
        joins.execute(scene.backend, tool, ARGS)
    assert not scene.calls and not scene.feature.writes


@pytest.mark.parametrize("failure", ["setter", "readback", "update", "post_update_readback", "inactive", "stale", "count"])
def test_native_failure_keeps_feature_checkpoint_and_restores_cursor(scene, failure):
    if failure == "setter":
        scene.feature.fail_key = "manifold"
    elif failure == "readback":
        scene.feature.ignore_key = "simplify"
    elif failure == "update":
        def failed_update(f):
            raise RuntimeError("native update failed")
        scene.part.UpdateObject = failed_update
    elif failure == "post_update_readback":
        scene.part.UpdateObject = lambda f: f.values.update(connex=False)
    elif failure == "inactive":
        scene.part.IsInactive = lambda f: True
    elif failure == "stale":
        scene.part.IsUpToDate = lambda f: False
    elif failure == "count":
        scene.feature.GetElementsSize = lambda: 99
    with pytest.raises(PartialMutationError) as error:
        joins.execute(scene.backend, "catia_join_geometry", ARGS)
    assert error.value.data["checkpoint"]["created_feature"] == "Join"
    assert not error.value.data["retry_allowed"]
    assert scene.shapes.rows == [scene.feature]
    assert scene.part.InWorkObject is scene.old_tip


@pytest.mark.parametrize("partial", [False, True])
def test_executor_distinguishes_preflight_from_partial_and_replays_once(tmp_path, scene, partial):
    calls = []
    if partial:
        scene.feature.fail_key = "manifold"
    else:
        scene.backend.current_sketch = object()

    def execute(tool, args):
        calls.append(tool)
        return joins.execute(scene.backend, tool, args)

    backend = SimpleNamespace(execute=execute, close=lambda: None)
    worker = STAExecutor(lambda: backend, StateStore(tmp_path / "join.sqlite3"),
                         timeout_sec=4, queue_size=8, backend_kind="mock")
    try:
        def submit(rid, version=0):
            return worker.submit(rid, "catia_join_geometry", ARGS, document_id="part",
                                 expected_state_version=version, mutating=True)
        failed = submit("join-failed-request")
        assert failed.state_version == int(partial)
        assert failed.data["partial_mutation_possible"] is partial
        assert submit("join-failed-request").state_version == int(partial)
        assert len(calls) == 1
        if partial:
            assert submit("join-stale-request").error_code == ErrorCode.STATE_CONFLICT
            assert len(calls) == 1
    finally:
        worker.shutdown()


@pytest.mark.parametrize("adapter", ["gsd", "concept"])
@pytest.mark.parametrize("fail", [False, True])
def test_legacy_defaults_preserved_and_setter_failures_not_swallowed(scene, monkeypatch, adapter, fail):
    from catia_agent_mcpv2.backends.real_com import RealComBackend
    if fail:
        scene.feature.fail_key = "manifold"
    scene.backend._assert_mutable = lambda: None
    scene.backend._gsd_factory = lambda: scene.part.HybridShapeFactory
    scene.backend._gsd_reference = lambda name: name
    scene.backend._gsd_append = lambda f, a, c: SimpleNamespace(data={}, checks=[])
    scene.part.CreateReferenceFromObject = lambda obj: obj
    monkeypatch.setattr(concept, "dynamic", lambda obj: obj)
    monkeypatch.setattr(concept, "resolve", lambda p, name: scene.geoset if name == "Surfaces" else name)
    monkeypatch.setattr(concept, "kind", lambda obj: "HybridBody")

    def run():
        if adapter == "gsd":
            return RealComBackend._execute_gsd(scene.backend, "catia_gsd_join", {"elements": ["A", "B"]})
        return concept.execute(scene.backend, "catia_concept_join",
                               {"elements": ["A", "B"], "target_geoset": "Surfaces", "name": "Join",
                                "tolerance_mm": 0.01})
    if fail:
        with pytest.raises(RuntimeError, match="setter failed"):
            run()
    else:
        run()
        assert scene.feature.values["connex"] is (adapter == "concept")
        assert scene.feature.values["manifold"] is (adapter == "concept")
        assert scene.feature.values["simplify"] is (adapter == "concept")
        assert scene.feature.values["tolerance_mm"] == (0.01 if adapter == "concept" else 0.001)
