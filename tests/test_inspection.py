from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from catia_agent_mcpv2.backends.base import UnsupportedCapabilityError, VerificationFailureError
from catia_agent_mcpv2.backends.inspection import bom, execute
from catia_agent_mcpv2.contracts import ToolResult
from catia_agent_mcpv2.server import create_server, public_tool_names


class Collection:
    def __init__(self, *items: Any):
        self.items = items
        self.Count = len(items)

    def Item(self, i: int) -> Any:
        return self.items[i - 1]


def component(name: str, source: str, part_number: str = "P", *children: Any) -> Any:
    return SimpleNamespace(Name=name, Products=Collection(*children), ReferenceProduct=SimpleNamespace(
        Name="Reference", PartNumber=part_number, Parent=SimpleNamespace(FullName=source)))


def test_bom_identity_counts_and_nested_instances() -> None:
    root = component("Assembly", "", "ROOT", component("A", "a.CATPart"),
                     component("Sub", "sub.CATProduct", "SUB", component("B", "a.CATPart")),
                     component("C", "b.CATPart"))
    rows = bom(root)
    assert [(r["source_file"], r["quantity"]) for r in rows] == [("a.CATPart", 2), ("b.CATPart", 1)]
    assert len(rows[0]["instance_paths"]) == 2
    assert bom(component("Empty", "")) == []


def test_bom_unsaved_and_depth_limit() -> None:
    assert len(bom(component("Root", "", "R", component("A", ""), component("B", "")))) == 2
    root = component("Leaf", "leaf.CATPart")
    for i in range(34):
        root = component(str(i), "", "R", root)
    with pytest.raises(VerificationFailureError):
        bom(root)


def test_bom_rejects_part_and_unknown_inspection() -> None:
    backend = SimpleNamespace(_active_document=lambda: object(), _document_kind=lambda doc: "Part")
    with pytest.raises(UnsupportedCapabilityError, match="CATProduct"):
        execute(backend, "catia_get_bom")
    with pytest.raises(UnsupportedCapabilityError, match="Unknown"):
        execute(backend, "catia_unknown")


def test_read_only_collection_inspection() -> None:
    part = SimpleNamespace(Bodies=Collection(SimpleNamespace(Name="Body", Shapes=Collection(1), Sketches=Collection(1, 2))),
                           MainBody=SimpleNamespace(Name="Body"), AxisSystems=Collection(SimpleNamespace(Name="Axis", Type=0, IsCurrent=True)),
                           HybridBodies=Collection(SimpleNamespace(Name="GSD", HybridShapes=Collection(1), HybridBodies=Collection())))
    backend = SimpleNamespace(_active_part=lambda: part)
    assert execute(backend, "catia_list_bodies").data["bodies"][0]["sketch_count"] == 2
    assert execute(backend, "catia_list_axis_systems").data["axis_systems"][0]["is_current"]
    assert execute(backend, "catia_list_hybrid_bodies").data["hybrid_bodies"][0]["path"] == "HybridBodies/1"


def test_unresolved_publication_is_not_silent_success() -> None:
    doc = SimpleNamespace(Product=SimpleNamespace(Publications=Collection(SimpleNamespace(Name="Unresolved"))))
    result = execute(SimpleNamespace(_active_document=lambda: doc), "catia_list_publications")
    assert not result.data["publications"][0]["resolved"]
    assert result.warnings == ["UNRESOLVED_PUBLICATIONS"]


def test_catalog_matches_actual_registration_and_schema(mock_settings: Any) -> None:
    server, service = create_server(mock_settings)
    try:
        fn = server._tool_manager.get_tool("catia_get_tool_catalog").fn
        result = ToolResult.model_validate(fn(include_schemas=True))
        assert result.backend == "system"
        assert result.data["registered_count"] == len(public_tool_names(server))
        assert [r["name"] for r in result.data["tools"]] == public_tool_names(server)
        assert "catia_get_bom" not in public_tool_names(server)
        assert result.data["legacy54_count"] == 54
        assert all(r["outputSchema"] == ToolResult.model_json_schema() for r in result.data["tools"])
        assert fn(query="list_bodies")["data"]["matched_count"] == 1
        search = server._tool_manager.get_tool("catia_search_knowledge").fn
        assert search(query="Pad", limit=0)["error_code"] == "INVALID_ARGUMENT"
        failed = service.call("catia_list_bodies", {}, {"request_id": "mock-inspection-1"})
        assert failed.error_code == "UNSUPPORTED_CAPABILITY" and failed.backend == "mock"
    finally:
        service.close()
    server, service = create_server(replace(mock_settings, profiles=("core", "legacy54", "assembly")))
    try:
        assert "catia_get_bom" not in public_tool_names(server)
    finally:
        service.close()
    server, service = create_server(replace(mock_settings, profiles=("core", "legacy54", "assembly", "inspection_bom_experimental")))
    try:
        assert "catia_get_bom" in public_tool_names(server)
    finally:
        service.close()


@pytest.mark.parametrize("query", ['Pad (Pocket)', '"', '---', 'Pad OR "', 'a:b* NEAR(x)', 'Pad'])
def test_knowledge_literal_query_does_not_raise(mock_service: Any, query: str) -> None:
    assert isinstance(mock_service.knowledge.search(query), list)
