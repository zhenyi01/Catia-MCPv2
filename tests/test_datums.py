from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import datums
from catia_agent_mcpv2.contracts import ErrorCode
from catia_agent_mcpv2.datum_contracts import DATUM_MUTATIONS, Frame, ObjectRef, SetSketchFrame


@pytest.mark.parametrize(
    "h,v",
    [
        ([0, 0, 0], [0, 1, 0]),
        ([1, 0, 0], [1, 0, 0]),
        ([1, 0, 0], [1, 1, 0]),
        ([float("nan"), 0, 0], [0, 1, 0]),
    ],
)
def test_invalid_frames(h, v):
    with pytest.raises(ValidationError):
        Frame(origin_mm=[0, 0, 0], horizontal=h, vertical=v)


def test_frame_normalizes_without_changing_direction():
    f = Frame(origin_mm=[1, 2, 3], horizontal=[0, 2, 0], vertical=[-3, 0, 0])
    assert f.horizontal == (0, 1, 0) and f.vertical == (-1, 0, 0)


@pytest.mark.parametrize(
    "spec",
    [
        {"kind": "path", "path": [{"collection": "Bodies", "name": "A"}], "name": "B"},
        {"kind": "path", "path": [{"collection": "Execute", "name": "A"}]},
        {"kind": "origin_plane", "name": "arbitrary"},
        {"kind": "publication", "name": "P", "expected_type": "Plane"},
    ],
)
def test_reference_contract_rejects_ambiguity_or_arbitrary_members(spec):
    with pytest.raises(ValidationError):
        ObjectRef.model_validate(spec)


def test_frame_input_requires_exactly_one_source():
    with pytest.raises(ValidationError):
        SetSketchFrame(body_name="A", sketch_name="B")
    with pytest.raises(ValidationError):
        SetSketchFrame(
            body_name="A",
            sketch_name="B",
            axis_system="AX",
            frame={"origin_mm": [0, 0, 0], "horizontal": [1, 0, 0], "vertical": [0, 1, 0]},
        )


def test_plane_preflight_rejects_off_plane_origin_and_direction():
    plane = [0, 0, 0, 1, 0, 0, 0, 1, 0]
    datums.check_plane([5, 6, 0, 0, 1, 0, -1, 0, 0], plane)
    for values in ([0, 0, 1, 1, 0, 0, 0, 1, 0], [0, 0, 0, 0, 0, 1, 1, 0, 0]):
        with pytest.raises(ValueError):
            datums.check_plane(values, plane)


def test_named_path_never_silently_selects_first_duplicate(monkeypatch):
    class Collection:
        Count = 2

        def Item(self, index):
            return SimpleNamespace(Name="Duplicate")

    backend = SimpleNamespace(_active_part=lambda: SimpleNamespace(Bodies=Collection()))
    with pytest.raises(Exception, match="found 2"):
        datums.resolve(backend, {"kind": "path", "path": [{"collection": "Bodies", "name": "Duplicate"}]})


def test_wrong_native_type_is_rejected_before_reference_creation(monkeypatch):
    class Collection:
        Count = 1

        def Item(self, index):
            return SimpleNamespace(Name="Body")

    backend = SimpleNamespace(_active_part=lambda: SimpleNamespace(Bodies=Collection()))
    monkeypatch.setattr(datums, "dynamic", lambda obj: obj)
    monkeypatch.setattr(datums, "kind", lambda obj: "Body")
    with pytest.raises(Exception, match="type mismatch"):
        datums.resolve(
            backend,
            {"kind": "path", "path": [{"collection": "Bodies", "name": "Body"}], "expected_type": "Sketch"},
        )


@pytest.mark.parametrize("tool", sorted(DATUM_MUTATIONS))
def test_mutations_require_explicit_document_and_version(mock_service, tool):
    response = mock_service.call(tool, {}, {"request_id": "missing-context", "document_id": "active"})
    assert response.error_code == ErrorCode.INVALID_ARGUMENT
    assert "Explicit" in response.data["message"]


def test_mock_does_not_fabricate_axis_geometry(mock_service):
    response = mock_service.call(
        "catia_create_axis_system",
        {"name": "AX", "frame": {"origin_mm": [0, 0, 0], "horizontal": [1, 0, 0], "vertical": [0, 1, 0]}},
        {"request_id": "mock-axis-001", "document_id": "part", "expected_state_version": 0},
    )
    assert response.error_code == ErrorCode.UNSUPPORTED_CAPABILITY


def test_readback_mismatch_and_length_are_rejected():
    from catia_agent_mcpv2.backends.base import VerificationFailureError

    for actual, expected in [([1, 2], [1]), ([1, 2], [1, 3])]:
        with pytest.raises(VerificationFailureError):
            datums.check_close(actual, expected, "test")


def test_body_volume_uses_explicit_body_not_current_main(monkeypatch):
    chosen = SimpleNamespace(Name="Chosen", Shapes=SimpleNamespace(Count=1))

    def create_reference(obj):
        assert obj is chosen
        return "chosen-reference"

    def measure(ref):
        assert ref == "chosen-reference"
        return SimpleNamespace(Volume=24e-9)

    backend = SimpleNamespace(
        _active_part=lambda: SimpleNamespace(CreateReferenceFromObject=create_reference),
        _spa_workbench=lambda: SimpleNamespace(GetMeasurable=measure),
    )
    monkeypatch.setattr(datums, "dynamic", lambda obj: obj)
    assert datums.body_volume(backend, chosen) == 24


def test_sketch_resolves_only_from_requested_body(monkeypatch):
    class Collection:
        def __init__(self, rows):
            self.rows = rows
            self.Count = len(rows)

        def Item(self, index):
            return self.rows[index - 1]

    chosen_sketch = SimpleNamespace(Name="SameName")
    wrong_sketch = SimpleNamespace(Name="SameName")
    bodies = Collection(
        [
            SimpleNamespace(Name="Wrong", Sketches=Collection([wrong_sketch])),
            SimpleNamespace(Name="Chosen", Sketches=Collection([chosen_sketch])),
        ]
    )
    backend = SimpleNamespace(
        _active_part=lambda: SimpleNamespace(Bodies=bodies, IsUpToDate=lambda obj: obj is chosen_sketch)
    )
    monkeypatch.setattr(datums, "dynamic", lambda obj: obj)

    def coordinates(obj, method, size):
        assert obj is chosen_sketch
        return [0, 0, 0, 1, 0, 0, 0, 1, 0]

    monkeypatch.setattr(datums, "array_output", coordinates)
    result = datums.execute(
        backend, "catia_get_sketch_frame", {"body_name": "Chosen", "sketch_name": "SameName"}
    )
    assert result.data["body_name"] == "Chosen" and result.data["up_to_date"]
