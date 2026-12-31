# CATIA MCPv2

CATIA V5 自动化服务，通过 MCP 将 Codex 等客户端连接到同一台 Windows 电脑上的 CATIA。支持标准输入输出（stdio）和本机 Streamable HTTP。

**v0.1.0** 默认通过 `all_tools` 公开 291 个工具。覆盖草图、零件设计、GSD 曲面、参数与公式、装配、工程图、测量和文件交换。保留 54 个兼容接口的名称和输入格式。

[模块速查](#按模块查找工具) · [完整工具名](#各模块完整工具名) · [安装](#安装) · [连接 Codex](#连接-codex) · [工具清单](docs/TOOLS_INVENTORY.md) · [输入参数与 JSON Schema](docs/TOOLS_INVENTORY.json) · [第三方说明](THIRD_PARTY_NOTICES.md)

## 按模块查找工具

下表按建模用途归类，每个公开工具只计一次。**291 个已注册工具中，钣金 8 个、分析 17 个目前仅预留接口**，调用会返回 `UNSUPPORTED_CAPABILITY`。其他工具的可用范围取决于 CATIA 版本、许可证和当前文档，部分功能尚未完成原生验证。

| 模块 | 数量 | 主要用途 | 代表工具 |
|---|---:|---|---|
| 草图 Sketcher | 27 | 绘制轮廓、投影几何，添加约束并检查草图。 | `catia_create_sketch`<br>`catia_sketch_slot`<br>`catia_sketch_constraint` |
| 零件设计 Part Design | 53 | 拉伸与切除、孔与螺纹、圆角、拔模、抽壳、阵列和布尔运算。 | `catia_pad`<br>`catia_pocket`<br>`catia_create_hole_on_face` |
| 线框与曲面 GSD | 69 | 构造曲线，提取边界，扫掠、放样、缝合与修复曲面。 | `catia_create_extract`<br>`catia_create_sweep`<br>`catia_create_loft` |
| 基准与几何引用 | 8 | 建立坐标系，定位面、边和几何引用。 | `catia_create_axis_system`<br>`catia_resolve_reference`<br>`catia_list_faces` |
| 参数化设计 Knowledgeware | 15 | 管理参数、公式、关系和设计表，调用 PowerCopy。 | `catia_create_parameter`<br>`catia_create_formula`<br>`catia_set_design_table_configuration` |
| 装配 Assembly Design | 22 | 插入与定位组件，设置约束，检查干涉并导出物料清单。 | `catia_add_component`<br>`catia_create_assembly_constraint`<br>`catia_check_interference` |
| 工程图 Drafting | 20 | 创建图纸、投影视图、剖视图和局部视图，添加尺寸与形位公差。 | `catia_new_drawing`<br>`catia_drawing_add_section_view`<br>`catia_drawing_add_gdt` |
| 测量与材料 SPA / Material | 10 | 测量距离、角度与包围盒，读取惯性属性，查询或赋予材料。 | `catia_measure_distance`<br>`catia_get_bounding_box`<br>`catia_get_inertia` |
| 视图与数据交换 | 13 | 控制显示、截图、导出文件，或基于 STEP 生成网格包。 | `catia_set_view`<br>`catia_screenshot`<br>`catia_export` |
| 连接与文档管理 | 13 | 连接 CATIA，新建、打开、切换和保存文档。 | `catia_connect`<br>`catia_list_documents`<br>`catia_open_document` |
| 概念设计与发布 | 6 | 检查概念模型、复制输入、管理发布元素和可见性。 | `catia_concept_inspect`<br>`catia_concept_copy_inputs`<br>`catia_concept_publication` |
| MCP 服务与任务管理 | 10 | 检索工具和知识库，检查服务状态，预演计划和查询请求结果。 | `catia_get_tool_catalog`<br>`catia_get_capabilities`<br>`catia_dry_run_plan` |
| 钣金 Sheet Metal | 8 | 仅预留接口，涉及壁、折弯、翻边和展开。 | `catia_sheet_metal_create_bend`<br>`catia_sheet_metal_create_flat_pattern` |
| 分析 Analysis | 17 | 仅预留接口，涉及分析工况、网格、求解和结果导出。 | `catia_add_analysis_case`<br>`catia_compute_analysis` |

### 如何查参数

例如，需要在已有面上打孔时，可调用 `catia_get_tool_catalog`，传入以下参数查看 `catia_create_hole_on_face` 的输入格式。查询目录无需打开 CATIA 文档。

```json
{
  "query": "catia_create_hole_on_face",
  "include_schemas": true
}
```

查找同类工具时，可将 `query` 改为 `hole` 或 `fillet`。服务的 `module` 筛选使用[注册清单](docs/TOOLS_INVENTORY.md)中的英文分类，部分分类与本页的用途分组不同。例如，本页将实体圆角归入零件设计。

### 各模块完整工具名

展开任一模块可查看完整命令名。需要离线筛选时，可下载 [CSV 清单](docs/TOOLS_INVENTORY.csv)，按 `layer = public` 筛选。

<details>
<summary>草图 Sketcher（27）</summary>

- `catia_audit_sketch`
- `catia_close_sketch`
- `catia_create_sketch`
- `catia_create_sketch_frame`
- `catia_delete_constraint`
- `catia_delete_sketch`
- `catia_delete_sketch_geometry`
- `catia_edit_sketch`
- `catia_get_sketch_frame`
- `catia_list_sketches`
- `catia_project_to_sketch`
- `catia_remove_sketch_constraint`
- `catia_set_sketch_frame`
- `catia_sketch_arc`
- `catia_sketch_centered_rectangle`
- `catia_sketch_circle`
- `catia_sketch_constraint`
- `catia_sketch_construction_line`
- `catia_sketch_ellipse`
- `catia_sketch_get_geometry`
- `catia_sketch_line`
- `catia_sketch_point`
- `catia_sketch_polygon`
- `catia_sketch_polyline`
- `catia_sketch_rectangle`
- `catia_sketch_slot`
- `catia_sketch_spline`

</details>

<details>
<summary>零件设计 Part Design（53）</summary>

- `catia_chamfer`
- `catia_circ_pattern`
- `catia_concept_body`
- `catia_concept_boolean`
- `catia_concept_thicken`
- `catia_create_face_fillet`
- `catia_create_hole_on_face`
- `catia_create_part_affinity`
- `catia_create_part_scaling`
- `catia_create_remove_face`
- `catia_create_split_body`
- `catia_create_thread`
- `catia_create_tritangent_fillet`
- `catia_create_variable_fillet`
- `catia_delete_feature`
- `catia_draft`
- `catia_fillet`
- `catia_get_face_fillet`
- `catia_get_feature_status`
- `catia_get_feature_tree`
- `catia_get_hole_on_face`
- `catia_get_part_affinity`
- `catia_get_part_scaling`
- `catia_get_split_body`
- `catia_get_thread`
- `catia_get_variable_fillet`
- `catia_groove`
- `catia_gsd_close_surface`
- `catia_gsd_thick_surface`
- `catia_hole`
- `catia_list_bodies`
- `catia_list_features`
- `catia_mirror`
- `catia_pad`
- `catia_pad_in_body`
- `catia_pocket`
- `catia_pocket_in_body`
- `catia_rect_pattern`
- `catia_rename_feature`
- `catia_rib`
- `catia_set_face_fillet`
- `catia_set_feature_active`
- `catia_set_hole_on_face`
- `catia_set_part_affinity`
- `catia_set_part_scaling`
- `catia_set_split_body`
- `catia_set_thread`
- `catia_set_variable_fillet`
- `catia_shaft`
- `catia_shell`
- `catia_slot`
- `catia_stiffener`
- `catia_thickness`

</details>

<details>
<summary>线框与曲面 GSD（69）</summary>

- `catia_check_surface_quality`
- `catia_concept_gsd`
- `catia_concept_join`
- `catia_create_blend`
- `catia_create_boundary`
- `catia_create_connect_curve`
- `catia_create_extract`
- `catia_create_extrapolate`
- `catia_create_fill`
- `catia_create_healing`
- `catia_create_helix`
- `catia_create_loft`
- `catia_create_parallel_curve`
- `catia_create_spine`
- `catia_create_surface_offset`
- `catia_create_sweep`
- `catia_get_blend_definition`
- `catia_get_boundary`
- `catia_get_connect_curve`
- `catia_get_extract`
- `catia_get_extrapolate`
- `catia_get_fill_definition`
- `catia_get_healing`
- `catia_get_helix`
- `catia_get_join_settings`
- `catia_get_loft_definition`
- `catia_get_parallel_curve`
- `catia_get_spine`
- `catia_get_surface_offset`
- `catia_get_sweep_definition`
- `catia_gsd_blend`
- `catia_gsd_circle`
- `catia_gsd_create_geoset`
- `catia_gsd_extrude`
- `catia_gsd_fill`
- `catia_gsd_intersection`
- `catia_gsd_join`
- `catia_gsd_line`
- `catia_gsd_list_elements`
- `catia_gsd_multi_section_surface`
- `catia_gsd_offset_surface`
- `catia_gsd_plane_3points`
- `catia_gsd_plane_offset`
- `catia_gsd_point`
- `catia_gsd_project`
- `catia_gsd_revolve`
- `catia_gsd_set_active_geoset`
- `catia_gsd_spline`
- `catia_gsd_split`
- `catia_gsd_sweep`
- `catia_gsd_symmetry`
- `catia_gsd_transform`
- `catia_gsd_trim`
- `catia_join_geometry`
- `catia_list_hybrid_bodies`
- `catia_set_blend_settings`
- `catia_set_boundary`
- `catia_set_connect_curve`
- `catia_set_extract`
- `catia_set_extrapolate`
- `catia_set_fill_boundaries`
- `catia_set_fill_settings`
- `catia_set_healing`
- `catia_set_helix`
- `catia_set_join_settings`
- `catia_set_loft_settings`
- `catia_set_parallel_curve`
- `catia_set_surface_offset`
- `catia_set_sweep_inputs`

</details>

<details>
<summary>基准与几何引用（8）</summary>

- `catia_create_axis_system`
- `catia_face_plane`
- `catia_get_axis_system`
- `catia_list_axis_systems`
- `catia_list_edges`
- `catia_list_faces`
- `catia_resolve_reference`
- `catia_set_axis_system`

</details>

<details>
<summary>参数化设计 Knowledgeware（15）</summary>

- `catia_audit_parameters`
- `catia_concept_powercopy`
- `catia_create_design_table`
- `catia_create_formula`
- `catia_create_parameter`
- `catia_delete_parameter`
- `catia_delete_relation`
- `catia_get_design_table`
- `catia_get_parameter`
- `catia_get_parameters`
- `catia_list_design_tables`
- `catia_list_relations`
- `catia_set_design_table_configuration`
- `catia_set_parameter`
- `catia_set_relation_active`

</details>

<details>
<summary>装配 Assembly Design（22）</summary>

- `catia_activate_component_shape`
- `catia_add_component`
- `catia_add_components`
- `catia_add_new_part`
- `catia_add_product_component`
- `catia_angle_constraint`
- `catia_check_interference`
- `catia_coincidence_constraint`
- `catia_create_assembly_constraint`
- `catia_duplicate_component`
- `catia_export_bom_csv`
- `catia_fix_constraint`
- `catia_get_bom`
- `catia_get_component_position`
- `catia_list_components`
- `catia_list_constraints`
- `catia_move_component`
- `catia_new_product`
- `catia_offset_constraint`
- `catia_remove_component`
- `catia_traverse_product`
- `catia_update_product`

</details>

<details>
<summary>工程图 Drafting（20）</summary>

- `catia_drawing_add_annotation`
- `catia_drawing_add_dimension`
- `catia_drawing_add_gdt`
- `catia_drawing_add_generative_view`
- `catia_drawing_add_section_view`
- `catia_drawing_add_sheet`
- `catia_drawing_check`
- `catia_drawing_create_broken_view`
- `catia_drawing_create_detail_view`
- `catia_drawing_create_table`
- `catia_drawing_delete_view`
- `catia_drawing_export`
- `catia_drawing_list_dimensions`
- `catia_drawing_list_sheets`
- `catia_drawing_list_texts`
- `catia_drawing_list_view_geometry`
- `catia_drawing_list_views`
- `catia_drawing_set_scale`
- `catia_drawing_update`
- `catia_new_drawing`

</details>

<details>
<summary>测量与材料 SPA / Material（10）</summary>

- `catia_apply_material`
- `catia_concept_measure`
- `catia_get_bounding_box`
- `catia_get_inertia`
- `catia_get_material`
- `catia_get_material_properties`
- `catia_list_materials`
- `catia_measure_angle`
- `catia_measure_distance`
- `catia_remove_material`

</details>

<details>
<summary>视图与数据交换（13）</summary>

- `catia_export`
- `catia_export_all_open`
- `catia_fit_all`
- `catia_list_export_formats`
- `catia_list_windows`
- `catia_publish_step_mesh`
- `catia_screenshot`
- `catia_set_background_color`
- `catia_set_graphic_properties`
- `catia_set_render_style`
- `catia_set_view`
- `catia_verify_export`
- `catia_zoom_view`

</details>

<details>
<summary>连接与文档管理（13）</summary>

- `catia_activate_document`
- `catia_close_document`
- `catia_connect`
- `catia_disconnect`
- `catia_get_active_document_info`
- `catia_list_documents`
- `catia_new_part`
- `catia_open_document`
- `catia_save_all`
- `catia_save_document`
- `catia_set_document_properties`
- `catia_update_part`
- `catia_verify_document`

</details>

<details>
<summary>概念设计与发布（6）</summary>

- `catia_concept_command`
- `catia_concept_copy_inputs`
- `catia_concept_inspect`
- `catia_concept_publication`
- `catia_concept_visibility`
- `catia_list_publications`

</details>

<details>
<summary>MCP 服务与任务管理（10）</summary>

- `catia_dry_run_plan`
- `catia_execute_command`
- `catia_execute_plan`
- `catia_get_capabilities`
- `catia_get_request_status`
- `catia_get_tool_catalog`
- `catia_health_check`
- `catia_plan_from_text`
- `catia_search_knowledge`
- `catia_validate_plan`

</details>

<details>
<summary>钣金 Sheet Metal（8） · 仅预留接口</summary>

- `catia_sheet_metal_create_bend`
- `catia_sheet_metal_create_corner_relief`
- `catia_sheet_metal_create_cutout`
- `catia_sheet_metal_create_flange`
- `catia_sheet_metal_create_flat_pattern`
- `catia_sheet_metal_create_hem`
- `catia_sheet_metal_create_joggle`
- `catia_sheet_metal_create_wall`

</details>

<details>
<summary>分析 Analysis（17） · 仅预留接口</summary>

- `catia_add_analysis_case`
- `catia_add_analysis_entity`
- `catia_add_analysis_mesh_part`
- `catia_add_analysis_set`
- `catia_add_analysis_solution`
- `catia_analysis_catalog`
- `catia_bind_analysis_mesh_support`
- `catia_bind_analysis_support`
- `catia_build_analysis_report`
- `catia_compute_analysis`
- `catia_create_analysis_document`
- `catia_create_analysis_result_image`
- `catia_export_analysis_result_data`
- `catia_inspect_analysis`
- `catia_run_analysis_transition`
- `catia_set_analysis_entity_value`
- `catia_set_analysis_mesh_specification`

</details>

## 安装

使用 Windows、64 位 Python 3.13 和已安装的 CATIA V5。开发环境为 V5R31，具体功能取决于本机工作台和许可证。解压源码，在项目根目录打开 PowerShell。请保留完整源码目录，运行时会读取其中的配置、契约和知识库。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

需要从 STEP 生成网格时，可额外运行 `.\.venv\Scripts\python.exe -m pip install -e ".[mesh]"`。该功能使用 OpenCascade，生成的网格与 CATIA 原生 STL 导出分开记录。

## 连接 Codex

启动本机共享服务。

```powershell
.\scripts\start-catia-mcp-http.bat
```

将以下配置加入 Codex 用户配置文件 `~/.codex/config.toml`。已有同名条目时更新原条目。

```toml
[mcp_servers.catia-v5]
url = "http://127.0.0.1:8765/mcp"
enabled = true
startup_timeout_sec = 120
tool_timeout_sec = 240
```

重载客户端的 MCP 连接。运行 `.\.venv\Scripts\python.exe scripts/check_mcp_connection.py` 检查真实连接。该命令可能启动 CATIA 并在本地生成含文档信息的检查报告。使用 stdio 的客户端可直接启动 `.venv\Scripts\python.exe -m catia_agent_mcpv2`，工作目录设为项目根目录。

## 使用范围

- 先调用 `catia_health_check`、`catia_connect`、`catia_get_capabilities`。通过 `catia_get_tool_catalog` 按名称或模块查找工具和参数。
- 224 个 canonical 命令和 11 个 concept 命令都已计入公开工具总数。通用入口 `catia_execute_command` 与 `catia_concept_command` 仍可使用。
- 发布配置默认限制文件操作在 `workspace/` 下，禁止覆盖。首次操作前，请在 `config/catia-v5-v2.toml` 的 `protected_documents` 中加入需要保护的文档名。只在可信的本机环境中运行。
- 修改型 canonical 命令需要唯一的 `request_id`、明确的 `document_id` 和当前 `expected_state_version`。遇到 `TIMEOUT_UNKNOWN` 时先调用 `catia_get_request_status` 确认执行结果。

## 离线检查

以下检查覆盖工具注册、兼容格式、参数验证和两种传输方式。模拟后端的结果仅用于接口检查。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_all_tools_registration.py tests/test_contract.py tests/test_transports.py
```
