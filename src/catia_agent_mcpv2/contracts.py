"""Public, serializable contracts shared by all server layers."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from catia_agent_mcpv2.error_text import safe_message


class ErrorCode(StrEnum):
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    NOT_CONNECTED = "NOT_CONNECTED"
    DOCUMENT_NOT_FOUND = "DOCUMENT_NOT_FOUND"
    STATE_CONFLICT = "STATE_CONFLICT"
    PATH_DENIED = "PATH_DENIED"
    ALREADY_EXISTS = "ALREADY_EXISTS"
    UNSUPPORTED_CAPABILITY = "UNSUPPORTED_CAPABILITY"
    TIMEOUT_UNKNOWN = "TIMEOUT_UNKNOWN"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    COM_ERROR = "COM_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    QUEUE_FULL = "QUEUE_FULL"
    RATE_LIMITED = "RATE_LIMITED"


class CommandMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(default_factory=lambda: str(uuid4()), min_length=8, max_length=128)
    document_id: str | None = None
    expected_state_version: int | None = Field(default=None, ge=0)
    dry_run: bool = False


class CoreCommandName(StrEnum):
    """Commands exposed by the typed allow-list dispatcher.

    This is deliberately a closed enum.  It cannot be used to execute Python,
    shell, CATScript, or arbitrary COM methods.
    """

    CONNECT = "catia_connect"
    DISCONNECT = "catia_disconnect"
    NEW_PART = "catia_new_part"
    NEW_PRODUCT = "catia_new_product"
    OPEN_DOCUMENT = "catia_open_document"
    SAVE_DOCUMENT = "catia_save_document"
    CLOSE_DOCUMENT = "catia_close_document"
    LIST_DOCUMENTS = "catia_list_documents"
    GET_ACTIVE_DOCUMENT_INFO = "catia_get_active_document_info"
    CREATE_SKETCH = "catia_create_sketch"
    CLOSE_SKETCH = "catia_close_sketch"
    SKETCH_LINE = "catia_sketch_line"
    SKETCH_RECTANGLE = "catia_sketch_rectangle"
    SKETCH_CENTERED_RECTANGLE = "catia_sketch_centered_rectangle"
    SKETCH_CIRCLE = "catia_sketch_circle"
    SKETCH_ARC = "catia_sketch_arc"
    SKETCH_ELLIPSE = "catia_sketch_ellipse"
    SKETCH_POLYLINE = "catia_sketch_polyline"
    SKETCH_POLYGON = "catia_sketch_polygon"
    SKETCH_SLOT = "catia_sketch_slot"
    SKETCH_SPLINE = "catia_sketch_spline"
    SKETCH_POINT = "catia_sketch_point"
    SKETCH_CONSTRAINT = "catia_sketch_constraint"
    SKETCH_GET_GEOMETRY = "catia_sketch_get_geometry"
    EDIT_SKETCH = "catia_edit_sketch"
    REMOVE_SKETCH_CONSTRAINT = "catia_remove_sketch_constraint"
    DELETE_SKETCH_GEOMETRY = "catia_delete_sketch_geometry"
    CREATE_PARAMETER = "catia_create_parameter"
    CREATE_FORMULA = "catia_create_formula"
    AUDIT_SKETCH = "catia_audit_sketch"
    AUDIT_PARAMETERS = "catia_audit_parameters"
    PAD = "catia_pad"
    POCKET = "catia_pocket"
    SHAFT = "catia_shaft"
    GROOVE = "catia_groove"
    FILLET = "catia_fillet"
    CHAMFER = "catia_chamfer"
    HOLE = "catia_hole"
    RECT_PATTERN = "catia_rect_pattern"
    CIRC_PATTERN = "catia_circ_pattern"
    MIRROR = "catia_mirror"
    SHELL = "catia_shell"
    DRAFT = "catia_draft"
    THICKNESS = "catia_thickness"
    LIST_FEATURES = "catia_list_features"
    LIST_EDGES = "catia_list_edges"
    LIST_FACES = "catia_list_faces"
    ADD_COMPONENT = "catia_add_component"
    ADD_NEW_PART = "catia_add_new_part"
    FIX_CONSTRAINT = "catia_fix_constraint"
    COINCIDENCE_CONSTRAINT = "catia_coincidence_constraint"
    OFFSET_CONSTRAINT = "catia_offset_constraint"
    ANGLE_CONSTRAINT = "catia_angle_constraint"
    MOVE_COMPONENT = "catia_move_component"
    LIST_COMPONENTS = "catia_list_components"
    LIST_CONSTRAINTS = "catia_list_constraints"
    MEASURE_DISTANCE = "catia_measure_distance"
    GET_INERTIA = "catia_get_inertia"
    GET_BOUNDING_BOX = "catia_get_bounding_box"
    GET_PARAMETERS = "catia_get_parameters"
    SET_PARAMETER = "catia_set_parameter"
    UPDATE_PART = "catia_update_part"
    PUBLISH_STEP_MESH = "catia_publish_step_mesh"
    EXPORT = "catia_export"
    SCREENSHOT = "catia_screenshot"
    SET_VIEW = "catia_set_view"
    FIT_ALL = "catia_fit_all"
    CREATE_SURFACE_OFFSET = "catia_create_surface_offset"
    SET_SURFACE_OFFSET = "catia_set_surface_offset"
    GET_SURFACE_OFFSET = "catia_get_surface_offset"
    CREATE_FILL = "catia_create_fill"
    GET_FILL_DEFINITION = "catia_get_fill_definition"
    SET_FILL_SETTINGS = "catia_set_fill_settings"
    SET_FILL_BOUNDARIES = "catia_set_fill_boundaries"
    CREATE_BLEND = "catia_create_blend"
    GET_BLEND_DEFINITION = "catia_get_blend_definition"
    SET_BLEND_SETTINGS = "catia_set_blend_settings"
    CREATE_SWEEP = "catia_create_sweep"
    GET_SWEEP_DEFINITION = "catia_get_sweep_definition"
    SET_SWEEP_INPUTS = "catia_set_sweep_inputs"
    CREATE_LOFT = "catia_create_loft"
    GET_LOFT_DEFINITION = "catia_get_loft_definition"
    SET_LOFT_SETTINGS = "catia_set_loft_settings"
    JOIN_GEOMETRY = "catia_join_geometry"
    SET_JOIN_SETTINGS = "catia_set_join_settings"
    GET_JOIN_SETTINGS = "catia_get_join_settings"
    CREATE_AXIS_SYSTEM = "catia_create_axis_system"
    SET_AXIS_SYSTEM = "catia_set_axis_system"
    GET_AXIS_SYSTEM = "catia_get_axis_system"
    CREATE_SKETCH_FRAME = "catia_create_sketch_frame"
    SET_SKETCH_FRAME = "catia_set_sketch_frame"
    GET_SKETCH_FRAME = "catia_get_sketch_frame"
    RESOLVE_REFERENCE = "catia_resolve_reference"
    PAD_IN_BODY = "catia_pad_in_body"
    POCKET_IN_BODY = "catia_pocket_in_body"
    GET_FEATURE_TREE = "catia_get_feature_tree"
    GET_PARAMETER = "catia_get_parameter"
    LIST_RELATIONS = "catia_list_relations"
    LIST_DESIGN_TABLES = "catia_list_design_tables"
    LIST_WINDOWS = "catia_list_windows"
    DRAWING_LIST_SHEETS = "catia_drawing_list_sheets"
    DRAWING_LIST_VIEWS = "catia_drawing_list_views"
    DRAWING_LIST_TEXTS = "catia_drawing_list_texts"
    RENAME_FEATURE = "catia_rename_feature"
    SET_FEATURE_ACTIVE = "catia_set_feature_active"
    SET_RELATION_ACTIVE = "catia_set_relation_active"
    DELETE_RELATION = "catia_delete_relation"
    CREATE_EXTRACT = "catia_create_extract"
    GET_EXTRACT = "catia_get_extract"
    SET_EXTRACT = "catia_set_extract"
    CREATE_BOUNDARY = "catia_create_boundary"
    GET_BOUNDARY = "catia_get_boundary"
    SET_BOUNDARY = "catia_set_boundary"
    CREATE_EXTRAPOLATE = "catia_create_extrapolate"
    GET_EXTRAPOLATE = "catia_get_extrapolate"
    SET_EXTRAPOLATE = "catia_set_extrapolate"
    CREATE_HEALING = "catia_create_healing"
    GET_HEALING = "catia_get_healing"
    SET_HEALING = "catia_set_healing"
    CREATE_HELIX = "catia_create_helix"
    GET_HELIX = "catia_get_helix"
    SET_HELIX = "catia_set_helix"
    ACTIVATE_DOCUMENT = "catia_activate_document"
    SAVE_ALL = "catia_save_all"
    SET_DOCUMENT_PROPERTIES = "catia_set_document_properties"
    ADD_COMPONENTS = "catia_add_components"
    ADD_PRODUCT_COMPONENT = "catia_add_product_component"
    GET_COMPONENT_POSITION = "catia_get_component_position"
    REMOVE_COMPONENT = "catia_remove_component"
    DELETE_CONSTRAINT = "catia_delete_constraint"
    CREATE_ASSEMBLY_CONSTRAINT = "catia_create_assembly_constraint"
    DRAWING_SET_SCALE = "catia_drawing_set_scale"
    DRAWING_UPDATE = "catia_drawing_update"
    DRAWING_DELETE_VIEW = "catia_drawing_delete_view"
    DRAWING_LIST_DIMENSIONS = "catia_drawing_list_dimensions"
    DRAWING_LIST_VIEW_GEOMETRY = "catia_drawing_list_view_geometry"
    LIST_SKETCHES = "catia_list_sketches"
    DELETE_SKETCH = "catia_delete_sketch"
    DELETE_PARAMETER = "catia_delete_parameter"
    SET_BACKGROUND_COLOR = "catia_set_background_color"
    SET_RENDER_STYLE = "catia_set_render_style"
    ZOOM_VIEW = "catia_zoom_view"
    MEASURE_ANGLE = "catia_measure_angle"
    LIST_EXPORT_FORMATS = "catia_list_export_formats"
    SHEET_METAL_CREATE_WALL = "catia_sheet_metal_create_wall"
    SHEET_METAL_CREATE_BEND = "catia_sheet_metal_create_bend"
    SHEET_METAL_CREATE_FLAT_PATTERN = "catia_sheet_metal_create_flat_pattern"
    SHEET_METAL_CREATE_FLANGE = "catia_sheet_metal_create_flange"
    SHEET_METAL_CREATE_HEM = "catia_sheet_metal_create_hem"
    SHEET_METAL_CREATE_JOGGLE = "catia_sheet_metal_create_joggle"
    SHEET_METAL_CREATE_CORNER_RELIEF = "catia_sheet_metal_create_corner_relief"
    SHEET_METAL_CREATE_CUTOUT = "catia_sheet_metal_create_cutout"
    ADD_ANALYSIS_CASE = "catia_add_analysis_case"
    ADD_ANALYSIS_ENTITY = "catia_add_analysis_entity"
    ADD_ANALYSIS_MESH_PART = "catia_add_analysis_mesh_part"
    ADD_ANALYSIS_SET = "catia_add_analysis_set"
    ADD_ANALYSIS_SOLUTION = "catia_add_analysis_solution"
    ANALYSIS_CATALOG = "catia_analysis_catalog"
    BIND_ANALYSIS_MESH_SUPPORT = "catia_bind_analysis_mesh_support"
    BIND_ANALYSIS_SUPPORT = "catia_bind_analysis_support"
    BUILD_ANALYSIS_REPORT = "catia_build_analysis_report"
    COMPUTE_ANALYSIS = "catia_compute_analysis"
    CREATE_ANALYSIS_DOCUMENT = "catia_create_analysis_document"
    CREATE_ANALYSIS_RESULT_IMAGE = "catia_create_analysis_result_image"
    EXPORT_ANALYSIS_RESULT_DATA = "catia_export_analysis_result_data"
    INSPECT_ANALYSIS = "catia_inspect_analysis"
    RUN_ANALYSIS_TRANSITION = "catia_run_analysis_transition"
    SET_ANALYSIS_ENTITY_VALUE = "catia_set_analysis_entity_value"
    SET_ANALYSIS_MESH_SPECIFICATION = "catia_set_analysis_mesh_specification"
    DELETE_FEATURE = "catia_delete_feature"
    SET_GRAPHIC_PROPERTIES = "catia_set_graphic_properties"
    CREATE_DESIGN_TABLE = "catia_create_design_table"
    GET_DESIGN_TABLE = "catia_get_design_table"
    SET_DESIGN_TABLE_CONFIGURATION = "catia_set_design_table_configuration"
    ACTIVATE_COMPONENT_SHAPE = "catia_activate_component_shape"
    DUPLICATE_COMPONENT = "catia_duplicate_component"
    EXPORT_BOM_CSV = "catia_export_bom_csv"
    SKETCH_CONSTRUCTION_LINE = "catia_sketch_construction_line"
    PROJECT_TO_SKETCH = "catia_project_to_sketch"
    CREATE_PARALLEL_CURVE = "catia_create_parallel_curve"
    GET_PARALLEL_CURVE = "catia_get_parallel_curve"
    SET_PARALLEL_CURVE = "catia_set_parallel_curve"
    DRAWING_CREATE_TABLE = "catia_drawing_create_table"
    DRAWING_CHECK = "catia_drawing_check"
    DRAWING_CREATE_DETAIL_VIEW = "catia_drawing_create_detail_view"
    DRAWING_CREATE_BROKEN_VIEW = "catia_drawing_create_broken_view"
    DRAWING_ADD_GDT = "catia_drawing_add_gdt"
    EXPORT_ALL_OPEN = "catia_export_all_open"
    CREATE_SPINE = "catia_create_spine"
    GET_SPINE = "catia_get_spine"
    LIST_MATERIALS = "catia_list_materials"
    APPLY_MATERIAL = "catia_apply_material"
    GET_MATERIAL = "catia_get_material"
    REMOVE_MATERIAL = "catia_remove_material"
    GET_MATERIAL_PROPERTIES = "catia_get_material_properties"
    FACE_PLANE = "catia_face_plane"
    CHECK_SURFACE_QUALITY = "catia_check_surface_quality"
    CREATE_CONNECT_CURVE = "catia_create_connect_curve"
    GET_CONNECT_CURVE = "catia_get_connect_curve"
    SET_CONNECT_CURVE = "catia_set_connect_curve"
    CREATE_SPLIT_BODY = "catia_create_split_body"
    GET_SPLIT_BODY = "catia_get_split_body"
    SET_SPLIT_BODY = "catia_set_split_body"
    CREATE_PART_SCALING = "catia_create_part_scaling"
    GET_PART_SCALING = "catia_get_part_scaling"
    SET_PART_SCALING = "catia_set_part_scaling"
    CREATE_PART_AFFINITY = "catia_create_part_affinity"
    GET_PART_AFFINITY = "catia_get_part_affinity"
    SET_PART_AFFINITY = "catia_set_part_affinity"
    CREATE_FACE_FILLET = "catia_create_face_fillet"
    GET_FACE_FILLET = "catia_get_face_fillet"
    SET_FACE_FILLET = "catia_set_face_fillet"
    CREATE_TRITANGENT_FILLET = "catia_create_tritangent_fillet"
    CREATE_REMOVE_FACE = "catia_create_remove_face"
    CREATE_VARIABLE_FILLET = "catia_create_variable_fillet"
    GET_VARIABLE_FILLET = "catia_get_variable_fillet"
    SET_VARIABLE_FILLET = "catia_set_variable_fillet"
    CREATE_HOLE_ON_FACE = "catia_create_hole_on_face"
    GET_HOLE_ON_FACE = "catia_get_hole_on_face"
    SET_HOLE_ON_FACE = "catia_set_hole_on_face"
    CREATE_THREAD = "catia_create_thread"
    GET_THREAD = "catia_get_thread"
    SET_THREAD = "catia_set_thread"
    GSD_TRANSFORM = "catia_gsd_transform"



MUTATING_CORE_COMMANDS = frozenset(
    {
        CoreCommandName.RENAME_FEATURE,
        CoreCommandName.CREATE_EXTRACT,
        CoreCommandName.SET_EXTRACT,
        CoreCommandName.CREATE_BOUNDARY,
        CoreCommandName.SET_BOUNDARY,
        CoreCommandName.CREATE_EXTRAPOLATE,
        CoreCommandName.SET_EXTRAPOLATE,
        CoreCommandName.CREATE_HEALING,
        CoreCommandName.SET_HEALING,
        CoreCommandName.CREATE_HELIX,
        CoreCommandName.SET_HELIX,
        CoreCommandName.GSD_TRANSFORM,
        CoreCommandName.CREATE_CONNECT_CURVE,
        CoreCommandName.SET_CONNECT_CURVE,
        CoreCommandName.CREATE_SPLIT_BODY,
        CoreCommandName.SET_SPLIT_BODY,
        CoreCommandName.CREATE_PART_SCALING,
        CoreCommandName.SET_PART_SCALING,
        CoreCommandName.CREATE_PART_AFFINITY,
        CoreCommandName.SET_PART_AFFINITY,
        CoreCommandName.CREATE_FACE_FILLET,
        CoreCommandName.SET_FACE_FILLET,
        CoreCommandName.CREATE_TRITANGENT_FILLET,
        CoreCommandName.CREATE_REMOVE_FACE,
        CoreCommandName.CREATE_VARIABLE_FILLET,
        CoreCommandName.SET_VARIABLE_FILLET,
        CoreCommandName.CREATE_HOLE_ON_FACE,
        CoreCommandName.SET_HOLE_ON_FACE,
        CoreCommandName.CREATE_THREAD,
        CoreCommandName.SET_THREAD,
        CoreCommandName.ACTIVATE_DOCUMENT,
        CoreCommandName.SAVE_ALL,
        CoreCommandName.SET_DOCUMENT_PROPERTIES,
        CoreCommandName.ADD_COMPONENTS,
        CoreCommandName.ADD_PRODUCT_COMPONENT,
        CoreCommandName.REMOVE_COMPONENT,
        CoreCommandName.DELETE_CONSTRAINT,
        CoreCommandName.CREATE_ASSEMBLY_CONSTRAINT,
        CoreCommandName.DRAWING_SET_SCALE,
        CoreCommandName.DRAWING_UPDATE,
        CoreCommandName.DRAWING_DELETE_VIEW,
        CoreCommandName.DELETE_SKETCH,
        CoreCommandName.DELETE_PARAMETER,
        CoreCommandName.SET_BACKGROUND_COLOR,
        CoreCommandName.SET_RENDER_STYLE,
        CoreCommandName.ZOOM_VIEW,
        CoreCommandName.SHEET_METAL_CREATE_WALL,
        CoreCommandName.SHEET_METAL_CREATE_BEND,
        CoreCommandName.SHEET_METAL_CREATE_FLAT_PATTERN,
        CoreCommandName.SHEET_METAL_CREATE_FLANGE,
        CoreCommandName.SHEET_METAL_CREATE_HEM,
        CoreCommandName.SHEET_METAL_CREATE_JOGGLE,
        CoreCommandName.SHEET_METAL_CREATE_CORNER_RELIEF,
        CoreCommandName.SHEET_METAL_CREATE_CUTOUT,
        CoreCommandName.ADD_ANALYSIS_CASE,
        CoreCommandName.ADD_ANALYSIS_ENTITY,
        CoreCommandName.ADD_ANALYSIS_MESH_PART,
        CoreCommandName.ADD_ANALYSIS_SET,
        CoreCommandName.ADD_ANALYSIS_SOLUTION,
        CoreCommandName.BIND_ANALYSIS_MESH_SUPPORT,
        CoreCommandName.BIND_ANALYSIS_SUPPORT,
        CoreCommandName.BUILD_ANALYSIS_REPORT,
        CoreCommandName.COMPUTE_ANALYSIS,
        CoreCommandName.CREATE_ANALYSIS_DOCUMENT,
        CoreCommandName.CREATE_ANALYSIS_RESULT_IMAGE,
        CoreCommandName.EXPORT_ANALYSIS_RESULT_DATA,
        CoreCommandName.RUN_ANALYSIS_TRANSITION,
        CoreCommandName.SET_ANALYSIS_ENTITY_VALUE,
        CoreCommandName.SET_ANALYSIS_MESH_SPECIFICATION,
        CoreCommandName.DELETE_FEATURE,
        CoreCommandName.SET_GRAPHIC_PROPERTIES,
        CoreCommandName.CREATE_DESIGN_TABLE,
        CoreCommandName.SET_DESIGN_TABLE_CONFIGURATION,
        CoreCommandName.ACTIVATE_COMPONENT_SHAPE,
        CoreCommandName.DUPLICATE_COMPONENT,
        CoreCommandName.EXPORT_BOM_CSV,
        CoreCommandName.SKETCH_CONSTRUCTION_LINE,
        CoreCommandName.PROJECT_TO_SKETCH,
        CoreCommandName.CREATE_PARALLEL_CURVE,
        CoreCommandName.SET_PARALLEL_CURVE,
        CoreCommandName.DRAWING_CREATE_TABLE,
        CoreCommandName.DRAWING_CREATE_DETAIL_VIEW,
        CoreCommandName.DRAWING_CREATE_BROKEN_VIEW,
        CoreCommandName.DRAWING_ADD_GDT,
        CoreCommandName.EXPORT_ALL_OPEN,
        CoreCommandName.CREATE_SPINE,
        CoreCommandName.APPLY_MATERIAL,
        CoreCommandName.REMOVE_MATERIAL,
        CoreCommandName.SET_FEATURE_ACTIVE,
        CoreCommandName.SET_RELATION_ACTIVE,
        CoreCommandName.DELETE_RELATION,
        CoreCommandName.CREATE_AXIS_SYSTEM,
        CoreCommandName.SET_AXIS_SYSTEM,
        CoreCommandName.CREATE_SKETCH_FRAME,
        CoreCommandName.SET_SKETCH_FRAME,
        CoreCommandName.PAD_IN_BODY,
        CoreCommandName.POCKET_IN_BODY,
        CoreCommandName.JOIN_GEOMETRY,
        CoreCommandName.SET_JOIN_SETTINGS,
        CoreCommandName.DISCONNECT,
        CoreCommandName.NEW_PART,
        CoreCommandName.NEW_PRODUCT,
        CoreCommandName.OPEN_DOCUMENT,
        CoreCommandName.SAVE_DOCUMENT,
        CoreCommandName.CLOSE_DOCUMENT,
        CoreCommandName.CREATE_SKETCH,
        CoreCommandName.CLOSE_SKETCH,
        CoreCommandName.SKETCH_LINE,
        CoreCommandName.SKETCH_RECTANGLE,
        CoreCommandName.SKETCH_CENTERED_RECTANGLE,
        CoreCommandName.SKETCH_CIRCLE,
        CoreCommandName.SKETCH_ARC,
        CoreCommandName.SKETCH_ELLIPSE,
        CoreCommandName.SKETCH_POLYLINE,
        CoreCommandName.SKETCH_POLYGON,
        CoreCommandName.SKETCH_SLOT,
        CoreCommandName.SKETCH_SPLINE,
        CoreCommandName.SKETCH_POINT,
        CoreCommandName.SKETCH_CONSTRAINT,
        CoreCommandName.EDIT_SKETCH,
        CoreCommandName.REMOVE_SKETCH_CONSTRAINT,
        CoreCommandName.DELETE_SKETCH_GEOMETRY,
        CoreCommandName.CREATE_PARAMETER,
        CoreCommandName.CREATE_FORMULA,
        CoreCommandName.PAD,
        CoreCommandName.POCKET,
        CoreCommandName.SHAFT,
        CoreCommandName.GROOVE,
        CoreCommandName.FILLET,
        CoreCommandName.CHAMFER,
        CoreCommandName.HOLE,
        CoreCommandName.RECT_PATTERN,
        CoreCommandName.CIRC_PATTERN,
        CoreCommandName.MIRROR,
        CoreCommandName.SHELL,
        CoreCommandName.DRAFT,
        CoreCommandName.THICKNESS,
        CoreCommandName.ADD_COMPONENT,
        CoreCommandName.ADD_NEW_PART,
        CoreCommandName.FIX_CONSTRAINT,
        CoreCommandName.COINCIDENCE_CONSTRAINT,
        CoreCommandName.OFFSET_CONSTRAINT,
        CoreCommandName.ANGLE_CONSTRAINT,
        CoreCommandName.SET_FILL_BOUNDARIES,
        CoreCommandName.MOVE_COMPONENT,
        CoreCommandName.SET_PARAMETER,
        CoreCommandName.UPDATE_PART,
        CoreCommandName.EXPORT,
        CoreCommandName.PUBLISH_STEP_MESH,
        CoreCommandName.SCREENSHOT,
    }
)


class CoreCommand(BaseModel):
    """A typed, allow-listed command envelope for new clients."""

    model_config = ConfigDict(extra="forbid")

    meta: CommandMeta
    tool: CoreCommandName
    arguments: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_mutation_context(self) -> CoreCommand:
        if self.tool not in MUTATING_CORE_COMMANDS:
            return self
        required = {"request_id", "document_id", "expected_state_version"}
        missing = sorted(required - self.meta.model_fields_set)
        if missing or self.meta.document_id is None or self.meta.expected_state_version is None:
            detail = ", ".join(missing or ["document_id", "expected_state_version"])
            raise ValueError(f"mutating core commands require explicit context: {detail}")
        return self


class ObjectRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    publication: str | None = None
    feature_path: str | None = None
    brep_name: str | None = None
    selection_query: str | None = None
    legacy_index: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def require_one_reference(self) -> ObjectRef:
        if not any(
            (self.publication, self.feature_path, self.brep_name, self.selection_query, self.legacy_index)
        ):
            raise ValueError("at least one object reference strategy is required")
        return self


class Verification(BaseModel):
    checks: list[str] = Field(default_factory=list)
    passed: bool = True
    fingerprint: str | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    success: bool
    error_code: ErrorCode | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    verification: Verification = Field(default_factory=Verification)
    request_id: str
    state_version: int | None = None
    backend: Literal["real", "mock", "system"]

    @classmethod
    def ok(
        cls,
        request_id: str,
        *,
        backend: Literal["real", "mock", "system"],
        data: dict[str, Any] | None = None,
        warnings: list[str] | None = None,
        verification: Verification | None = None,
        state_version: int | None = None,
    ) -> ToolResult:
        return cls(
            success=True,
            data=data or {},
            warnings=warnings or [],
            verification=verification or Verification(),
            request_id=request_id,
            state_version=state_version,
            backend=backend,
        )

    @classmethod
    def fail(
        cls,
        request_id: str,
        code: ErrorCode,
        message: str,
        *,
        backend: Literal["real", "mock", "system"],
        data: dict[str, Any] | None = None,
        warnings: list[str] | None = None,
        state_version: int | None = None,
    ) -> ToolResult:
        payload = {"message": safe_message(message)}
        payload.update(data or {})
        return cls(
            success=False,
            error_code=code,
            data=payload,
            warnings=warnings or [],
            verification=Verification(passed=False),
            request_id=request_id,
            state_version=state_version,
            backend=backend,
        )

    def as_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class PlanStep(BaseModel):
    id: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    requires: list[str] = Field(default_factory=list)
    checkpoint: bool = False
    acceptance: list[str] = Field(default_factory=list)


class FeaturePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(default_factory=lambda: str(uuid4()))
    title: str
    units: Literal["mm", "inch"] = "mm"
    datum_strategy: str = "XY/YZ/ZX origin planes"
    manufacturing_rules: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    clarifications: list[str] = Field(default_factory=list)
    steps: list[PlanStep]
    final_acceptance: list[str] = Field(default_factory=list)
