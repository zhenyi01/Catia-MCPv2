from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_connect
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_connect_contracts import GSD_CONNECT_MODELS, GSD_CONNECT_MUTATIONS
from catia_agent_mcpv2.service import MUTATING_TOOLS


def ref(name):
    return {"kind": "publication", "name": name}


def arguments():
    return {
        "geoset_name": "Wireframe",
        "name": "Connector",
        "curve_1": ref("Curve1"),
        "point_1": ref("Point1"),
        "curve_2": ref("Curve2"),
        "point_2": ref("Point2"),
        "continuity_1": "g1",
        "continuity_2": "g2",
        "tension_1": 1.5,
        "tension_2": 2.0,
        "orientation_1": 1,
        "orientation_2": -1,
        "trim": False,
    }


@pytest.mark.parametrize("tool", sorted(GSD_CONNECT_MODELS))
def test_connect_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    payload = arguments() if not tool.startswith("catia_get_") else {
        "geoset_name": "Wireframe", "name": "Connector"
    }
    with pytest.raises(ValidationError):
        GSD_CONNECT_MODELS[tool].model_validate({**payload, "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(GSD_CONNECT_MUTATIONS))
def test_connect_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


@pytest.mark.parametrize(
    ("field", "value"),
    [("continuity_1", "g3"), ("orientation_2", 0), ("tension_1", 0), ("tension_2", -1)],
)
def test_connect_rejects_unsupported_modes(field, value):
    with pytest.raises(ValidationError):
        GSD_CONNECT_MODELS["catia_create_connect_curve"].model_validate(
            {**arguments(), field: value}
        )


def test_connect_definition_reads_r31_members(monkeypatch):
    feature = NS(
        FirstCurve="Curve1",
        FirstPoint="Point1",
        SecondCurve="Curve2",
        SecondPoint="Point2",
        FirstContinuity=1,
        SecondContinuity=2,
        FirstTension=NS(Value=1.5),
        SecondTension=NS(Value=2.0),
        FirstOrientation=1,
        SecondOrientation=-1,
        Trim=False,
    )
    monkeypatch.setattr(gsd_connect, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(gsd_connect, "get_scalar", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(gsd_connect, "display", str)
    assert gsd_connect.definition(feature) == {
        "curve_1": "Curve1",
        "point_1": "Point1",
        "curve_2": "Curve2",
        "point_2": "Point2",
        "continuity_1": "g1",
        "continuity_2": "g2",
        "tension_1": 1.5,
        "tension_2": 2.0,
        "orientation_1": 1,
        "orientation_2": -1,
        "trim": False,
    }
