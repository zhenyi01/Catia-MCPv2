import math
from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_helix as gh
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_helix_contracts import GSD_HELIX_MODELS, GSD_HELIX_MUTATIONS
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
    monkeypatch.setattr(gh, "dynamic", lambda obj: obj)
    monkeypatch.setattr(gh, "kind", lambda obj: obj.native_type)
    monkeypatch.setattr(gh, "get_scalar", getattr)
    monkeypatch.setattr(gh, "get_object", getattr)
    monkeypatch.setattr(gh, "put_object", setattr)
    monkeypatch.setattr(gh, "display", lambda obj: obj.DisplayName if obj is not None else None)
    monkeypatch.setattr(gh, "resolve", lambda backend, spec: (NS(DisplayName=spec["name"]), {"selector": spec}))
    shapes = Collection()
    geoset = NS(Name="Output", HybridShapes=shapes, AppendHybridShape=lambda obj: shapes.values.append(obj))

    def make(axis, invert, point, pitch, height, clockwise, start, taper, outward):
        feature = NS(
            Name="Auto", native_type="HybridShapeHelix", Axis=axis, InvertAxis=invert,
            StartingPoint=point, Pitch=NS(Value=pitch), Height=NS(Value=height),
            RevolNumber=NS(Value=height / pitch), ClockwiseRevolution=clockwise,
            StartingAngle=NS(Value=start), TaperAngle=NS(Value=taper),
            TaperOutward=outward, PitchLawType=0,
        )
        feature.SetPitch = lambda value: setattr(feature.Pitch, "Value", value)
        feature.SetHeight = lambda value: (
            setattr(feature.Height, "Value", value),
            setattr(feature.RevolNumber, "Value", value / feature.Pitch.Value),
        )
        feature.SetStartingAngle = lambda value: setattr(feature.StartingAngle, "Value", value)
        feature.SetTaperAngle = lambda value: setattr(feature.TaperAngle, "Value", value)
        return feature

    part = NS(
        HybridBodies=Collection(geoset), InWorkObject="old-tip",
        HybridShapeFactory=NS(AddNewHelix=make), UpdateObject=lambda obj: None,
        IsUpToDate=lambda obj: True, IsInactive=lambda obj: False,
    )
    return NS(_active_part=lambda: part, current_sketch=None, _refresh=lambda: None)


def arguments() -> dict:
    return {
        "geoset_name": "Output", "name": "Helix.1",
        "axis": {"kind": "publication", "name": "Axis"},
        "starting_point": {"kind": "publication", "name": "Start"},
        "pitch_mm": 5.0, "height_mm": 20.0, "clockwise": True,
        "starting_angle_deg": 30.0,
    }


@pytest.mark.parametrize("tool", sorted(GSD_HELIX_MODELS))
def test_helix_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        GSD_HELIX_MODELS[tool].model_validate({"geoset_name": "Output", "name": "H", "raw_com": "Quit"})


def test_helix_schema_rejects_unvalidated_modes():
    with pytest.raises(ValidationError):
        GSD_HELIX_MODELS["catia_create_helix"].model_validate({**arguments(), "pitch_mode": "law"})
    with pytest.raises(ValidationError):
        GSD_HELIX_MODELS["catia_create_helix"].model_validate({**arguments(), "taper_angle_deg": 2})


@pytest.mark.parametrize("tool", sorted(GSD_HELIX_MUTATIONS))
def test_helix_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": arguments(), "meta": {}})
    assert mock_service.call(tool, arguments()).error_code == "INVALID_ARGUMENT"


def test_create_get_set_and_restore(backend):
    created = gh.execute(backend, "catia_create_helix", arguments())
    assert created.data["pitch_mm"] == 5.0
    assert created.data["revolution_count"] == 4.0
    assert math.isclose(created.data["starting_angle_deg"], 30.0)
    changed = gh.execute(backend, "catia_set_helix", {**arguments(), "pitch_mm": 4.0, "height_mm": 24.0})
    assert changed.data["pitch_mm"] == 4.0
    assert changed.data["height_mm"] == 24.0
    read = gh.execute(backend, "catia_get_helix", {"geoset_name": "Output", "name": "Helix.1"})
    assert read.data["clockwise"] is True
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_create_helix", arguments())


def test_wrong_type_and_variable_pitch_rejected(backend):
    gh.execute(backend, "catia_create_helix", arguments())
    feature = backend._active_part().HybridBodies.Item(1).HybridShapes.Item(1)
    feature.native_type = "HybridShapeLineExplicit"
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_get_helix", {"geoset_name": "Output", "name": "Helix.1"})
    feature.native_type = "HybridShapeHelix"
    feature.PitchLawType = 1
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_set_helix", arguments())


def test_partial_failure_preserves_feature_and_checkpoint(backend):
    part = backend._active_part()
    part.UpdateObject = lambda obj: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        gh.execute(backend, "catia_create_helix", arguments())
    assert error.value.data["checkpoint"]["created_feature"] == "Helix.1"
    assert part.InWorkObject == "old-tip"
    assert part.HybridBodies.Item(1).HybridShapes.Count == 1
