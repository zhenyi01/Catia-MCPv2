"""Fill/Blend support safety, SI conversion and postcondition failure boundaries."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import fills_blends as fb
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.fill_blend_contracts import (
    FILL_BLEND_MUTATIONS,
    CreateBlend,
    CreateFill,
    FillSettings,
    SetBlend,
    SetFillBoundaries,
)


def ref(name):
    return {"kind": "path", "path": [{"collection": "HybridShapes", "name": name}]}


def args(fill=True):
    rows = [dict(curve=ref(n), support=ref("Support")) for n in ("A", "B")]
    model = CreateFill if fill else CreateBlend
    return model.model_validate(dict(geoset_name="Surfaces", name="Surface", **{"boundaries" if fill else "limits": rows})).model_dump()


@pytest.mark.parametrize("value", [0, -1, float("inf"), float("nan")])
def test_invalid_deviation(value):
    with pytest.raises(ValidationError):
        CreateFill.model_validate({**args(), "settings": {"maximum_deviation_mm": value}})


@pytest.mark.parametrize("fill", [True, False])
def test_missing_support_and_duplicate_curves(fill):
    model = CreateFill if fill else CreateBlend
    key = "boundaries" if fill else "limits"
    data = args(fill)
    data[key][0]["support"] = None
    if fill:
        data["settings"]["continuity"] = 1
    else:
        data[key][0]["continuity"] = 1
    with pytest.raises(ValidationError):
        model.model_validate(data)
    data = args(fill)
    data[key][1]["curve"] = data[key][0]["curve"]
    with pytest.raises(ValidationError):
        model.model_validate(data)


def test_blend_closed_or_repeated_update_not_accepted():
    data = args(False)
    data["limits"][0]["closed"] = True
    with pytest.raises(ValidationError):
        CreateBlend.model_validate(data)
    row = dict(index=1, curve=ref("A"), continuity=0, orientation=1, transition=1)
    with pytest.raises(ValidationError):
        SetBlend.model_validate(dict(geoset_name="Surfaces", name="Surface", settings={}, limits=[row, row]))


def test_deviation_must_be_active_to_be_requested():
    for settings in ({"tolerant": True}, {"maximum_deviation_mm": 0.02}):
        with pytest.raises(ValidationError):
            FillSettings.model_validate(settings)


@pytest.mark.parametrize("tool", sorted(FILL_BLEND_MUTATIONS))
def test_mutations_require_explicit_state(mock_service, tool):
    result = mock_service.call(tool, {}, {"request_id": "fillblend-context", "document_id": "active"})
    assert result.error_code == ErrorCode.INVALID_ARGUMENT


@pytest.mark.parametrize("fill", [True, False])
def test_mock_never_certifies_surfaces(mock_service, fill):
    result = mock_service.call("catia_create_fill" if fill else "catia_create_blend", args(fill),
                              {"request_id": "fillblend-mock", "document_id": "P", "expected_state_version": 0})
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
    class Surface:
        def __init__(self, fill):
            self.fill = fill
            self.Name = "Surface"
            self.values = {"Continuity": 0, "PlaneOnlyMode": False, "TolerantMode": False,
                           "MaximumDeviationValue": 0.000001, "Coupling": 1, "RuledDevelopableSurface": False}
            self.rows = [] if fill else [dict(), dict()]
        def AddBound(self, r):
            self.rows.append(dict(curve=r, support=None, continuity=0))
        def AddSupportAtBound(self, c, s):
            next(r for r in self.rows if r["curve"] == c)["support"] = s
        def GetBoundSize(self):
            return len(self.rows)
        def GetBoundAtPosition(self, i):
            return self.rows[i-1]["curve"]
        def GetSupportAtPosition(self, i):
            return self.rows[i-1].get("support")
        def SetBoundaryContinuity(self, c, i):
            self.rows[i-1]["continuity"] = c
        def GetBoundaryContinuity(self, i):
            return self.rows[i-1]["continuity"]
        def GetConstraintsSize(self):
            return 0
        def ReplaceBoundAtPosition(self, r, i):
            self.rows[i-1]["curve"] = r
        def ReplaceSupportAtPosition(self, s, i):
            self.rows[i-1]["support"] = s
    for member, key in (("Curve", "curve"), ("Support", "support"), ("Continuity", "continuity"),
                        ("Orientation", "orientation"), ("Transition", "transition"),
                        ("TrimSupport", "trim_support_mode"), ("BorderMode", "border_mode")):
        setattr(Surface, "Set"+member, lambda self, i, v, k=key: self.rows[i-1].update({k: v}))
        setattr(Surface, "Get"+member, lambda self, i, k=key: self.rows[i-1].get(k))
    rows, calls = [], []
    geoset = SimpleNamespace(Name="Surfaces", HybridShapes=Collection(rows), AppendHybridShape=rows.append)
    def factory(fill):
        calls.append("create")
        return Surface(fill)
    tip = object()
    part = SimpleNamespace(HybridBodies=Collection([geoset]), InWorkObject=tip,
                           HybridShapeFactory=SimpleNamespace(AddNewFill=lambda: factory(True), AddNewBlend=lambda: factory(False)),
                           UpdateObject=lambda f: calls.append("update"), IsUpToDate=lambda f: True, IsInactive=lambda f: False)
    backend = SimpleNamespace(_active_part=lambda: part, _refresh=lambda: None, current_sketch=None)
    monkeypatch.setattr(fb, "dynamic", lambda o: o)
    monkeypatch.setattr(fb, "kind", lambda o: "HybridShapeFill" if o.fill else "HybridShapeBlend")
    monkeypatch.setattr(fb, "resolve", lambda b, r: (r["path"][-1]["name"], {}))
    monkeypatch.setattr(fb, "display", lambda r: r)
    monkeypatch.setattr(fb, "get_scalar", lambda f, k: f.values[k])
    monkeypatch.setattr(fb, "put_scalar", lambda f, k, v: f.values.update({k: v}))
    return SimpleNamespace(part=part, backend=backend, rows=rows, tip=tip, calls=calls)


def test_fill_si_conversion_and_uniform_continuity_restore(scene):
    data = args()
    data["settings"].update(continuity=2, tolerant=True, maximum_deviation_mm=0.05)
    result = fb.execute(scene.backend, "catia_create_fill", data)
    f = scene.rows[0]
    assert f.values["MaximumDeviationValue"] == 0.00005
    assert result.data["settings"]["maximum_deviation_mm"] == 0.05
    assert [r["continuity"] for r in result.data["boundaries"]] == [2, 2]
    assert not result.data["geometric_continuity_verified"]
    data["settings"]["continuity"] = 0
    updated = fb.execute(scene.backend, "catia_set_fill_settings", {k: v for k, v in data.items() if k != "boundaries"})
    assert updated.data["checkpoint"]["previous_definition"]["settings"]["continuity"] == 2
    assert all(r["continuity"] == 0 for r in updated.data["boundaries"])
    assert scene.part.InWorkObject is f


def test_inactive_deviation_is_disclosed_without_claiming_it_is_applied(scene):
    result = fb.execute(scene.backend, "catia_create_fill", args())
    assert result.data["settings"]["maximum_deviation_mm"] is None
    assert result.data["raw_maximum_deviation_mm"] == 0.001


@pytest.mark.parametrize("fill", [True, False])
def test_enabling_continuity_without_existing_support_is_preflight(scene, fill):
    data = args(fill)
    for r in data["boundaries" if fill else "limits"]:
        r["support"] = None
    fb.execute(scene.backend, "catia_create_fill" if fill else "catia_create_blend", data)
    update = dict(name="Surface", geoset_name="Surfaces", settings=data["settings"])
    if fill:
        update["settings"]["continuity"] = 1
    else:
        update["limits"] = [dict(index=1, curve=ref("A"), continuity=1, orientation=1, transition=1)]
    before = len(scene.calls)
    with pytest.raises(PreMutationError):
        fb.execute(scene.backend, "catia_set_fill_settings" if fill else "catia_set_blend_settings", update)
    assert len(scene.calls) == before


def test_blend_identity_and_settings_change(scene):
    fb.execute(scene.backend, "catia_create_blend", args(False))
    update = dict(name="Surface", geoset_name="Surfaces", settings={"coupling": "vertices"},
                  limits=[dict(index=1, curve=ref("Wrong"), continuity=1, orientation=-1, transition=-1)])
    with pytest.raises(PreMutationError):
        fb.execute(scene.backend, "catia_set_blend_settings", update)
    update["limits"][0]["curve"] = ref("A")
    changed = fb.execute(scene.backend, "catia_set_blend_settings", update)
    assert changed.data["limits"][0]["continuity"] == 1
    assert changed.data["limits"][1]["curve"] == "B"
    assert all(r["trim_support_mode"] == 1 for r in changed.data["limits"])


@pytest.mark.parametrize("fill", [True, False])
@pytest.mark.parametrize("failure", ["update", "support", "setting", "inactive"])
def test_post_creation_failures_keep_checkpoint(scene, fill, failure):
    def update(f):
        if failure == "update":
            raise RuntimeError("Native update failure")
        if failure == "support":
            f.rows[0]["support"] = "Wrong"
        if failure == "setting":
            if fill:
                f.rows[0]["continuity"] = 1
            else:
                f.values["Coupling"] = 2
    scene.part.UpdateObject = update
    scene.part.IsInactive = lambda f: failure == "inactive"
    with pytest.raises(PartialMutationError) as exc:
        fb.execute(scene.backend, "catia_create_fill" if fill else "catia_create_blend", args(fill))
    assert len(scene.rows) == 1 and scene.part.InWorkObject is scene.tip
    assert exc.value.data["checkpoint"]["created_feature"] == "Surface"
    assert not exc.value.data["retry_allowed"]


def test_fill_settings_cannot_silently_change_references(scene):
    data = args()
    fb.execute(scene.backend, "catia_create_fill", data)
    scene.part.UpdateObject = lambda f: f.rows[0].update(curve="Other")
    with pytest.raises(PartialMutationError):
        fb.execute(scene.backend, "catia_set_fill_settings", {k: v for k, v in data.items() if k != "boundaries"})


def test_blend_settings_cannot_change_untouched_limit(scene):
    fb.execute(scene.backend, "catia_create_blend", args(False))
    scene.part.UpdateObject = lambda f: f.rows[1].update(continuity=2)
    with pytest.raises(PartialMutationError):
        fb.execute(scene.backend, "catia_set_blend_settings", dict(name="Surface", geoset_name="Surfaces", settings={"coupling": "ratio"}, limits=[]))


def fill_replace(index, curve="C", support="Support2"):
    return dict(geoset_name="Surfaces", name="Surface",
                boundaries=[dict(index=index, curve=ref(curve), support=ref(support) if support else None)])


def test_fill_boundary_update_contract_rejects_bad_input():
    for bad in ([], [dict(index=0, curve=ref("A"))], [dict(index=101, curve=ref("A"))],
                [dict(index=1, curve=ref("A")), dict(index=1, curve=ref("B"))]):
        with pytest.raises(ValidationError):
            SetFillBoundaries.model_validate(dict(geoset_name="Surfaces", name="Surface", boundaries=bad))


def test_fill_boundary_replacement_reads_back_and_preserves_others(scene):
    fb.execute(scene.backend, "catia_create_fill", args())
    result = fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2))
    assert result.data["replaced"] == [2] and result.data["boundary_count"] == 2
    assert result.data["settings"]["continuity"] == 0
    assert result.data["boundaries"][1]["curve"] == "C"
    assert result.data["boundaries"][1]["support"] == "Support2"
    assert result.data["boundaries"][0]["curve"] == "A"
    assert result.data["boundaries"][0]["support"] == "Support"
    previous = result.data["checkpoint"]["previous_definition"]
    assert previous["boundaries"][1]["curve"] == "B" and previous["boundaries"][0]["curve"] == "A"
    assert "fill_boundaries_replaced" in result.checks


@pytest.mark.parametrize("index", [0, 3])
def test_fill_boundary_index_out_of_range_is_preflight(scene, index):
    fb.execute(scene.backend, "catia_create_fill", args())
    before = len(scene.calls)
    with pytest.raises(PreMutationError):
        fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(index))
    assert len(scene.calls) == before


@pytest.mark.parametrize("continuity", [0, 2])
def test_fill_boundary_replace_requires_explicit_support(scene, continuity):
    data = args()
    data["settings"]["continuity"] = continuity
    fb.execute(scene.backend, "catia_create_fill", data)
    before = len(scene.calls)
    with pytest.raises(PreMutationError):
        fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2, support=None))
    assert len(scene.calls) == before


def test_fill_boundary_replace_native_update_failure_keeps_checkpoint(scene):
    fb.execute(scene.backend, "catia_create_fill", args())
    created_tip = scene.part.InWorkObject
    def update(f):
        raise RuntimeError("Native update failure")
    scene.part.UpdateObject = update
    with pytest.raises(PartialMutationError) as exc:
        fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2))
    assert exc.value.data["checkpoint"]["previous_definition"]["boundaries"][1]["curve"] == "B"
    assert not exc.value.data["retry_allowed"] and scene.part.InWorkObject is created_tip


def test_fill_boundary_replace_cannot_change_untouched_boundary(scene):
    fb.execute(scene.backend, "catia_create_fill", args())
    def update(f):
        f.rows[0]["curve"] = "Other"
    scene.part.UpdateObject = update
    with pytest.raises(PartialMutationError):
        fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2))


@pytest.mark.parametrize("problem", ["duplicate", "mixed"])
def test_fill_replace_preflight_preserves_definition(scene, problem):
    fb.execute(scene.backend, "catia_create_fill", args())
    if problem == "mixed":
        scene.rows[0].rows[0]["continuity"] = 1
    before = fb.definition(scene.rows[0], True)
    calls = list(scene.calls)
    with pytest.raises(PreMutationError):
        fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2, "A" if problem == "duplicate" else "C"))
    assert fb.definition(scene.rows[0], True) == before
    assert scene.calls == calls


@pytest.mark.parametrize("field", ["curve", "support", "continuity", "raw_deviation"])
def test_fill_replace_detects_changed_readback(scene, field):
    fb.execute(scene.backend, "catia_create_fill", args())
    def update(f):
        if field == "raw_deviation":
            f.values["MaximumDeviationValue"] = 0.1
        else:
            f.rows[1][field] = 1 if field == "continuity" else "Wrong"
    scene.part.UpdateObject = update
    with pytest.raises(PartialMutationError) as exc:
        fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2))
    assert not exc.value.data["retry_allowed"]


def test_fill_replace_without_support_and_add_support(scene):
    data = args()
    for row in data["boundaries"]:
        row["support"] = None
    fb.execute(scene.backend, "catia_create_fill", data)
    result = fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2, support=None))
    assert result.data["boundaries"][1]["support"] is None
    result = fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2, "B"))
    assert result.data["boundaries"][1]["support"] == "Support2"


def test_fill_replace_reattaches_support_removed_by_native_curve_replacement(scene):
    fb.execute(scene.backend, "catia_create_fill", args())
    feature = scene.rows[0]
    feature.ReplaceBoundAtPosition = lambda curve, index: feature.rows[index-1].update(curve=curve, support=None)
    def invalid_replace(support, index):
        raise AssertionError("Cannot replace a removed support")
    feature.ReplaceSupportAtPosition = invalid_replace
    result = fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2))
    assert result.data["boundaries"][1]["support"] == "Support2"


def test_fill_support_only_replacement_does_not_reset_curve(scene):
    fb.execute(scene.backend, "catia_create_fill", args())
    def invalid_replace(curve, index):
        raise AssertionError("Unchanged curve must not be replaced")
    scene.rows[0].ReplaceBoundAtPosition = invalid_replace
    result = fb.execute(scene.backend, "catia_set_fill_boundaries", fill_replace(2, "B"))
    assert result.data["boundaries"][1]["support"] == "Support2"
