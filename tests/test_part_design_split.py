from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import part_design_split
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.part_design_split_contracts import (
    PART_DESIGN_SPLIT_MODELS,
    PART_DESIGN_SPLIT_MUTATIONS,
)
from catia_agent_mcpv2.service import MUTATING_TOOLS


def input_args():
    return {
        "body_name": "PartBody",
        "name": "MidSplit",
        "cutting_element": {"kind": "origin_plane", "name": "xy"},
        "keep_positive_side": True,
    }


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_SPLIT_MODELS))
def test_split_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    payload = input_args() if not tool.startswith("catia_get_") else {
        "body_name": "PartBody", "name": "MidSplit"
    }
    with pytest.raises(ValidationError):
        PART_DESIGN_SPLIT_MODELS[tool].model_validate({**payload, "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_SPLIT_MUTATIONS))
def test_split_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


@pytest.mark.parametrize(("side", "expected"), [(1, True), (0, False)])
def test_split_definition_reads_r31_members(monkeypatch, side, expected):
    feature = NS(Surface="Plane.1", SplittingSide=side)
    monkeypatch.setattr(part_design_split, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(part_design_split, "get_scalar", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(part_design_split, "display", str)
    assert part_design_split.definition(feature) == {
        "cutting_element": "Plane.1",
        "keep_positive_side": expected,
    }
