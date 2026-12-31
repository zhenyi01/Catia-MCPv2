"""Explicit in-memory backend for contract and workflow tests."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any, cast

from catia_agent_mcpv2.admin_contracts import ADMIN_MODELS
from catia_agent_mcpv2.assembly_admin_contracts import ASSEMBLY_ADMIN_MODELS
from catia_agent_mcpv2.backends.base import BackendResult, UnsupportedCapabilityError
from catia_agent_mcpv2.backends.inspection import INSPECTION_NAMES
from catia_agent_mcpv2.datum_contracts import DATUM_MODELS
from catia_agent_mcpv2.design_table_contracts import DESIGN_TABLE_MODELS
from catia_agent_mcpv2.document_closure_contracts import DOCUMENT_CLOSURE_MODELS
from catia_agent_mcpv2.drafting_advanced_contracts import DRAFTING_ADVANCED_MODELS
from catia_agent_mcpv2.fill_blend_contracts import FILL_BLEND_MODELS
from catia_agent_mcpv2.gsd_connect_contracts import GSD_CONNECT_MODELS
from catia_agent_mcpv2.gsd_helix_contracts import GSD_HELIX_MODELS
from catia_agent_mcpv2.gsd_parallel_curve_contracts import GSD_PARALLEL_CURVE_MODELS
from catia_agent_mcpv2.gsd_spine_contracts import GSD_SPINE_MODELS
from catia_agent_mcpv2.gsd_transform_contracts import GSD_TRANSFORM_MODELS
from catia_agent_mcpv2.join_contracts import JOIN_MODELS
from catia_agent_mcpv2.licensed_contracts import LICENSE_MODELS
from catia_agent_mcpv2.loft_contracts import LOFT_MODELS
from catia_agent_mcpv2.material_contracts import MATERIAL_MODELS
from catia_agent_mcpv2.mesh_contracts import MESH_TOOL
from catia_agent_mcpv2.modifier_contracts import MODIFIER_MODELS
from catia_agent_mcpv2.offset_contracts import OFFSET_MODELS
from catia_agent_mcpv2.part_design_face_contracts import PART_DESIGN_FACE_MODELS
from catia_agent_mcpv2.part_design_hole_contracts import PART_DESIGN_HOLE_MODELS
from catia_agent_mcpv2.part_design_split_contracts import PART_DESIGN_SPLIT_MODELS
from catia_agent_mcpv2.part_design_thread_contracts import PART_DESIGN_THREAD_MODELS
from catia_agent_mcpv2.part_design_transform_contracts import PART_DESIGN_TRANSFORM_MODELS
from catia_agent_mcpv2.shape_factory_tools import ARGUMENT_MODELS
from catia_agent_mcpv2.sketch_projection_contracts import SKETCH_PROJECTION_MODELS
from catia_agent_mcpv2.spa_geometry_contracts import SPA_GEOMETRY_MODELS
from catia_agent_mcpv2.sweep_contracts import SWEEP_MODELS


class MockBackend:
    kind = "mock"

    def __init__(self) -> None:
        self.connected = False
        self.documents: dict[str, dict[str, Any]] = {}
        self.active: str | None = None
        self.current_sketch: str | None = None

    def capabilities(self) -> dict[str, Any]:
        return {
            "backend": "mock",
            "connected": self.connected,
            "profiles": {
                "core": True,
                "legacy54": True,
                "surface": True,
                "assembly": True,
                "drawing": False,
                "sheet_metal": False,
                "analysis": False,
                "full": False,
            },
            "warning": "Mock results are not CATIA acceptance evidence.",
        }

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult:
        if tool_name == MESH_TOOL:
            raise UnsupportedCapabilityError("Mock cannot certify STEP-derived mesh publication")
        if tool_name in INSPECTION_NAMES or tool_name in ARGUMENT_MODELS or tool_name in MODIFIER_MODELS or tool_name in DATUM_MODELS or tool_name in JOIN_MODELS or tool_name in LOFT_MODELS or tool_name in SWEEP_MODELS or tool_name in FILL_BLEND_MODELS or tool_name in OFFSET_MODELS or tool_name in PART_DESIGN_SPLIT_MODELS or tool_name in PART_DESIGN_FACE_MODELS or tool_name in PART_DESIGN_HOLE_MODELS or tool_name in PART_DESIGN_THREAD_MODELS or tool_name in PART_DESIGN_TRANSFORM_MODELS or tool_name in GSD_CONNECT_MODELS or tool_name in GSD_HELIX_MODELS or tool_name in GSD_PARALLEL_CURVE_MODELS or tool_name in GSD_SPINE_MODELS or tool_name in GSD_TRANSFORM_MODELS or tool_name in MATERIAL_MODELS or tool_name in SPA_GEOMETRY_MODELS or tool_name in ADMIN_MODELS or tool_name in DESIGN_TABLE_MODELS or tool_name in ASSEMBLY_ADMIN_MODELS or tool_name in SKETCH_PROJECTION_MODELS or tool_name in DOCUMENT_CLOSURE_MODELS or tool_name in DRAFTING_ADVANCED_MODELS:
            raise UnsupportedCapabilityError("Native inspection is not implemented by Mock; use real CATIA")
        if tool_name in {"__capabilities__", "__health__"}:
            return BackendResult(data=self.capabilities(), checks=["mock_backend_identified"])
        if tool_name in LICENSE_MODELS or tool_name.startswith(("catia_sheet_metal_", "catia_analysis_")):
            raise UnsupportedCapabilityError(
                f"{tool_name} requires a real, locally verified licensed workbench"
            )
        method = getattr(self, f"_tool_{tool_name}", None)
        if method:
            return cast(BackendResult, method(arguments))
        if tool_name.startswith("catia_gsd_"):
            return self._generic_feature(tool_name, arguments, family="surface")
        if tool_name in {
            "catia_pad",
            "catia_pocket",
            "catia_shaft",
            "catia_groove",
            "catia_fillet",
            "catia_chamfer",
            "catia_hole",
            "catia_rect_pattern",
            "catia_circ_pattern",
            "catia_mirror",
            "catia_shell",
            "catia_draft",
            "catia_thickness",
        }:
            return self._generic_feature(tool_name, arguments, family="part_design")
        if tool_name.startswith("catia_sketch_"):
            return self._sketch_geometry(tool_name, arguments)
        if tool_name in {
            "catia_fix_constraint",
            "catia_coincidence_constraint",
            "catia_offset_constraint",
            "catia_angle_constraint",
            "catia_move_component",
        }:
            return self._generic_feature(tool_name, arguments, family="assembly")
        return BackendResult(data={"tool": tool_name, "arguments": arguments}, warnings=["MOCK_GENERIC"])

    def close(self) -> None:
        self.connected = False

    def _require_active(self) -> dict[str, Any]:
        if self.active is None:
            raise RuntimeError("No active document")
        return self.documents[self.active]

    def _fingerprint(self) -> str:
        payload = repr((self.active, self.documents)).encode()
        return sha256(payload).hexdigest()

    def _tool_catia_connect(self, arguments: dict[str, Any]) -> BackendResult:
        self.connected = True
        return BackendResult(data={"connected": True, "mode": "mock"}, checks=["backend_explicit_mock"])

    def _tool_catia_disconnect(self, arguments: dict[str, Any]) -> BackendResult:
        self.connected = False
        return BackendResult(data={"connected": False})

    def _new_document(self, kind: str, name: str) -> BackendResult:
        extension = "CATPart" if kind == "Part" else "CATProduct"
        key = name if "." in name else f"{name}.{extension}"
        self.documents[key] = {"name": key, "kind": kind, "features": [], "parameters": {}}
        self.active = key
        return BackendResult(
            data={"document_id": key, "name": key, "kind": kind}, fingerprint=self._fingerprint()
        )

    def _tool_catia_new_part(self, arguments: dict[str, Any]) -> BackendResult:
        return self._new_document("Part", str(arguments.get("name") or "Part"))

    def _tool_catia_new_product(self, arguments: dict[str, Any]) -> BackendResult:
        return self._new_document("Product", str(arguments.get("name") or "Product"))

    def _tool_catia_list_documents(self, arguments: dict[str, Any]) -> BackendResult:
        return BackendResult(data={"documents": list(self.documents.values()), "active": self.active})

    def _tool_catia_get_active_document_info(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        return BackendResult(data={**document, "document_id": self.active}, fingerprint=self._fingerprint())

    def _tool_catia_close_document(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        name = str(document["name"])
        self.documents.pop(name)
        self.active = next(iter(self.documents), None)
        return BackendResult(data={"closed": name, "active": self.active})

    def _tool_catia_open_document(self, arguments: dict[str, Any]) -> BackendResult:
        path = Path(str(arguments["file_path"]))
        kind = "Product" if path.suffix.casefold() == ".catproduct" else "Part"
        return self._new_document(kind, path.name)

    def _tool_catia_save_document(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        return BackendResult(data={"saved": arguments.get("file_path") or document["name"]})

    def _tool_catia_create_sketch(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        name = str(arguments.get("name") or f"Sketch.{len(document['features']) + 1}")
        feature = {
            "name": name,
            "type": "Sketch",
            "plane": arguments.get("plane", "xy"),
            "geometry": [],
        }
        document["features"].append(feature)
        self.current_sketch = name
        return BackendResult(data=feature, fingerprint=self._fingerprint())

    def _tool_catia_close_sketch(self, arguments: dict[str, Any]) -> BackendResult:
        name = self.current_sketch
        self.current_sketch = None
        return BackendResult(data={"closed_sketch": name}, fingerprint=self._fingerprint())

    def _sketch_geometry(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        if self.current_sketch is None:
            raise RuntimeError("No sketch is open")
        sketch = next(item for item in document["features"] if item["name"] == self.current_sketch)
        entity = {"type": tool_name.removeprefix("catia_sketch_"), **arguments}
        sketch["geometry"].append(entity)
        return BackendResult(
            data={"sketch": self.current_sketch, "entity": entity},
            fingerprint=self._fingerprint(),
        )

    def _tool_catia_sketch_get_geometry(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        sketches = [item for item in document["features"] if item["type"] == "Sketch"]
        return BackendResult(data={"sketches": sketches})

    def _generic_feature(self, tool_name: str, arguments: dict[str, Any], *, family: str) -> BackendResult:
        document = self._require_active()
        feature = {
            "name": str(arguments.get("name") or f"{tool_name}.{len(document['features']) + 1}"),
            "type": tool_name,
            "family": family,
            "arguments": arguments,
        }
        document["features"].append(feature)
        return BackendResult(data={"feature": feature}, fingerprint=self._fingerprint())

    def _tool_catia_list_features(self, arguments: dict[str, Any]) -> BackendResult:
        return BackendResult(
            data={"features": self._require_active()["features"]},
            fingerprint=self._fingerprint(),
        )

    def _tool_catia_list_edges(self, arguments: dict[str, Any]) -> BackendResult:
        return BackendResult(data={"edges": []}, warnings=["MOCK_HAS_NO_BREP_EDGES"])

    def _tool_catia_fillet(self, arguments: dict[str, Any]) -> BackendResult:
        result = self._generic_feature("catia_fillet", arguments, family="part_design")
        if not arguments.get("edge_name") and not arguments.get("object_ref"):
            result.warnings.append("LEGACY_AUTOFILLET_FALLBACK")
        return result

    def _tool_catia_get_parameters(self, arguments: dict[str, Any]) -> BackendResult:
        return BackendResult(data={"parameters": self._require_active()["parameters"]})

    def _tool_catia_set_parameter(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        document["parameters"][str(arguments["name"])] = arguments["value"]
        return BackendResult(data={"parameter": arguments["name"], "value": arguments["value"]})

    def _tool_catia_update_part(self, arguments: dict[str, Any]) -> BackendResult:
        self._require_active()
        return BackendResult(data={"updated": True}, checks=["mock_update"])

    def _tool_catia_get_bounding_box(self, arguments: dict[str, Any]) -> BackendResult:
        self._require_active()
        return BackendResult(data={"min": [0.0, 0.0, 0.0], "max": [100.0, 60.0, 40.0], "unit": "mm"})

    def _tool_catia_get_inertia(self, arguments: dict[str, Any]) -> BackendResult:
        self._require_active()
        return BackendResult(data={"volume_mm3": 240000.0, "mass_kg": None}, warnings=["MOCK_ESTIMATE"])

    def _tool_catia_export(self, arguments: dict[str, Any]) -> BackendResult:
        self._require_active()
        path = Path(str(arguments["file_path"]))
        path.write_text("CATIA Agent MCP v2 mock export\n", encoding="utf-8")
        return BackendResult(data={"path": str(path), "bytes": path.stat().st_size}, checks=["file_created"])

    def _tool_catia_list_components(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._require_active()
        return BackendResult(data={"components": document.get("components", [])})

    def _tool_catia_list_constraints(self, arguments: dict[str, Any]) -> BackendResult:
        return BackendResult(data={"constraints": []})
