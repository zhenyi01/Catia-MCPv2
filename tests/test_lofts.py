"""Loft contract and native adapter regression; doubles never certify geometry."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import lofts
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.loft_contracts import (
    LOFT_MUTATIONS,
    CreateLoft,
    GetLoft,
    LoftSection,
    LoftSettings,
    SetLoft,
)


def ref(name):
    return {"kind": "path", "path": [{"collection": "HybridShapes", "name": name}]}


def args():
    return CreateLoft.model_validate({"geoset_name": "Surfaces", "name": "Loft", "sections": [
        {"curve": ref("A"), "orientation": 1}, {"curve": ref("B"), "orientation": -1}]}).model_dump()


@pytest.mark.parametrize("changes", [
    {"orientation": 0}, {"orientation": 2}, {"closed": True},
    {"closing_point": ref("P")}, {"orientation": 1, "arbitrary": True},
])
def test_section_rejects_ambiguous_orientation_and_closing_point(changes):
    with pytest.raises(ValidationError):
        LoftSection.model_validate({"curve": ref("A"), "orientation": 1, **changes})


@pytest.mark.parametrize("changes", [{"coupling": "auto"}, {"canonical_detection": 3}, {"context": 1}, {"smooth_angle": 3}])
def test_unverified_settings_not_exposed(changes):
    with pytest.raises(ValidationError):
        LoftSettings.model_validate(changes)


def test_duplicate_sections_guides_and_indices_rejected():
    data = args()
    with pytest.raises(ValidationError):
        CreateLoft.model_validate({**data, "sections": [data["sections"][0]] * 2})
    with pytest.raises(ValidationError):
        CreateLoft.model_validate({**data, "guides": [{"curve": ref("G")}] * 2})
    with pytest.raises(ValidationError):
        GetLoft(geoset_name="G", name="L", section_indices=[1, 1])
    with pytest.raises(ValidationError):
        GetLoft(geoset_name="G", name="L", section_indices=[0])
    with pytest.raises(ValidationError):
        SetLoft(geoset_name="G", name="L", settings={}, orientations=[{"index": 1, "curve": ref("A"), "orientation": 1}] * 2)


@pytest.mark.parametrize("tool", sorted(LOFT_MUTATIONS))
def test_loft_requires_explicit_context(mock_service, tool):
    result = mock_service.call(tool, {}, {"request_id": "loft-no-context", "document_id": "active"})
    assert result.error_code == ErrorCode.INVALID_ARGUMENT


def test_mock_cannot_return_success_for_loft(mock_service):
    result = mock_service.call("catia_create_loft", args(), {"request_id": "mock-loft-test", "document_id": "P", "expected_state_version": 0})
    assert result.error_code == ErrorCode.UNSUPPORTED_CAPABILITY and result.state_version == 0


@pytest.fixture
def scene(monkeypatch):
    class Collection:
        def __init__(self, rows):
            self.rows = rows
        @property
        def Count(self):
            return len(self.rows)
        def Item(self, index):
            return self.rows[index - 1]
    class Loft:
        Name = "Loft"
        def __init__(self):
            self.values = {"Context": 0, "SectionCoupling": 1, "CanonicalDetection": 0}
            self.sections, self.guides = [], []
            self.spine, self.start, self.end = None, None, None
        def AddSectionToLoft(self, curve, orientation, point):
            self.sections.append((curve, orientation, point))
        def AddGuide(self, curve):
            self.guides.append((curve, None))
        def AddGuideWithTangent(self, curve, tangent):
            self.guides.append((curve, tangent))
        def GetNbOfGuides(self):
            return len(self.guides)
        def SetSpine(self, curve):
            self.spine = curve
        def SetStartSectionTangent(self, curve):
            self.start = curve
        def SetEndSectionTangent(self, curve):
            self.end = curve
        def ModifySectionOrient(self, curve, orientation):
            self.sections = [(c, orientation if c == curve else o, p) for c, o, p in self.sections]
    f = Loft()
    rows, calls = [], []
    g = SimpleNamespace(Name="Surfaces", HybridShapes=Collection(rows), AppendHybridShape=rows.append)
    tip = object()
    def create():
        calls.append("create")
        return f
    p = SimpleNamespace(HybridBodies=Collection([g]), HybridShapeFactory=SimpleNamespace(AddNewLoft=create),
                        InWorkObject=tip, UpdateObject=lambda f: calls.append("update"),
                        IsUpToDate=lambda f: True, IsInactive=lambda f: False)
    b = SimpleNamespace(_active_part=lambda: p, current_sketch=None, _refresh=lambda: None)
    monkeypatch.setattr(lofts, "dynamic", lambda obj: obj)
    monkeypatch.setattr(lofts, "kind", lambda obj: "HybridShapeLoft")
    monkeypatch.setattr(lofts, "resolve", lambda b, r: (r["path"][-1]["name"], {}))
    monkeypatch.setattr(lofts, "display", lambda r: r)
    monkeypatch.setattr(lofts, "put_scalar", lambda f, k, v: f.values.update({k: v}))
    monkeypatch.setattr(lofts, "get_scalar", lambda f, k: f.values[k])
    def outputs(f, member, sig, *values):
        if member == "GetSectionFromLoft":
            return f.sections[values[0] - 1]
        if member == "GetGuide":
            return f.guides[values[0] - 1]
        if member == "GetSpine":
            return (1 if f.spine else 2, f.spine)
        if member == "GetStartAndEndSectionTangent":
            return (f.start, f.end)
        raise AssertionError(member)
    monkeypatch.setattr(lofts, "outputs", outputs)
    return SimpleNamespace(feature=f, part=p, backend=b, rows=rows, tip=tip, calls=calls)


def test_create_explicit_inputs_and_modify_orientation(scene):
    data = {**args(), "guides": [{"curve": ref("G"), "tangent_surface": ref("T")}],
            "spine": ref("S"), "start_tangent": ref("ST"), "end_tangent": ref("ET")}
    result = lofts.execute(scene.backend, "catia_create_loft", data)
    assert result.data["sections"][1]["orientation"] == -1
    assert result.data["guides"] == [{"curve": "G", "tangent_surface": "T"}]
    assert result.data["spine"] == {"type": 1, "curve": "S"}
    assert (result.data["start_tangent"], result.data["end_tangent"]) == ("ST", "ET")
    assert scene.part.InWorkObject is scene.feature
    modified = lofts.execute(scene.backend, "catia_set_loft_settings", {"name": "Loft", "geoset_name": "Surfaces",
        "settings": {"coupling": "vertices", "canonical_detection": 1},
        "orientations": [{"index": 2, "curve": ref("B"), "orientation": 1}]})
    assert modified.data["sections"][0]["orientation"] == 1
    assert modified.data["checkpoint"]["previous_definition"]["sections"][0]["orientation"] == -1


def test_wrong_section_identity_is_preflight_failure(scene):
    lofts.execute(scene.backend, "catia_create_loft", args())
    before = len(scene.calls)
    with pytest.raises(PreMutationError, match="index"):
        lofts.execute(scene.backend, "catia_set_loft_settings", {"name": "Loft", "geoset_name": "Surfaces",
            "settings": {"coupling": "ratio", "canonical_detection": 0},
            "orientations": [{"index": 2, "curve": ref("A"), "orientation": 1}]})
    assert len(scene.calls) == before


@pytest.mark.parametrize("explicit", [False, True])
def test_unavailable_spine_getter_is_disclosed_and_cannot_verify_explicit_spine(scene, monkeypatch, explicit):
    import pywintypes
    original = lofts.outputs
    def getter(f, member, signature, *values):
        if member == "GetSpine":
            raise pywintypes.com_error(-2147024809, "native getter unavailable", None, None)
        return original(f, member, signature, *values)
    monkeypatch.setattr(lofts, "outputs", getter)
    data = args()
    if explicit:
        data["spine"] = ref("S")
        with pytest.raises(PartialMutationError):
            lofts.execute(scene.backend, "catia_create_loft", data)
    else:
        result = lofts.execute(scene.backend, "catia_create_loft", data)
        assert result.data["spine"]["readback"] == "unavailable"
        assert result.data["spine"]["type"] is None


def test_invalid_native_section_index_does_not_mutate(scene):
    lofts.execute(scene.backend, "catia_create_loft", args())
    before = len(scene.calls)
    with pytest.raises(PreMutationError):
        lofts.execute(scene.backend, "catia_set_loft_settings", {"name": "Loft", "geoset_name": "Surfaces",
            "settings": {"coupling": "ratio", "canonical_detection": 0},
            "orientations": [{"index": 99, "curve": ref("A"), "orientation": 1}]})
    assert len(scene.calls) == before


@pytest.mark.parametrize("failure", ["setter", "update", "post_update", "orientation", "inactive", "guide"])
def test_partial_failures_never_report_success_and_keep_checkpoint(scene, monkeypatch, failure):
    if failure == "setter":
        def put(*args):
            raise RuntimeError("setter failed")
        monkeypatch.setattr(lofts, "put_scalar", put)
    elif failure == "update":
        def update(f):
            raise RuntimeError("update failed")
        scene.part.UpdateObject = update
    elif failure == "post_update":
        scene.part.UpdateObject = lambda f: f.values.update(Context=1)
    elif failure == "orientation":
        scene.part.UpdateObject = lambda f: f.sections.__setitem__(0, ("A", -1, None))
    elif failure == "inactive":
        scene.part.IsInactive = lambda f: True
    elif failure == "guide":
        scene.part.UpdateObject = lambda f: f.guides.append(("Unexpected", None))
    with pytest.raises(PartialMutationError) as error:
        lofts.execute(scene.backend, "catia_create_loft", args())
    assert error.value.data["checkpoint"]["created_feature"] == "Loft"
    assert not error.value.data["retry_allowed"] and scene.rows == [scene.feature]
    assert scene.part.InWorkObject is scene.tip
