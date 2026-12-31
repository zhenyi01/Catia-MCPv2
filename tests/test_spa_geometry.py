from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import spa_geometry
from catia_agent_mcpv2.contracts import CoreCommandName
from catia_agent_mcpv2.spa_geometry_contracts import SPA_GEOMETRY_MODELS


@pytest.mark.parametrize("tool", sorted(SPA_GEOMETRY_MODELS))
def test_spa_geometry_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        SPA_GEOMETRY_MODELS[tool].model_validate(
            {"brep_name": "Face:(Brp:(Pad.1;0:(Brp:(...))))", "raw_com": "Quit"}
        )


def test_face_plane_reads_native_plane_and_area(monkeypatch):
    measurable = NS(Area=0.0025)
    reference = object()
    backend = NS(
        _exact_brep_reference=lambda value: reference,
        _spa_workbench=lambda: NS(GetMeasurable=lambda value: measurable),
    )
    monkeypatch.setattr(spa_geometry, "dynamic", lambda value: value)
    monkeypatch.setattr(
        spa_geometry,
        "array_output",
        lambda obj, method, count: [10.0, 20.0, 30.0, 2.0, 0.0, 0.0, 0.0, 3.0, 0.0],
    )

    result = spa_geometry.execute(
        backend,
        "catia_face_plane",
        {"brep_name": "Face:(Brp:(Pad.1;0:(Brp:(...))))"},
    )

    assert result.data["origin_mm"] == [10.0, 20.0, 30.0]
    assert result.data["direction_1"] == [2.0, 0.0, 0.0]
    assert result.data["direction_2"] == [0.0, 3.0, 0.0]
    assert result.data["normal"] == [0.0, 0.0, 1.0]
    assert result.data["area_mm2"] == pytest.approx(2500.0)
    assert result.checks == ["spa_plane_read", "spa_area_read", "unit_normal_verified"]


def test_face_plane_rejects_degenerate_native_directions(monkeypatch):
    measurable = NS(Area=0.001)
    backend = NS(
        _exact_brep_reference=lambda value: object(),
        _spa_workbench=lambda: NS(GetMeasurable=lambda value: measurable),
    )
    monkeypatch.setattr(spa_geometry, "dynamic", lambda value: value)
    monkeypatch.setattr(
        spa_geometry,
        "array_output",
        lambda obj, method, count: [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 2.0, 0.0, 0.0],
    )

    with pytest.raises(spa_geometry.VerificationFailureError):
        spa_geometry.execute(backend, "catia_face_plane", {"brep_name": "Face:invalid"})


def test_mock_service_never_certifies_spa_geometry(mock_service):
    result = mock_service.call("catia_face_plane", {"brep_name": "Face:fixture"})
    assert result.error_code == "UNSUPPORTED_CAPABILITY"


def test_surface_quality_rejects_invalid_or_duplicate_pairs():
    model = SPA_GEOMETRY_MODELS["catia_check_surface_quality"]
    elements = [
        {"kind": "origin_plane", "name": "xy"},
        {"kind": "origin_plane", "name": "yz"},
    ]
    with pytest.raises(ValidationError):
        model.model_validate({"elements": elements, "gap_pairs": [[1, 1]]})
    with pytest.raises(ValidationError):
        model.model_validate({"elements": elements, "gap_pairs": [[1, 2], [2, 1]]})


def test_surface_quality_reads_areas_states_and_requested_gaps(monkeypatch):
    first_ref = object()
    second_ref = object()
    first_obj = NS(Name="Surface1")
    second_obj = NS(Name="Surface2")
    first_measure = NS(Area=0.002, GetMinimumDistance=lambda ref: 3.0)
    second_measure = NS(Area=0.004)
    part = NS(IsUpToDate=lambda obj: obj is first_obj, IsInactive=lambda obj: False)
    workbench = NS(GetMeasurable=lambda ref: first_measure if ref is first_ref else second_measure)
    backend = NS(_active_part=lambda: part, _spa_workbench=lambda: workbench)
    resolved = iter(
        (
            (first_ref, {"type": "HybridShapeFill", "display_name": "Surface1"}),
            (second_ref, {"type": "HybridShapeOffset", "display_name": "Surface2"}),
        )
    )
    objects = iter((first_obj, second_obj))
    monkeypatch.setattr(spa_geometry, "resolve", lambda backend, spec: next(resolved))
    monkeypatch.setattr(spa_geometry, "_path_object", lambda part, spec: next(objects))
    monkeypatch.setattr(spa_geometry, "dynamic", lambda value: value)
    monkeypatch.setattr(spa_geometry, "kind", lambda obj: "HybridShapeFill")
    monkeypatch.setattr(
        spa_geometry,
        "array_output",
        lambda obj, method, count: [1.0, 2.0, 3.0] if obj is first_measure else [4.0, 5.0, 6.0],
    )

    result = spa_geometry.execute(
        backend,
        "catia_check_surface_quality",
        {
            "elements": [
                {"kind": "path", "path": [{"collection": "HybridBodies", "name": "G1"}]},
                {"kind": "path", "path": [{"collection": "HybridBodies", "name": "G2"}]},
            ],
            "gap_pairs": [[1, 2]],
        },
    )

    assert [row["area_mm2"] for row in result.data["elements"]] == [2000.0, 4000.0]
    assert result.data["elements"][0]["up_to_date"] is True
    assert result.data["elements"][1]["up_to_date"] is False
    assert result.data["gaps"] == [{"first": 1, "second": 2, "minimum_distance_mm": 3.0}]
    assert result.data["updated_by_command"] is False
