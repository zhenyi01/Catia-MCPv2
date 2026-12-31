"""Backend-neutral orchestration, safety policy, and legacy dispatch."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, cast
from uuid import uuid4

from pydantic import ValidationError

from catia_agent_mcpv2.admin_contracts import ADMIN_MUTATIONS
from catia_agent_mcpv2.assembly_admin_contracts import ASSEMBLY_ADMIN_MUTATIONS
from catia_agent_mcpv2.backends.base import Backend
from catia_agent_mcpv2.backends.mock import MockBackend
from catia_agent_mcpv2.backends.real_com import RealComBackend
from catia_agent_mcpv2.completion_contracts import COMPLETION_MUTATIONS
from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS, is_mutation
from catia_agent_mcpv2.config import PROJECT_ROOT, Settings, load_settings
from catia_agent_mcpv2.contracts import CommandMeta, CoreCommand, ErrorCode, FeaturePlan, ToolResult
from catia_agent_mcpv2.datum_contracts import DATUM_MODELS, DATUM_MUTATIONS
from catia_agent_mcpv2.design_table_contracts import DESIGN_TABLE_MUTATIONS
from catia_agent_mcpv2.document_closure_contracts import DOCUMENT_CLOSURE_MUTATIONS
from catia_agent_mcpv2.drafting_advanced_contracts import DRAFTING_ADVANCED_MUTATIONS
from catia_agent_mcpv2.error_text import public_error
from catia_agent_mcpv2.extraction_contracts import EXTRACTION_MODELS, EXTRACTION_MUTATIONS
from catia_agent_mcpv2.fill_blend_contracts import FILL_BLEND_MODELS, FILL_BLEND_MUTATIONS
from catia_agent_mcpv2.gates import implementation_fingerprint
from catia_agent_mcpv2.gsd_connect_contracts import GSD_CONNECT_MUTATIONS
from catia_agent_mcpv2.gsd_extrapolate_contracts import GSD_EXTRAPOLATE_MODELS, GSD_EXTRAPOLATE_MUTATIONS
from catia_agent_mcpv2.gsd_healing_contracts import GSD_HEALING_MODELS, GSD_HEALING_MUTATIONS
from catia_agent_mcpv2.gsd_helix_contracts import GSD_HELIX_MUTATIONS
from catia_agent_mcpv2.gsd_parallel_curve_contracts import GSD_PARALLEL_CURVE_MUTATIONS
from catia_agent_mcpv2.gsd_spine_contracts import GSD_SPINE_MUTATIONS
from catia_agent_mcpv2.gsd_transform_contracts import GSD_TRANSFORM_MUTATIONS
from catia_agent_mcpv2.join_contracts import JOIN_MODELS, JOIN_MUTATIONS
from catia_agent_mcpv2.knowledge import KnowledgeBase
from catia_agent_mcpv2.licensed_contracts import LICENSE_MUTATIONS
from catia_agent_mcpv2.loft_contracts import LOFT_MODELS, LOFT_MUTATIONS
from catia_agent_mcpv2.material_contracts import MATERIAL_MUTATIONS
from catia_agent_mcpv2.mesh_contracts import MESH_TOOL
from catia_agent_mcpv2.modifier_contracts import MODIFIER_MODELS
from catia_agent_mcpv2.module_contracts import MODULE_MODELS, MODULE_MUTATIONS
from catia_agent_mcpv2.offset_contracts import OFFSET_MODELS, OFFSET_MUTATIONS
from catia_agent_mcpv2.parametric_contracts import ARG_MODELS, validate_arguments
from catia_agent_mcpv2.part_design_face_contracts import PART_DESIGN_FACE_MUTATIONS
from catia_agent_mcpv2.part_design_hole_contracts import PART_DESIGN_HOLE_MUTATIONS
from catia_agent_mcpv2.part_design_split_contracts import PART_DESIGN_SPLIT_MUTATIONS
from catia_agent_mcpv2.part_design_thread_contracts import PART_DESIGN_THREAD_MUTATIONS
from catia_agent_mcpv2.part_design_transform_contracts import PART_DESIGN_TRANSFORM_MUTATIONS
from catia_agent_mcpv2.path_policy import PathPolicy, PathPolicyError
from catia_agent_mcpv2.planner import child_request_id, plan_from_text, validate_plan
from catia_agent_mcpv2.runtime import STAExecutor
from catia_agent_mcpv2.shape_factory_tools import ARGUMENT_MODELS, MUTATIONS, PROFILE, require_context
from catia_agent_mcpv2.sketch_projection_contracts import SKETCH_PROJECTION_MUTATIONS
from catia_agent_mcpv2.state import StateStore
from catia_agent_mcpv2.sweep_contracts import SWEEP_MODELS, SWEEP_MUTATIONS

MUTATING_TOOLS = {
    "catia_disconnect",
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
    "catia_set_parameter",
    "catia_update_part",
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
    "catia_export",
    "catia_screenshot",
}
MUTATING_TOOLS.add(MESH_TOOL)
MUTATING_TOOLS.update(MUTATIONS)
MUTATING_TOOLS.update(DATUM_MUTATIONS)
MUTATING_TOOLS.update(JOIN_MUTATIONS)
MUTATING_TOOLS.update(LOFT_MUTATIONS)
MUTATING_TOOLS.update(SWEEP_MUTATIONS)
MUTATING_TOOLS.update(FILL_BLEND_MUTATIONS)
MUTATING_TOOLS.update(OFFSET_MUTATIONS)
MUTATING_TOOLS.update(MODULE_MUTATIONS)
MUTATING_TOOLS.update(EXTRACTION_MUTATIONS)
MUTATING_TOOLS.update(GSD_EXTRAPOLATE_MUTATIONS)
MUTATING_TOOLS.update(GSD_HEALING_MUTATIONS)
MUTATING_TOOLS.update(GSD_HELIX_MUTATIONS)
MUTATING_TOOLS.update(GSD_PARALLEL_CURVE_MUTATIONS)
MUTATING_TOOLS.update(COMPLETION_MUTATIONS)
MUTATING_TOOLS.update(LICENSE_MUTATIONS)
MUTATING_TOOLS.update(ADMIN_MUTATIONS)
MUTATING_TOOLS.update(DESIGN_TABLE_MUTATIONS)
MUTATING_TOOLS.update(ASSEMBLY_ADMIN_MUTATIONS)
MUTATING_TOOLS.update(SKETCH_PROJECTION_MUTATIONS)
MUTATING_TOOLS.update(DOCUMENT_CLOSURE_MUTATIONS)
MUTATING_TOOLS.update(DRAFTING_ADVANCED_MUTATIONS)
MUTATING_TOOLS.update(GSD_SPINE_MUTATIONS)
MUTATING_TOOLS.update(GSD_TRANSFORM_MUTATIONS)
MUTATING_TOOLS.update(GSD_CONNECT_MUTATIONS)
MUTATING_TOOLS.update(PART_DESIGN_SPLIT_MUTATIONS)
MUTATING_TOOLS.update(PART_DESIGN_FACE_MUTATIONS)
MUTATING_TOOLS.update(PART_DESIGN_HOLE_MUTATIONS)
MUTATING_TOOLS.update(PART_DESIGN_THREAD_MUTATIONS)
MUTATING_TOOLS.update(PART_DESIGN_TRANSFORM_MUTATIONS)
MUTATING_TOOLS.update(MATERIAL_MUTATIONS)

READ_EXTENSIONS = {".catpart", ".catproduct", ".catdrawing", ".step", ".stp", ".iges", ".igs"}
WRITE_EXTENSIONS = {
    ".catpart",
    ".catproduct",
    ".catdrawing",
    ".step",
    ".stp",
    ".stl",
    ".iges",
    ".igs",
    ".png",
    ".jpg",
    ".jpeg",
    ".pdf",
    ".dwg",
    ".dxf",
}


_active_service: CatiaService | None = None


def set_active_service(service: CatiaService | None) -> None:
    global _active_service
    _active_service = service


def dispatch_legacy(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if _active_service is None:
        raise RuntimeError("CATIA service is not initialized")
    clean = {key: value for key, value in arguments.items() if value is not None}
    return _active_service.call_legacy(tool_name, clean).as_dict()


def dispatch_canonical(
    tool_name: str, arguments: dict[str, Any], meta: CommandMeta | dict[str, Any]
) -> dict[str, Any]:
    if _active_service is None:
        raise RuntimeError("CATIA service is not initialized")
    clean = {key: value for key, value in arguments.items() if value is not None}
    return _active_service.call(tool_name, clean, meta, legacy=False).as_dict()


class CatiaService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or load_settings()
        self.startup_fingerprint = implementation_fingerprint()
        self.state = StateStore(self.settings.database_path)
        self.paths = PathPolicy(
            self.settings.read_roots,
            self.settings.write_roots,
            allow_overwrite=self.settings.allow_overwrite,
        )
        self.knowledge = KnowledgeBase(self.settings.database_path, PROJECT_ROOT / "knowledge")
        backend_factory: Callable[[], Backend]
        if self.settings.backend == "mock":
            backend_factory = MockBackend
        else:

            def backend_factory() -> Backend:
                return RealComBackend(self.settings)

        self.executor = STAExecutor(
            backend_factory,
            self.state,
            timeout_sec=self.settings.operation_timeout_sec,
            queue_size=self.settings.queue_size,
            backend_kind=cast(Literal["real", "mock"], self.settings.backend),
        )
        set_active_service(self)

    def close(self) -> None:
        set_active_service(None)
        self.executor.shutdown()

    def call_legacy(self, tool_name: str, arguments: dict[str, Any]) -> ToolResult:
        meta = CommandMeta(request_id=str(uuid4()), document_id="active")
        return self.call(tool_name, arguments, meta, legacy=True)

    def execute_core_command(self, command: CoreCommand | dict[str, Any]) -> ToolResult:
        try:
            parsed = command if isinstance(command, CoreCommand) else CoreCommand.model_validate(command)
        except ValidationError as exc:
            request_id = "invalid-request"
            if isinstance(command, dict):
                meta = command.get("meta")
                if isinstance(meta, dict):
                    request_id = str(meta.get("request_id") or request_id)
            return ToolResult.fail(
                request_id,
                ErrorCode.INVALID_ARGUMENT,
                public_error(exc),
                backend="system",
            )
        return self.call(parsed.tool.value, parsed.arguments, parsed.meta, legacy=False)

    def call(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None,
        meta: CommandMeta | dict[str, Any] | None = None,
        *,
        legacy: bool = False,
    ) -> ToolResult:
        try:
            command = meta if isinstance(meta, CommandMeta) else CommandMeta.model_validate(meta or {})
        except ValidationError as exc:
            return ToolResult.fail(
                str((meta or {}).get("request_id", "invalid-request"))
                if isinstance(meta, dict)
                else "invalid-request",
                ErrorCode.INVALID_ARGUMENT,
                public_error(exc),
                backend="system",
            )
        args = {key: value for key, value in (arguments or {}).items() if value is not None}
        try:
            if tool_name == MESH_TOOL:
                require_context(command)
            if tool_name in MODULE_MUTATIONS | EXTRACTION_MUTATIONS | GSD_CONNECT_MUTATIONS | GSD_EXTRAPOLATE_MUTATIONS | GSD_HEALING_MUTATIONS | GSD_HELIX_MUTATIONS | GSD_PARALLEL_CURVE_MUTATIONS | GSD_TRANSFORM_MUTATIONS | COMPLETION_MUTATIONS | LICENSE_MUTATIONS | ADMIN_MUTATIONS | DESIGN_TABLE_MUTATIONS | ASSEMBLY_ADMIN_MUTATIONS | SKETCH_PROJECTION_MUTATIONS | DRAFTING_ADVANCED_MUTATIONS:
                require_context(command)
            if tool_name in DATUM_MUTATIONS | JOIN_MUTATIONS | LOFT_MUTATIONS | SWEEP_MUTATIONS | FILL_BLEND_MUTATIONS | OFFSET_MUTATIONS:
                require_context(command)
            if tool_name in PART_DESIGN_SPLIT_MUTATIONS:
                require_context(command)
            if tool_name in PART_DESIGN_FACE_MUTATIONS:
                require_context(command)
            if tool_name in PART_DESIGN_HOLE_MUTATIONS:
                require_context(command)
            if tool_name in PART_DESIGN_THREAD_MUTATIONS:
                require_context(command)
            if tool_name in PART_DESIGN_TRANSFORM_MUTATIONS:
                require_context(command)
            if tool_name in MODIFIER_MODELS and tool_name != "catia_list_faces":
                if legacy:
                    raise ValueError("Use catia_execute_command with explicit body, face identities and modifier parameters")
                require_context(command)
            if tool_name in ARGUMENT_MODELS:
                if tool_name in MUTATIONS:
                    if PROFILE not in self.settings.profiles and "all_tools" not in self.settings.profiles:
                        return ToolResult.fail(command.request_id, ErrorCode.UNSUPPORTED_CAPABILITY,
                            "ShapeFactory experimental profile is disabled", backend="system")
                    require_context(command)
                args = ARGUMENT_MODELS[tool_name].model_validate(args).model_dump()
            args = (CONCEPT_MODELS[tool_name].model_validate(args).model_dump(exclude_none=True)
                    if tool_name in CONCEPT_MODELS else validate_arguments(tool_name, args))
            if tool_name == MESH_TOOL and command.document_id != "mesh:" + args["source_sha256"]:
                raise ValueError("Mesh publication document_id must be mesh:<source_sha256>; CATIA state is separate")
            if tool_name in CONCEPT_MODELS:
                if is_mutation(tool_name, args) and (not command.document_id or command.document_id == "active"
                        or command.expected_state_version is None or legacy):
                    raise ValueError("Concept mutations require explicit document_id and expected_state_version")
                for key in ("source_file", "template_file"):
                    if key in args:
                        args[key] = str(self.paths.resolve_read(args[key], {".catpart"}))
                if tool_name == "catia_concept_powercopy":
                    from catia_agent_mcpv2.powercopy_contract import validate_contract
                    args["contract_source"] = str(self.paths.resolve_read(args["contract_source"], {".json"}))
                    contract = json.loads(Path(args["contract_source"]).read_text(encoding="utf-8"))
                    if not isinstance(contract, dict) or not isinstance(contract.get("evidence"), dict):
                        raise ValueError("PowerCopy contract and evidence must be objects")
                    self.paths.resolve_read(contract.get("evidence", {}).get("file", ""), {".json"})
                    validate_contract(args)
                if command.dry_run:
                    return ToolResult.ok(command.request_id, backend="system",
                        data={"validated": True, "tool": tool_name, "arguments": args,
                              "geometric_validation": "not_performed"},
                        warnings=["DRY_RUN_NO_CATIA_MUTATION"],
                        state_version=self.state.get_state_version(command.document_id))
                args["_expected_document_id"] = command.document_id
        except (PathPolicyError, OSError) as exc:
            return ToolResult.fail(command.request_id, ErrorCode.PATH_DENIED, public_error(exc), backend="system")
        except (ValueError, TypeError, KeyError) as exc:
            return ToolResult.fail(command.request_id, ErrorCode.INVALID_ARGUMENT, public_error(exc), backend="system")
        if not legacy and tool_name not in CONCEPT_MODELS and command.document_id not in (None, "active"):
            args["_expected_document_id"] = command.document_id
        warnings = ["IDEMPOTENCY_WEAKENED"] if legacy else []
        if command.dry_run and tool_name in MUTATING_TOOLS:
            return ToolResult.ok(
                command.request_id,
                backend="system",
                data={"validated": True, "tool": tool_name, "arguments": args},
                warnings=warnings + ["DRY_RUN_NO_CATIA_MUTATION"],
                state_version=self.state.get_state_version(command.document_id),
            )
        return self.executor.submit(
            command.request_id,
            tool_name,
            args,
            document_id=command.document_id,
            expected_state_version=command.expected_state_version,
            mutating=(is_mutation(tool_name, args) if tool_name in CONCEPT_MODELS else
                tool_name in MUTATING_TOOLS or (tool_name.startswith("catia_gsd_") and tool_name != "catia_gsd_list_elements")),
            warnings=warnings,
            prepare=lambda prepared: self._apply_path_policy(tool_name, prepared),
        )

    def health_check(self, meta: CommandMeta | dict[str, Any] | None = None) -> ToolResult:
        command = meta if isinstance(meta, CommandMeta) else CommandMeta.model_validate(meta or {})
        result = self.executor.submit(
            command.request_id,
            "__health__",
            {},
            document_id=None,
            expected_state_version=None,
            mutating=False,
        )
        result.data["executor"] = self.executor.status()
        result.data["runtime_root"] = str(self.settings.runtime_root)
        return result

    def capabilities(self, meta: CommandMeta | dict[str, Any] | None = None) -> ToolResult:
        command = meta if isinstance(meta, CommandMeta) else CommandMeta.model_validate(meta or {})
        result = self.executor.submit(
            command.request_id,
            "__capabilities__",
            {},
            document_id=None,
            expected_state_version=None,
            mutating=False,
        )
        result.data["configured_profiles"] = list(self.settings.profiles)
        result.data["tool_exposure"] = {
            "all_implemented": "all_tools" in self.settings.profiles,
            "native_certification_required_for_registration": "all_tools" not in self.settings.profiles,
            "boundary": "Registration does not certify geometry or licenses; execution checks remain active.",
        }
        current_fingerprint = implementation_fingerprint()
        reload_required = current_fingerprint != self.startup_fingerprint
        result.data["runtime_implementation"] = {
            "startup_fingerprint": self.startup_fingerprint,
            "current_files_fingerprint": current_fingerprint,
            "reload_required": reload_required,
            "scope": "Source snapshot at service startup; file changes require a fresh process",
        }
        if reload_required and self.settings.backend == "real":
            for profile in ("core", "surface", "assembly", "drawing", "full"):
                result.data.get("profiles", {})[profile] = False
            result.warnings.append("SOURCE_CHANGED_RESTART_REQUIRED")
        result.data["step_mesh_publication"] = {"tool": MESH_TOOL, "source": "explicit SHA256-bound STEP",
            "engine": "OpenCascade optional mesh dependency", "output": "ZIP: source.step, mesh.stl, verification.json",
            "accesses_catia_document": False, "native_stl_gate_passed": False}
        result.data["forbidden_tools"] = ["python", "shell", "catscript", "raw_com"]
        result.data["extraction_api"] = {
            "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in EXTRACTION_MODELS.items()},
            "boundary": "Single-element non-propagating Extract and complete surface Boundary; no healing/propagated continuity certification",
        }
        result.data["gsd_extrapolate_api"] = {
            "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in GSD_EXTRAPOLATE_MODELS.items()},
            "boundary": "Length-limited single-boundary Extrapolate only; no until/multi-boundary/full continuity certification",
        }
        result.data["gsd_healing_api"] = {
            "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in GSD_HEALING_MODELS.items()},
            "boundary": "Single-input Healing only; no freeze/keep-sharp/multi-body/full continuity certification",
        }
        result.data["module_completion_api"] = {
            "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in MODULE_MODELS.items()},
            "boundary": "Typed bounded operations; registration is not whole-module native certification",
        }
        result.data["shape_factory_api"] = {
            "experimental_profile": PROFILE, "enabled": PROFILE in self.settings.profiles or "all_tools" in self.settings.profiles,
            "mutation_tools": sorted(MUTATIONS), "native_r31_acceptance": "pending",
            "argument_schemas": {name: model.model_json_schema() for name, model in ARGUMENT_MODELS.items()},
            "scope": "Exact named direct Body shapes/sketches; solid mutations restricted to MainBody",
        }
        result.data["filesystem_policy"] = self.paths.describe()
        result.data["concept_api"] = {
            "version": 1, "dispatcher": "catia_concept_command",
            "implementation": "real" if self.settings.backend == "real" else "not_implemented",
            "acceptance": "see project real-run evidence; capability listing is not acceptance",
            "argument_schemas": {name: model.model_json_schema() for name, model in CONCEPT_MODELS.items()},
        }
        result.data["parametric_api"] = {
            "version": 1,
            "dispatcher": "catia_execute_command",
            "implementation": "real" if self.settings.backend == "real" else "contract_only",
            "argument_schemas": {name: model.model_json_schema() for name, model in ARG_MODELS.items()},
            "audit_boundary": "Constraint health does not prove full constraint, topology or drawing compliance.",
        }
        result.data["p1_offset_api"] = {"version": 1, "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in OFFSET_MODELS.items()},
            "boundary": "No face suppression; obsolete precision argument is not a tolerance control"}
        result.data["p1_fill_blend_api"] = {"version": 1, "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in FILL_BLEND_MODELS.items()},
            "boundary": "Uniform Fill continuity and open-limit Blend; geometric continuity requires independent evidence"}
        result.data["p1_sweep_api"] = {"version": 1, "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in SWEEP_MODELS.items()},
            "boundary": "Explicit profile, already positioned, surface-only; advanced positioning and laws excluded"}
        result.data["p1_loft_api"] = {"version": 1, "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in LOFT_MODELS.items()},
            "boundary": "Surface-only; indexed section readback; no general continuity or full certification"}
        result.data["p1_join_api"] = {"version": 1, "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in JOIN_MODELS.items()},
            "boundary": "Settings readback is not independent geometric continuity certification"}
        result.data["p1_datum_api"] = {"version": 1, "dispatcher": "catia_execute_command",
            "argument_schemas": {name: model.model_json_schema() for name, model in DATUM_MODELS.items()},
            "scope": "Coordinate frames; exact named container paths/publications; explicit Body Pad/Pocket",
            "association_boundary": "Axis input is a coordinate snapshot; native positioned-sketch associations are not claimed"}
        result.data["p0_api"] = {"version": 1, "face_inventory": "catia_execute_command/catia_list_faces",
            "modifier_schemas": {name: model.model_json_schema() for name, model in MODIFIER_MODELS.items()},
            "scope": "Explicit current MainBody faces; standard draft only; legacy modifier names retained but require canonical arguments",
            "gate_boundary": "Historical unbound reports do not certify the current implementation"}
        return result

    def request_status(self, request_id: str) -> ToolResult:
        record = self.state.get_request(request_id)
        lookup_id = str(uuid4())
        if record is None:
            return ToolResult.fail(
                lookup_id, ErrorCode.DOCUMENT_NOT_FOUND, "request_id was not found", backend="system"
            )
        return ToolResult.ok(
            lookup_id,
            backend="system",
            data={
                "request_id": record.request_id,
                "tool": record.tool_name,
                "status": record.status,
                "result": record.result,
            },
        )

    def plan_from_text(self, text: str, title: str | None = None) -> ToolResult:
        request_id = str(uuid4())
        plan = plan_from_text(text, title)
        evidence = self.knowledge.search(text)
        return ToolResult.ok(
            request_id, backend="system", data={"plan": plan.model_dump(mode="json"), "knowledge": evidence}
        )

    def validate_feature_plan(self, plan: dict[str, Any]) -> ToolResult:
        request_id = str(uuid4())
        try:
            parsed = FeaturePlan.model_validate(plan)
        except ValidationError as exc:
            return ToolResult.fail(request_id, ErrorCode.INVALID_ARGUMENT, public_error(exc), backend="system")
        validation = validate_plan(parsed)
        if not validation["valid"]:
            return ToolResult.fail(
                request_id,
                ErrorCode.VERIFICATION_FAILED,
                "plan validation failed",
                backend="system",
                data=validation,
            )
        return ToolResult.ok(request_id, backend="system", data=validation)

    def execute_feature_plan(
        self, plan: dict[str, Any], meta: dict[str, Any], *, dry_run: bool
    ) -> ToolResult:
        request = CommandMeta.model_validate(meta)
        parsed = FeaturePlan.model_validate(plan)
        validation = validate_plan(parsed)
        if not validation["valid"]:
            return ToolResult.fail(
                request.request_id,
                ErrorCode.VERIFICATION_FAILED,
                "plan validation failed",
                backend="system",
                data=validation,
            )
        if dry_run:
            return ToolResult.ok(
                request.request_id,
                backend="system",
                data={"validation": validation, "plan": parsed.model_dump(mode="json")},
                warnings=["DRY_RUN_NO_CATIA_MUTATION"],
            )
        completed: list[dict[str, Any]] = []
        for step in parsed.steps:
            if step.checkpoint:
                completed.append(
                    {
                        "checkpoint": step.id,
                        "state_version": self.state.get_state_version(request.document_id),
                    }
                )
            result = self.call(
                step.tool,
                step.arguments,
                CommandMeta(
                    request_id=child_request_id(request.request_id, step.id),
                    document_id=request.document_id,
                    expected_state_version=self.state.get_state_version(request.document_id),
                ),
            )
            completed.append({"step": step.id, "result": result.as_dict()})
            if not result.success:
                return ToolResult.fail(
                    request.request_id,
                    result.error_code or ErrorCode.INTERNAL_ERROR,
                    f"plan stopped at step {step.id}",
                    backend=result.backend,
                    data={"completed": completed, "checkpoint": step.id},
                    state_version=result.state_version,
                )
        return ToolResult.ok(
            request.request_id,
            backend=cast(Literal["real", "mock"], self.settings.backend),
            data={"completed": completed, "validation": validation},
            state_version=self.state.get_state_version(request.document_id),
        )

    def _apply_path_policy(self, tool_name: str, arguments: dict[str, Any]) -> None:
        if tool_name == MESH_TOOL:
            arguments["source_step_file"] = str(self.paths.resolve_read(arguments["source_step_file"], {".step", ".stp"}))
            overwrite = bool(arguments.pop("overwrite", False))
            arguments["package_path"] = str(self.paths.resolve_write(arguments["package_path"], {".zip"}, overwrite=overwrite))
            arguments["_allow_replace"] = overwrite and self.settings.allow_overwrite
            return
        if tool_name in {"catia_open_document", "catia_add_component"} and "file_path" in arguments:
            arguments["file_path"] = str(
                self.paths.resolve_read(str(arguments["file_path"]), READ_EXTENSIONS)
            )
        if tool_name == "catia_add_components":
            arguments["file_paths"] = [
                str(self.paths.resolve_read(str(path), READ_EXTENSIONS)) for path in arguments["file_paths"]
            ]
        if tool_name == "catia_create_design_table":
            arguments["file_path"] = str(
                self.paths.resolve_read(str(arguments["file_path"]), {".txt", ".csv", ".xls", ".xlsx"})
            )
        if tool_name in {"catia_list_materials", "catia_apply_material"}:
            arguments["catalog_path"] = str(
                self.paths.resolve_read(str(arguments["catalog_path"]), {".catmaterial"})
            )
        if tool_name == "catia_export_bom_csv":
            overwrite = bool(arguments.pop("overwrite", False))
            target = self.paths.resolve_write(str(arguments["file_path"]), {".csv"}, overwrite=overwrite)
            arguments["file_path"] = str(target)
            arguments["_temporary_path"] = str(self.paths.temporary_sibling(target))
        if tool_name == "catia_export_all_open":
            overwrite = bool(arguments.pop("overwrite", False))
            directory = self.paths.resolve_write_directory(str(arguments["directory"]))
            arguments["directory"] = str(directory)
            arguments["_overwrite_allowed"] = overwrite and self.settings.allow_overwrite
        if tool_name == "catia_drawing_add_generative_view" and "source_file" in arguments:
            arguments["source_file"] = str(
                self.paths.resolve_read(str(arguments["source_file"]), READ_EXTENSIONS)
            )
        if tool_name in {"catia_save_document", "catia_export", "catia_screenshot"} and arguments.get(
            "file_path"
        ):
            overwrite = bool(arguments.pop("overwrite", False))
            target = self.paths.resolve_write(
                str(arguments["file_path"]), WRITE_EXTENSIONS, overwrite=overwrite
            )
            arguments["file_path"] = str(target)
            if tool_name in {"catia_export", "catia_screenshot"}:
                arguments["_temporary_path"] = str(self.paths.temporary_sibling(target))
        if tool_name == "catia_drawing_export" and arguments.get("file_path"):
            overwrite = bool(arguments.pop("overwrite", False))
            target = self.paths.resolve_write(
                str(arguments["file_path"]), {".pdf", ".dwg"}, overwrite=overwrite
            )
            arguments["file_path"] = str(target)
            arguments["_temporary_path"] = str(self.paths.temporary_sibling(target))
