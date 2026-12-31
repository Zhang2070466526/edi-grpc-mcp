# EDI gRPC MCP

**把射频设计与仿真，接入智能体的工作流。**

连接 EDI、ANSYS HFSS、CST 与 LASPCEM，让工程操作、模型查询、异步求解、规格验收与产物交付在同一条工作流中完成。

[![PyPI](https://img.shields.io/pypi/v/edi-grpc-mcp?label=PyPI)](https://pypi.org/project/edi-grpc-mcp/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)](pyproject.toml)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D4)](docs/WIN7部署与启动手册.md)
[![MCP](https://img.shields.io/badge/MCP-Streamable_HTTP_%7C_stdio-111827)](docs/HTTP_API.md#postman-and-mcp)
[![License](https://img.shields.io/badge/License-MIT-16A34A)](LICENSE)

**123 个工具 · 工程与模型 · 多引擎仿真 · 射频计算 · 结果验收**

> 从“这个工程里有什么”，到“这轮仿真是否达标”，让智能体沿着可查询、可追踪、有产物的工程步骤推进。

## 目录

- [能力版图](#能力版图)
- [工作流示例](#工作流示例)
- [架构](#架构)
- [快速开始](#快速开始)
- [执行状态与结果](#执行状态与结果)
- [远程部署与访问边界](#远程部署与访问边界)
- [开发与验证](#开发与验证)
- [文档](#文档)
- [常见问题](#常见问题)

## 能力版图

| 能力 | 可以完成什么 | 代表工具 |
|---|---|---|
| **工程与原理图** | 扫描工程、查询器件与变量、更新参数、调整连线和布局 | `list_epp_projects` · `list_schematic_components` · `update_components_from_schematic` |
| **模型与建模** | 检索公共／个人模型、批量查询射频参数、提交拟合或参数化建模任务 | `search_public_models` · `batch_query_component_rf_params` · `modeling_run` |
| **电磁仿真** | 调用 HFSS、CST、LASPCEM，管理求解任务、查询进度并导出 S 参数 | `start_hfss_analysis_async` · `cst_solve_async` · `run_laspcem_solve_async` |
| **TR 与混频链路** | 执行纯射频链路和多级混频仿真；混频支持只读预检、控制项及独立扫 LO | `run_tr_simulation` · `preflight_mixer_simulation` · `start_mixer_simulation_async` |
| **微波与射频计算** | 传输线综合、滤波器阶数、功分器设计、级联指标与混频杂散分析 | `calculate_transline` · `design_wilkinson` · `calculate_cascade` · `analyze_mixer_spur` |
| **结果与交付** | 曲线查询、结果对比、S 参数规格验收、独立报告生成和文件取回 | `list_result_curves` · `compare_simulation_results` · `check_snp_spec` · `fetch_artifact` |

全部 123 个工具的入口见[工具清单](docs/TOOL_INDEX.md)，参数、示例和返回契约见[工具 API](docs/TOOLS_API.md)。实际部署的可见工具以 `tools/list` 与 `/ready` 为准；过滤模式和冻结包差异见[分模式索引](docs/TOOL_INDEX_FILTERED.md)。

## 工作流示例

### 混频链路：先检查，再提交，再看结果

> “检查这个接收工程的端口、本振和控制项；条件满足后提交下变频仿真，返回变频增益、噪声和本振泄漏。”

```text
describe_tool → preflight_mixer_simulation → start_mixer_simulation_async
                                                        ↓ task_id
                                      get_mixer_simulation_status
                                                        ↓
                                  指标 / gain_points / artifacts
```

预检不启动求解。提交后按 `task_id` 查询，默认读取摘要，需要完整结果时再请求 `detail="full"`。混频工具直接返回指标与产物；需要报告的 TR 工作流可将仿真结果交给独立的 `export_simulation_report`。

### 电磁仿真：同样的步骤，匹配各引擎的能力

> “对引擎机上的工程启动求解，查看进度，完成后导出 S 参数，按频段要求验收并取回文件。”

| 步骤 | HFSS | CST | LASPCEM |
|---|---|---|---|
| 提交求解 | `start_hfss_analysis_async` | `cst_solve_async` | `run_laspcem_solve_async` |
| 查询进度 | `get_hfss_analysis_status` | `cst_solve_query` | `laspcem_solve_query` |
| 管理任务 | `hfss_task_list` / `hfss_task_cancel` | `cst_task_list` / `cst_task_cancel` | `laspcem_task_list` / `laspcem_task_cancel` |
| 导出 S 参数 | `export_hfss_snp` | `cst_export_snp` | `export_laspcem_snp` |

导出的 Touchstone 文件可交给 `check_snp_spec` 做规格验收，或用 `compare_snp` 对比结果。参数与取消语义按各工具契约执行。

### 接入前先发现能力

不知道准确工具名时，用 `describe_tool("你的诉求")` 检索；参数不确定时，用 `describe_tool("工具名")` 查结构和示例。执行前可用 `check_tool_readiness` 检查对应工具的运行条件。

## 架构

```mermaid
flowchart TB
    Client["MCP 客户端 / 智能体"] -->|"Streamable HTTP / stdio"| Service["EDI gRPC MCP"]
    Chat["内置网页 Chat · 可选"] --> Service
    Service --> Registry["工具发现 · 参数校验 · 能力路由"]
    Registry --> EDI["EDI gRPC / ADS"]
    Registry --> EM["HFSS · CST · LASPCEM"]
    Registry --> Programs["TR · Mixer · TurboCharts · 报告程序"]
    Registry --> RF["本地微波与射频计算"]
    Service --> Tasks["异步队列 · 日志 · 持久化任务历史"]
    Service --> Files["指标 · 图表 · 报告 · 产物下载"]
```

客户端负责发起和组织任务，引擎机执行软件操作与仿真。工程路径、安装路径和产物路径均按**引擎机文件系统**解释；远程客户端通过服务返回的链接或 `fetch_artifact` 取回文件。

MCP 客户端可以直接调用工具。内置网页 Chat 另外需要配置 `LLM_*`；视觉分析使用独立的 `VISION_*` 配置，并会向配置的第三方接口发送图片。

## 快速开始

### 1. 准备环境

按使用的能力安装 EDI、ADS、HFSS、CST、LASPCEM 或配套独立程序及许可证。纯本地计算工具按自身运行条件使用，无需启动全部引擎。Win7 使用[专门的部署路径](docs/WIN7部署与启动手册.md)，依赖与普通开发环境分别维护。

已发布的软件包：

```powershell
pip install edi-grpc-mcp
```

源码开发，在仓库根目录安装依赖：

```powershell
uv sync --group dev
```

Python 版本和依赖以 [pyproject.toml](pyproject.toml) 与锁文件为准。软件包不附带各仿真引擎的安装环境。

### 2. 配置

在运行目录准备 `.env`，以下是常用配置示例：

```ini
MCP_TRANSPORT=streamable-http
MCP_BIND_HOST=127.0.0.1
MCP_PORT=50026
EDA_GRPC_SERVER=127.0.0.1:50055

# 留空时按工具自身规则检测路径或分配输出位置
EDI_PATH=
MCP_RESULT_DIR=
MCP_TASK_HISTORY_PATH=

# 0：全量工具；其他模式见分模式索引
MCP_HIDE_INTERNAL_TOOLS=0

# 未配置时沿用默认进程白名单；显式置空才关闭
# MCP_ALLOWED_PROCESSES=hermes_cli.main,edi-agent-service.exe
```

`.env` 不提交到版本库，默认不会覆盖已有系统环境变量。修改配置后重启服务。其他安装路径、Chat、视觉和远程 Host 配置见 [Settings 说明](docs/IMPLEMENTATION.md#21-配置统一settings)，完整字段和默认值以 [Settings 定义](servers/common/settings.py)为准。

### 3. 启动与检查

安装包入口：

```powershell
edi-grpc-mcp
```

源码入口：

```powershell
uv run python start_servers.py
```

启动后分别检查服务初始化和 EDI 连通性：

```powershell
Invoke-RestMethod http://127.0.0.1:50026/ready
Invoke-RestMethod http://127.0.0.1:50026/health
```

`/ready` 初始化中返回 503，完成后返回 200；`/health` 提供 `mcp_ready`、`eda_grpc_ready` 等状态。服务已就绪不代表每种引擎都可用，执行前按工具检查运行条件。

### 4. 连接客户端

| 接入方式 | 配置入口 | 适用场景 |
|---|---|---|
| **Streamable HTTP** | `http://127.0.0.1:50026/mcp` | 支持该传输的 MCP 客户端、本机或局域网接入 |
| **stdio** | 命令 `edi-grpc-mcp`，参数 `--transport stdio` | 由客户端管理服务子进程 |
| **网页 Chat** | `http://127.0.0.1:50026/ui` | 配置 `LLM_*` 后使用内置聊天界面 |
| **Postman** | 导入 [请求集合](docs/EDI_MCP.postman_collection.json) | 初始化、发现工具、按功能测试请求 |

stdio 客户端配置示例：

```json
{
  "mcpServers": {
    "eda": {
      "command": "edi-grpc-mcp",
      "args": ["--transport", "stdio"]
    }
  }
}
```

源码模式可参照仓库 [.mcp.json](.mcp.json)，将其中目录替换为本机仓库路径。HTTP 初始化、请求头和结果判读见 [MCP 调试步骤](docs/HTTP_API.md#postman-and-mcp)。

## 执行状态与结果

**提交成功、任务完成、指标达标，分别检查。**

| 要确认什么 | 检查方式 |
|---|---|
| 服务能否接入 | `/ready`、MCP 初始化及工具发现 |
| 当前工具能否执行 | `check_tool_readiness`；混频工程再做只读预检 |
| 异步任务是否结束 | 保存提交返回的 `task_id`，用对应查询工具获取终态 |
| 是否取得有效业务结果 | 按该工具契约读取 `success`、`status`、`outcome_known` 和错误／警告字段 |
| 结果是否满足规格 | 对支持的 S 参数结果调用 `check_snp_spec`，检查每条验收结论 |
| 文件在哪里 | 查看 `artifacts` 与实际输出路径，使用下载链接或 `fetch_artifact` |

部分指标失败时仍可能有有效结果，应检查指标状态、警告和失败工况。超时或连接中断也不等于引擎已明确失败，先确认任务及产物，再决定是否重跑。

服务重启后，实时队列记录可能不可用，可用 `list_simulation_history` 查询持久化摘要与产物路径。历史区分 **`QUEUE_INTERRUPTED`（排队中断）**和 **`TRACKING_INTERRUPTED`（执行跟踪中断）**；后者不代表已经确认引擎求解失败。服务不会自动重放工具调用。

## 远程部署与访问边界

引擎机使用非环回地址启动，客户端将 MCP 地址中的主机部分替换为引擎机地址：

```powershell
uv run python start_servers.py --host 0.0.0.0
```

打包交付可使用 `start_local.bat` / `start_remote.bat`。端口默认 50026，也可通过 `--port` 或配置调整。

- **执行位置**：引擎及许可证位于服务机，客户端提交的工程路径必须在服务机可访问。
- **接入控制**：本机 `/mcp` 使用进程白名单；非环回模式忽略该白名单。当前沿用可信本机／内网直接访问的约定，没有账号或 Bearer token 鉴权体系。
- **地址与产物**：常规产物链接按请求 Host 推导。反代域名可能需要配置 `MCP_EXTRA_ALLOWED_HOSTS`；异步任务产物的地址限制和取回方式见 HTTP 文档。
- **调用范围**：过滤模式决定实例可见的工具；Chat 的确认流程与 MCP 直连调用具有各自的行为边界。

详细的[安全边界](docs/HTTP_API.md#security-boundaries)、[远程排障](docs/HTTP_API.md)和[实现机制](docs/IMPLEMENTATION.md#remote-access)集中维护在对应文档中。

## 开发与验证

### 模块分工

```text
servers/
├── common/             配置、响应、路径、指标与 HTTP 状态
├── protocol/           MCP 参数校验、协议兼容与进程访问控制
├── tooling/            工具注册、目录、分类、发现与运行条件
├── tasks/              通用异步任务与跨引擎历史
├── eda/                EDI 工程、原理图、模型与 gRPC 接入
├── ansys/ · cst/ · laspcem/   电磁仿真引擎适配
├── simulation_tool/    TR、Mixer、报告、寻路与绘图程序包装
├── microwave/ · rf_analysis/ 微波计算、射频链路与 Touchstone 分析
├── turbocharts/        ADS RAW 曲线与结果对比
├── multimodal_vision/  图片、视觉、文档与产物访问
└── chat/ · resources_prompts/ 交互入口、引用资料与工作流模板
```

各包 `__init__.py` 说明职责和使用边界。扩展工具按[开发约束](docs/IMPLEMENTATION.md#development-guide)同步注册元数据、参数模型、业务说明、示例和测试。

### 回归与文档维护

```powershell
uv run pytest -q
uv run python scripts/precommit_check.py
```

提交检查覆盖文档目录、工具索引、注册表、工具数口径与未定义名称。测试数量以本次执行结果为准；涉及引擎的改动还需验证真实执行和产物。

修改工具或文档标题后，按需重新生成：

```powershell
uv run python scripts/gen_tool_index.py
uv run python scripts/gen_http_tool_params.py
uv run python scripts/doc_navigation.py
```

### 构建与交付

```powershell
uv build
powershell -File scripts/build.ps1
```

源码发布在核对构建产物和本机发布凭据后执行 `uv publish`。PyInstaller 输出目录型产物 `dist/edi-mcp/`，包含服务 EXE、`_internal`、启动脚本与配置模板，必须整体交付。构建脚本执行敏感配置过滤、体积检查和 EXE 冒烟；Win7 的依赖、补丁和交付检查以[部署手册](docs/WIN7部署与启动手册.md)为准。

## 文档

按问题进入对应文档，各 Markdown 正文前均提供章节目录。

| 你要做什么 | 文档入口 |
|---|---|
| 查工具、定位参数和实现章节 | [工具清单](docs/TOOL_INDEX.md) · [分模式索引](docs/TOOL_INDEX_FILTERED.md) |
| 填参数、看请求和返回示例 | [工具 API](docs/TOOLS_API.md) |
| 调 HTTP、配置 Postman、排查接入 | [HTTP 文档](docs/HTTP_API.md) · [Postman 请求集合](docs/EDI_MCP.postman_collection.json) |
| 理解通信与任务机制、开发新工具 | [实现原理与开发约束](docs/IMPLEMENTATION.md) |
| 部署 Win7、打包或现场排障 | [Win7 部署与启动](docs/WIN7部署与启动手册.md) |
| 查询当前缺陷与待办 | [审查报告](docs/审查报告.md) |
| 查看底层 EDI 协议 | [gRPC 协议](proto/grpc接口调用.md) |
| 查看独立程序的详细契约 | [Mixer](servers/simulation_tool/Mixer_Simulator使用说明.md) · [TR](servers/simulation_tool/TR_Simulator使用说明.md) · [报告](servers/simulation_tool/Report_Exporter使用说明.md) |
| 评估后续可观测性建设 | [Langfuse 方案](docs/Langfuse集成方案.md)（未实施） |

## 常见问题

| 现象 | 下一步 |
|---|---|
| 服务已启动，依赖 EDI 的工具仍不可用 | 检查 EDI 是否运行、`EDA_GRPC_SERVER` 是否正确，再查对应工具的运行条件 |
| 能列出工具，执行时报参数错误 | 用 `describe_tool` 查完整字段，按错误中的 `missing`、`next_actions` 修正 |
| 异步调用后不知道结果在哪里 | 保存 `task_id` 并查询终态，检查实际输出路径及 `artifacts` |
| 客户端超时，服务端可能仍在计算 | 先查询任务、日志与产物，确认执行状态后再重试 |
| 远程请求返回 403 或 421 | 根据错误码、request_id 和 Host 配置查 [HTTP 排障说明](docs/HTTP_API.md) |
| 下载链接打不开 | 确认服务机文件仍在原路径，用 `fetch_artifact` 重新获取访问入口 |
| 端口被占用 | 查看启动日志和占用进程，确认可关闭旧服务后再处理；也可指定其他端口 |

---

[MIT License](LICENSE) · 工程接口、运行条件与已知边界以当前文档和目标服务实际返回为准。
