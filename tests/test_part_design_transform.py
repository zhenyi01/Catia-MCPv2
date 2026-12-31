from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import part_design_transform
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.part_design_transform_contracts import (
    PART_DESIGN_TRANSFORM_MODELS,
    PART_DESIGN_TRANSFORM_MUTATIONS,
)
from catia_agent_mcpv2.service import MUTATING_TOOLS


def scaling_args():
    return {
        "body_name": "PartBody",
        "name": "BodyScaling",
        "reference": {"kind": "origin_plane", "name": "xy"},
        "factor": 2.0,
    }


def affinity_args():
    return {
        "body_name": "PartBody",
        "name": "BodyAffinity",
        "x_ratio": 1.5,
        "y_ratio": 2.0,
        "z_ratio": 0.5,
    }


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_TRANSFORM_MODELS))
def test_transform_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    payload = {"body_name": "PartBody", "name": "BodyTransform"}
    if not tool.startswith("catia_get_"):
        payload = scaling_args() if tool.endswith("scaling") else affinity_args()
    with pytest.raises(ValidationError):
        PART_DESIGN_TRANSFORM_MODELS[tool].model_validate({**payload, "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_TRANSFORM_MUTATIONS))
def test_transform_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


@pytest.mark.parametrize("field", ["factor", "x_ratio", "y_ratio", "z_ratio"])
def test_transform_rejects_non_positive_ratios(field):
    payload = scaling_args() if field == "factor" else affinity_args()
    payload[field] = 0.0
    model = PART_DESIGN_TRANSFORM_MODELS[
        "catia_create_part_scaling" if field == "factor" else "catia_create_part_affinity"
    ]
    with pytest.raises(ValidationError):
        model.model_validate(payload)


def test_scaling_definition_reads_r31_members(monkeypatch):
    feature = NS(Factor=NS(Value=2.5), ScalingReference="xy plane")
    monkeypatch.setattr(part_design_transform, "dynamic", lambda obj: obj)
    monkeypatch.setattr(part_design_transform, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(part_design_transform, "display", str)
    assert part_design_transform.scaling_definition(feature) == {
        "reference": "xy plane",
        "factor": 2.5,
    }


def test_affinity_definition_reads_underlying_hybrid_shape(monkeypatch):
    hybrid = NS(
        XRatios=NS(Value=1.2),
        YRatios=NS(Value=2.0),
        ZRatios=NS(Value=0.5),
        VolumeResult=False,
    )
    monkeypatch.setattr(part_design_transform, "dynamic", lambda obj: obj)
    assert part_design_transform.affinity_definition(NS(HybridShape=hybrid)) == {
        "x_ratio": 1.2,
        "y_ratio": 2.0,
        "z_ratio": 0.5,
        "volume_result": False,
    }


@pytest.mark.parametrize(
    ("description", "power"),
    [
        ({"selector": {"kind": "origin_plane"}, "type": "AnyObject"}, 1),
        ({"selector": {"kind": "path"}, "type": "HybridShapePointCoord"}, 3),
    ],
)
def test_scaling_volume_power_is_reference_type_specific(description, power):
    assert part_design_transform.scaling_volume_power(description) == power


def test_scaling_rejects_unverified_reference_type():
    with pytest.raises(part_design_transform.PreMutationError):
        part_design_transform.scaling_volume_power({"selector": {"kind": "path"}, "type": "Line"})
