from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_transform
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_transform_contracts import GSD_TRANSFORM_MODELS, GSD_TRANSFORM_MUTATIONS
from catia_agent_mcpv2.service import MUTATING_TOOLS


def ref(name):
    return {"kind": "publication", "name": name}


def base(operation):
    return {"geoset_name": "Transforms", "name": operation.title(), "element": ref("Input"),
            "operation": operation}


def test_gsd_transform_schema_is_closed_and_registered():
    model = GSD_TRANSFORM_MODELS["catia_gsd_transform"]
    assert CoreCommandName.GSD_TRANSFORM.value in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        model.model_validate({**base("translate"), "vector_mm": [1, 0, 0], "raw_com": "Quit"})


@pytest.mark.parametrize(
    ("operation", "extra"),
    [
        ("translate", {"vector_mm": [10, 0, 0]}),
        ("rotate", {"reference": ref("Axis"), "value": 90}),
        ("symmetry", {"reference": ref("Plane")}),
        ("scale", {"reference": ref("Center"), "value": 2}),
    ],
)
def test_gsd_transform_accepts_only_operation_specific_arguments(operation, extra):
    model = GSD_TRANSFORM_MODELS["catia_gsd_transform"]
    assert model.model_validate({**base(operation), **extra}).operation == operation
    with pytest.raises(ValidationError):
        model.model_validate({**base(operation), **extra, "vector_mm": [0, 0, 0]})


def test_gsd_transform_requires_mutation_context(mock_service):
    tool = "catia_gsd_transform"
    assert tool in GSD_TRANSFORM_MUTATIONS
    assert tool in MUTATING_TOOLS and CoreCommandName.GSD_TRANSFORM in MUTATING_CORE_COMMANDS
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


@pytest.mark.parametrize(
    ("operation", "feature", "expected"),
    [
        (
            "translate",
            NS(ElemToTranslate="Input", Distance=NS(Value=10.0), VectorType=0,
               CoordXValue=1.0, CoordYValue=0.0, CoordZValue=0.0),
            {"element": "Input", "distance_mm": 10.0, "vector_type": 0,
             "direction_components": [1.0, 0.0, 0.0]},
        ),
        (
            "rotate",
            NS(ElemToRotate="Input", Axis="Axis", Angle=NS(Value=90.0)),
            {"element": "Input", "reference": "Axis", "angle_deg": 90.0},
        ),
        (
            "symmetry",
            NS(ElemToSymmetry="Input", Reference="Plane"),
            {"element": "Input", "reference": "Plane"},
        ),
        (
            "scale",
            NS(ElemToScale="Input", Center="Center", Ratio=NS(Value=2.0)),
            {"element": "Input", "reference": "Center", "ratio": 2.0},
        ),
    ],
)
def test_native_definition_maps_r31_members(monkeypatch, operation, feature, expected):
    monkeypatch.setattr(gsd_transform, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(gsd_transform, "get_scalar", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(gsd_transform, "display", str)
    assert gsd_transform._native_definition(feature, operation) == expected
