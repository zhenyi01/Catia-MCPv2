from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends.parametric import sketch_constraint
from catia_agent_mcpv2.contracts import CoreCommand
from catia_agent_mcpv2.parametric_contracts import (
    ConstraintArgs,
    FormulaArgs,
    ParameterArgs,
    SketchEllipseArgs,
    SketchPolygonArgs,
    SketchPolylineArgs,
    SketchSlotArgs,
    formula_symbols,
)


def test_scalar_properties_use_explicit_dispatch_flags() -> None:
    from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar

    calls = []
    dispatch = SimpleNamespace(GetIDsOfNames=lambda member: 123,
        Invoke=lambda *args: calls.append(args) or 35.0)
    obj = SimpleNamespace(_oleobj_=dispatch)
    put_scalar(obj, "Value", 35.0)
    assert get_scalar(obj, "Value") == 35.0
    assert calls == [(123, 0, 4, 0, 35.0), (123, 0, 2, 1)]


def test_parametric_update_restores_history_tip_after_failure() -> None:
    from catia_agent_mcpv2.backends.parametric import update_parametric_part

    part = SimpleNamespace(InWorkObject="FinalTip")
    def fail() -> None:
        part.InWorkObject = "EarlierSketch"
        raise RuntimeError("solver failed")
    part.Update = fail
    with pytest.raises(RuntimeError, match="solver failed"):
        update_parametric_part(part)
    assert part.InWorkObject == "FinalTip"


@pytest.mark.parametrize("expression", ["", "p.foo", "open(p)", "__import__('os')", "p[0]", "p ** 2", "1e999 * p", "True * p"])
def test_formula_rejects_code_and_nonfinite_literals(expression: str) -> None:
    with pytest.raises(ValueError):
        formula_symbols(expression)


def test_formula_requires_exact_input_map_and_rejects_self_dependency() -> None:
    assert formula_symbols("(width - gap) / 2") == {"width", "gap"}
    assert formula_symbols("width * 1e-3") == {"width"}
    with pytest.raises(ValidationError, match="exactly match"):
        FormulaArgs(name="F", target="T", expression="width / 2", inputs={"gap": "G"})
    with pytest.raises(ValidationError, match="own target"):
        FormulaArgs(name="F", target="T", expression="width / 2", inputs={"width": "T"})


def test_new_mutations_require_context() -> None:
    for name in (
        "catia_create_parameter",
        "catia_create_formula",
        "catia_edit_sketch",
        "catia_sketch_ellipse",
        "catia_sketch_polyline",
        "catia_sketch_polygon",
        "catia_sketch_slot",
        "catia_delete_sketch_geometry",
        "catia_create_extrapolate",
        "catia_set_extrapolate",
        "catia_create_healing",
        "catia_set_healing",
    ):
        with pytest.raises(ValidationError, match="explicit context"):
            CoreCommand.model_validate({"tool": name, "arguments": {}, "meta": {}})


def test_invalid_constraints_fail_before_geometry_changes() -> None:
    with pytest.raises(ValidationError, match="reference dimension"):
        ConstraintArgs(type="radius", value=25, mode="reference")
    with pytest.raises(ValidationError, match="arity"):
        ConstraintArgs(type="tangent", references=[{"element": 2}])
    with pytest.raises(ValidationError):
        ParameterArgs(name="Radius", value=float("nan"), governance="variable", source="test")


def test_boolean_and_string_parameter_contracts() -> None:
    assert ParameterArgs(name="Enabled", kind="boolean", value=True, governance="variable", source="test").value is True
    assert ParameterArgs(name="Code", kind="string", value="A-01", governance="fixed", source="test").value == "A-01"
    with pytest.raises(ValidationError, match="boolean"):
        ParameterArgs(name="Enabled", kind="boolean", value=1, governance="variable", source="test")
    with pytest.raises(ValidationError, match="string"):
        ParameterArgs(name="Code", kind="string", value="bad\x00value", governance="fixed", source="test")
    with pytest.raises(ValidationError, match="numeric"):
        ParameterArgs(name="Length", kind="length", value=True, governance="variable", source="test")


def test_create_boolean_and_string_parameters_use_native_factories() -> None:
    from catia_agent_mcpv2.backends.parametric import create_parameter

    created = {}

    class Parameters:
        Count = 0

        def CreateBoolean(self, name: str, value: bool):  # type: ignore[no-untyped-def]
            created[name] = ("boolean", value)
            return SimpleNamespace(Name=name, Value=value, ValueAsString=lambda: str(value), Comment="")

        def CreateString(self, name: str, value: str):  # type: ignore[no-untyped-def]
            created[name] = ("string", value)
            return SimpleNamespace(Name=name, Value=value, ValueAsString=lambda: value, Comment="")

    backend = SimpleNamespace(_active_part=lambda: SimpleNamespace(Parameters=Parameters()))
    assert create_parameter(
        backend,
        {"name": "Enabled", "kind": "boolean", "value": True, "governance": "variable", "source": "test"},
    ).data["value"] is True
    assert create_parameter(
        backend,
        {"name": "Code", "kind": "string", "value": "A-01", "governance": "fixed", "source": "test"},
    ).data["value"] == "A-01"
    assert created == {"Enabled": ("boolean", True), "Code": ("string", "A-01")}


def test_new_sketch_geometry_contracts_reject_degenerate_inputs() -> None:
    with pytest.raises(ValidationError, match="minor_radius"):
        SketchEllipseArgs(major_radius=5, minor_radius=6)
    with pytest.raises(ValidationError, match="zero-length"):
        SketchPolylineArgs(points=[{"x": 0, "y": 0}, {"x": 0, "y": 0}])
    with pytest.raises(ValidationError, match="at least three"):
        SketchPolylineArgs(points=[{"x": 0, "y": 0}, {"x": 1, "y": 0}], closed=True)
    with pytest.raises(ValidationError):
        SketchPolygonArgs(radius=10, sides=2)
    with pytest.raises(ValidationError, match="greater than width"):
        SketchSlotArgs(length=10, width=10)


def test_sketch_polyline_creates_segments_and_optional_closure() -> None:
    from catia_agent_mcpv2.backends.real_com import RealComBackend

    calls = []

    class Factory:
        def CreateLine(self, *args):  # type: ignore[no-untyped-def]
            item = SimpleNamespace(Name=f"Line.{len(calls) + 1}")
            calls.append(args)
            return item

    backend = SimpleNamespace(
        _require_sketch=lambda: (SimpleNamespace(Name="Sketch.1"), Factory()),
        _rename_geometry=RealComBackend._rename_geometry,
    )
    result = RealComBackend._op_sketch_polyline(
        backend,
        {
            "points": [{"x": 0, "y": 0}, {"x": 10, "y": 0}, {"x": 10, "y": 5}],
            "closed": True,
            "name_prefix": "Profile",
        },
    )
    assert calls == [(0.0, 0.0, 10.0, 0.0), (10.0, 0.0, 10.0, 5.0), (10.0, 5.0, 0.0, 0.0)]
    assert result.data["geometry"] == ["Profile.1", "Profile.2", "Profile.3"]
    assert "closed_profile" in result.checks


def test_sketch_slot_uses_two_lines_and_two_arcs() -> None:
    from catia_agent_mcpv2.backends.real_com import RealComBackend

    calls = []

    class Factory:
        def CreateLine(self, *args):  # type: ignore[no-untyped-def]
            calls.append(("line", args))
            return SimpleNamespace(Name=f"Line.{len(calls)}")

        def CreateCircle(self, *args):  # type: ignore[no-untyped-def]
            calls.append(("arc", args))
            return SimpleNamespace(Name=f"Arc.{len(calls)}")

        def CreatePoint(self, *args):  # type: ignore[no-untyped-def]
            calls.append(("point", args))
            return SimpleNamespace(Name=f"Point.{len(calls)}", Construction=False)

    backend = SimpleNamespace(
        _require_sketch=lambda: (SimpleNamespace(Name="Sketch.1"), Factory()),
        _rename_geometry=RealComBackend._rename_geometry,
    )
    result = RealComBackend._op_sketch_slot(
        backend,
        {"length": 20, "width": 6, "cx": 0, "cy": 0, "angle": 0, "name_prefix": "Slot"},
    )
    assert [kind for kind, _ in calls[:4]] == ["line", "arc", "line", "arc"]
    assert [kind for kind, _ in calls[4:]] == ["point", "point"]
    assert result.data["geometry"] == ["Slot.1", "Slot.2", "Slot.3", "Slot.4"]
    assert "closed_slot_profile" in result.checks


def test_sketch_polygon_creates_closed_segment_loop() -> None:
    from catia_agent_mcpv2.backends.real_com import RealComBackend

    calls = []

    class Factory:
        def CreateLine(self, *args):  # type: ignore[no-untyped-def]
            calls.append(args)
            return SimpleNamespace(Name=f"Line.{len(calls)}")

    backend = SimpleNamespace(
        _require_sketch=lambda: (SimpleNamespace(Name="Sketch.1"), Factory()),
        _rename_geometry=RealComBackend._rename_geometry,
    )
    result = RealComBackend._op_sketch_polygon(
        backend,
        {"radius": 10, "sides": 5, "cx": 0, "cy": 0, "angle": 90, "name_prefix": "Pentagon"},
    )
    assert len(calls) == 5
    assert result.data["geometry"] == ["Pentagon.1", "Pentagon.2", "Pentagon.3", "Pentagon.4", "Pentagon.5"]
    assert result.data["closed"] is True
    assert "closed_profile" in result.checks


@pytest.mark.parametrize(("kind", "expected", "refs"), [
    ("radius", 14, [2]), ("horizontal", 10, [2]), ("vertical", 13, [2]),
    ("parallel", 8, [2, 3]), ("fix", 0, [2]), ("distance", 5, [2]),
])
def test_r31_constraint_semantics(monkeypatch, kind, expected, refs) -> None:  # type: ignore[no-untyped-def]
    calls = []
    c = SimpleNamespace(Name="Constraint.1", Dimension=SimpleNamespace(Value=0.0), Mode=0)
    collection = SimpleNamespace(
        Count=0,
        AddMonoEltCst=lambda *args: (calls.append(args), c)[1],
        AddBiEltCst=lambda *args: (calls.append(args), c)[1],
        AddTriEltCst=lambda *args: (calls.append(args), c)[1],
    )
    sketch = SimpleNamespace(Constraints=collection, Evaluate=lambda: None)
    backend = SimpleNamespace(_require_sketch=lambda: (sketch, None))
    monkeypatch.setattr("catia_agent_mcpv2.backends.parametric.resolve_ref", lambda b, s, r: r["element"])
    monkeypatch.setattr("catia_agent_mcpv2.backends.parametric.constraint_row", lambda obj: {"name": obj.Name})
    args = {"type": kind, "references": [{"element": i} for i in refs]}
    if kind in {"radius", "distance"}:
        args["value"] = 25
    sketch_constraint(backend, args)
    assert calls == [(expected, *refs)]


def test_parametric_capability_exposes_closed_schemas(mock_settings) -> None:  # type: ignore[no-untyped-def]
    from catia_agent_mcpv2.service import CatiaService

    service = CatiaService(mock_settings)
    try:
        api = service.capabilities().data["parametric_api"]
        assert api["version"] == 1
        assert api["implementation"] == "contract_only"
        assert api["argument_schemas"]["catia_create_formula"]["additionalProperties"] is False
    finally:
        service.close()
