# CATIA MCPv2

CATIA V5 自动化服务，通过 MCP 将 Codex 等客户端连接到同一台 Windows 电脑上的 CATIA。支持标准输入输出（stdio）和本机 Streamable HTTP。

**v0.1.0** 默认通过 `all_tools` 公开 291 个工具。覆盖草图、零件设计、GSD 曲面、参数与公式、装配、工程图、测量和文件交换。保留 54 个兼容接口的名称和输入格式。

[工具清单](docs/TOOLS_INVENTORY.md) · [输入参数与 JSON Schema](docs/TOOLS_INVENTORY.json) · [第三方说明](THIRD_PARTY_NOTICES.md)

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

钣金和分析工作台的 25 个接口目前只定义了调用契约，实际调用会返回 `UNSUPPORTED_CAPABILITY`。

- 先调用 `catia_health_check`、`catia_connect`、`catia_get_capabilities`。通过 `catia_get_tool_catalog` 按名称或模块查找工具和参数。
- 224 个 canonical 命令和 11 个 concept 命令都已计入公开工具总数。通用入口 `catia_execute_command` 与 `catia_concept_command` 仍可使用。部分功能尚未通过原生验证，注册数量不代表几何验收结果。
- 发布配置默认限制文件操作在 `workspace/` 下，禁止覆盖。首次操作前，请在 `config/catia-v5-v2.toml` 的 `protected_documents` 中加入需要保护的文档名。只在可信的本机环境中运行。
- 修改型 canonical 命令需要唯一的 `request_id`、明确的 `document_id` 和当前 `expected_state_version`。遇到 `TIMEOUT_UNKNOWN` 时先调用 `catia_get_request_status` 确认执行结果。

## 离线检查

以下检查覆盖工具注册、兼容格式、参数验证和两种传输方式。模拟后端的结果仅用于接口检查。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_all_tools_registration.py tests/test_contract.py tests/test_transports.py
```
