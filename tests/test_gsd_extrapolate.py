from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_extrapolate as gx
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_extrapolate_contracts import GSD_EXTRAPOLATE_MODELS, GSD_EXTRAPOLATE_MUTATIONS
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
    monkeypatch.setattr(gx, "dynamic", lambda obj: obj)
    monkeypatch.setattr(gx, "kind", lambda obj: obj.native_type)
    monkeypatch.setattr(gx, "get_scalar", getattr)
    monkeypatch.setattr(gx, "get_object", getattr)
    monkeypatch.setattr(gx, "put_object", setattr)
    monkeypatch.setattr(gx, "display", lambda obj: obj.DisplayName if obj is not None else None)
    monkeypatch.setattr(gx, "resolve", lambda backend, spec: (NS(DisplayName=spec["name"]), {"selector": spec}))
    shapes = Collection()
    geoset = NS(Name="Output", HybridShapes=shapes, AppendHybridShape=lambda obj: shapes.values.append(obj))

    def make(boundary, surface, length):
        feature = NS(
            Name="Auto",
            native_type="HybridShapeExtrapol",
            Boundary=boundary,
            ElemToExtrapol=surface,
            Length=NS(Value=length),
            LimitType=0,
        )
        feature.GetBoundary = lambda index: feature.Boundary
        feature.SetBoundary = lambda index, ref: setattr(feature, "Boundary", ref)
        feature.GetLength = lambda index: feature.Length
        feature.SetLengthD = lambda index, value: setattr(feature.Length, "Value", value)
        feature.GetNumberOfExtrapolations = lambda: 1
        return feature

    part = NS(
        HybridBodies=Collection(geoset),
        InWorkObject="old-tip",
        HybridShapeFactory=NS(AddNewExtrapolLength=make),
        UpdateObject=lambda obj: None,
        IsUpToDate=lambda obj: True,
        IsInactive=lambda obj: False,
        CreateReferenceFromObject=lambda obj: NS(DisplayName=obj.Name),
    )
    return NS(_active_part=lambda: part, current_sketch=None, _refresh=lambda: None)


def arguments() -> dict:
    return {
        "geoset_name": "Output",
        "name": "Feature",
        "boundary": {"kind": "publication", "name": "Boundary"},
        "surface": {"kind": "publication", "name": "Surface"},
        "length_mm": 5.0,
    }


@pytest.mark.parametrize("tool", sorted(GSD_EXTRAPOLATE_MODELS))
def test_extrapolate_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        GSD_EXTRAPOLATE_MODELS[tool].model_validate({"geoset_name": "Output", "name": "Feature", "raw_com": "Quit"})


def test_extrapolate_schema_is_explicitly_limited():
    with pytest.raises(ValidationError):
        GSD_EXTRAPOLATE_MODELS["catia_create_extrapolate"].model_validate({**arguments(), "length_mm": 0})
    with pytest.raises(ValidationError):
        GSD_EXTRAPOLATE_MODELS["catia_create_extrapolate"].model_validate({**arguments(), "mode": "until"})


@pytest.mark.parametrize("tool", sorted(GSD_EXTRAPOLATE_MUTATIONS))
def test_extrapolate_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": arguments(), "meta": {}})
    assert mock_service.call(tool, arguments()).error_code == "INVALID_ARGUMENT"


def test_create_read_replace_and_restore(backend):
    result = gx.execute(backend, "catia_create_extrapolate", arguments())
    assert result.data["boundary"] == "Boundary"
    assert result.data["surface"] == "Surface"
    assert result.data["length_mm"] == 5.0
    for length in [8.0, 5.0]:
        result = gx.execute(
            backend,
            "catia_set_extrapolate",
            {**arguments(), "boundary": {"kind": "publication", "name": "Boundary2"}, "length_mm": length},
        )
        assert result.data["boundary"] == "Boundary2"
        assert result.data["length_mm"] == length
    assert gx.execute(backend, "catia_get_extrapolate", {"geoset_name": "Output", "name": "Feature"}).data["surface"] == "Surface"
    with pytest.raises(PreMutationError):
        gx.execute(backend, "catia_create_extrapolate", arguments())


def test_wrong_type_and_unsupported_edit_rejected(backend):
    gx.execute(backend, "catia_create_extrapolate", arguments())
    feature = backend._active_part().HybridBodies.Item(1).HybridShapes.Item(1)
    feature.native_type = "HybridShapeBoundary"
    with pytest.raises(PreMutationError):
        gx.execute(backend, "catia_get_extrapolate", {"geoset_name": "Output", "name": "Feature"})
    feature.native_type = "HybridShapeExtrapol"
    feature.LimitType = 1
    with pytest.raises(PreMutationError):
        gx.execute(backend, "catia_set_extrapolate", arguments())


def test_partial_failure_preserves_checkpoint_and_restores_cursor(backend):
    part = backend._active_part()
    part.UpdateObject = lambda obj: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        gx.execute(backend, "catia_create_extrapolate", arguments())
    assert error.value.data["checkpoint"]["created_feature"] == "Feature"
    assert part.InWorkObject == "old-tip"
    assert part.HybridBodies.Item(1).HybridShapes.Count == 1
