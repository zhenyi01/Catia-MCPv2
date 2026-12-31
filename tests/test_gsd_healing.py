from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_healing as gh
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_healing_contracts import GSD_HEALING_MODELS, GSD_HEALING_MUTATIONS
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
    monkeypatch.setattr(gh, "display", lambda obj: obj.DisplayName if obj is not None else None)
    monkeypatch.setattr(gh, "resolve", lambda backend, spec: (NS(DisplayName=spec["name"]), {"selector": spec}))
    shapes = Collection()
    geoset = NS(Name="Output", HybridShapes=shapes, AppendHybridShape=lambda obj: shapes.values.append(obj))

    def make(body):
        feature = NS(
            Name="Auto",
            native_type="HybridShapeHealing",
            BodyToHeal=body,
            NoOfBodiesToHeal=1,
            NoOfElementsToFreeze=0,
            NoOfEdgesToKeepSharp=0,
            Continuity=0,
            CanonicFreeMode=0,
            MergingDistance=NS(Value=0.001),
            DistanceObjective=NS(Value=0.001),
            TangencyAngle=NS(Value=0.008726646259971648),
        )
        feature.GetBodyToHeal = lambda index: feature.BodyToHeal
        feature.ReplaceToHealElement = lambda index, ref: setattr(feature, "BodyToHeal", ref)
        feature.SetMergingDistance = lambda value: setattr(feature.MergingDistance, "Value", value)
        feature.SetDistanceObjective = lambda value: setattr(feature.DistanceObjective, "Value", value)
        feature.SetTangencyAngle = lambda value: setattr(feature.TangencyAngle, "Value", value)
        return feature

    part = NS(
        HybridBodies=Collection(geoset),
        InWorkObject="old-tip",
        HybridShapeFactory=NS(AddNewHealing=make),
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
        "body_to_heal": {"kind": "publication", "name": "Surface"},
        "merging_distance_mm": 0.01,
        "distance_objective_mm": 0.02,
        "tangency_angle_deg": 1.5,
    }


@pytest.mark.parametrize("tool", sorted(GSD_HEALING_MODELS))
def test_healing_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        GSD_HEALING_MODELS[tool].model_validate({"geoset_name": "Output", "name": "Feature", "raw_com": "Quit"})


def test_healing_schema_rejects_out_of_scope_values():
    with pytest.raises(ValidationError):
        GSD_HEALING_MODELS["catia_create_healing"].model_validate({**arguments(), "merging_distance_mm": 0})
    with pytest.raises(ValidationError):
        GSD_HEALING_MODELS["catia_create_healing"].model_validate({**arguments(), "tangency_angle_deg": 181})


@pytest.mark.parametrize("tool", sorted(GSD_HEALING_MUTATIONS))
def test_healing_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": arguments(), "meta": {}})
    assert mock_service.call(tool, arguments()).error_code == "INVALID_ARGUMENT"


def test_create_read_replace_and_restore(backend):
    result = gh.execute(backend, "catia_create_healing", arguments())
    assert result.data["body_to_heal"] == "Surface"
    assert result.data["bodies_to_heal_count"] == 1
    assert result.data["tangency_angle_deg"] == pytest.approx(1.5)
    for target in ["Replacement", "Surface"]:
        result = gh.execute(
            backend,
            "catia_set_healing",
            {**arguments(), "body_to_heal": {"kind": "publication", "name": target}, "tangency_angle_deg": 2.0},
        )
        assert result.data["body_to_heal"] == target
        assert result.data["tangency_angle_deg"] == pytest.approx(2.0)
    assert gh.execute(backend, "catia_get_healing", {"geoset_name": "Output", "name": "Feature"}).data["body_to_heal"] == "Surface"
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_create_healing", arguments())


def test_wrong_type_and_unsupported_edit_rejected(backend):
    gh.execute(backend, "catia_create_healing", arguments())
    feature = backend._active_part().HybridBodies.Item(1).HybridShapes.Item(1)
    feature.native_type = "HybridShapeExtrapol"
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_get_healing", {"geoset_name": "Output", "name": "Feature"})
    feature.native_type = "HybridShapeHealing"
    feature.NoOfBodiesToHeal = 2
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_set_healing", arguments())
    feature.NoOfBodiesToHeal = 1
    feature.NoOfElementsToFreeze = 1
    with pytest.raises(PreMutationError):
        gh.execute(backend, "catia_set_healing", arguments())


def test_partial_failure_preserves_checkpoint_and_restores_cursor(backend):
    part = backend._active_part()
    part.UpdateObject = lambda obj: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        gh.execute(backend, "catia_create_healing", arguments())
    assert error.value.data["checkpoint"]["created_feature"] == "Feature"
    assert part.InWorkObject == "old-tip"
    assert part.HybridBodies.Item(1).HybridShapes.Count == 1
