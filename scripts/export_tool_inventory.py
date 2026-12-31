"""Export registration and routed command schemas without connecting to CATIA."""
from __future__ import annotations

import csv
import json
import os
import tempfile
from dataclasses import replace
from datetime import datetime

from catia_agent_mcpv2.concept_contracts import CONCEPT_MODELS
from catia_agent_mcpv2.config import PROJECT_ROOT, load_settings
from catia_agent_mcpv2.contracts import MUTATING_CORE_COMMANDS, CoreCommandName
from catia_agent_mcpv2.gates import acceptance_gates, implementation_fingerprint
from catia_agent_mcpv2.module_contracts import module_for
from catia_agent_mcpv2.parametric_contracts import ARG_MODELS
from catia_agent_mcpv2.server import create_server


def category(name):
    return module_for(name)


def snapshot(settings):
    server, service = create_server(settings)
    try:
        return {tool.name: dict(name=tool.name, description=tool.description,
                               inputSchema=tool.parameters,
                               annotations=tool.annotations.model_dump() if tool.annotations else {})
                for tool in server._tool_manager.list_tools()}
    finally:
        service.close()


def main():
    root = PROJECT_ROOT
    old_local = os.environ.get("LOCALAPPDATA")
    try:
        with tempfile.TemporaryDirectory(prefix="catia-inventory-") as temp:
            os.environ["LOCALAPPDATA"] = temp
            settings = load_settings(root / "config/catia-v5-v2.toml")
            current = snapshot(replace(settings, backend="real", auto_launch=False))
            all_tools = snapshot(replace(settings, backend="mock", auto_launch=False,
                                         profiles=("core", "legacy54", "surface", "assembly", "drawing", "full", "all_tools", "shape_factory_experimental", "inspection_bom_experimental")))
    finally:
        if old_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = old_local
    assert set(current) <= set(all_tools)
    contracts = {}
    for file in ["legacy54.json", "upstream78.json"]:
        contracts.update({r["name"]: r for r in json.loads((root / "contracts" / file).read_text(encoding="utf-8"))["tools"]})
    rows = []
    for name, data in sorted(all_tools.items()):
        rows.append(dict(layer="public", name=name, category=category(name), entrypoint=name,
                         status="当前配置公开注册" if name in current else "当前未公开：门禁限制或实验配置关闭",
                         effects="只读提示" if data["annotations"].get("readOnlyHint", data["annotations"].get("read_only_hint", False)) else "可修改/依参数而定",
                         description=data["description"], inputSchema=data["inputSchema"]))
    for item in sorted(CoreCommandName, key=lambda item: item.value):
        name = item.value
        schema = ARG_MODELS[name].model_json_schema() if name in ARG_MODELS else contracts.get(name, {}).get("inputSchema", {})
        rows.append(dict(layer="canonical", name=name, category=category(name), entrypoint="catia_execute_command",
                         status="通用入口子命令；注册不等于原生认证", effects="修改" if item in MUTATING_CORE_COMMANDS else "只读/连接",
                         description=all_tools.get(name, contracts.get(name, {})).get("description", name.removeprefix("catia_").replace("_", " ")),
                         inputSchema=schema))
    for name, model in sorted(CONCEPT_MODELS.items()):
        schema = model.model_json_schema()
        operations = schema.get("properties", {}).get("operation", {}).get("enum", [])
        rows.append(dict(layer="concept", name=name, category=category(name), entrypoint="catia_concept_command",
                         status="类型化子命令；依操作与许可检查", effects="依操作而定",
                         description=("操作: " + ", ".join(operations)) if operations else name.removeprefix("catia_concept_").replace("_", " "),
                         inputSchema=schema))
    gsd_operations = CONCEPT_MODELS["catia_concept_gsd"].model_json_schema()["properties"]["operation"]["enum"]
    history_path = root / "docs/VALIDATION_HISTORY.json"
    history = json.loads(history_path.read_text(encoding="utf-8")).get("by_tool", {}) if history_path.exists() else {}
    for row in rows:
        evidence = history.get(row["name"], [])
        passed = sum(item.get("success") is True for item in evidence)
        failed = sum(item.get("success") is False for item in evidence)
        row["validation_status"] = (f"历史真实调用成功 {passed} / 失败 {failed}；当前完整验收未认证"
                                    if evidence else "未汇总到真实调用记录；不影响注册")
        row["historical_evidence"] = evidence
    result = dict(generated_at=datetime.now().astimezone().isoformat(), implementation_fingerprint=implementation_fingerprint(),
                  source="Fresh server registration; no CATIA connection or CAD commands executed",
                  counts=dict(current_public=len(current), all_profiles_public=len(all_tools),
                              currently_not_public=len(set(all_tools)-set(current)), canonical=len(CoreCommandName),
                              concept=len(CONCEPT_MODELS), distinct_names=len({r["name"] for r in rows}),
                              gsd_operations=len(gsd_operations)),
                  configured_profiles=settings.profiles, acceptance_gates=acceptance_gates(),
                  boundary="Mock used only to enumerate optional registrations, never as native acceptance. Counts overlap; do not sum.",
                  tools=rows, gsd_operation_schemas={n: contracts['catia_gsd_'+n]['inputSchema'] for n in gsd_operations})
    output = root / "docs"
    (output / "TOOLS_INVENTORY.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output / "TOOLS_INVENTORY.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["layer", "category", "name", "entrypoint", "status", "validation_status", "effects", "required_arguments", "description"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({**{k: row[k] for k in fields if k in row}, "required_arguments": ", ".join(row["inputSchema"].get("required", []))})
    lines = ["# CATIA MCP v2 工具完整清单", "", f"生成时间：{result['generated_at']}。源码指纹：`{result['implementation_fingerprint']}`。", "",
             "由当前源码和配置离线实例化注册表生成，未连接 CATIA、未操作文档。可重复运行 `scripts/export_tool_inventory.py`。", "",
             "| 口径 | 数量 |", "|---|---:|"]
    labels = {"current_public":"当前配置公开 MCP 工具", "all_profiles_public":"全部配置（含实验）可注册的公开工具", "currently_not_public":"当前未公开的可选工具", "canonical":"canonical 子命令", "concept":"concept 子命令", "distinct_names":"以上去重名称", "gsd_operations":"concept GSD 内部操作"}
    lines += [f"| {labels[k]} | {v} |" for k, v in result["counts"].items()]
    lines += ["", "这些集合存在重叠，不能相加作为工具总数。公开注册也不代表许可证、原生能力或验收已通过。可选工具通过 Mock 注册表枚举，仅代表代码入口存在；当前进程实际可用性需查询 `catia_get_capabilities`。", "",
              "完整输入 schema 和 GSD 操作参数见 [JSON](TOOLS_INVENTORY.json)；可筛选表格见 [CSV](TOOLS_INVENTORY.csv)。修改型 canonical 调用要求 request_id、明确 document_id、expected_state_version；TIMEOUT_UNKNOWN 后先查询请求状态，禁止盲目重试。", ""]
    for layer, title in [("public", "公开入口（含当前关闭的可选项）"), ("canonical", "catia_execute_command 子命令"), ("concept", "catia_concept_command 子命令")]:
        lines += [f"## {title}", "", "| 类别 | 名称 | 状态 | 验证记录 | 效果 | 必填参数 | 功能 |", "|---|---|---|---|---|---|---|"]
        for row in rows:
            if row["layer"] != layer:
                continue
            desc = " ".join(row["description"].split()).replace("|", "/")
            required = (", ".join(row["inputSchema"].get("required", [])) or "—") if row["inputSchema"] else "无独立固定 schema"
            lines.append(f"| {row['category']} | `{row['name']}` | {row['status']} | {row['validation_status']} | {row['effects']} | {required} | {desc} |")
        lines.append("")
    lines += ["## GSD 内部操作", "", ", ".join(f"`{n}`" for n in gsd_operations), "", "这些操作经 `catia_concept_command` → `catia_concept_gsd` 调用，不另计公开工具。参数 schema 见 JSON 的 gsd_operation_schemas。", ""]
    (output / "TOOLS_INVENTORY.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(result["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
