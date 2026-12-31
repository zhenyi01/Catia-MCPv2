from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import part_design_thread
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.part_design_thread_contracts import (
    PART_DESIGN_THREAD_MODELS,
    PART_DESIGN_THREAD_MUTATIONS,
)
from catia_agent_mcpv2.service import MUTATING_TOOLS


def create_args():
    return {
        "body_name": "PartBody",
        "name": "Thread.1",
        "lateral_face": "Selection_RSur:cylinder",
        "limit_face": "Selection_RSur:top",
        "diameter_mm": 20.0,
        "pitch_mm": 2.0,
        "depth_mm": 15.0,
        "handedness": "right",
    }


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_THREAD_MODELS))
def test_thread_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    if tool == "catia_create_thread":
        payload = create_args()
    elif tool == "catia_set_thread":
        payload = {"body_name": "PartBody", "name": "Thread.1", "diameter_mm": 20.0, "pitch_mm": 1.5, "depth_mm": 18.0}
    else:
        payload = {"body_name": "PartBody", "name": "Thread.1"}
    with pytest.raises(ValidationError):
        PART_DESIGN_THREAD_MODELS[tool].model_validate({**payload, "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_THREAD_MUTATIONS))
def test_thread_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_thread_definition_reads_r31_members(monkeypatch):
    feature = NS(
        LateralFaceElement="Cylinder",
        LimitFaceElement="Top",
        Diameter=20.0,
        Pitch=2.0,
        Depth=15.0,
        Side=0,
    )
    monkeypatch.setattr(part_design_thread, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(part_design_thread, "display", str)
    assert part_design_thread.definition(feature) == {
        "lateral_face": "Cylinder",
        "limit_face": "Top",
        "diameter_mm": 20.0,
        "pitch_mm": 2.0,
        "depth_mm": 15.0,
        "side": 0,
    }
