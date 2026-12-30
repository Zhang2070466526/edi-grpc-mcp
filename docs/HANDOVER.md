# EDI gRPC MCP 项目交接文档

## 目录

- **[项目概述](#项目概述)**：项目定位、本地 MCP 模式
- **[代码仓库](#代码仓库)**：仓库地址
- **[目录结构](#目录结构)**：项目文件树
- **[技术栈](#技术栈)**：依赖库、版本
- **[MCP 工具清单](#mcp-工具清单)**：工具索引与调用契约
- **[配置说明](#配置说明)**：.env 配置
- **[启动方式](#启动方式)**：运行命令
- **[通信流程](#通信流程)**：gRPC / 本地调用
- **[并发控制](#并发控制)**：锁、信号量
- **[测试](#测试)**：测试命令
- **[打包](#打包)**：PyPI / PyInstaller
- **[工具注册机制](#工具注册机制)**：@mcp.tool() 装饰器
- **[扩展开发](#扩展开发)**：新增工具、重编译 proto
- **[关键设计决策](#关键设计决策)**：传输、异步语义、产物格式等
- **[注意事项](#注意事项)**：50+ 条避坑清单
- **[维护人](#维护人)**：负责人、版本

---

## 项目概述

将 EDA-PMDS/EDI 的 gRPC 接口和本地命令行工具封装为 MCP 服务，使 AI 客户端能通过自然语言操作 EDA 工程。

MCP 服务与 EDI、HFSS、CST 或 LASPCEM 运行在引擎机上。客户端可同机连接，也可通过 Streamable HTTP 远程接入。工程路径和仿真产物以引擎机的文件系统为准。

## 代码仓库

D:\GitLabCode\edi-grpc-mcp

## 目录结构

```
proto/                  # protobuf 协议文件
servers/
  __init__.py            # 全局 FastMCP 实例 + 版本号
  common/                 # 配置、公共工具函数、指标、HTTP 状态
  tasks/                  # 通用异步任务队列与跨引擎任务历史
  protocol/               # MCP 参数校验、协议兼容、进程访问控制
  tooling/                # 工具注册与分类、发现、运行条件、参数模型
    registry_server.py    # 工具注册与 Web 路由注册
  resources_prompts/       # 13 个 Resource + 7 个 Prompt
  multimodal_vision/      # 图片 + 视觉分析 + 文档工具
    token_registry.py     # 图片与文档的临时访问令牌
  eda/                   # EDI 工程工具（45 个）
    __init__.py           # 公共 API + 工具清单
    config.py             # 配置 / 路径检测
    project_reader.py     # ProjectReader + S-expression 解析器
    grpc_client.py        # gRPC 通信层（FetchEvent → PerformAction）
    project_manage.py     # 工程管理（10 工具）
    simulation.py         # 仿真（5 工具）
    simulation_components.py  # 仿真器件（7 工具）
    simulation_component_catalog.json  # 参数目录 v2.0
    design_export.py      # 网表/截图/CSV（3 工具）
    signal_chain.py       # 信号链路追踪（1 工具）
    model_replace.py      # 模型替换（1 工具）
    model_library.py      # 模型库 + 原理图库 + 拓扑设计（5 工具）
    soft_ip.py            # 按描述下载芯片模型（1 工具）
    edi_launcher.py       # 启动 EDI + 服务诊断（3 工具）
    workspace_ops.py      # 工作区：创建/切换/查询（4 工具）
    schematic_ops.py      # 原理图扩展操作
  turbocharts/
    config.py             # run_turbocharts（信号量串行）
    convert_raw.py        # RAW 转图 + 曲线查询（2 工具）
    compare_results.py    # 仿真对比（1 工具）
  ansys/                  # ANSYS HFSS 工具
    config.py             # 进程检测/COM 附着/锁文件
    project_manage.py     # 工程打开/关闭/启动/信息
    run_analysis.py       # 异步仿真
  cst/                    # CST 电磁仿真工具
    __init__.py           # 公共 API re-export
    cst_api.py            # 安装检测/API 加载/会话管理
    simulate.py           # 仿真求解（异步，一次性会话）
    result_export.py      # 结果导出（S 参数 / 远场方向图）
  microwave/              # 微波无源电路计算（7 个，本地纯计算）
    tools.py              # 封装 calculate_transline / design_wilkinson
    transline.py          # 4 线型特性阻抗/线宽
    wilkinson_designer.py # 多级威尔金森功分器
    filter_order/         # 阶数评估（高通/低通/带通/带阻滤波器 + 功分器/巴伦节数）
  rf_analysis/            # 射频链路计算与 Touchstone 结果分析
    mixer_spur.py         # analyze_mixer_spur（混频杂散枚举）
    rf_dynamic_range.py   # calculate_rf_dynamic_range（噪声底/灵敏度/动态范围）
    snp_compare.py        # Touchstone 读取、对齐与重归一化
  simulation_tool/        # 独立仿真 exe 包装（4 个，固定目录直接调 exe）
    config.py             # exe 路径 / 子进程执行器 / ADS 探测
    report_export.py      # export_simulation_report（报告 exe）
    tr_simulation.py      # run_tr_simulation（TR 仿真 exe）
    mixer_simulation.py   # run_mixer_simulation（混频链路仿真 exe）
    xy_chart.py       # draw_chart（XY 数据绘图）
  chat/                   # 聊天模块
    service.py            # 聊天服务（会话/LLM/工具闭环）
    routes.py             # Web 路由（/health /chat /ui /tools/list）
    index.html            # 聊天前端页面
start_servers.py         # 一键启动入口（源码态：uv run python start_servers.py）
edi_entry.py             # 打包入口：主服务 / `--com-child` 共用同一个 exe（见下）
tests/                   # 测试套件
scripts/                 # 打包脚本 + PyInstaller 配置 + 启动脚本
docs/                    # 文档（API 参考/实现原理/交接/gRPC 协议）
.mcp.json                # Claude Code 配置
.env                     # 环境变量（不提交 Git）
pyproject.toml           # uv 项目配置 + PyPI 元数据
LICENSE                  # MIT 许可证
README.md                # 项目主文档
```

## 技术栈

普通源码环境使用 uv，项目声明的最低 Python 版本为 `3.10`，主要依赖为 `mcp>=1.28.1,<2`、`grpcio>=1.82.1,<2`、`protobuf>=7.35.0,<8`。完整声明见 [pyproject.toml](../pyproject.toml)。Win7 采用独立冻结环境，依赖和补丁以 [Win7 部署与启动手册](./WIN7部署与启动手册.md) 为准。

CST 电磁仿真依赖：CST 官方 Python 接口（cst.interface / cst.results，通过注册表定位，需本机安装 CST）

PyPI: https://pypi.org/project/edi-grpc-mcp/  |  当前版本：0.1.13

## MCP 工具清单

源码版 `0.1.13` 在 `MCP_HIDE_INTERNAL_TOOLS=0` 下注册 **123 个工具**。工程、建模、仿真、射频计算和产物工具见自动生成的[全量索引](./TOOL_INDEX.md)与[分模式索引](./TOOL_INDEX_FILTERED.md)。实际部署以 `/ready` 返回的 `tool_count` 和 `tools_hash` 为准。

单个工具的参数、默认值和示例以 `describe_tool("工具名")` 为准，按领域查阅见 [工具 API](./TOOLS_API.md)。历史快照中的 101 个工具对应 2026-11-26 的 `0.1.13` 版本，工具集指纹为 `e20f2d44`。

## 配置说明

每台电脑独立配置 `.env`，所有服务均为本机调用：

```
EDA_GRPC_SERVER=127.0.0.1:50055
EDI_PATH=                                    # 留空自动检测（往上找 EDI 根）
MCP_RESULT_DIR=                              # 默认产物目录（工具生成截图/图表/报告/CSV 时没传输出路径就落到这；留空 = 系统临时目录下 mcp_result/，即 %TEMP%/mcp_result）
MCP_TRANSPORT=streamable-http
MCP_PORT=50026
MCP_HIDE_INTERNAL_TOOLS=0               # 0 全量，1 隐藏内部工具，2 仅内部工具与本地计算，3 隐藏软 IP 与 LASPCEM
# MCP_ALLOWED_PROCESSES=hermes_cli.main,edi-agent-service.exe  # 内置默认值，显式留空会关闭白名单
MCP_BIND_HOST=127.0.0.1                   # 监听地址；远程填 0.0.0.0（等价 --host 0.0.0.0）
MCP_EXTRA_ALLOWED_HOSTS=                  # 手工补 Host 允许列表（逗号分隔）；只在客户端用自动枚举不到的名字时才需要
MCP_PROBE_ENABLED=1                       # 白名单关闭时（本机置空/远程自动忽略）的来源进程探针开关（建议保持 1）
```

## 启动方式

```powershell
cd D:\GitLabCode\edi-grpc-mcp
uv run python start_servers.py                        # HTTP 模式（推荐，仅本机 127.0.0.1）
uv run python start_servers.py --host 0.0.0.0          # 接受局域网/远程访问（第十八轮新增）
uv run python start_servers.py --transport stdio       # stdio 模式
```

## 通信流程

gRPC 工具：AI 客户端 -> MCP 工具 -> grpc_client.call_grpc() -> PerformAction + FetchEvent -> 返回结果

本地工具：AI 客户端 -> MCP 工具 -> subprocess -> 返回结果

## 并发控制

- EDA gRPC 操作：全局 RLock，最大并发 1
- 文件读取：允许并发（最多 4）
- Turbocharts：BoundedSemaphore(1)
- CST 求解：TaskRunner 单 worker 串行（异步任务队列）
- 单实例控制：启动时检查端口，被占用时自动结束占用进程再启动

## 测试

```powershell
uv run pytest -q
uv run python scripts/precommit_check.py
```

## 打包

### PyPI（源码包）

```powershell
uv build
uv publish
```

首次使用需创建 `.pypirc` 配置 PyPI 令牌（已加入 `.gitignore`）。

发布后用户通过 `pip install edi-grpc-mcp` 安装，通过 `edi-grpc-mcp` 命令启动。

### PyInstaller（免安装二进制包）

```powershell
powershell -File scripts/build.ps1
# 输出: dist/edi-mcp/（含 edi_mcp_server.exe + start_local.bat + start_remote.bat + .env，约 90 MB）
# 打包完成后自动跑 scripts/smoke_test_exe.py 冒烟测试（启动 exe → 健康检查 → 工具注册），不通过则打包失败
```

目录型打包，复制 `dist/edi-mcp/` 到目标电脑后创建 `.env` 即可运行。

## 工具注册机制

工具函数在 `servers/` 各业务包中用 `@mcp.tool()` 定义，由 `servers/tooling/registry_server.py` 导入并触发注册。各包的 `__init__.py` 说明职责和推荐入口。

```
start_servers.py  ->  servers/tooling/registry_server.py  ->  servers/eda/project_manage.py
  （解析参数并启动）    （加载工具并配置注册表）                （定义 @mcp.tool()）
```

## 扩展开发

添加 gRPC 工具时，在 `servers/eda/` 对应文件中添加 `@mcp.tool()` 装饰器，并由 `servers/tooling/registry_server.py` 导入该模块。

重新生成 proto：
```powershell
python -m grpc_tools.protoc -I proto --python_out=proto --grpc_python_out=proto proto/ecserver.proto
# 编辑 proto/ecserver_pb2_grpc.py：import ecserver_pb2 -> from proto import ecserver_pb2
```

## 关键设计决策

### 传输方式
- Streamable HTTP + stateless 模式（默认），端点 `/mcp`
- stdio 模式用于 Claude Code 等桌面客户端
- SSE 已删除，不支持

### 异步仿真语义
- `outcome_known`：是否收到 EDI 最终事件（SUCCEEDED/FAILED 时为 True）
- `task_success`：仅 outcome_known=True 有意义；None = 结果未知
- TIMEOUT/STREAM_DISCONNECTED：outcome_known=False, task_success=None
- MCP 自身异常：failure_source="mcp"

### 产物格式
- 所有文件生成工具返回统一的 `artifacts` 数组
- MCP 负责生成，客户端负责显示——message 用"已生成"不说"已显示"
- 文档预览和产物下载使用 HTTP 链接。链接有效性取决于引擎机上原路径中的文件是否仍可访问。远程客户端需要取回文件时，可用工具返回的 `download_url`，或调用 `fetch_artifact(file_path)`。

### 配置管理
- 所有环境变量收敛到 `servers/common/settings.py` → Settings dataclass (frozen)
- 启动时 validate() 校验 gRPC 地址格式、端口范围、传输方式
- EDI_PATH / TURBOCHARTS_PATH 留空自动检测

### 访问控制
- 本机 `/mcp` 由进程白名单 `MCP_ALLOWED_PROCESSES` 控制，默认 `hermes_cli.main,edi-agent-service.exe`。显式置空可关闭白名单。匹配规则和适用路由见 [实现文档 §3.2](./IMPLEMENTATION.md#32-进程白名单)。
- ⚠️ **远程 / 局域网部署**（服务在远程机/引擎机，客户端在主机）：
  - 引擎机用 `--host 0.0.0.0` 启动。服务枚举本机网卡 IP 和主机名用于 Host 校验，并按请求 Host 生成下载地址。`.snp`、`.raw` 等可通过 `fetch_artifact` 取回。非环回模式忽略本机进程白名单。
  - 历史端到端实测见 2026-09-21 的提交 `9125cdb` 所整理的记录。LAN、主机名和 IPv6 三种方式共通过 **31/31** 项检查，LAN 链接返回 HTTP 200，下载文件字节一致。
  - **地址零配置**：绑 `0.0.0.0` + 枚举本机 IP/**主机名**（实测：白名单只列 IP 时，用主机名访问会被 421，且大小写敏感）+ 请求 `Host` 推导；`MCP_EXTRA_ALLOWED_HOSTS` 只在看到 421 时补。
  - **本期不加鉴权**（内网直接访问）：留空白名单后 `/tools/list`、`/metrics`、`/upload`、`/chat` 均匿名可达；`/health` `/metrics` 等自定义路由**不走** Host 校验。
  - 多台引擎机可在客户端配置多个服务器条目，例如 `eda-hfss` 和 `eda-cst`。
  - 重启会清除内存中的任务状态。查询旧 `task_id` 可能返回 `TASK_NOT_FOUND` 和 `outcome_known=false`。重启机器后检查 EDI 是否已开启，并在 `/ready` 确认 `grpc` 状态。
  - **异常排查**：`docs/HTTP_API.md`「远程排障速查」（421/403/连不上/404/断点续传）。
  - 远程接入机制见 [实现文档 §3](./IMPLEMENTATION.md#三特殊机制)。遗留问题见 [审查报告](./审查报告.md)。

### Chat 与工具注册
- Chat 工具列表从 MCP 元数据自动生成，排除同步阻塞和 COM 依赖工具
- 破坏性操作需用户确认（支持肯定词），5 分钟过期
- 重启后旧 session 返回 Session not found，不伪造
- Chat 前端 `/ui`：侧栏工具分类 + 搜索 + 折叠、消息气泡 + 时间戳、EDI 在线状态圆点、输入区全宽对齐
- Chat 前端 session 连续性：后端在 session 失效时自动创建新 session 并返回新 id，前端同步更新，保证多轮对话上下文连续

---

## 注意事项

### 环境与兼容性
1. proto 目录名为 `proto`，避免与 grpcio 包名冲突
2. stdio 模式禁止向 stdout 输出任何内容
3. `.env` 通过 python-dotenv 加载，load_dotenv() 默认不覆盖系统环境变量
4. Windows 路径反斜杠在 `.env` 中不需要转义
5. Windows HTTP 使用 SelectorEventLoop 避免 WinError 64
6. PyPI 包仅含 Python 源码，不含 PyInstaller 二进制；Windows 专属（pywin32/COM）

### 超时与并发
7. gRPC 超时上限：open/close 300s, simulate 3600s, turbocharts 600s
8. EDA gRPC 操作全局 RLock 串行化，所有调用排队等待
9. 异步仿真 ThreadPoolExecutor(max_workers=1)，最多 8 个排队任务
10. Turbocharts BoundedSemaphore(1) 串行执行
11. ANSYS HFSS 单 worker 队列，最多 10 个，2h TTL 清理

### gRPC 通信
12. FetchEvent 必须在 PerformAction 之前建立，否则 EDI 返回 "external handler not ready"
13. task_id 和 client_uuid 由 MCP 侧生成，贯穿 FetchEvent → PerformAction → 状态/结果
14. ads_output 通过 FetchEvent 增量推送，原样追加不 strip，最终事件片段同样追加
15. PerformAction 回显需三重校验：client_uuid / task_id / event_type 全部匹配
16. gRPC 服务地址格式必须为 `host:port`

### ANSYS / COM
17. COM 附着支持多 ProgID 回退（AnsoftHfss.HfssScriptInterface / Ansoft.ElectronicsDesktop）
18. AEDT 锁文件管理：打开前检查/清理失效锁，PID 活跃时绝不删除，关闭后安全移除
19. AEDT 路径自动检测：环境变量 → 注册表 → 默认目录（按版本号取最新）

### 打包与构建
20. EXE 使用 exclude_binaries=True，DLL/Pyd 放 _internal/，不可单独分发
21. UPX 压缩已关闭（原生 DLL 兼容性）
22. 构建脚本体积阈值：目录 > 105MB 或 ZIP > 80MB 失败
23. matplotlib.use("Agg") 必须在 import matplotlib.pyplot 之前
24. Pillow AVIF/WebP 编码器已通过 .spec excludes 排除
25. 打包时自动过滤敏感配置（LLM_API_KEY 等），强制 MCP_TRANSPORT=streamable-http
    · excludes 不能排除 `unittest`：matplotlib 依赖的 pyparsing.testing 会 `import unittest`，排除后 exe 启动报 `ModuleNotFoundError`

### 重启与恢复
26. 重启后旧 MCP session 失效，客户端需重新 initialize
27. 仿真任务在内存中，重启后查询返回 TASK_NOT_FOUND
28. 不自动生成文件、不自动修改工程、不自动重跑仿真
29. `/ready` 端点初始化中返回 503，就绪后返回 200
30. 生命周期日志：MCP_STARTING → MCP_READY → MCP_STOPPING → MCP_STOPPED

### 图片与文档
31. show_image 始终返回 ImageContent，不依赖工作区
33. analyze_image 仅用户明确要求时调用，会上传到第三方
34. open_document 生成 60 分钟 HTTP token，链接按请求 Host 推导（远程也可访问）

### 工具注册
35. 新增 MCP 工具自动注册到 Chat（除非加入 _CHAT_EXCLUDED_TOOLS）
36. `start_servers.py` 使用私有属性 _tool_manager，MCP 版本升级后需验证
37. 工具数量由启动时动态统计，不在文档中写死

### 新增接口
38. `attach_out_component` (ATTACH_OUT_COMPONENT=17)：为器件引脚挂载 Out 器件并自动连线
39. proto 重编译后需手动修复 `ecserver_pb2_grpc.py` 的 import 路径（`ecserver_pb2` → `from proto import ecserver_pb2`）

### 日志系统
40. 所有模块使用 `logging.getLogger(__name__)` 统一日志，输出到 `%TEMP%/edi/data/log/`
41. Chat 记录 request_id + 工具调用参数（脱敏），turbocharts 记录命令行和耗时
42. report 记录文件类型/模型名/图表数/器件数，vision 记录 HTTP 状态和响应体
43. gRPC 记录 SUBSCRIBING → ACCEPTED → SUCCEEDED/FAILED/TIMEOUT 完整阶段
44. 启动记录 MCP_STARTING → MCP_READY → MCP_STOPPING → MCP_STOPPED 生命周期

### Chat 增强
45. 支持 📎 文件上传 / 粘贴图片 / 拖拽文件，自动上传到 `%TEMP%/mcp/uploads/`
46. 图片上传后自动提示 LLM 调用 `analyze_image`，文档提示 `open_document`
47. session 失效自动创建新会话，对用户透明

### turbocharts
48. 多条 VSWR+CSV 自动拆分为多次调用，每次一条 VSWR，无需手动分次

### analyze_image 修复
49. `_encode()` 返回值 bug：成功时 MIME 字符串被误当作 error 返回
50. URL 拼接双 `/v1` 修复、DashScope Omni 缺少 `modalities: ["text"]` 修复
51. 默认 prompt 加强，content 数组兼容，短内容（<5 字符）拒绝

### CST 电磁仿真
52. CST 官方 Python 接口通过注册表定位（CST DESIGN ENVIRONMENT_AMD64.exe），需本机安装 CST
53. 求解与远场导出采用一次性会话（连接 → run_solver → 保存/导远场 → 关闭），不保持会话复用；导出 S 参数无会话直接读结果
54. CST 求解/导出逻辑原在参考脚本 `cst_libraries.py` 中，现已全部抽取到 `simulate.py`（求解）与 `result_export.py`（S 参数 + 远场方向图），参考脚本已删除
55. CST/HFSS 异步任务复用通用 `TaskRunner`（`servers/tasks/task_runner.py`）；EDA 仿真保留自有注册表（增量日志推送 + gRPC 回调 + ACCEPTED 状态是 TaskRunner 无法优雅承载的）
56. CST 求解/导出统一走 `cst_runner` 串行队列（含 `cst_export_snp` 经 `run_sync` 同步执行），避免无会话读结果与求解会话并发

## 维护人

- 负责人：--
- 更新时间：2026-09-05
- 当前版本：0.1.13


