"""CATIA V5 COM backend.

All instances of this class are created and used only by the STA worker.
"""

from __future__ import annotations

import math
import os
import struct
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

import win32com.client
from pypdf import PdfReader, PdfWriter

from catia_agent_mcpv2.admin_contracts import ADMIN_MODELS, ADMIN_MUTATIONS
from catia_agent_mcpv2.assembly_admin_contracts import ASSEMBLY_ADMIN_MODELS, ASSEMBLY_ADMIN_MUTATIONS
from catia_agent_mcpv2.backends.base import (
    BackendResult,
    ProtectedDocumentError,
    UnsupportedCapabilityError,
    VerificationFailureError,
)
from catia_agent_mcpv2.backends.inspection import INSPECTION_NAMES
from catia_agent_mcpv2.completion_contracts import COMPLETION_MODELS, COMPLETION_MUTATIONS
from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS, is_mutation
from catia_agent_mcpv2.config import Settings
from catia_agent_mcpv2.datum_contracts import DATUM_MODELS, DATUM_MUTATIONS
from catia_agent_mcpv2.design_table_contracts import DESIGN_TABLE_MODELS, DESIGN_TABLE_MUTATIONS
from catia_agent_mcpv2.document_closure_contracts import (
    DOCUMENT_CLOSURE_MODELS,
    DOCUMENT_CLOSURE_MUTATIONS,
)
from catia_agent_mcpv2.drafting_advanced_contracts import (
    DRAFTING_ADVANCED_MODELS,
    DRAFTING_ADVANCED_MUTATIONS,
)
from catia_agent_mcpv2.extraction_contracts import EXTRACTION_MODELS, EXTRACTION_MUTATIONS
from catia_agent_mcpv2.fill_blend_contracts import FILL_BLEND_MODELS, FILL_BLEND_MUTATIONS
from catia_agent_mcpv2.gates import MANDATORY_FULL_PROFILES, acceptance_gates
from catia_agent_mcpv2.gsd_connect_contracts import GSD_CONNECT_MODELS, GSD_CONNECT_MUTATIONS
from catia_agent_mcpv2.gsd_extrapolate_contracts import GSD_EXTRAPOLATE_MODELS, GSD_EXTRAPOLATE_MUTATIONS
from catia_agent_mcpv2.gsd_healing_contracts import GSD_HEALING_MODELS, GSD_HEALING_MUTATIONS
from catia_agent_mcpv2.gsd_helix_contracts import GSD_HELIX_MODELS, GSD_HELIX_MUTATIONS
from catia_agent_mcpv2.gsd_parallel_curve_contracts import (
    GSD_PARALLEL_CURVE_MODELS,
    GSD_PARALLEL_CURVE_MUTATIONS,
)
from catia_agent_mcpv2.gsd_spine_contracts import GSD_SPINE_MODELS, GSD_SPINE_MUTATIONS
from catia_agent_mcpv2.gsd_transform_contracts import GSD_TRANSFORM_MODELS, GSD_TRANSFORM_MUTATIONS
from catia_agent_mcpv2.join_contracts import JOIN_MODELS, JOIN_MUTATIONS
from catia_agent_mcpv2.licensed_contracts import LICENSE_MODELS, LICENSE_MUTATIONS
from catia_agent_mcpv2.loft_contracts import LOFT_MODELS, LOFT_MUTATIONS
from catia_agent_mcpv2.material_contracts import MATERIAL_MODELS, MATERIAL_MUTATIONS
from catia_agent_mcpv2.mesh_contracts import MESH_TOOL
from catia_agent_mcpv2.module_contracts import MODULE_MODELS, MODULE_MUTATIONS
from catia_agent_mcpv2.offset_contracts import OFFSET_MODELS, OFFSET_MUTATIONS
from catia_agent_mcpv2.part_design_face_contracts import (
    PART_DESIGN_FACE_MODELS,
    PART_DESIGN_FACE_MUTATIONS,
)
from catia_agent_mcpv2.part_design_hole_contracts import (
    PART_DESIGN_HOLE_MODELS,
    PART_DESIGN_HOLE_MUTATIONS,
)
from catia_agent_mcpv2.part_design_split_contracts import (
    PART_DESIGN_SPLIT_MODELS,
    PART_DESIGN_SPLIT_MUTATIONS,
)
from catia_agent_mcpv2.part_design_thread_contracts import (
    PART_DESIGN_THREAD_MODELS,
    PART_DESIGN_THREAD_MUTATIONS,
)
from catia_agent_mcpv2.part_design_transform_contracts import (
    PART_DESIGN_TRANSFORM_MODELS,
    PART_DESIGN_TRANSFORM_MUTATIONS,
)
from catia_agent_mcpv2.shape_factory_tools import ARGUMENT_MODELS, MUTATIONS, PROFILE
from catia_agent_mcpv2.sketch_projection_contracts import (
    SKETCH_PROJECTION_MODELS,
    SKETCH_PROJECTION_MUTATIONS,
)
from catia_agent_mcpv2.spa_geometry_contracts import SPA_GEOMETRY_MODELS
from catia_agent_mcpv2.sweep_contracts import SWEEP_MODELS, SWEEP_MUTATIONS


class RealComBackend:
    kind = "real"

    MUTATING_TOOLS = {
        "catia_new_part",
        "catia_new_product",
        "catia_open_document",
        "catia_save_document",
        "catia_close_document",
        "catia_create_sketch",
        "catia_close_sketch",
        "catia_sketch_line",
        "catia_sketch_rectangle",
        "catia_sketch_centered_rectangle",
        "catia_sketch_circle",
        "catia_sketch_arc",
        "catia_sketch_ellipse",
        "catia_sketch_polyline",
        "catia_sketch_polygon",
        "catia_sketch_slot",
        "catia_sketch_spline",
        "catia_sketch_point",
        "catia_sketch_constraint",
        "catia_edit_sketch",
        "catia_remove_sketch_constraint",
        "catia_delete_sketch_geometry",
        "catia_create_parameter",
        "catia_create_formula",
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
        "catia_add_component",
        "catia_add_new_part",
        "catia_fix_constraint",
        "catia_coincidence_constraint",
        "catia_offset_constraint",
        "catia_angle_constraint",
        "catia_move_component",
        "catia_update_product",
        "catia_check_interference",
        "catia_new_drawing",
        "catia_drawing_add_sheet",
        "catia_drawing_add_generative_view",
        "catia_drawing_add_section_view",
        "catia_drawing_add_dimension",
        "catia_drawing_add_annotation",
        "catia_drawing_export",
        "catia_set_parameter",
        "catia_update_part",
    }

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.app: Any = None
        self.current_sketch: Any | None = None
        self.current_factory: Any | None = None
        self.last_sketch_name: str | None = None
        self.last_sketch_point: tuple[float, float] | None = None
        self.active_geoset_name: str | None = None
        self.drawing_source_files: set[Path] = set()

    def close(self) -> None:
        self.current_factory = None
        self.current_sketch = None
        self.active_geoset_name = None
        self.drawing_source_files.clear()
        self.app = None

    def capabilities(self) -> dict[str, Any]:
        connected = self._is_connected()
        active_kind: str | None = None
        surface = False
        if connected:
            try:
                document = self._active_document()
                active_kind = self._document_kind(document)
                surface = active_kind == "Part" and hasattr(document.Part, "HybridShapeFactory")
            except Exception:
                pass
        gates = acceptance_gates()
        profile_status = {
            profile: connected and bool(gates[profile]["passed"]) for profile in MANDATORY_FULL_PROFILES
        }
        return {
            "backend": "real",
            "connected": connected,
            "catia_caption": self._caption() if connected else None,
            "active_document_kind": active_kind,
            "profiles": {
                "core": profile_status["core"],
                "legacy54": connected,
                "surface": profile_status["surface"],
                "assembly": profile_status["assembly"],
                "drawing": profile_status["drawing"],
                "sheet_metal": False,
                "analysis": False,
                "full": all(profile_status.values()),
            },
            "acceptance_gates": gates,
            "probed_features": {
                "hybrid_shape_factory": surface,
                "sheet_metal_license": False,
                "analysis_elfini_license": False,
            },
            "unsupported_reason": {
                "sheet_metal": "No licensed Sheet Metal workbench was verified on this machine.",
                "analysis": "No licensed Analysis/ELFINI workbench was verified on this machine.",
            },
        }

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult:
        if tool_name in MUTATIONS and PROFILE not in self.settings.profiles and "all_tools" not in self.settings.profiles:
            raise UnsupportedCapabilityError("ShapeFactory experimental profile is disabled")
        if tool_name == MESH_TOOL:
            from catia_agent_mcpv2.mesh_publication import publish
            return publish(arguments)
        if tool_name in {"__capabilities__", "__health__"}:
            return BackendResult(data=self.capabilities(), checks=["sta_com_probe"])
        if tool_name == "catia_connect":
            return self._op_connect(arguments)
        if tool_name == "catia_disconnect":
            return self._op_disconnect(arguments)
        if tool_name in LICENSE_MODELS or tool_name.startswith(("catia_sheet_metal_", "catia_analysis_")):
            raise UnsupportedCapabilityError(f"{tool_name} requires a locally verified licensed workbench")
        self._ensure_connected()
        if tool_name in CONCEPT_MODELS:
            from catia_agent_mcpv2.backends.concept import execute
            expected = arguments.pop("_expected_document_id", None)
            if expected and expected != self._document_id():
                raise ProtectedDocumentError("Active document differs from explicit concept document_id")
            if is_mutation(tool_name, arguments):
                self._assert_mutable()
            return execute(self, tool_name, arguments)
        expected_document = arguments.pop("_expected_document_id", None)
        if (expected_document and tool_name not in {"catia_new_part", "catia_new_product", "catia_new_drawing", "catia_open_document"}
                and expected_document != self._document_id()):
            raise ProtectedDocumentError("Active document differs from explicit document_id")
        if tool_name in self.MUTATING_TOOLS | MUTATIONS | DATUM_MUTATIONS | JOIN_MUTATIONS | LOFT_MUTATIONS | SWEEP_MUTATIONS | FILL_BLEND_MUTATIONS | OFFSET_MUTATIONS | PART_DESIGN_SPLIT_MUTATIONS | PART_DESIGN_FACE_MUTATIONS | PART_DESIGN_HOLE_MUTATIONS | PART_DESIGN_THREAD_MUTATIONS | PART_DESIGN_TRANSFORM_MUTATIONS | MODULE_MUTATIONS | EXTRACTION_MUTATIONS | GSD_CONNECT_MUTATIONS | GSD_EXTRAPOLATE_MUTATIONS | GSD_HEALING_MUTATIONS | GSD_HELIX_MUTATIONS | GSD_PARALLEL_CURVE_MUTATIONS | GSD_SPINE_MUTATIONS | GSD_TRANSFORM_MUTATIONS | MATERIAL_MUTATIONS | COMPLETION_MUTATIONS | LICENSE_MUTATIONS | ADMIN_MUTATIONS | DESIGN_TABLE_MUTATIONS | ASSEMBLY_ADMIN_MUTATIONS | SKETCH_PROJECTION_MUTATIONS | DOCUMENT_CLOSURE_MUTATIONS | DRAFTING_ADVANCED_MUTATIONS and tool_name not in {
            "catia_new_part",
            "catia_new_product",
            "catia_new_drawing",
            "catia_open_document",
        }:
            self._assert_mutable()
        if tool_name in EXTRACTION_MODELS:
            from catia_agent_mcpv2.backends.extraction import execute as execute_extraction
            return execute_extraction(self, tool_name, arguments)
        if tool_name in GSD_EXTRAPOLATE_MODELS:
            from catia_agent_mcpv2.backends.gsd_extrapolate import execute as execute_extrapolate
            return execute_extrapolate(self, tool_name, arguments)
        if tool_name in GSD_HEALING_MODELS:
            from catia_agent_mcpv2.backends.gsd_healing import execute as execute_healing
            return execute_healing(self, tool_name, arguments)
        if tool_name in GSD_HELIX_MODELS:
            from catia_agent_mcpv2.backends.gsd_helix import execute as execute_helix
            return execute_helix(self, tool_name, arguments)
        if tool_name in GSD_PARALLEL_CURVE_MODELS:
            from catia_agent_mcpv2.backends.gsd_parallel_curve import execute as execute_parallel_curve
            return execute_parallel_curve(self, tool_name, arguments)
        if tool_name in GSD_SPINE_MODELS:
            from catia_agent_mcpv2.backends.gsd_spine import execute as execute_spine
            return execute_spine(self, tool_name, arguments)
        if tool_name in GSD_CONNECT_MODELS:
            from catia_agent_mcpv2.backends.gsd_connect import execute as execute_gsd_connect
            return execute_gsd_connect(self, tool_name, arguments)
        if tool_name in GSD_TRANSFORM_MODELS:
            from catia_agent_mcpv2.backends.gsd_transform import execute as execute_gsd_transform
            return execute_gsd_transform(self, tool_name, arguments)
        if tool_name in MATERIAL_MODELS:
            from catia_agent_mcpv2.backends.materials import execute as execute_material
            return execute_material(self, tool_name, arguments)
        if tool_name in SPA_GEOMETRY_MODELS:
            from catia_agent_mcpv2.backends.spa_geometry import execute as execute_spa_geometry
            return execute_spa_geometry(self, tool_name, arguments)
        if tool_name in PART_DESIGN_SPLIT_MODELS:
            from catia_agent_mcpv2.backends.part_design_split import execute as execute_part_design_split
            return execute_part_design_split(self, tool_name, arguments)
        if tool_name in PART_DESIGN_FACE_MODELS:
            from catia_agent_mcpv2.backends.part_design_face import execute as execute_part_design_face
            return execute_part_design_face(self, tool_name, arguments)
        if tool_name in PART_DESIGN_HOLE_MODELS:
            from catia_agent_mcpv2.backends.part_design_hole import execute as execute_part_design_hole
            return execute_part_design_hole(self, tool_name, arguments)
        if tool_name in PART_DESIGN_THREAD_MODELS:
            from catia_agent_mcpv2.backends.part_design_thread import execute as execute_part_design_thread
            return execute_part_design_thread(self, tool_name, arguments)
        if tool_name in PART_DESIGN_TRANSFORM_MODELS:
            from catia_agent_mcpv2.backends.part_design_transform import (
                execute as execute_part_design_transform,
            )
            return execute_part_design_transform(self, tool_name, arguments)
        if tool_name in COMPLETION_MODELS:
            from catia_agent_mcpv2.backends.completion_ops import execute as execute_completion
            return execute_completion(self, tool_name, arguments)
        if tool_name in ADMIN_MODELS:
            from catia_agent_mcpv2.backends.admin_ops import execute as execute_admin
            return execute_admin(self, tool_name, arguments)
        if tool_name in DESIGN_TABLE_MODELS:
            from catia_agent_mcpv2.backends.design_tables import execute as execute_design_table
            return execute_design_table(self, tool_name, arguments)
        if tool_name in ASSEMBLY_ADMIN_MODELS:
            from catia_agent_mcpv2.backends.assembly_admin import execute as execute_assembly_admin
            return execute_assembly_admin(self, tool_name, arguments)
        if tool_name in SKETCH_PROJECTION_MODELS:
            from catia_agent_mcpv2.backends.sketch_projection import execute as execute_sketch_projection
            return execute_sketch_projection(self, tool_name, arguments)
        if tool_name in DOCUMENT_CLOSURE_MODELS:
            from catia_agent_mcpv2.backends.document_closure import execute as execute_document_closure
            return execute_document_closure(self, tool_name, arguments)
        if tool_name in DRAFTING_ADVANCED_MODELS:
            from catia_agent_mcpv2.backends.drafting_advanced import execute as execute_drafting
            return execute_drafting(self, tool_name, arguments)
        if tool_name in MODULE_MODELS:
            from catia_agent_mcpv2.backends.module_ops import execute as execute_module
            return execute_module(self, tool_name, arguments)
        if tool_name in OFFSET_MODELS:
            from catia_agent_mcpv2.backends.offsets import execute as execute_offset
            return execute_offset(self, tool_name, arguments)
        if tool_name in FILL_BLEND_MODELS:
            from catia_agent_mcpv2.backends.fills_blends import execute as execute_fill_blend
            return execute_fill_blend(self, tool_name, arguments)
        if tool_name in SWEEP_MODELS:
            from catia_agent_mcpv2.backends.sweeps import execute as execute_sweep
            return execute_sweep(self, tool_name, arguments)
        if tool_name in LOFT_MODELS:
            from catia_agent_mcpv2.backends.lofts import execute as execute_loft
            return execute_loft(self, tool_name, arguments)
        if tool_name in JOIN_MODELS:
            from catia_agent_mcpv2.backends.joins import execute as execute_join
            return execute_join(self, tool_name, arguments)
        if tool_name in DATUM_MODELS:
            from catia_agent_mcpv2.backends.datums import execute as execute_datums
            return execute_datums(self, tool_name, arguments)
        if tool_name in ARGUMENT_MODELS:
            from catia_agent_mcpv2.backends.shape_factory import execute as execute_shape

            return execute_shape(self, tool_name, arguments)
        if tool_name in INSPECTION_NAMES:
            from catia_agent_mcpv2.backends.inspection import execute as inspect_read_only

            return inspect_read_only(self, tool_name)
        method = getattr(self, f"_op_{tool_name.removeprefix('catia_')}", None)
        if method is None:
            if tool_name.startswith("catia_gsd_"):
                return self._execute_gsd(tool_name, arguments)
            raise UnsupportedCapabilityError(f"{tool_name} is not implemented by the verified real backend")
        result: BackendResult = method(arguments)
        if result.fingerprint is None and self._is_connected() and int(self.app.Documents.Count) > 0:
            result.fingerprint = self._fingerprint()
        return result

    def _is_connected(self) -> bool:
        if self.app is None:
            return False
        try:
            _ = self.app.Caption
            return True
        except Exception:
            self.app = None
            return False

    def _caption(self) -> str:
        return str(self.app.Caption) if self.app is not None else ""

    def _ensure_connected(self) -> None:
        if not self._is_connected():
            self._op_connect({})

    def _op_connect(self, arguments: dict[str, Any]) -> BackendResult:
        if self._is_connected():
            return BackendResult(
                data={"connected": True, "caption": self._caption(), "launched": False},
                checks=["sta_connection_alive"],
            )
        try:
            raw = win32com.client.GetActiveObject("CATIA.Application")
            self.app = win32com.client.dynamic.Dispatch(raw)
            return BackendResult(
                data={"connected": True, "caption": self._caption(), "launched": False},
                checks=["attached_existing_catia"],
            )
        except Exception as attach_error:
            if not self.settings.auto_launch:
                raise RuntimeError(
                    "CATIA is not connected and automatic launch is disabled"
                ) from attach_error
        raw = win32com.client.Dispatch("CATIA.Application")
        self.app = win32com.client.dynamic.Dispatch(raw)
        self.app.Visible = self.settings.visible
        return BackendResult(
            data={"connected": True, "caption": self._caption(), "launched": True},
            checks=["catia_launched_on_sta"],
        )

    def _op_disconnect(self, arguments: dict[str, Any]) -> BackendResult:
        self.close()
        return BackendResult(data={"connected": False, "catia_process_closed": False})

    def _active_document(self) -> Any:
        if self.app is None:
            raise RuntimeError("CATIA is not connected")
        try:
            return win32com.client.dynamic.Dispatch(self.app.ActiveDocument)
        except Exception as exc:
            raise RuntimeError("No active document in CATIA") from exc

    def _document_kind(self, document: Any) -> str:
        name = str(getattr(document, "Name", ""))
        suffix = Path(name).suffix.casefold()
        if suffix == ".catpart":
            return "Part"
        if suffix == ".catproduct":
            return "Product"
        if suffix == ".catdrawing":
            return "Drawing"
        try:
            _ = document.Part
            return "Part"
        except Exception:
            pass
        try:
            _ = document.Product
            return "Product"
        except Exception:
            return "Unknown"

    def _document_id(self, document: Any | None = None) -> str:
        doc = document or self._active_document()
        try:
            full_name = str(doc.FullName)
            if full_name:
                return full_name
        except Exception:
            pass
        return str(doc.Name)

    def _assert_mutable(self) -> None:
        document = self._active_document()
        name = str(document.Name).casefold()
        if name in self.settings.protected_documents:
            raise ProtectedDocumentError(f"protected document cannot be modified: {document.Name}")

    def _active_part(self) -> Any:
        document = self._active_document()
        try:
            return win32com.client.dynamic.Dispatch(document.Part)
        except Exception as exc:
            raise RuntimeError("Active document is not a CATPart") from exc

    def _main_body(self) -> Any:
        part = self._active_part()
        selected = getattr(self, "concept_working_body", None)
        if selected and selected[0] == self._document_id():
            return win32com.client.dynamic.Dispatch(part.Bodies.Item(selected[1]))
        try:
            return win32com.client.dynamic.Dispatch(part.MainBody)
        except Exception:
            bodies = part.Bodies
            if bodies.Count == 0:
                return bodies.Add()
            return win32com.client.dynamic.Dispatch(bodies.Item(1))

    def _active_product(self) -> Any:
        try:
            return win32com.client.dynamic.Dispatch(self._active_document().Product)
        except Exception as exc:
            raise RuntimeError("Active document is not a CATProduct") from exc

    def _origin_planes(self) -> dict[str, Any]:
        origin = self._active_part().OriginElements
        return {"xy": origin.PlaneXY, "yz": origin.PlaneYZ, "zx": origin.PlaneZX}

    def _refresh(self) -> None:
        try:
            self.app.ActiveWindow.ActiveViewer.Reframe()
        except Exception:
            pass

    def _fingerprint(self) -> str:
        document = self._active_document()
        facts: list[Any] = [str(document.Name), self._document_kind(document)]
        try:
            part = document.Part
            body = part.MainBody
            facts.extend((body.Shapes.Count, body.Sketches.Count, part.Bodies.Count))
        except Exception:
            pass
        try:
            facts.append(bool(document.Saved))
        except Exception:
            pass
        return sha256(repr(facts).encode()).hexdigest()

    def _op_new_part(self, arguments: dict[str, Any]) -> BackendResult:
        document = win32com.client.dynamic.Dispatch(self.app.Documents.Add("Part"))
        name = arguments.get("name")
        warnings: list[str] = []
        if name:
            try:
                document.Product.PartNumber = str(name)
            except Exception:
                warnings.append("PART_NUMBER_NOT_SET")
        return BackendResult(
            data={
                "document_id": self._document_id(document),
                "name": str(document.Name),
                "kind": "Part",
            },
            warnings=warnings,
            checks=["new_part_created"],
        )

    def _op_new_product(self, arguments: dict[str, Any]) -> BackendResult:
        document = win32com.client.dynamic.Dispatch(self.app.Documents.Add("Product"))
        name = arguments.get("name")
        if name:
            document.Product.PartNumber = str(name)
        return BackendResult(
            data={
                "document_id": self._document_id(document),
                "name": str(document.Name),
                "kind": "Product",
            },
            checks=["new_product_created"],
        )

    def _op_open_document(self, arguments: dict[str, Any]) -> BackendResult:
        requested = Path(str(arguments["file_path"])).resolve()
        for index in range(1, self.app.Documents.Count + 1):
            candidate = win32com.client.dynamic.Dispatch(self.app.Documents.Item(index))
            if Path(str(candidate.FullName)).resolve() == requested:
                candidate.Activate()
                return BackendResult(data={"document_id": self._document_id(candidate),
                    "name": str(candidate.Name), "kind": self._document_kind(candidate), "reused": True},
                    checks=["existing_document_activated"])
        document = win32com.client.dynamic.Dispatch(self.app.Documents.Open(str(arguments["file_path"])))
        return BackendResult(
            data={
                "document_id": self._document_id(document),
                "name": str(document.Name),
                "kind": self._document_kind(document),
            },
            checks=["document_opened"],
        )

    def _op_save_document(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._active_document()
        target = arguments.get("file_path")
        if target:
            document.SaveAs(str(target))
        else:
            document.Save()
        return BackendResult(
            data={"document_id": self._document_id(document), "path": str(target or document.FullName)},
            checks=["document_saved"],
        )

    def _op_close_document(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._active_document()
        name = str(document.Name)
        if bool(arguments.get("save")):
            document.Save()
        document.Close()
        self.current_sketch = None
        self.current_factory = None
        return BackendResult(data={"closed": name, "saved": bool(arguments.get("save"))})

    def _op_list_documents(self, arguments: dict[str, Any]) -> BackendResult:
        documents: list[dict[str, Any]] = []
        active_name = None
        try:
            active_name = str(self.app.ActiveDocument.Name)
        except Exception:
            pass
        collection = self.app.Documents
        for index in range(1, collection.Count + 1):
            document = win32com.client.dynamic.Dispatch(collection.Item(index))
            documents.append(
                {
                    "index": index,
                    "document_id": self._document_id(document),
                    "name": str(document.Name),
                    "kind": self._document_kind(document),
                    "active": str(document.Name) == active_name,
                    "protected": str(document.Name).casefold() in self.settings.protected_documents,
                }
            )
        return BackendResult(data={"documents": documents, "active": active_name})

    def _op_get_active_document_info(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._active_document()
        data: dict[str, Any] = {
            "document_id": self._document_id(document),
            "name": str(document.Name),
            "kind": self._document_kind(document),
            "protected": str(document.Name).casefold() in self.settings.protected_documents,
        }
        try:
            data["saved"] = bool(document.Saved)
            data["full_name"] = str(document.FullName)
        except Exception:
            pass
        return BackendResult(data=data, checks=["active_document_inspected"])

    def _op_create_sketch(self, arguments: dict[str, Any]) -> BackendResult:
        if self.current_sketch is not None:
            raise ValueError("close the current sketch before creating another")
        plane_key = str(arguments.get("plane") or "xy").casefold()
        part = self._active_part()
        body = self._main_body()
        part.InWorkObject = body
        support_name = str(arguments.get("support_name") or "").strip()
        if support_name:
            reference = self._named_reference(support_name)
            support_label = support_name
        else:
            if plane_key not in self._origin_planes():
                raise ValueError("plane must be xy, yz, or zx")
            reference = part.CreateReferenceFromObject(self._origin_planes()[plane_key])
            support_label = plane_key
        sketch = win32com.client.dynamic.Dispatch(body.Sketches.Add(reference))
        if arguments.get("name"):
            sketch.Name = str(arguments["name"])
        self.current_sketch = sketch
        self.current_factory = win32com.client.dynamic.Dispatch(sketch.OpenEdition())
        self.last_sketch_name = str(sketch.Name)
        return BackendResult(
            data={"name": str(sketch.Name), "plane": plane_key, "support": support_label, "open": True},
            checks=["sketch_opened_for_edition"] + (["named_sketch_support"] if support_name else []),
        )

    def _require_sketch(self) -> tuple[Any, Any]:
        if self.current_sketch is None or self.current_factory is None:
            raise RuntimeError("No sketch is open for edition")
        return self.current_sketch, self.current_factory

    def _op_close_sketch(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, _ = self._require_sketch()
        name = str(sketch.Name)
        sketch.CloseEdition()
        self.current_sketch = None
        self.current_factory = None
        self._active_part().UpdateObject(sketch)
        self._refresh()
        return BackendResult(data={"name": name, "open": False}, checks=["sketch_closed", "part_updated"])

    def _op_sketch_line(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        line = factory.CreateLine(
            float(arguments["x1"]),
            float(arguments["y1"]),
            float(arguments["x2"]),
            float(arguments["y2"]),
        )
        is_centerline = bool(arguments.get("centerline"))
        checks: list[str] = []
        if is_centerline:
            sketch.CenterLine = line
            checks.append("sketch_centerline_assigned")
        return BackendResult(
            data={
                "sketch": str(sketch.Name),
                "geometry": str(line.Name),
                "type": "line",
                "centerline": is_centerline,
            },
            checks=checks,
        )

    def _op_sketch_rectangle(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        x1, y1 = float(arguments["x1"]), float(arguments["y1"])
        x2, y2 = float(arguments["x2"]), float(arguments["y2"])
        lines = [
            factory.CreateLine(x1, y1, x2, y1),
            factory.CreateLine(x2, y1, x2, y2),
            factory.CreateLine(x2, y2, x1, y2),
            factory.CreateLine(x1, y2, x1, y1),
        ]
        return BackendResult(
            data={"sketch": str(sketch.Name), "geometry": [str(item.Name) for item in lines], "closed": True},
            checks=["four_lines_created"],
        )

    def _op_sketch_centered_rectangle(self, arguments: dict[str, Any]) -> BackendResult:
        cx, cy = float(arguments.get("cx") or 0), float(arguments.get("cy") or 0)
        width, height = float(arguments["width"]), float(arguments["height"])
        return self._op_sketch_rectangle(
            {"x1": cx - width / 2, "y1": cy - height / 2, "x2": cx + width / 2, "y2": cy + height / 2}
        )

    def _op_sketch_circle(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        circle = factory.CreateClosedCircle(
            float(arguments.get("cx") or 0),
            float(arguments.get("cy") or 0),
            float(arguments["radius"]),
        )
        center = factory.CreatePoint(float(arguments.get("cx") or 0), float(arguments.get("cy") or 0))
        center.Construction = True
        circle.CenterPoint = center
        return BackendResult(
            data={"sketch": str(sketch.Name), "geometry": str(circle.Name), "type": "circle"}
        )

    def _op_sketch_arc(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        start = math.radians(float(arguments["start_angle"]))
        end = math.radians(float(arguments["end_angle"]))
        arc = factory.CreateCircle(
            float(arguments["cx"]),
            float(arguments["cy"]),
            float(arguments["radius"]),
            start,
            end,
        )
        cx, cy, radius = float(arguments["cx"]), float(arguments["cy"]), float(arguments["radius"])
        for attr, x, y in (
            ("CenterPoint", cx, cy),
            ("StartPoint", cx + radius * math.cos(start), cy + radius * math.sin(start)),
            ("EndPoint", cx + radius * math.cos(end), cy + radius * math.sin(end)),
        ):
            point = factory.CreatePoint(x, y)
            point.Construction = True
            setattr(arc, attr, point)
        return BackendResult(data={"sketch": str(sketch.Name), "geometry": str(arc.Name), "type": "arc"})

    @staticmethod
    def _rename_geometry(items: list[Any], prefix: str | None) -> list[str]:
        names = []
        for index, item in enumerate(items, start=1):
            if prefix:
                item.Name = f"{prefix}.{index}"
            names.append(str(item.Name))
        return names

    def _op_sketch_ellipse(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        angle = math.radians(float(arguments.get("angle") or 0.0))
        major_x, major_y = math.cos(angle), math.sin(angle)
        cx, cy = float(arguments.get("cx") or 0.0), float(arguments.get("cy") or 0.0)
        major = float(arguments["major_radius"])
        minor = float(arguments["minor_radius"])
        ellipse = factory.CreateClosedEllipse(cx, cy, cx + major_x, cy + major_y, major, minor)
        if arguments.get("name"):
            ellipse.Name = str(arguments["name"])
        center = factory.CreatePoint(cx, cy)
        center.Construction = True
        try:
            ellipse.CenterPoint = center
        except Exception:
            pass
        return BackendResult(
            data={
                "sketch": str(sketch.Name),
                "geometry": str(ellipse.Name),
                "type": "ellipse",
                "center": [cx, cy],
                "major_radius": major,
                "minor_radius": minor,
                "angle": float(arguments.get("angle") or 0.0),
            },
            checks=["native_ellipse_created"],
        )

    def _op_sketch_polyline(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        points = [(float(point["x"]), float(point["y"])) for point in arguments["points"]]
        segments = [factory.CreateLine(a[0], a[1], b[0], b[1]) for a, b in zip(points, points[1:], strict=False)]
        closed = bool(arguments.get("closed"))
        if closed:
            a, b = points[-1], points[0]
            segments.append(factory.CreateLine(a[0], a[1], b[0], b[1]))
        names = self._rename_geometry(segments, arguments.get("name_prefix"))
        return BackendResult(
            data={"sketch": str(sketch.Name), "geometry": names, "type": "polyline", "closed": closed},
            checks=["polyline_segments_created"] + (["closed_profile"] if closed else []),
        )

    def _op_sketch_polygon(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        cx, cy = float(arguments.get("cx") or 0.0), float(arguments.get("cy") or 0.0)
        radius = float(arguments["radius"])
        sides = int(arguments["sides"])
        start = math.radians(float(arguments.get("angle") or 0.0))
        points = [
            (
                cx + radius * math.cos(start + 2.0 * math.pi * index / sides),
                cy + radius * math.sin(start + 2.0 * math.pi * index / sides),
            )
            for index in range(sides)
        ]
        segments = [
            factory.CreateLine(a[0], a[1], b[0], b[1])
            for a, b in zip(points, [*points[1:], points[0]], strict=True)
        ]
        names = self._rename_geometry(segments, arguments.get("name_prefix"))
        return BackendResult(
            data={
                "sketch": str(sketch.Name),
                "geometry": names,
                "type": "polygon",
                "closed": True,
                "sides": sides,
                "radius": radius,
                "angle": float(arguments.get("angle") or 0.0),
            },
            checks=["polygon_segments_created", "closed_profile"],
        )

    def _op_sketch_slot(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        cx, cy = float(arguments.get("cx") or 0.0), float(arguments.get("cy") or 0.0)
        length, width = float(arguments["length"]), float(arguments["width"])
        radius = width / 2.0
        half_center_distance = (length - width) / 2.0
        theta = math.radians(float(arguments.get("angle") or 0.0))
        ux, uy = math.cos(theta), math.sin(theta)
        nx, ny = -uy, ux
        left = (cx - ux * half_center_distance, cy - uy * half_center_distance)
        right = (cx + ux * half_center_distance, cy + uy * half_center_distance)
        left_top = (left[0] + nx * radius, left[1] + ny * radius)
        right_top = (right[0] + nx * radius, right[1] + ny * radius)
        right_bottom = (right[0] - nx * radius, right[1] - ny * radius)
        left_bottom = (left[0] - nx * radius, left[1] - ny * radius)
        top = factory.CreateLine(left_top[0], left_top[1], right_top[0], right_top[1])
        right_arc = factory.CreateCircle(right[0], right[1], radius, theta - math.pi / 2.0, theta + math.pi / 2.0)
        bottom = factory.CreateLine(right_bottom[0], right_bottom[1], left_bottom[0], left_bottom[1])
        left_arc = factory.CreateCircle(left[0], left[1], radius, theta + math.pi / 2.0, theta + 3.0 * math.pi / 2.0)
        items = [top, right_arc, bottom, left_arc]
        names = self._rename_geometry(items, arguments.get("name_prefix"))
        for point in (left, right):
            center = factory.CreatePoint(point[0], point[1])
            center.Construction = True
        return BackendResult(
            data={
                "sketch": str(sketch.Name),
                "geometry": names,
                "type": "slot",
                "closed": True,
                "length": length,
                "width": width,
                "angle": float(arguments.get("angle") or 0.0),
            },
            checks=["two_lines_two_arcs_created", "closed_slot_profile"],
        )

    def _op_sketch_spline(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        points = arguments["points"]
        if len(points) < 2:
            raise ValueError("spline requires at least two points")
        control_points = [factory.CreatePoint(float(point[0]), float(point[1])) for point in points]
        spline = factory.CreateSpline(control_points)
        closing = None
        if bool(arguments.get("closed")):
            closing = factory.CreateLine(
                float(points[-1][0]),
                float(points[-1][1]),
                float(points[0][0]),
                float(points[0][1]),
            )
        return BackendResult(
            data={
                "sketch": str(sketch.Name),
                "geometry": str(spline.Name),
                "closed": closing is not None,
            }
        )

    def _op_sketch_point(self, arguments: dict[str, Any]) -> BackendResult:
        sketch, factory = self._require_sketch()
        x, y = float(arguments["x"]), float(arguments["y"])
        point = factory.CreatePoint(x, y)
        self.last_sketch_point = (x, y)
        return BackendResult(data={"sketch": str(sketch.Name), "geometry": str(point.Name), "type": "point"})

    def _op_sketch_constraint(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import sketch_constraint

        return sketch_constraint(self, arguments)

    def _op_create_parameter(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import create_parameter

        return create_parameter(self, arguments)

    def _op_create_formula(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import create_formula

        return create_formula(self, arguments)

    def _op_audit_sketch(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import audit_sketch

        return audit_sketch(self, arguments)

    def _op_audit_parameters(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import audit_parameters

        return audit_parameters(self, arguments)

    def _op_edit_sketch(self, arguments: dict[str, Any]) -> BackendResult:
        if self.current_sketch is not None:
            raise ValueError("close the current sketch before editing another")
        sketch = self._last_sketch(str(arguments["sketch_name"]))
        self._active_part().InWorkObject = sketch
        self.current_sketch = sketch
        self.current_factory = win32com.client.dynamic.Dispatch(sketch.OpenEdition())
        return BackendResult(data={"name": str(sketch.Name), "open": True}, checks=["named_sketch_opened"])

    def _op_remove_sketch_constraint(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import constraint_row

        sketch, _ = self._require_sketch()
        name = str(arguments["constraint_name"])
        before = constraint_row(sketch.Constraints.Item(name))
        count = int(sketch.Constraints.Count)
        sketch.Constraints.Remove(name)
        sketch.Evaluate()
        if int(sketch.Constraints.Count) != count - 1:
            raise VerificationFailureError("constraint removal count mismatch")
        return BackendResult(data={"sketch": str(sketch.Name), "removed": before}, checks=["exact_named_constraint_removed"])

    def _op_delete_sketch_geometry(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import sketch_geometry

        sketch, _ = self._require_sketch()
        name = str(arguments["geometry_name"])
        elements = sketch.GeometricElements
        before_geometry, before_errors = sketch_geometry(sketch)
        matches = [row for row in before_geometry if row["name"] == name]
        if len(matches) != 1:
            raise VerificationFailureError(f"Sketch geometry name must resolve once; found {len(matches)}")
        if matches[0].get("type") == "Axis2D":
            raise ValueError("Axis2D cannot be deleted")
        before_count = int(elements.Count)
        try:
            elements.Remove(name)
        except Exception:
            selection = self._active_document().Selection
            selection.Clear()
            try:
                selection.Add(elements.Item(name))
                selection.Delete()
            finally:
                selection.Clear()
        sketch.Evaluate()
        after_geometry, after_errors = sketch_geometry(sketch)
        if any(row["name"] == name for row in after_geometry) or int(elements.Count) != before_count - 1:
            raise VerificationFailureError("Sketch geometry deletion readback failed")
        return BackendResult(
            data={
                "sketch": str(sketch.Name),
                "deleted": matches[0],
                "remaining_geometry": after_geometry,
                "read_errors_before": before_errors,
                "read_errors_after": after_errors,
            },
            checks=["exact_named_geometry_deleted", "native_geometry_count_decremented"],
        )

    def _op_sketch_get_geometry(self, arguments: dict[str, Any]) -> BackendResult:
        sketch = self.current_sketch
        if sketch is None:
            body = self._main_body()
            if body.Sketches.Count == 0:
                return BackendResult(data={"geometry": []})
            sketch = body.Sketches.Item(body.Sketches.Count)
        elements = sketch.GeometricElements
        geometry = []
        for index in range(1, elements.Count + 1):
            item = elements.Item(index)
            geometry.append({"index": index, "name": str(item.Name)})
        return BackendResult(data={"sketch": str(sketch.Name), "geometry": geometry})

    def _last_sketch(self, name: str | None = None) -> Any:
        sketches = self._main_body().Sketches
        if name:
            return win32com.client.dynamic.Dispatch(sketches.Item(name))
        if sketches.Count == 0:
            raise RuntimeError("No sketch exists in the active body")
        return win32com.client.dynamic.Dispatch(sketches.Item(sketches.Count))

    def _last_shape(self, name: str | None = None) -> Any:
        shapes = self._main_body().Shapes
        if name:
            return win32com.client.dynamic.Dispatch(shapes.Item(name))
        if shapes.Count == 0:
            raise RuntimeError("No Part Design feature exists in the active body")
        return win32com.client.dynamic.Dispatch(shapes.Item(shapes.Count))

    def _shape_factory(self) -> Any:
        return win32com.client.dynamic.Dispatch(self._active_part().ShapeFactory)

    def _finish_feature(self, feature: Any, feature_type: str) -> BackendResult:
        part = self._active_part()
        part.UpdateObject(feature)
        self._refresh()
        parameter_refs = {}
        if feature_type in {"Pad", "Pocket"}:
            parameter_refs["first_limit"] = str(feature.FirstLimit.Dimension.Name)
        if feature_type == "Hole":
            parameter_refs["diameter"] = str(feature.Diameter.Name)
            parameter_refs["depth"] = str(feature.BottomLimit.Dimension.Name)
        if feature_type == "Fillet":
            parameter_refs["radius"] = str(feature.Radius.Name)
        return BackendResult(
            data={"name": str(feature.Name), "type": feature_type, "parameter_refs": parameter_refs},
            checks=["feature_created", "part_update_object"],
        )

    def _op_pad(self, arguments: dict[str, Any]) -> BackendResult:
        feature = win32com.client.dynamic.Dispatch(
            self._shape_factory().AddNewPad(
                self._last_sketch(arguments.get("sketch_name")),
                float(arguments["height"]),
            )
        )
        direction = str(arguments.get("direction") or "normal")
        if arguments.get("name"):
            feature.Name = str(arguments["name"])
        if bool(arguments.get("symmetric")) or direction == "both":
            feature.IsSymmetric = True
        elif direction == "reverse":
            feature.DirectionOrientation = 1
        return self._finish_feature(feature, "Pad")

    def _op_pocket(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar

        direction = str(arguments.get("direction") or "normal").casefold()
        if direction not in {"normal", "reverse", "auto_into_material"}:
            raise ValueError("direction must be normal, reverse, or auto_into_material")
        verify_material = direction == "auto_into_material" or bool(
            arguments.get("verify_material_removal")
        )
        volume_before = self._body_volume_mm3_best_effort() if verify_material else None
        feature = win32com.client.dynamic.Dispatch(
            self._shape_factory().AddNewPocket(
                self._last_sketch(arguments.get("sketch_name")),
                float(arguments["depth"]),
            )
        )
        final_direction = "normal"
        if arguments.get("name"):
            feature.Name = str(arguments["name"])
        if direction == "reverse":
            put_scalar(feature, "DirectionOrientation", 1)
            final_direction = "reverse"
        result = self._finish_feature(feature, "Pocket")
        # Reassert the requested orientation after initialization via an explicit
        # property call, then read the actual COM property back.
        wanted_orientation = 1 if direction == "reverse" else 0
        put_scalar(feature, "DirectionOrientation", wanted_orientation)
        self._active_part().UpdateObject(feature)
        self._refresh()
        if int(get_scalar(feature, "DirectionOrientation")) != wanted_orientation:
            raise VerificationFailureError("Pocket orientation readback differs from request")
        self._active_part().Update()
        volume_after = self._body_volume_mm3_best_effort() if verify_material else None
        tolerance = max(1e-6, abs(volume_before or 0.0) * 1e-9)
        removed = (
            volume_before - volume_after
            if volume_before is not None and volume_after is not None
            else None
        )
        if direction == "auto_into_material" and removed is not None and removed <= tolerance:
            put_scalar(feature, "DirectionOrientation", 1)
            self._active_part().UpdateObject(feature)
            self._active_part().Update()
            self._refresh()
            final_direction = "reverse"
            volume_after = self._body_volume_mm3_best_effort()
            removed = (
                volume_before - volume_after
                if volume_before is not None and volume_after is not None
                else None
            )
            result.checks.append("pocket_orientation_inverted_once")
        if verify_material and volume_before is None:
            result.warnings.append("POCKET_MATERIAL_DELTA_UNAVAILABLE")
        elif verify_material and (removed is None or removed <= tolerance):
            raise VerificationFailureError(
                "Pocket updated but positive material removal could not be verified; inspect the existing "
                "feature and request status before any retry"
            )
        result.data.update(
            {
                "direction": final_direction,
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "material_removed_mm3": removed,
            }
        )
        if removed is not None and removed > tolerance:
            result.checks.append("positive_material_removal")
        return result

    def _op_shaft(self, arguments: dict[str, Any]) -> BackendResult:
        feature = win32com.client.dynamic.Dispatch(
            self._shape_factory().AddNewShaft(self._last_sketch(arguments.get("sketch_name")))
        )
        angle = float(arguments.get("angle") or 360)
        if angle != 360:
            try:
                feature.FirstAngle.Value = angle
            except Exception:
                feature.FirstAngle = angle
        return self._finish_feature(feature, "Shaft")

    def _op_groove(self, arguments: dict[str, Any]) -> BackendResult:
        feature = win32com.client.dynamic.Dispatch(
            self._shape_factory().AddNewGroove(self._last_sketch(arguments.get("sketch_name")))
        )
        angle = float(arguments.get("angle") or 360)
        if angle != 360:
            try:
                feature.FirstAngle.Value = angle
            except Exception:
                feature.FirstAngle = angle
        return self._finish_feature(feature, "Groove")

    def _exact_brep_reference(self, brep_name: str) -> Any:
        """Resolve only the caller supplied BRepName against the current feature.

        There is intentionally no Selection.Search fallback: changing an exact
        request into an all-edge operation is unsafe and non-deterministic.
        """

        if not brep_name.strip():
            raise VerificationFailureError("BRepName must not be empty")
        selection_queries = {
            "Selection_REdge:": ("Topology.CGMEdge,all", "Topology.Edge,all"),
            "Selection_RSur:": ("Topology.CGMFace,all", "Topology.Face,all"),
        }
        queries = next(
            (value for prefix, value in selection_queries.items() if brep_name.startswith(prefix)),
            None,
        )
        if queries is not None:
            # Selection.Reference.DisplayName uses a different serialized syntax
            # from CreateReferenceFromBRepName. Resolve that exact identity only.
            selection = self._active_document().Selection
            saved = [selection.Item2(index).Value for index in range(1, selection.Count2 + 1)]
            try:
                for query in queries:
                    selection.Clear()
                    selection.Search(query)
                    matches = [
                        selection.Item2(index).Reference
                        for index in range(1, selection.Count2 + 1)
                        if str(selection.Item2(index).Reference.DisplayName) == brep_name
                    ]
                    if len(matches) == 1:
                        return matches[0]
                    if len(matches) > 1:
                        raise VerificationFailureError(
                            f"Exact selected topology must resolve once; found {len(matches)}"
                        )
                raise VerificationFailureError("Exact selected topology did not resolve")
            finally:
                selection.Clear()
                for value in saved:
                    selection.Add(value)
        try:
            return self._active_part().CreateReferenceFromBRepName(brep_name, self._last_shape())
        except Exception as exc:
            raise VerificationFailureError(
                f"Exact BRepName could not be resolved against the current feature: {brep_name}"
            ) from exc

    def _topology_reference(self, topology: str, requested_name: str | None = None) -> Any:
        if topology != "Edge" or not requested_name:
            raise VerificationFailureError(f"An exact BRepName is required for {topology}")
        return self._exact_brep_reference(requested_name)

    def _op_fillet(self, arguments: dict[str, Any]) -> BackendResult:
        factory = self._shape_factory()
        radius = float(arguments["radius"])
        object_ref = arguments.get("object_ref")
        requested_name = arguments.get("edge_name")
        edge_names = arguments.get("edge_names")
        if edge_names is not None:
            if not isinstance(edge_names, list) or not edge_names or not all(isinstance(n, str) and n.strip() for n in edge_names):
                raise ValueError("edge_names must be a nonempty list of exact BRepNames")
            if requested_name or object_ref:
                raise ValueError("use edge_names or a single edge reference, not both")
            requested_name = edge_names[0]
        if object_ref is not None:
            if not isinstance(object_ref, dict) or not object_ref.get("brep_name"):
                raise VerificationFailureError("Fillet ObjectRef requires an explicit brep_name")
            requested_name = object_ref["brep_name"]
        if requested_name:
            reference = self._exact_brep_reference(str(requested_name))
            additional_references = [self._exact_brep_reference(n) for n in (edge_names or [])[1:]]
            try:
                feature = factory.AddNewEdgeFilletWithConstantRadius(reference, 1, radius)
                for other_reference in additional_references:
                    feature.AddObjectToFillet(other_reference)
                if arguments.get("name"):
                    feature.Name = str(arguments["name"])
            except Exception as exc:
                raise VerificationFailureError(
                    f"CATIA rejected the exact fillet BRepName at radius {radius}: {requested_name}"
                ) from exc
            return self._finish_feature(win32com.client.dynamic.Dispatch(feature), "Fillet")
        try:
            feature = factory.AddNewAutoFillet(radius, radius)
        except Exception as exc:
            raise RuntimeError(f"CATIA AddNewAutoFillet failed at radius {radius}") from exc
        result = self._finish_feature(win32com.client.dynamic.Dispatch(feature), "Fillet")
        result.warnings.append("LEGACY_AUTOFILLET_FALLBACK")
        result.checks.append("autofillet_legacy_compatibility")
        return result

    def _op_chamfer(self, arguments: dict[str, Any]) -> BackendResult:
        reference = self._topology_reference("Edge", arguments.get("edge_name"))
        feature = self._shape_factory().AddNewChamfer(
            reference,
            1,
            0,
            float(arguments["length"]),
            float(arguments.get("angle") or 45),
        )
        return self._finish_feature(win32com.client.dynamic.Dispatch(feature), "Chamfer")

    def _op_hole(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import get_scalar, put_scalar

        sketch = self._last_sketch(arguments.get("sketch_name"))
        factory = self._shape_factory()
        direction = str(arguments.get("direction") or "reverse").casefold()
        if direction not in {"normal", "reverse", "auto_into_material"}:
            raise ValueError("direction must be normal, reverse, or auto_into_material")
        verify_material = direction == "auto_into_material" or bool(
            arguments.get("verify_material_removal")
        )
        volume_before = self._body_volume_mm3_best_effort() if verify_material else None
        warnings: list[str] = []
        creation_method = "AddNewHoleFromSketch"
        feature = win32com.client.dynamic.Dispatch(
            factory.AddNewHoleFromSketch(sketch, float(arguments["depth"]))
        )
        if arguments.get("name"):
            feature.Name = str(arguments["name"])
        if self.last_sketch_point is not None and not arguments.get("sketch_name"):
            warnings.append("HOLE_POINT_SEED_RETAINED_FOR_LEGACY_COMPATIBILITY")
        try:
            feature.Diameter.Value = float(arguments["diameter"])
        except Exception:
            feature.Diameter = float(arguments["diameter"])
        feature.BottomType = 0
        final_direction = "normal"
        if direction == "reverse":
            feature.Reverse()
            final_direction = "reverse"
        if bool(arguments.get("threaded")):
            feature.ThreadingMode = 1
        result = self._finish_feature(feature, "Hole")
        # Explicitly reassert and read the scalar after feature initialization.
        put_scalar(feature.Diameter, "Value", float(arguments["diameter"]))
        self._active_part().UpdateObject(feature)
        self._refresh()
        if abs(get_scalar(feature.Diameter, "Value") - float(arguments["diameter"])) > 1e-7:
            raise VerificationFailureError("Hole diameter readback differs from request")
        self._active_part().Update()
        volume_after = self._body_volume_mm3_best_effort() if verify_material else None
        tolerance = max(1e-6, abs(volume_before or 0.0) * 1e-9)
        removed = (
            volume_before - volume_after
            if volume_before is not None and volume_after is not None
            else None
        )
        if direction == "auto_into_material" and removed is not None and removed <= tolerance:
            feature.Reverse()
            self._active_part().UpdateObject(feature)
            self._active_part().Update()
            self._refresh()
            final_direction = "reverse"
            volume_after = self._body_volume_mm3_best_effort()
            removed = (
                volume_before - volume_after
                if volume_before is not None and volume_after is not None
                else None
            )
            result.checks.append("hole_direction_reversed_once")
        # Apply the final size by the parameter method after orientation has settled.
        # Measure only after that method-based edit and the complete Part update.
        part = self._active_part()
        diameter_parameter = part.Parameters.Item(str(feature.Diameter.Name))
        diameter_parameter.ValuateFromString(f"{float(arguments['diameter'])}mm")
        part.Update()
        volume_after = self._body_volume_mm3_best_effort() if verify_material else None
        removed = volume_before - volume_after if volume_before is not None and volume_after is not None else None
        result.data["diameter_readback_mm"] = float(diameter_parameter.Value)
        if abs(float(diameter_parameter.Value) - float(arguments["diameter"])) > 1e-7:
            raise VerificationFailureError("Final hole diameter differs after orientation update")
        if verify_material and volume_before is None:
            warnings.append("HOLE_MATERIAL_DELTA_UNAVAILABLE")
        elif verify_material and (removed is None or removed <= tolerance):
            raise VerificationFailureError(
                "Hole updated but positive material removal could not be verified; inspect the existing "
                "feature and request status before any retry"
            )
        result.data.update(
            {
                "creation_method": creation_method,
                "direction": final_direction,
                "volume_before_mm3": volume_before,
                "volume_after_mm3": volume_after,
                "material_removed_mm3": removed,
            }
        )
        result.warnings.extend(warnings)
        if removed is not None and removed > tolerance:
            result.checks.append("positive_material_removal")
        return result

    def _op_rect_pattern(self, arguments: dict[str, Any]) -> BackendResult:
        feature = self._shape_factory().AddNewRectPattern(
            self._last_shape(arguments.get("feature_name")),
            int(arguments["dir1_count"]),
            int(arguments.get("dir2_count") or 1),
            float(arguments["dir1_spacing"]),
            float(arguments.get("dir2_spacing") or 0),
            1,
            1,
            True,
        )
        return self._finish_feature(win32com.client.dynamic.Dispatch(feature), "RectPattern")

    def _op_circ_pattern(self, arguments: dict[str, Any]) -> BackendResult:
        count = int(arguments["count"])
        if count < 2:
            raise ValueError("count must be at least 2")
        spacing = float(arguments.get("angular_spacing") or (360.0 / count))
        axis_name = str(arguments.get("axis_name") or "").strip()
        center_name = str(arguments.get("rotation_center_name") or "").strip()
        if not axis_name or not center_name:
            raise VerificationFailureError(
                "CATIA R31 circular patterns require axis_name and rotation_center_name from stable named datums"
            )
        axis_reference = self._named_reference(axis_name)
        center_reference = self._named_reference(center_name)
        feature = self._shape_factory().AddNewCircPattern(
            self._last_shape(arguments.get("feature_name")),
            1,
            count,
            0.0,
            spacing,
            1,
            1,
            center_reference,
            axis_reference,
            bool(arguments.get("reverse_axis", False)),
            float(arguments.get("rotation_angle") or 0.0),
            bool(arguments.get("radius_aligned", False)),
        )
        result = self._finish_feature(win32com.client.dynamic.Dispatch(feature), "CircPattern")
        result.data.update(
            {
                "instances": count,
                "angular_spacing_deg": spacing,
                "axis_name": axis_name,
                "rotation_center_name": center_name,
                "r31_signature_arity": 12,
            }
        )
        result.checks.extend(["explicit_rotation_axis", "explicit_rotation_center"])
        return result

    def _op_mirror(self, arguments: dict[str, Any]) -> BackendResult:
        plane = str(arguments["plane"]).casefold()
        if plane not in self._origin_planes():
            raise ValueError("plane must be xy, yz, or zx")
        reference = self._active_part().CreateReferenceFromObject(self._origin_planes()[plane])
        feature = self._shape_factory().AddNewMirror(reference)
        return self._finish_feature(win32com.client.dynamic.Dispatch(feature), "Mirror")

    def _op_shell(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.modifiers import execute
        return execute(self, "catia_shell", arguments)

    def _op_draft(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.modifiers import execute
        return execute(self, "catia_draft", arguments)

    def _op_thickness(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.modifiers import execute
        return execute(self, "catia_thickness", arguments)

    def _op_list_faces(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.modifiers import list_faces
        return list_faces(self, arguments)

    def _op_list_features(self, arguments: dict[str, Any]) -> BackendResult:
        part = self._active_part()
        body = self._main_body()
        features: list[dict[str, Any]] = []
        for index in range(1, body.Shapes.Count + 1):
            feature = body.Shapes.Item(index)
            feature_type = str(getattr(feature, "Type", type(feature).__name__))
            try:
                dynamic_feature = win32com.client.dynamic.Dispatch(feature._oleobj_)
                feature_type = str(dynamic_feature._oleobj_.GetTypeInfo().GetDocumentation(-1)[0])
            except Exception:
                pass
            features.append(
                {
                    "index": index,
                    "name": str(feature.Name),
                    "type": feature_type,
                    "up_to_date": bool(part.IsUpToDate(feature)),
                }
            )
        return BackendResult(
            data={"body": str(body.Name), "features": features,
                  "in_work_object": str(part.InWorkObject.Name), "body_count": part.Bodies.Count,
                  "history_tip": str(body.Shapes.Item(body.Shapes.Count).Name) if body.Shapes.Count else None},
            checks=["feature_typeinfo_inspected"],
        )

    def _op_list_edges(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import array_output

        selection = self._active_document().Selection
        selection.Clear()
        searches = []
        for query in ("Topology.Edge,all", "Topology.CGMEdge,all", "CATPrtSearch.Edge,all"):
            selection.Clear()
            try:
                selection.Search(query)
                searches.append({"query": query, "count": selection.Count2})
                if selection.Count2:
                    break
            except Exception as exc:
                searches.append({"query": query, "error": str(exc)})
                continue
        edges = []
        for index in range(1, selection.Count2 + 1):
            selected = selection.Item2(index)
            value = selected.Value
            row = {"index": index, "name": str(getattr(value, "Name", f"Edge.{index}")),
                   "brep_name": str(selected.Reference.DisplayName)}
            try:
                measurable = win32com.client.dynamic.Dispatch(
                    self._spa_workbench().GetMeasurable(selected.Reference)._oleobj_)
                row["length_raw"] = float(measurable.Length)
                row["curve_points_raw"] = array_output(measurable, "GetPointsOnCurve", 9)
            except Exception as exc:
                row["measurement_error"] = str(exc)
            edges.append(row)
        selection.Clear()
        return BackendResult(data={"edges": edges, "searches": searches}, checks=["topology_search"])

    def _op_add_component(self, arguments: dict[str, Any]) -> BackendResult:
        product = self._active_product()
        product.Products.AddComponentsFromFiles([str(arguments["file_path"])], "All")
        product.Update()
        return BackendResult(data={"path": str(arguments["file_path"])}, checks=["component_inserted"])

    def _op_add_new_part(self, arguments: dict[str, Any]) -> BackendResult:
        component = self._active_product().Products.AddNewProduct("Part")
        if arguments.get("name"):
            component.PartNumber = str(arguments["name"])
        return BackendResult(data={"name": str(component.Name), "part_number": str(component.PartNumber)})

    def _component(self, name: str) -> Any:
        return self._active_product().Products.Item(name)

    def _constraints(self) -> Any:
        raw = self._active_product().Connections("CATIAConstraints")
        return win32com.client.dynamic.Dispatch(raw._oleobj_)

    def _component_reference(self, component: Any) -> Any:
        product = self._active_product()
        path = f"{product.PartNumber}/{component.Name}/!{product.PartNumber}/{component.Name}/"
        try:
            return product.CreateReferenceFromName(path)
        except Exception as exc:
            raise VerificationFailureError(
                f"Component occurrence reference could not be resolved exactly: {component.Name}"
            ) from exc

    def _component_geometry_reference(self, component_name: str, element_name: str) -> Any:
        product = self._active_product()
        component = win32com.client.dynamic.Dispatch(self._component(component_name))
        try:
            source_document = win32com.client.dynamic.Dispatch(component.ReferenceProduct.Parent)
            source_part = win32com.client.dynamic.Dispatch(source_document.Part)
        except Exception as exc:
            raise VerificationFailureError(
                f"Component does not resolve to a CATPart reference: {component_name}"
            ) from exc
        key = element_name.casefold().replace("_", " ")
        plane_aliases = {
            "xy": source_part.OriginElements.PlaneXY,
            "xy plane": source_part.OriginElements.PlaneXY,
            "yz": source_part.OriginElements.PlaneYZ,
            "yz plane": source_part.OriginElements.PlaneYZ,
            "zx": source_part.OriginElements.PlaneZX,
            "zx plane": source_part.OriginElements.PlaneZX,
        }
        local_object = plane_aliases.get(key)
        if local_object is None:
            matches: list[Any] = []
            for body_index in range(1, source_part.Bodies.Count + 1):
                body = source_part.Bodies.Item(body_index)
                for index in range(1, body.Shapes.Count + 1):
                    item = body.Shapes.Item(index)
                    if str(item.Name).casefold() == key:
                        matches.append(item)
                for index in range(1, body.Sketches.Count + 1):
                    item = body.Sketches.Item(index)
                    if str(item.Name).casefold() == key:
                        matches.append(item)
            if len(matches) != 1:
                raise VerificationFailureError(
                    f"Component element must resolve exactly once: {component_name}/{element_name}; "
                    f"matches={len(matches)}"
                )
            local_object = matches[0]
        local_reference = source_part.CreateReferenceFromObject(local_object)
        display_name = str(local_reference.DisplayName)
        contextual_path = f"{product.PartNumber}/{component.Name}/!{display_name}"
        try:
            return product.CreateReferenceFromName(contextual_path)
        except Exception as exc:
            raise VerificationFailureError(
                f"Contextual component reference could not be resolved: {contextual_path}"
            ) from exc

    def _op_fix_constraint(self, arguments: dict[str, Any]) -> BackendResult:
        component = self._component(str(arguments["component_name"]))
        constraint = self._constraints().AddMonoEltCst(0, self._component_reference(component))
        self._active_product().Update()
        return BackendResult(
            data={"name": str(constraint.Name), "type": "fix", "status": int(constraint.Status)},
            checks=["assembly_constraint_created", "product_updated"],
        )

    def _bi_constraint(self, arguments: dict[str, Any], code: int, kind: str) -> BackendResult:
        element1 = str(arguments.get("element1") or "xy plane")
        element2 = str(arguments.get("element2") or "xy plane")
        constraint = self._constraints().AddBiEltCst(
            code,
            self._component_geometry_reference(str(arguments["component1"]), element1),
            self._component_geometry_reference(str(arguments["component2"]), element2),
        )
        if kind == "offset":
            constraint.Dimension.Value = float(arguments["offset"])
        if kind == "angle":
            constraint.Dimension.Value = float(arguments["angle"])
        self._active_product().Update()
        return BackendResult(
            data={"name": str(constraint.Name), "type": kind, "status": int(constraint.Status)},
            checks=["assembly_constraint_created", "product_updated"],
        )

    def _op_coincidence_constraint(self, arguments: dict[str, Any]) -> BackendResult:
        return self._bi_constraint(arguments, 2, "coincidence")

    def _op_offset_constraint(self, arguments: dict[str, Any]) -> BackendResult:
        return self._bi_constraint(arguments, 1, "offset")

    def _op_angle_constraint(self, arguments: dict[str, Any]) -> BackendResult:
        return self._bi_constraint(arguments, 6, "angle")

    def _op_move_component(self, arguments: dict[str, Any]) -> BackendResult:
        component = self._component(str(arguments["component_name"]))
        matrix = [0.0] * 12
        returned = component.Position.GetComponents(matrix)
        if isinstance(returned, (list, tuple)) and len(returned) == 12:
            matrix = [float(value) for value in returned]
        if not any(abs(value) > 1e-12 for value in matrix[:9]):
            matrix[:9] = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        rx = math.radians(float(arguments.get("rx") or 0))
        ry = math.radians(float(arguments.get("ry") or 0))
        rz = math.radians(float(arguments.get("rz") or 0))
        if any((rx, ry, rz)):
            cx, sx = math.cos(rx), math.sin(rx)
            cy, sy = math.cos(ry), math.sin(ry)
            cz, sz = math.cos(rz), math.sin(rz)
            matrix[:9] = [
                cz * cy,
                sz * cy,
                -sy,
                cz * sy * sx - sz * cx,
                sz * sy * sx + cz * cx,
                cy * sx,
                cz * sy * cx + sz * sx,
                sz * sy * cx - cz * sx,
                cy * cx,
            ]
        matrix[9] += float(arguments.get("tx") or 0)
        matrix[10] += float(arguments.get("ty") or 0)
        matrix[11] += float(arguments.get("tz") or 0)
        component.Position.SetComponents(matrix)
        self._active_product().Update()
        return BackendResult(
            data={"name": str(component.Name), "position_matrix": matrix},
            checks=["component_transform_applied", "product_updated"],
        )

    def _op_update_product(self, arguments: dict[str, Any]) -> BackendResult:
        product = self._active_product()
        product.Update()
        return BackendResult(data={"updated": True}, checks=["product_updated"])

    def _op_traverse_product(self, arguments: dict[str, Any]) -> BackendResult:
        def walk(product: Any, path: str) -> dict[str, Any]:
            matrix = [0.0] * 12
            try:
                returned = product.Position.GetComponents(matrix)
                if isinstance(returned, (list, tuple)) and len(returned) == 12:
                    matrix = [float(value) for value in returned]
                if not any(abs(value) > 1e-12 for value in matrix[:9]):
                    matrix[:9] = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
            except Exception:
                matrix = []
            children = [
                walk(product.Products.Item(index), f"{path}/{product.Products.Item(index).Name}")
                for index in range(1, product.Products.Count + 1)
            ]
            return {
                "name": str(product.Name),
                "part_number": str(product.PartNumber),
                "path": path,
                "position_matrix": matrix,
                "children": children,
            }

        root = self._active_product()
        return BackendResult(
            data={"tree": walk(root, str(root.Name))},
            checks=["assembly_tree_traversed"],
        )

    def _op_check_interference(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._active_document()
        product = self._active_product()
        if product.Products.Count < 2:
            raise ValueError("interference check requires at least two components")
        selection = document.Selection
        selection.Clear()
        for index in range(1, product.Products.Count + 1):
            selection.Add(product.Products.Item(index))
        spa = self._spa_workbench()
        raw_clashes = spa.Clashes
        if raw_clashes is None:
            selection.Clear()
            raise UnsupportedCapabilityError("SPA Clash collection is unavailable for this product")
        clashes = win32com.client.dynamic.Dispatch(raw_clashes._oleobj_)
        clash = win32com.client.dynamic.Dispatch(clashes.AddFromSel()._oleobj_)
        selection.Clear()
        clash.ComputationType = 0
        clash.InterferenceType = 2
        clash.Compute()
        conflicts = win32com.client.dynamic.Dispatch(clash.Conflicts._oleobj_)
        values = [
            {
                "index": index,
                "name": str(getattr(conflicts.Item(index), "Name", f"Conflict.{index}")),
            }
            for index in range(1, conflicts.Count + 1)
        ]
        return BackendResult(
            data={"conflict_count": int(conflicts.Count), "conflicts": values},
            checks=["spa_clash_computed"],
        )

    def _op_list_components(self, arguments: dict[str, Any]) -> BackendResult:
        products = self._active_product().Products
        components = []
        for index in range(1, products.Count + 1):
            component = products.Item(index)
            components.append(
                {
                    "index": index,
                    "name": str(component.Name),
                    "part_number": str(component.PartNumber),
                }
            )
        return BackendResult(data={"components": components})

    def _op_list_constraints(self, arguments: dict[str, Any]) -> BackendResult:
        constraints = self._constraints()
        values = []
        for index in range(1, constraints.Count + 1):
            constraint = constraints.Item(index)
            values.append(
                {
                    "index": index,
                    "name": str(constraint.Name),
                    "type": str(getattr(constraint, "Type", "unknown")),
                    "status": int(getattr(constraint, "Status", -1)),
                }
            )
        return BackendResult(data={"constraints": values})

    def _named_reference(self, name: str) -> Any:
        document = self._active_document()
        selection = document.Selection
        selection.Clear()
        selection.Search(f"Name={name},all")
        if selection.Count == 0:
            selection.Clear()
            raise RuntimeError(f"Element not found: {name}")
        reference = self._active_part().CreateReferenceFromObject(selection.Item(1).Value)
        selection.Clear()
        return reference

    def _op_measure_distance(self, arguments: dict[str, Any]) -> BackendResult:
        spa = self._spa_workbench()
        first = win32com.client.dynamic.Dispatch(
            spa.GetMeasurable(self._named_reference(str(arguments["element1"])))._oleobj_
        )
        distance_m = float(first.GetMinimumDistance(self._named_reference(str(arguments["element2"]))))
        return BackendResult(data={"distance_mm": distance_m * 1_000.0})

    def _spa_workbench(self) -> Any:
        """Force late binding for SPAWorkbench.

        CATIA R31 returns a generic Workbench whose generated pywin32 wrapper
        omits GetMeasurable.  Re-dispatching the underlying IDispatch object is
        required; otherwise pywin32 may misclassify it as an unrelated MecMod
        interface.
        """

        raw = self._active_document().GetWorkbench("SPAWorkbench")
        return win32com.client.dynamic.Dispatch(raw._oleobj_)

    def _measurable_body(self) -> Any:
        part = self._active_part()
        reference = part.CreateReferenceFromObject(self._main_body())
        measurable = self._spa_workbench().GetMeasurable(reference)
        return win32com.client.dynamic.Dispatch(measurable._oleobj_)

    def _body_volume_mm3_best_effort(self) -> float | None:
        try:
            return float(self._measurable_body().Volume) * 1_000_000_000.0
        except Exception:
            return None

    def _op_get_inertia(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import array_output

        measurable = self._measurable_body()
        data: dict[str, Any] = {}
        try:
            volume_m3 = float(measurable.Volume)
            area_m2 = float(measurable.Area)
            data["volume_mm3"] = volume_m3 * 1_000_000_000.0
            data["area_mm2"] = area_m2 * 1_000_000.0
        except Exception:
            pass
        try:
            data["center_of_gravity_mm"] = array_output(measurable, "GetCOG", 3)
        except Exception:
            pass
        density = arguments.get("density")
        if density is not None and "volume_mm3" in data:
            data["density_kg_m3"] = float(density)
            data["mass_kg"] = float(density) * data["volume_mm3"] * 1e-9
        return BackendResult(data=data, checks=["spa_measurable"])

    def _op_get_bounding_box(self, arguments: dict[str, Any]) -> BackendResult:
        temporary_root = self.settings.runtime_root / "temp"
        temporary_root.mkdir(parents=True, exist_ok=True)
        temporary = temporary_root / f"bounding-box-{uuid4().hex}.stl"
        try:
            self._active_document().ExportData(str(temporary), "stl")
            points = self._read_stl_vertices(temporary)
        finally:
            temporary.unlink(missing_ok=True)
        if not points:
            raise VerificationFailureError("CATIA STL tessellation contained no vertices")
        minimum = [min(point[index] for point in points) for index in range(3)]
        maximum = [max(point[index] for point in points) for index in range(3)]
        return BackendResult(
            data={
                "min": {"x": minimum[0], "y": minimum[1], "z": minimum[2]},
                "max": {"x": maximum[0], "y": maximum[1], "z": maximum[2]},
                "dimensions": {
                    "length_x": maximum[0] - minimum[0],
                    "length_y": maximum[1] - minimum[1],
                    "length_z": maximum[2] - minimum[2],
                },
                "unit": "mm",
                "vertex_samples": len(points),
            },
            warnings=["TESSELLATED_BOUNDING_BOX"],
            checks=["catia_stl_export", "stl_vertices_non_empty"],
        )

    @staticmethod
    def _read_stl_vertices(path: Path) -> list[tuple[float, float, float]]:
        return [vertex for triangle in RealComBackend._read_stl_triangles(path) for vertex in triangle]

    @staticmethod
    def _read_stl_triangles(
        path: Path,
    ) -> list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]]:
        payload = path.read_bytes()
        triangles: list[
            tuple[
                tuple[float, float, float],
                tuple[float, float, float],
                tuple[float, float, float],
            ]
        ] = []
        if len(payload) >= 84:
            triangle_count = struct.unpack_from("<I", payload, 80)[0]
            expected = 84 + triangle_count * 50
            if triangle_count and expected <= len(payload):
                for offset in range(84, expected, 50):
                    facet = struct.unpack_from("<12fH", payload, offset)
                    triangles.append(
                        (
                            (facet[3], facet[4], facet[5]),
                            (facet[6], facet[7], facet[8]),
                            (facet[9], facet[10], facet[11]),
                        )
                    )
                return triangles
        vertices: list[tuple[float, float, float]] = []
        for line in payload.decode("ascii", errors="ignore").splitlines():
            values = line.strip().split()
            if len(values) == 4 and values[0].casefold() == "vertex":
                vertices.append((float(values[1]), float(values[2]), float(values[3])))
                if len(vertices) == 3:
                    triangles.append((vertices[0], vertices[1], vertices[2]))
                    vertices.clear()
        return triangles

    def _op_get_parameters(self, arguments: dict[str, Any]) -> BackendResult:
        parameters = self._active_part().Parameters
        query = str(arguments.get("filter") or "").casefold()
        values = []
        for index in range(1, parameters.Count + 1):
            parameter = parameters.Item(index)
            name = str(parameter.Name)
            if query and query not in name.casefold():
                continue
            try:
                value = parameter.Value
            except Exception:
                value = None
            values.append({"index": index, "name": name, "value": value})
        return BackendResult(data={"parameters": values})

    def _op_set_parameter(self, arguments: dict[str, Any]) -> BackendResult:
        from catia_agent_mcpv2.backends.parametric import governance, update_parametric_part

        if self.current_sketch is not None:
            raise ValueError("close the current sketch before changing a parameter")
        part = self._active_part()
        parameter = part.Parameters.Item(str(arguments["name"]))
        authority = governance(parameter)
        if authority and authority.get("governance") != "variable":
            raise ValueError("fixed and derived governed parameters cannot be set directly")
        if parameter.OptionalRelation is not None:
            raise ValueError("formula-driven parameter cannot be set directly; change its independent input")
        old = parameter.Value
        requested = arguments["value"]
        if isinstance(old, bool):
            if not isinstance(requested, bool):
                raise ValueError("boolean parameter requires a true/false value")
            parameter.Value = requested
        elif isinstance(old, str):
            if not isinstance(requested, str) or "\x00" in requested:
                raise ValueError("string parameter requires text without NUL characters")
            parameter.Value = requested
        else:
            if isinstance(requested, bool):
                raise ValueError("numeric parameter requires a finite numeric value")
            parameter.Value = float(requested)
        update_parametric_part(part)
        return BackendResult(
            data={"name": str(parameter.Name), "old_value": old, "new_value": parameter.Value,
                  "display": str(parameter.ValueAsString())},
            checks=["parameter_set", "part_updated"],
        )

    def _op_update_part(self, arguments: dict[str, Any]) -> BackendResult:
        part = self._active_part()
        part.Update()
        return BackendResult(data={"updated": True}, checks=["part_update"])

    def _op_export(self, arguments: dict[str, Any]) -> BackendResult:
        document = self._active_document()
        target = Path(str(arguments["file_path"]))
        temporary = Path(str(arguments.get("_temporary_path") or target))
        format_name = str(arguments.get("format") or target.suffix.lstrip(".")).casefold()
        formats = {
            "step": "stp",
            "stp": "stp",
            "iges": "igs",
            "igs": "igs",
            "stl": "stl",
            "3dxml": "3dxml",
            "vrml": "wrl",
            "wrl": "wrl",
        }
        if format_name not in formats:
            raise ValueError(f"unsupported export format: {format_name}")
        document.ExportData(str(temporary), formats[format_name])
        if not temporary.exists() or temporary.stat().st_size == 0:
            raise RuntimeError("CATIA export did not create a non-empty file")
        if temporary != target:
            os.replace(temporary, target)
        return BackendResult(
            data={"path": str(target), "format": formats[format_name], "bytes": target.stat().st_size},
            checks=["non_empty_export", "atomic_replace" if temporary != target else "direct_export"],
        )

    def _op_screenshot(self, arguments: dict[str, Any]) -> BackendResult:
        target = Path(str(arguments["file_path"]))
        temporary = Path(str(arguments.get("_temporary_path") or target))
        formats = {".jpg": 5, ".jpeg": 5, ".tif": 2, ".tiff": 2, ".pdf": 6, ".svg": 7}
        if target.suffix.casefold() not in formats:
            raise ValueError("R31 native capture requires JPEG/TIFF/PDF/SVG; use .jpg for raster evidence")
        self.app.ActiveWindow.ActiveViewer.CaptureToFile(formats[target.suffix.casefold()], str(temporary))
        if not temporary.exists() or temporary.stat().st_size == 0:
            raise RuntimeError("CATIA screenshot did not create a non-empty file")
        if temporary != target:
            os.replace(temporary, target)
        return BackendResult(
            data={
                "path": str(target),
                "bytes": target.stat().st_size,
                "requested_size": [int(arguments.get("width") or 1920), int(arguments.get("height") or 1080)],
            },
            checks=["screenshot_created"],
        )

    def _op_set_view(self, arguments: dict[str, Any]) -> BackendResult:
        view = str(arguments["view"]).casefold()
        if view not in {"front", "back", "top", "bottom", "left", "right", "isometric", "isometric_z_up"}:
            raise ValueError(f"unsupported view: {view}")
        if arguments.get("hide_construction"):
            part = self._active_part()
            selection = self._active_document().Selection
            selection.Clear()
            try:
                for i in range(1, part.HybridBodies.Count + 1):
                    selection.Add(part.HybridBodies.Item(i))
                for i in range(1, part.Bodies.Count + 1):
                    sketches = part.Bodies.Item(i).Sketches
                    for j in range(1, sketches.Count + 1):
                        selection.Add(sketches.Item(j))
                for plane in self._origin_planes().values():
                    selection.Add(plane)
                selection.VisProperties.SetShow(1)
            finally:
                selection.Clear()
        views = {
            "front": ((0, 0, -1), (0, 1, 0)),
            "back": ((0, 0, 1), (0, 1, 0)),
            "top": ((0, -1, 0), (0, 0, -1)),
            "bottom": ((0, 1, 0), (0, 0, 1)),
            "left": ((1, 0, 0), (0, 1, 0)),
            "right": ((-1, 0, 0), (0, 1, 0)),
            "isometric": ((-1, -1, -1), (0, 1, 0)),
            "isometric_z_up": ((1, 1, -1), (0, 0, 1)),
        }
        if view not in views:
            raise ValueError(f"unsupported view: {view}")
        viewpoint = self.app.ActiveWindow.ActiveViewer.Viewpoint3D
        viewpoint.PutSightDirection(list(views[view][0]))
        viewpoint.PutUpDirection(list(views[view][1]))
        self._refresh()
        return BackendResult(data={"view": view}, checks=["view_orientation_set", "viewer_reframed"])

    def _op_fit_all(self, arguments: dict[str, Any]) -> BackendResult:
        self._refresh()
        return BackendResult(data={"fitted": True}, checks=["viewer_reframed"])

    def _active_drawing(self) -> Any:
        document = self._active_document()
        if self._document_kind(document) != "Drawing":
            raise RuntimeError("Active document is not a CATDrawing")
        return document

    def _drawing_sheet(self, name: str | None = None) -> Any:
        sheets = self._active_drawing().Sheets
        if name:
            return win32com.client.dynamic.Dispatch(sheets.Item(name))
        return win32com.client.dynamic.Dispatch(sheets.ActiveSheet)

    def _drawing_view(self, name: str, sheet_name: str | None = None) -> Any:
        try:
            return win32com.client.dynamic.Dispatch(self._drawing_sheet(sheet_name).Views.Item(name))
        except Exception as exc:
            raise VerificationFailureError(f"Drawing view was not found exactly: {name}") from exc

    def _op_new_drawing(self, arguments: dict[str, Any]) -> BackendResult:
        document = win32com.client.dynamic.Dispatch(self.app.Documents.Add("Drawing"))
        self.drawing_source_files.clear()
        if arguments.get("name"):
            document.Sheets.Item(1).Name = str(arguments["name"])
        return BackendResult(
            data={"document_id": self._document_id(document), "name": str(document.Name), "kind": "Drawing"},
            checks=["new_drawing_created"],
        )

    def _op_drawing_add_sheet(self, arguments: dict[str, Any]) -> BackendResult:
        drawing = self._active_drawing()
        sheet = win32com.client.dynamic.Dispatch(drawing.Sheets.Add(str(arguments["name"])))
        sheet.Scale = float(arguments.get("scale") or 1.0)
        warnings: list[str] = []
        try:
            sheet.PaperSize = 5  # catPaperA3
        except Exception:
            warnings.append("DRAWING_PAPER_SIZE_NOT_SET")
        if arguments.get("orientation") is not None:
            orientation = 1 if str(arguments["orientation"]).casefold() == "landscape" else 0
            try:
                sheet.Orientation = orientation
            except Exception:
                try:
                    sheet.PageSetup.Orientation = orientation
                except Exception:
                    warnings.append("DRAWING_ORIENTATION_NOT_SET")
        sheet.Activate()
        return BackendResult(
            data={"name": str(sheet.Name), "scale": float(sheet.Scale)},
            warnings=warnings,
            checks=["drawing_sheet_created"],
        )

    def _op_drawing_add_generative_view(self, arguments: dict[str, Any]) -> BackendResult:
        drawing = self._active_drawing()
        sheet = self._drawing_sheet(arguments.get("sheet_name"))
        source = None
        try:
            source = win32com.client.dynamic.Dispatch(self.app.Documents.Open(str(arguments["source_file"])))
            drawing.Activate()
            view = win32com.client.dynamic.Dispatch(sheet.Views.Add(str(arguments["name"])))
            view.x = float(arguments.get("x") or 100.0)
            view.y = float(arguments.get("y") or 100.0)
            view.Scale = float(arguments.get("scale") or 1.0)
            behavior = win32com.client.dynamic.Dispatch(view.GenerativeBehavior._oleobj_)
            behavior.Document = source.Product
            orientation = str(arguments.get("orientation") or "front").casefold()
            directions = {
                "front": (1.0, 0.0, 0.0, 0.0, 1.0, 0.0),
                "top": (1.0, 0.0, 0.0, 0.0, 0.0, 1.0),
                "right": (0.0, 1.0, 0.0, 0.0, 0.0, 1.0),
            }
            if orientation == "isometric":
                behavior.DefineIsometricView(1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
            elif orientation in directions:
                behavior.DefineFrontView(*directions[orientation])
            else:
                raise ValueError("orientation must be front, top, right, or isometric")
            behavior.Update()
            sheet.Update()
            self.drawing_source_files.add(Path(str(arguments["source_file"])).resolve(strict=True))
            return BackendResult(
                data={
                    "name": str(view.Name),
                    "sheet": str(sheet.Name),
                    "orientation": orientation,
                    "source_file": str(arguments["source_file"]),
                },
                checks=["generative_view_created", "drawing_sheet_updated"],
            )
        finally:
            if source is not None:
                source.Close()
                drawing.Activate()

    def _op_drawing_add_section_view(self, arguments: dict[str, Any]) -> BackendResult:
        sheet = self._drawing_sheet(arguments.get("sheet_name"))
        parent = self._drawing_view(str(arguments["parent_view"]), arguments.get("sheet_name"))
        view = win32com.client.dynamic.Dispatch(sheet.Views.Add(str(arguments["name"])))
        view.x = float(arguments.get("x") or 200.0)
        view.y = float(arguments.get("y") or 100.0)
        profile = arguments["profile_points"]
        if len(profile) < 2 or any(
            not isinstance(point, (list, tuple)) or len(point) != 2 for point in profile
        ):
            raise ValueError("section profile requires at least two [x, y] points")
        flat_profile = [float(value) for point in profile for value in point]
        behavior = win32com.client.dynamic.Dispatch(view.GenerativeBehavior._oleobj_)
        parent_behavior = win32com.client.dynamic.Dispatch(parent.GenerativeBehavior._oleobj_)
        behavior.DefineSectionView(flat_profile, 0, 0, int(arguments.get("side") or 0), parent_behavior)
        behavior.Update()
        sheet.Update()
        return BackendResult(
            data={"name": str(view.Name), "parent_view": str(parent.Name), "sheet": str(sheet.Name)},
            checks=["section_view_created", "drawing_sheet_updated"],
        )

    def _op_drawing_add_dimension(self, arguments: dict[str, Any]) -> BackendResult:
        view = self._drawing_view(str(arguments["view_name"]), arguments.get("sheet_name"))
        view.Activate()
        factory = win32com.client.dynamic.Dispatch(view.Factory2D._oleobj_)
        point1 = arguments["point1"]
        point2 = arguments["point2"]
        if len(point1) != 2 or len(point2) != 2:
            raise ValueError("dimension point1 and point2 must be [x, y]")
        first = factory.CreatePoint(float(point1[0]), float(point1[1]))
        second = factory.CreatePoint(float(point2[0]), float(point2[1]))
        dimensions = win32com.client.dynamic.Dispatch(view.Dimensions._oleobj_)
        before = int(dimensions.Count)
        created = dimensions.Add(
            0,
            (first, second),
            (float(point1[0]), float(point1[1]), float(point2[0]), float(point2[1])),
            0,
        )
        after = int(dimensions.Count)
        if after != before + 1:
            raise VerificationFailureError("CATIA did not create a native DrawingDimension")
        dimension = created or dimensions.Item(after)
        return BackendResult(
            data={"name": str(dimension.Name), "view": str(view.Name), "count": after},
            checks=["native_drawing_dimension_created"],
        )

    def _op_drawing_add_annotation(self, arguments: dict[str, Any]) -> BackendResult:
        view = self._drawing_view(str(arguments["view_name"]), arguments.get("sheet_name"))
        texts = win32com.client.dynamic.Dispatch(view.Texts._oleobj_)
        annotation = texts.Add(
            str(arguments["text"]), float(arguments.get("x") or 0), float(arguments.get("y") or 0)
        )
        return BackendResult(
            data={"text": str(annotation.Text), "view": str(view.Name)},
            checks=["drawing_annotation_created"],
        )

    def _op_drawing_export(self, arguments: dict[str, Any]) -> BackendResult:
        drawing = self._active_drawing()
        target = Path(str(arguments["file_path"]))
        temporary = Path(str(arguments.get("_temporary_path") or target))
        format_name = str(arguments.get("format") or target.suffix.lstrip(".")).casefold()
        if format_name in {"pdf", "dwg"} and temporary.suffix.casefold() != f".{format_name}":
            temporary = temporary.parent / f"catia-{format_name}-{uuid4().hex}.{format_name}"
        if format_name not in {"pdf", "dwg"}:
            raise ValueError("drawing export format must be pdf or dwg")
        if not bool(drawing.Saved):
            raise VerificationFailureError("Save the CATDrawing before verified export")
        dwg_before = set(temporary.parent.glob("*.dwg")) if format_name == "dwg" else set()
        drawing_path = Path(str(drawing.FullName)).resolve(strict=True)
        drawing.Close()
        opened_sources: list[Any] = []
        reopened_drawing: Any | None = None
        application = win32com.client.dynamic.Dispatch(self.app._oleobj_)
        old_printer = application.ActivePrinter
        landscape_pdf = False
        try:
            for source_path in sorted(self.drawing_source_files):
                opened_sources.append(
                    win32com.client.dynamic.Dispatch(self.app.Documents.Open(str(source_path)))
                )
            reopened_drawing = win32com.client.dynamic.Dispatch(self.app.Documents.Open(str(drawing_path)))
            reopened_drawing.Activate()
            sheet = win32com.client.dynamic.Dispatch(
                reopened_drawing.Sheets.Item(
                    arguments.get("sheet_name") or reopened_drawing.Sheets.ActiveSheet.Name
                )
            )
            sheet.Activate()
            sheet.ForceUpdate()
            reopened_drawing.Save()
            landscape_pdf = int(sheet.Orientation) == 1
            if format_name == "dwg":
                reopened_drawing.ExportData(str(temporary), "dwg")
            else:
                application.ActivePrinter = application.Printers.Item("Microsoft Print to PDF")
                sheet.PrintToFile(str(temporary))
        finally:
            application.ActivePrinter = old_printer
            for source in reversed(opened_sources):
                source.Close()
            if reopened_drawing is None:
                reopened_drawing = win32com.client.dynamic.Dispatch(
                    self.app.Documents.Open(str(drawing_path))
                )
            reopened_drawing.Activate()
        if format_name == "pdf" and landscape_pdf:
            self._normalize_pdf_orientation(temporary)
        if format_name == "dwg" and not temporary.exists():
            created = [path for path in temporary.parent.glob("*.dwg") if path not in dwg_before]
            requested_sheet = str(arguments.get("sheet_name") or "").casefold()
            matching = [
                path for path in created if requested_sheet and requested_sheet in path.stem.casefold()
            ]
            if matching or created:
                selected = max(matching or created, key=lambda path: path.stat().st_size)
                os.replace(selected, temporary)
                for extra in created:
                    if extra != selected and extra.exists():
                        extra.unlink()
        if not temporary.exists() or temporary.stat().st_size == 0:
            raise VerificationFailureError(f"CATIA did not create a non-empty {format_name.upper()} export")
        if temporary != target:
            os.replace(temporary, target)
        return BackendResult(
            data={"path": str(target), "format": format_name, "bytes": target.stat().st_size},
            checks=["drawing_export_non_empty", "atomic_replace" if temporary != target else "direct_export"],
        )

    @staticmethod
    def _normalize_pdf_orientation(path: Path) -> None:
        reader = PdfReader(path)
        if not reader.pages:
            raise VerificationFailureError("CATIA PDF export contained no pages")
        if all(float(page.mediabox.width) >= float(page.mediabox.height) for page in reader.pages):
            return
        normalized = path.with_name(f"catia-normalized-{uuid4().hex}.pdf")
        writer = PdfWriter()
        for page in reader.pages:
            if float(page.mediabox.width) < float(page.mediabox.height):
                page.rotate(90)
            writer.add_page(page)
        with normalized.open("wb") as handle:
            writer.write(handle)
        os.replace(normalized, path)

    def _gsd_geoset(self, *, create: bool = True) -> Any:
        part = self._active_part()
        geosets = part.HybridBodies
        if self.active_geoset_name:
            try:
                return win32com.client.dynamic.Dispatch(geosets.Item(self.active_geoset_name))
            except Exception:
                self.active_geoset_name = None
        if geosets.Count:
            geoset = win32com.client.dynamic.Dispatch(geosets.Item(geosets.Count))
            self.active_geoset_name = str(geoset.Name)
            return geoset
        if not create:
            raise VerificationFailureError("No active Geometrical Set exists")
        geoset = win32com.client.dynamic.Dispatch(geosets.Add())
        geoset.Name = "GSD_Set"
        self.active_geoset_name = str(geoset.Name)
        return geoset

    def _gsd_factory(self) -> Any:
        return win32com.client.dynamic.Dispatch(self._active_part().HybridShapeFactory)

    def _gsd_find_objects(self, name: str) -> list[Any]:
        part = self._active_part()
        matches: list[Any] = []
        marker = "/HybridShapes["
        if marker in name and name.endswith("]"):
            geoset_name, index_text = name.rsplit(marker, 1)
            try:
                geoset = part.HybridBodies.Item(geoset_name)
                return [geoset.HybridShapes.Item(int(index_text[:-1]))]
            except Exception:
                return []
        planes = self._origin_planes()
        key = name.casefold()
        if key in planes:
            return [planes[key]]

        def walk_hybrid_body(body: Any) -> None:
            shapes = body.HybridShapes
            for index in range(1, shapes.Count + 1):
                item = shapes.Item(index)
                if str(item.Name).casefold() == key:
                    matches.append(item)
            nested = body.HybridBodies
            for index in range(1, nested.Count + 1):
                walk_hybrid_body(nested.Item(index))

        for index in range(1, part.HybridBodies.Count + 1):
            walk_hybrid_body(part.HybridBodies.Item(index))
        for body_index in range(1, part.Bodies.Count + 1):
            body = part.Bodies.Item(body_index)
            for index in range(1, body.Shapes.Count + 1):
                item = body.Shapes.Item(index)
                if str(item.Name).casefold() == key:
                    matches.append(item)
            for index in range(1, body.Sketches.Count + 1):
                item = body.Sketches.Item(index)
                if str(item.Name).casefold() == key:
                    matches.append(item)
        return matches

    def _gsd_object(self, name: str) -> Any:
        matches = self._gsd_find_objects(name)
        if len(matches) != 1:
            raise VerificationFailureError(
                f"GSD element name must resolve exactly once: {name}; matches={len(matches)}"
            )
        return matches[0]

    def _gsd_reference(self, value: Any) -> Any:
        if isinstance(value, str):
            item = self._gsd_object(value)
        elif isinstance(value, (list, tuple)) and len(value) == 3:
            point = self._gsd_factory().AddNewPointCoord(*(float(item) for item in value))
            self._gsd_geoset().AppendHybridShape(point)
            self._active_part().UpdateObject(point)
            item = point
        else:
            raise ValueError("GSD reference must be an exact element name or [x, y, z]")
        return self._active_part().CreateReferenceFromObject(item)

    def _gsd_append(self, feature: Any, arguments: dict[str, Any], check: str) -> BackendResult:
        geoset = self._gsd_geoset()
        geoset.AppendHybridShape(feature)
        if arguments.get("name"):
            feature.Name = str(arguments["name"])
        self._active_part().UpdateObject(feature)
        self._refresh()
        data: dict[str, Any] = {"name": str(feature.Name), "geoset": str(geoset.Name)}
        if "offset" in arguments and "base_plane" in arguments:
            data["parameter_refs"] = {"offset": str(feature.Offset.Name)}
        return BackendResult(
            data=data,
            checks=[check, "part_update_object"],
        )

    def _execute_gsd(self, tool_name: str, arguments: dict[str, Any]) -> BackendResult:
        self._assert_mutable()
        part = self._active_part()
        factory = self._gsd_factory()
        operation = tool_name.removeprefix("catia_gsd_")
        if operation == "create_geoset":
            geoset = win32com.client.dynamic.Dispatch(part.HybridBodies.Add())
            geoset.Name = str(arguments.get("name") or "GSD_Set")
            self.active_geoset_name = str(geoset.Name)
            part.UpdateObject(geoset)
            return BackendResult(data={"name": str(geoset.Name)}, checks=["geometrical_set_created"])
        if operation == "set_active_geoset":
            geoset = win32com.client.dynamic.Dispatch(part.HybridBodies.Item(str(arguments["name"])))
            self.active_geoset_name = str(geoset.Name)
            return BackendResult(data={"name": self.active_geoset_name}, checks=["active_geoset_selected"])
        if operation == "list_elements":
            values: list[dict[str, Any]] = []
            for body_index in range(1, part.HybridBodies.Count + 1):
                geoset = part.HybridBodies.Item(body_index)
                elements: list[dict[str, Any]] = []
                for index in range(1, geoset.HybridShapes.Count + 1):
                    item = geoset.HybridShapes.Item(index)
                    record: dict[str, Any] = {
                        "index": index,
                        "name": str(item.Name),
                        "ref": f"{geoset.Name}/HybridShapes[{index}]",
                    }
                    selection = self._active_document().Selection
                    selection.Clear()
                    selection.Add(item)
                    try:
                        record["show_status"] = int(selection.VisProperties.GetShow())
                    except Exception:
                        record["show_status"] = None
                    finally:
                        selection.Clear()
                    measurable: Any | None = None
                    try:
                        reference = part.CreateReferenceFromObject(item)
                        measurable = win32com.client.dynamic.Dispatch(
                            self._spa_workbench().GetMeasurable(reference)._oleobj_
                        )
                        record["area_mm2"] = float(measurable.Area) * 1_000_000.0
                        record["geometry"] = "surface"
                    except Exception:
                        try:
                            if measurable is None:
                                raise RuntimeError("element is not measurable")
                            record["length_mm"] = float(measurable.Length) * 1_000.0
                            record["geometry"] = "curve"
                        except Exception:
                            record["geometry"] = "other"
                    elements.append(record)
                values.append({"name": str(geoset.Name), "elements": elements})
            return BackendResult(data={"geosets": values}, checks=["gsd_tree_traversed"])
        if operation == "point":
            feature = factory.AddNewPointCoord(
                float(arguments["x"]), float(arguments["y"]), float(arguments["z"])
            )
        elif operation == "line":
            feature = factory.AddNewLinePtPt(
                self._gsd_reference(arguments["point1"]), self._gsd_reference(arguments["point2"])
            )
        elif operation == "plane_offset":
            feature = factory.AddNewPlaneOffset(
                self._gsd_reference(str(arguments["base_plane"])),
                float(arguments["offset"]),
                bool(arguments.get("reverse")),
            )
        elif operation == "plane_3points":
            feature = factory.AddNewPlane3Points(
                self._gsd_reference(arguments["point1"]),
                self._gsd_reference(arguments["point2"]),
                self._gsd_reference(arguments["point3"]),
            )
        elif operation == "spline":
            feature = factory.AddNewSpline()
            for point in arguments["points"]:
                feature.AddPoint(self._gsd_reference(point))
            feature.SetClosing(int(bool(arguments.get("closed"))))
        elif operation == "circle":
            feature = factory.AddNewCircleCtrRad(
                self._gsd_reference(arguments["center"]),
                self._gsd_reference(str(arguments["support_plane"])),
                False,
                float(arguments["radius"]),
            )
            try:
                feature.SetLimitation(1)
            except Exception:
                pass
        elif operation == "project":
            feature = factory.AddNewProject(
                self._gsd_reference(str(arguments["element"])),
                self._gsd_reference(str(arguments["support"])),
            )
        elif operation == "intersection":
            feature = factory.AddNewIntersection(
                self._gsd_reference(str(arguments["element1"])),
                self._gsd_reference(str(arguments["element2"])),
            )
        elif operation == "multi_section_surface":
            feature = factory.AddNewLoft()
            for section in arguments["sections"]:
                feature.AddSectionToLoft(self._gsd_reference(section), 1, None)
            for guide in arguments.get("guides") or []:
                feature.AddGuide(self._gsd_reference(guide))
        elif operation == "sweep":
            feature = factory.AddNewSweepExplicit(
                self._gsd_reference(str(arguments["profile"])),
                self._gsd_reference(str(arguments["guide"])),
            )
        elif operation == "extrude":
            direction = arguments["direction"]
            direction_object = factory.AddNewDirectionByCoord(*(float(item) for item in direction))
            feature = factory.AddNewExtrude(
                self._gsd_reference(str(arguments["profile"])),
                float(arguments["limit1"]),
                float(arguments.get("limit2") or 0),
                direction_object,
            )
        elif operation == "revolve":
            feature = factory.AddNewRevol(
                self._gsd_reference(str(arguments["profile"])),
                float(arguments.get("angle1") or 360),
                float(arguments.get("angle2") or 0),
                self._gsd_reference(str(arguments["axis"])),
            )
        elif operation == "fill":
            feature = factory.AddNewFill()
            for boundary in arguments["boundaries"]:
                feature.AddBound(self._gsd_reference(boundary))
        elif operation == "blend":
            feature = factory.AddNewBlend()
            feature.SetCurve(1, self._gsd_reference(str(arguments["curve1"])))
            feature.SetCurve(2, self._gsd_reference(str(arguments["curve2"])))
        elif operation == "offset_surface":
            feature = factory.AddNewOffset(
                self._gsd_reference(str(arguments["surface"])),
                float(arguments["offset"]),
                bool(arguments.get("reverse")),
                0.01,
            )
        elif operation == "join":
            elements = arguments["elements"]
            feature = factory.AddNewJoin(self._gsd_reference(elements[0]), self._gsd_reference(elements[1]))
            for element in elements[2:]:
                feature.AddElement(self._gsd_reference(element))
            from catia_agent_mcpv2.backends.joins import configure
            configure(feature, {"connex": False, "manifold": False, "simplify": False})
        elif operation == "split":
            feature = factory.AddNewHybridSplit(
                self._gsd_reference(str(arguments["element"])),
                self._gsd_reference(str(arguments["cutter"])),
                -1 if bool(arguments.get("reverse")) else 1,
            )
        elif operation == "trim":
            feature = factory.AddNewHybridTrim(
                self._gsd_reference(str(arguments["element1"])),
                -1 if bool(arguments.get("reverse1")) else 1,
                self._gsd_reference(str(arguments["element2"])),
                -1 if bool(arguments.get("reverse2")) else 1,
            )
        elif operation == "symmetry":
            feature = factory.AddNewSymmetry(
                self._gsd_reference(str(arguments["element"])),
                self._gsd_reference(str(arguments["plane"])),
            )
        elif operation in {"thick_surface", "close_surface"}:
            surface = self._gsd_reference(str(arguments["surface"]))
            part.InWorkObject = self._main_body()
            if operation == "thick_surface":
                solid = self._shape_factory().AddNewThickSurface(
                    surface,
                    0,
                    float(arguments["thickness1"]),
                    float(arguments.get("thickness2") or 0),
                )
                return self._finish_feature(win32com.client.dynamic.Dispatch(solid), "ThickSurface")
            solid = self._shape_factory().AddNewCloseSurface(surface)
            return self._finish_feature(win32com.client.dynamic.Dispatch(solid), "CloseSurface")
        else:
            raise UnsupportedCapabilityError(f"Unsupported GSD operation: {tool_name}")
        result = self._gsd_append(feature, arguments, f"gsd_{operation}_created")
        if operation == "join":
            from catia_agent_mcpv2.backends.joins import read_settings, verify
            result.data["settings"] = read_settings(feature)
            verify(result.data["settings"], {"connex": False, "manifold": False, "simplify": False})
            result.checks.append("join_settings_readback")
        return result
