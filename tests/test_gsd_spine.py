from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_spine as spine
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_spine_contracts import GSD_SPINE_MODELS, GSD_SPINE_MUTATIONS
from catia_agent_mcpv2.service import MUTATING_TOOLS


def ref(name):
    return {"kind": "publication", "name": name}


@pytest.mark.parametrize("tool", sorted(GSD_SPINE_MODELS))
def test_spine_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        GSD_SPINE_MODELS[tool].model_validate({"raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(GSD_SPINE_MUTATIONS))
def test_spine_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_spine_requires_two_unique_sections():
    model = GSD_SPINE_MODELS["catia_create_spine"]
    with pytest.raises(ValidationError):
        model.model_validate({"geoset_name": "G", "name": "S", "sections": [ref("A")]})
    with pytest.raises(ValidationError):
        model.model_validate({"geoset_name": "G", "name": "S", "sections": [ref("A"), ref("A")]})


def test_spine_definition_reads_bounded_native_references(monkeypatch):
    feature = NS(
        GetNumberOfSections=lambda: 2,
        GetNumberOfGuides=lambda: 1,
        StartPoint="P0",
        Orientation=-1,
    )
    monkeypatch.setattr(spine, "_out_reference", lambda _feature, member, index: f"{member}.{index}")
    monkeypatch.setattr(spine, "display", lambda value: value)
    data = spine.definition(feature)
    assert data == {
        "sections": ["GetSection.1", "GetSection.2"],
        "guides": ["GetGuide.1"],
        "section_count": 2,
        "guide_count": 1,
        "start_point": "P0",
        "orientation": -1,
    }
