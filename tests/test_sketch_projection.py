from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import sketch_projection as sp
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.service import MUTATING_TOOLS
from catia_agent_mcpv2.sketch_projection_contracts import (
    SKETCH_PROJECTION_MODELS,
    SKETCH_PROJECTION_MUTATIONS,
)


class Collection:
    def __init__(self, *values):
        self.values = list(values)

    @property
    def Count(self):
        return len(self.values)

    def Item(self, index):
        return self.values[index - 1]


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setattr(sp, "dynamic", lambda value: value)
    monkeypatch.setattr(sp, "kind", lambda value: value.native_type)
    monkeypatch.setattr(sp, "resolve", lambda backend, source: (NS(Name="3DRef"), {"selector": source}))
    elements = Collection(NS(Name="HAxis", native_type="Line2D"))
    sketch = NS(Name="TargetSketch", GeometricElements=elements, Evaluate=lambda: None)

    def line(*coordinates):
        value = NS(Name=f"Line.{elements.Count}", native_type="Line2D", Construction=False)
        elements.values.append(value)
        return value

    def projection(reference):
        value = NS(Name=f"Projection.{elements.Count}", native_type="Line2D")
        elements.values.append(value)
        return value

    factory = NS(CreateLine=line, CreateProjection=projection)
    return NS(_require_sketch=lambda: (sketch, factory), _refresh=lambda: None)


def source() -> dict:
    return {"kind": "path", "path": [
        {"collection": "HybridBodies", "name": "Inputs"},
        {"collection": "HybridShapes", "name": "Line3D"},
    ], "expected_type": "HybridShapeLinePtPt"}


@pytest.mark.parametrize("tool", sorted(SKETCH_PROJECTION_MODELS))
def test_sketch_projection_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        SKETCH_PROJECTION_MODELS[tool].model_validate({"sketch_name": "TargetSketch", "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(SKETCH_PROJECTION_MUTATIONS))
def test_sketch_projection_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": {}, "meta": {}})
    assert mock_service.call(tool, {}).error_code == "INVALID_ARGUMENT"


def test_projection_contract_rejects_publication_and_complex_type():
    model = SKETCH_PROJECTION_MODELS["catia_project_to_sketch"]
    with pytest.raises(ValidationError):
        model.model_validate({"sketch_name": "TargetSketch", "source": {"kind": "publication", "name": "Source"}})
    with pytest.raises(ValidationError):
        model.model_validate({"sketch_name": "TargetSketch", "source": {
            **source(), "expected_type": "HybridShapeSpline",
        }})


def test_create_construction_line_and_projection(backend):
    line = sp.execute(backend, "catia_sketch_construction_line", {
        "sketch_name": "TargetSketch", "x1_mm": 0, "y1_mm": 0,
        "x2_mm": 10, "y2_mm": 0, "name": "Construction.1",
    })
    assert line.data["construction"] is True
    projected = sp.execute(backend, "catia_project_to_sketch", {
        "sketch_name": "TargetSketch", "source": source(), "name": "Projection.1",
    })
    assert projected.data["name"] == "Projection.1"


def test_wrong_open_sketch_and_partial_failure(backend):
    with pytest.raises(PreMutationError):
        sp.execute(backend, "catia_project_to_sketch", {
            "sketch_name": "OtherSketch", "source": source(),
        })
    sketch, _ = backend._require_sketch()
    sketch.Evaluate = lambda: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        sp.execute(backend, "catia_sketch_construction_line", {
            "sketch_name": "TargetSketch", "x1_mm": 0, "y1_mm": 0, "x2_mm": 1, "y2_mm": 0,
        })
    assert error.value.data["checkpoint"]["geometry_count_before"] >= 1
