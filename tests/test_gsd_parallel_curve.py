from types import SimpleNamespace as NS

import pytest
from pydantic import ValidationError

from catia_agent_mcpv2.backends import gsd_parallel_curve as gp
from catia_agent_mcpv2.backends.base import PartialMutationError, PreMutationError
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommand, CoreCommandName
from catia_agent_mcpv2.gsd_parallel_curve_contracts import (
    GSD_PARALLEL_CURVE_MODELS,
    GSD_PARALLEL_CURVE_MUTATIONS,
)
from catia_agent_mcpv2.service import MUTATING_TOOLS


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
    monkeypatch.setattr(gp, "dynamic", lambda value: value)
    monkeypatch.setattr(gp, "kind", lambda value: value.native_type)
    monkeypatch.setattr(gp, "get_scalar", getattr)
    monkeypatch.setattr(gp, "get_object", getattr)
    monkeypatch.setattr(gp, "put_object", setattr)
    monkeypatch.setattr(gp, "display", lambda value: value.DisplayName)
    monkeypatch.setattr(gp, "resolve", lambda backend, spec: (NS(DisplayName=spec["name"]), {"selector": spec}))
    shapes = Collection()
    geoset = NS(Name="Results", HybridShapes=shapes, AppendHybridShape=lambda value: shapes.values.append(value))

    def make(curve, support, distance, invert, geodesic):
        return NS(Name="Auto", native_type="HybridShapeCurvePar", CurveOffseted=curve,
                  Support=support, Offset=NS(Value=distance), InvertDirection=invert,
                  Geodesic=geodesic, LawType=0, CurveParType=0, KeepBothSides=False)

    part = NS(HybridBodies=Collection(geoset), HybridShapeFactory=NS(AddNewCurvePar=make),
              InWorkObject="old-tip", UpdateObject=lambda value: None,
              IsUpToDate=lambda value: True, IsInactive=lambda value: False)
    return NS(_active_part=lambda: part, current_sketch=None, _refresh=lambda: None)


def arguments() -> dict:
    return {"geoset_name": "Results", "name": "Parallel.1",
            "curve": {"kind": "publication", "name": "Curve"},
            "support": {"kind": "origin_plane", "name": "xy"},
            "distance_mm": 5.0}


@pytest.mark.parametrize("tool", sorted(GSD_PARALLEL_CURVE_MODELS))
def test_parallel_curve_commands_have_closed_schemas(tool):
    assert tool in {item.value for item in CoreCommandName}
    with pytest.raises(ValidationError):
        GSD_PARALLEL_CURVE_MODELS[tool].model_validate({"geoset_name": "Results", "name": "P", "raw_com": "Quit"})


@pytest.mark.parametrize("tool", sorted(GSD_PARALLEL_CURVE_MUTATIONS))
def test_parallel_curve_mutations_require_context(tool, mock_service):
    assert tool in MUTATING_TOOLS and tool in {item.value for item in MUTATING_CORE_COMMANDS}
    with pytest.raises(ValidationError):
        CoreCommand.model_validate({"tool": tool, "arguments": arguments(), "meta": {}})
    assert mock_service.call(tool, arguments()).error_code == "INVALID_ARGUMENT"


def test_schema_rejects_geodesic_mode():
    with pytest.raises(ValidationError):
        GSD_PARALLEL_CURVE_MODELS["catia_create_parallel_curve"].model_validate({**arguments(), "geodesic": True})


def test_create_get_set_and_scope(backend):
    created = gp.execute(backend, "catia_create_parallel_curve", arguments())
    assert created.data["distance_mm"] == 5.0
    changed = gp.execute(backend, "catia_set_parallel_curve", {**arguments(), "distance_mm": 8.0,
                                                                "invert_direction": True})
    assert changed.data["distance_mm"] == 8.0 and changed.data["invert_direction"] is True
    read = gp.execute(backend, "catia_get_parallel_curve", {"geoset_name": "Results", "name": "Parallel.1"})
    assert read.data["geodesic"] is False
    feature = backend._active_part().HybridBodies.Item(1).HybridShapes.Item(1)
    feature.Geodesic = True
    with pytest.raises(PreMutationError):
        gp.execute(backend, "catia_get_parallel_curve", {"geoset_name": "Results", "name": "Parallel.1"})


def test_partial_failure_preserves_checkpoint(backend):
    backend._active_part().UpdateObject = lambda value: (_ for _ in ()).throw(RuntimeError("native failure"))
    with pytest.raises(PartialMutationError) as error:
        gp.execute(backend, "catia_create_parallel_curve", arguments())
    assert error.value.data["checkpoint"]["created_feature"] == "Parallel.1"
    assert backend._active_part().InWorkObject == "old-tip"
