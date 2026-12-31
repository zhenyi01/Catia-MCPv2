from __future__ import annotations

from types import SimpleNamespace

import pytest

from catia_agent_mcpv2.backends.base import BackendResult
from catia_agent_mcpv2.backends.real_com import RealComBackend


@pytest.fixture(autouse=True)
def scalar_com_properties(monkeypatch):  # type: ignore[no-untyped-def]
    # These feature-direction tests isolate geometry decisions; explicit IDispatch
    # property flags are covered independently in test_parametric.py.
    monkeypatch.setattr("catia_agent_mcpv2.backends.parametric.put_scalar", setattr)
    monkeypatch.setattr("catia_agent_mcpv2.backends.parametric.get_scalar", getattr)


class _Hole:
    def __init__(self) -> None:
        self.Name = "Hole.1"
        self.Diameter = SimpleNamespace(Value=0.0, Name="HoleDiameter", ValuateFromString=lambda text: None)
        self.BottomType = None
        self.reverse_calls = 0

    def Reverse(self) -> None:
        self.reverse_calls += 1


class _Pocket(_Hole):
    def __init__(self) -> None:
        super().__init__()
        self.Name = "Pocket.1"
        self.DirectionOrientation = 0


class _Factory:
    def __init__(self, feature: object) -> None:
        self.feature = feature
        self.calls: list[tuple[object, ...]] = []

    def AddNewHoleFromSketch(self, sketch: object, depth: float) -> object:
        self.calls.append(("hole", sketch, depth))
        return self.feature

    def AddNewPocket(self, sketch: object, depth: float) -> object:
        self.calls.append(("pocket", sketch, depth))
        return self.feature

    def AddNewCircPattern(self, *arguments: object) -> object:
        self.calls.append(arguments)
        return self.feature


class _SketchFactory:
    def __init__(self) -> None:
        self.line = SimpleNamespace(Name="Line.1")

    def CreateLine(self, x1: float, y1: float, x2: float, y2: float) -> object:
        return self.line


def _backend() -> RealComBackend:
    backend = object.__new__(RealComBackend)
    backend.last_sketch_point = None
    return backend


def test_sketch_line_can_be_assigned_as_shaft_centerline() -> None:
    backend = _backend()
    sketch = SimpleNamespace(Name="ShaftProfile", CenterLine=None)
    factory = _SketchFactory()
    backend.current_sketch = sketch
    backend.current_factory = factory

    result = backend._op_sketch_line(
        {"x1": 0.0, "y1": 0.0, "x2": 35.0, "y2": 0.0, "centerline": True}
    )

    assert sketch.CenterLine is factory.line
    assert result.data["centerline"] is True
    assert "sketch_centerline_assigned" in result.checks


def test_hole_auto_direction_reverses_once_after_zero_material_delta(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    backend = _backend()
    hole = _Hole()
    factory = _Factory(hole)
    volumes = iter((100.0, 100.0, 90.0))
    monkeypatch.setattr("catia_agent_mcpv2.backends.real_com.win32com.client.dynamic.Dispatch", lambda item: item)
    monkeypatch.setattr(backend, "_last_sketch", lambda name=None: "PositionSketch")
    monkeypatch.setattr(backend, "_shape_factory", lambda: factory)
    monkeypatch.setattr(backend, "_body_volume_mm3_best_effort", lambda: next(volumes, 90.0))
    monkeypatch.setattr(backend, "_active_part", lambda: SimpleNamespace(UpdateObject=lambda feature: None, Update=lambda: None,
        Parameters=SimpleNamespace(Item=lambda name: hole.Diameter)))
    monkeypatch.setattr(backend, "_refresh", lambda: None)
    monkeypatch.setattr(
        backend,
        "_finish_feature",
        lambda feature, feature_type: BackendResult(data={"name": feature.Name, "type": feature_type}),
    )

    result = backend._op_hole(
        {"diameter": 7.0, "depth": 6.0, "sketch_name": "PositionSketch", "direction": "auto_into_material"}
    )

    assert hole.reverse_calls == 1
    assert result.data["direction"] == "reverse"
    assert result.data["material_removed_mm3"] == 10.0
    assert "positive_material_removal" in result.checks


def test_pocket_auto_direction_reverses_once_and_proves_removal(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    backend = _backend()
    pocket = _Pocket()
    factory = _Factory(pocket)
    volumes = iter((100.0, 100.0, 85.0))
    monkeypatch.setattr("catia_agent_mcpv2.backends.real_com.win32com.client.dynamic.Dispatch", lambda item: item)
    monkeypatch.setattr(backend, "_last_sketch", lambda name=None: "ValleySketch")
    monkeypatch.setattr(backend, "_shape_factory", lambda: factory)
    monkeypatch.setattr(backend, "_body_volume_mm3_best_effort", lambda: next(volumes))
    monkeypatch.setattr(backend, "_active_part", lambda: SimpleNamespace(UpdateObject=lambda feature: None, Update=lambda: None))
    monkeypatch.setattr(backend, "_refresh", lambda: None)
    monkeypatch.setattr(
        backend,
        "_finish_feature",
        lambda feature, feature_type: BackendResult(data={"name": feature.Name, "type": feature_type}),
    )

    result = backend._op_pocket(
        {"depth": 35.0, "sketch_name": "ValleySketch", "direction": "auto_into_material"}
    )

    assert pocket.DirectionOrientation == 1
    assert result.data["direction"] == "reverse"
    assert result.data["material_removed_mm3"] == 15.0
    assert "positive_material_removal" in result.checks


def test_circular_pattern_uses_r31_twelve_argument_contract(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    backend = _backend()
    pattern = SimpleNamespace(Name="CircPattern.1")
    factory = _Factory(pattern)
    monkeypatch.setattr("catia_agent_mcpv2.backends.real_com.win32com.client.dynamic.Dispatch", lambda item: item)
    monkeypatch.setattr(backend, "_shape_factory", lambda: factory)
    monkeypatch.setattr(backend, "_last_shape", lambda name=None: "Hole.1")
    monkeypatch.setattr(backend, "_named_reference", lambda name: f"ref:{name}")
    monkeypatch.setattr(
        backend,
        "_finish_feature",
        lambda feature, feature_type: BackendResult(data={"name": feature.Name, "type": feature_type}),
    )

    result = backend._op_circ_pattern(
        {
            "feature_name": "Hole.1",
            "count": 4,
            "angular_spacing": 90.0,
            "rotation_center_name": "DATUM_ORIGIN",
            "axis_name": "DATUM_Z_AXIS",
        }
    )

    call = factory.calls[0]
    assert len(call) == 12
    assert call[1:5] == (1, 4, 0.0, 90.0)
    assert call[7:9] == ("ref:DATUM_ORIGIN", "ref:DATUM_Z_AXIS")
    assert result.data["r31_signature_arity"] == 12
    assert "explicit_rotation_axis" in result.checks
