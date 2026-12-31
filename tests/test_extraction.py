from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import extraction as ex
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.extraction_contracts import EXTRACTION_MODELS, EXTRACTION_MUTATIONS
from catia_agent_mcpv2.service import MUTATING_TOOLS


class Collection:
    def __init__(self, *values):
        self.values = list(values)

    @property
    def Count(self):
        return len(self.values)

    def Item(self, index):
        return self.values[index - 1]


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(ex, "dynamic", lambda obj: obj)
    monkeypatch.setattr(ex, "kind", lambda obj: obj.native_type)
    monkeypatch.setattr(ex, "get_scalar", getattr)
    monkeypatch.setattr(ex, "put_scalar", setattr)
    monkeypatch.setattr(ex, "get_object", getattr)
    monkeypatch.setattr(ex, "put_object", setattr)
    monkeypatch.setattr(ex, "display", lambda obj: obj.DisplayName if obj is not None else None)
    monkeypatch.setattr(ex, "resolve", lambda backend, spec: (NS(DisplayName=spec["name"]), {"selector": spec}))
    shapes = Collection()
    geoset = NS(Name="Output", HybridShapes=shapes, AppendHybridShape=lambda obj: shapes.values.append(obj))
    def make(ref, extract):
        return NS(Name="Auto", native_type="HybridShapeExtract" if extract else "HybridShapeBoundary",
                  Elem=ref, InitialElement=ref, PropagationType=3, Propagation=4, ComplementaryExtract=False, IsFederated=False,
                  **dict.fromkeys(ex.ACTIVITIES, False))
    part = NS(HybridBodies=Collection(geoset), InWorkObject="old-tip",
              HybridShapeFactory=NS(AddNewExtract=lambda ref: make(ref, True), AddNewBoundaryOfSurface=lambda ref: make(ref, False)),
              UpdateObject=lambda obj: None, IsUpToDate=lambda obj: True, IsInactive=lambda obj: False,
              CreateReferenceFromObject=lambda obj: NS(DisplayName=obj.Name))
    return NS(_active_part=lambda: part, current_sketch=None, _refresh=lambda: None)


def arguments(extract=True):
    return {"geoset_name": "Output", "name": "Feature", "element" if extract else "surface": {"kind": "publication", "name": "Input"}}


@pytest.mark.parametrize("tool", sorted(EXTRACTION_MODELS))
def test_only_new_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        EXTRACTION_MODELS[tool].model_validate({"geoset_name": "Output", "name": "Feature", "raw_com": "Quit"})


def test_propagation_and_mode_are_explicitly_limited():
    with pytest.raises(ValidationError):
        EXTRACTION_MODELS["catia_create_extract"].model_validate({**arguments(), "propagation": "tangent"})
    with pytest.raises(ValidationError):
        EXTRACTION_MODELS["catia_create_boundary"].model_validate({**arguments(False), "mode": "seeded"})


@pytest.mark.parametrize("tool", sorted(EXTRACTION_MUTATIONS))
def test_new_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": arguments(tool.endswith("extract")), "meta": {}})
    assert mock_service.call(tool, arguments(tool.endswith("extract"))).error_code == "INVALID_ARGUMENT"


@pytest.mark.parametrize("suffix", ["extract", "boundary"])
def test_create_read_replace_and_restore(backend, suffix):
    args = arguments(suffix == "extract")
    key = "element" if suffix == "extract" else "surface"
    result = ex.execute(backend, "catia_create_" + suffix, args)
    assert result.data[key] == "Input"
    for name in ["Replacement", "Input"]:
        result = ex.execute(backend, "catia_set_" + suffix, {**args, key: {"kind": "publication", "name": name}})
        assert result.data[key] == name
    assert ex.execute(backend, "catia_get_" + suffix, {"geoset_name": "Output", "name": "Feature"}).data[key] == "Input"
    with pytest.raises(PreMutationError):
        ex.execute(backend, "catia_create_" + suffix, args)


def test_wrong_type_and_unsupported_edit_rejected(backend):
    ex.execute(backend, "catia_create_extract", arguments())
    with pytest.raises(PreMutationError):
        ex.execute(backend, "catia_set_boundary", arguments(False))
    feature = backend._active_part().HybridBodies.Item(1).HybridShapes.Item(1)
    feature.PropagationType = 2
    with pytest.raises(PreMutationError):
        ex.execute(backend, "catia_set_extract", arguments())
    assert feature.Elem.DisplayName == "Input"


def test_partial_failure_preserves_checkpoint_and_restores_cursor(backend):
    part = backend._active_part()
    part.UpdateObject = lambda obj: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        ex.execute(backend, "catia_create_extract", arguments())
    assert error.value.data["checkpoint"]["created_feature"] == "Feature"
    assert part.InWorkObject == "old-tip"
    assert part.HybridBodies.Item(1).HybridShapes.Count == 1
