from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import part_design_hole
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.part_design_hole_contracts import (
    PART_DESIGN_HOLE_MODELS,
    PART_DESIGN_HOLE_MUTATIONS,
)
from catia_agent_mcpv2.service import MUTATING_TOOLS


def create_args():
    return {
        "body_name": "PartBody",
        "name": "FaceHole",
        "support_face": "Selection_RSur:top",
        "center_mm": (20.0, 15.0, 20.0),
        "diameter_mm": 10.0,
        "depth_mm": 10.0,
        "mode": "simple_blind",
    }


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_HOLE_MODELS))
def test_hole_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    if tool == "catia_create_hole_on_face":
        payload = create_args()
    elif tool == "catia_set_hole_on_face":
        payload = {"body_name": "PartBody", "name": "FaceHole", "diameter_mm": 8.0, "depth_mm": 15.0}
    else:
        payload = {"body_name": "PartBody", "name": "FaceHole"}
    with pytest.raises(ValidationError):
        PART_DESIGN_HOLE_MODELS[tool].model_validate({**payload, "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_HOLE_MUTATIONS))
def test_hole_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


@pytest.mark.parametrize("field", ["diameter_mm", "depth_mm"])
def test_hole_rejects_non_positive_dimensions(field):
    payload = create_args()
    payload[field] = 0.0
    with pytest.raises(ValidationError):
        PART_DESIGN_HOLE_MODELS["catia_create_hole_on_face"].model_validate(payload)


def test_hole_definition_reads_r31_members(monkeypatch):
    feature = NS(
        Diameter=NS(Value=10.0),
        BottomLimit=NS(Dimension=NS(Value=12.0)),
        Type=0,
        BottomType=0,
        ThreadingMode=0,
    )
    monkeypatch.setattr(part_design_hole, "dynamic", lambda obj: obj)
    monkeypatch.setattr(part_design_hole, "array_output", lambda obj, member, count: [1.0, 2.0, 3.0])
    assert part_design_hole.definition(feature) == {
        "center_mm": [1.0, 2.0, 3.0],
        "diameter_mm": 10.0,
        "depth_mm": 12.0,
        "hole_type": 0,
        "bottom_type": 0,
        "threading_mode": 0,
    }
