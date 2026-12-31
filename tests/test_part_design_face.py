from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import part_design_face
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.part_design_face_contracts import (
    PART_DESIGN_FACE_MODELS,
    PART_DESIGN_FACE_MUTATIONS,
)
from catia_agent_mcpv2.service import MUTATING_TOOLS


def create_args():
    return {
        "body_name": "PartBody",
        "name": "FaceFillet.1",
        "first_face": "Selection_RSur:first",
        "second_face": "Selection_RSur:second",
        "radius_mm": 2.0,
    }


def tritangent_args():
    return {
        "body_name": "PartBody",
        "name": "TritangentFillet.1",
        "first_face": "Selection_RSur:first",
        "second_face": "Selection_RSur:second",
        "face_to_remove": "Selection_RSur:remove",
    }


def remove_face_args():
    return {
        "body_name": "PartBody",
        "name": "RemoveFace.1",
        "face_to_remove": "Selection_RSur:cylinder",
    }


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_FACE_MODELS))
def test_face_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    if tool == "catia_create_face_fillet":
        payload = create_args()
    elif tool == "catia_create_tritangent_fillet":
        payload = tritangent_args()
    elif tool == "catia_create_remove_face":
        payload = remove_face_args()
    elif tool == "catia_set_face_fillet":
        payload = {"body_name": "PartBody", "name": "FaceFillet.1", "radius_mm": 3.0}
    else:
        payload = {"body_name": "PartBody", "name": "FaceFillet.1"}
    with pytest.raises(ValidationError):
        PART_DESIGN_FACE_MODELS[tool].model_validate({**payload, "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(PART_DESIGN_FACE_MUTATIONS))
def test_face_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_face_fillet_rejects_non_positive_radius():
    with pytest.raises(ValidationError):
        PART_DESIGN_FACE_MODELS["catia_create_face_fillet"].model_validate(
            {**create_args(), "radius_mm": 0.0}
        )


def test_face_fillet_definition_reads_r31_members(monkeypatch):
    feature = NS(FirstFace="FaceA", SecondFace="FaceB", Radius=NS(Value=2.5))
    monkeypatch.setattr(part_design_face, "dynamic", lambda obj: obj)
    monkeypatch.setattr(part_design_face, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(part_design_face, "display", str)
    assert part_design_face.face_fillet_definition(NS(), feature) == {
        "first_face": "FaceA",
        "second_face": "FaceB",
        "radius_mm": 2.5,
        "support_readback": "native_face_fillet_interface",
    }


def test_face_fillet_radius_falls_back_to_native_parameter_sublist(monkeypatch):
    radius = NS(Value=3.0)
    parameters = NS(Count=2, Item=lambda index: radius if index == 1 else NS(Value=True))
    part = NS(Parameters=NS(SubList=lambda feature, recursive: parameters))
    monkeypatch.setattr(part_design_face, "dynamic", lambda obj: obj)
    monkeypatch.setattr(
        part_design_face,
        "kind",
        lambda obj: "Length" if obj is radius else "BoolParam",
    )
    assert part_design_face.face_fillet_radius(part, NS()) is radius


def test_tritangent_definition_reads_r31_members(monkeypatch):
    feature = NS(FirstFace="FaceA", SecondFace="FaceB", FaceToRemove="FaceC")
    monkeypatch.setattr(part_design_face, "get_object", lambda obj, member: getattr(obj, member))
    monkeypatch.setattr(part_design_face, "display", str)
    assert part_design_face.tritangent_definition(feature) == {
        "first_face": "FaceA",
        "second_face": "FaceB",
        "face_to_remove": "FaceC",
    }
