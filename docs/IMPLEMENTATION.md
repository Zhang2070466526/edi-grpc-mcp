# EDI gRPC MCP 实现原理与机制

> 本文档覆盖底层通信、公用设置、远程访问、产物传输、123 个工具的逐类实现，以及 13 个 Resource 和 8 个 Prompt。

> 调用方入口：[工具契约与 HTTP 参数表](TOOLS_API.md)、
> [HTTP 路由与 Postman 调试](HTTP_API.md#postman-and-mcp)。

---

<!-- BEGIN DOCUMENT TOC -->
## 目录

- [一、底层通信原理](#一底层通信原理)
  - [1.1 通信类型总览](#11-通信类型总览)
  - [1.2 gRPC 异步调用模型](#12-grpc-异步调用模型)
  - [1.3 异步任务模型与队列](#13-异步任务模型与队列)
  - [1.4 本地文件读取](#14-本地文件读取)
  - [1.5 subprocess 命令行](#15-subprocess-命令行)
  - [1.6 COM 与 CST 接口](#16-com-与-cst-接口)
- [二、公有设置与公有方法](#二公有设置与公有方法)
  - [2.1 配置统一（Settings）](#21-配置统一settings)
  - [2.2 公有方法（utils.py）](#22-公有方法utilspy)
  - [2.3 错误码体系](#23-错误码体系)
  - [2.4 返回字段语义 — outcome_known / task_success](#24-返回字段语义--outcome_known--task_success)
  - [2.5 产物统一格式（artifacts）](#25-产物统一格式artifacts)
  - [2.6 参数校验分层与参数目录](#26-参数校验分层与参数目录)
- [三、特殊机制](#三特殊机制)
  - [3.1 远程访问](#31-远程访问)
  - [3.2 进程白名单](#32-进程白名单)
  - [3.3 产物传输](#33-产物传输)
  - [3.4 并发与排队](#34-并发与排队)
  - [3.5 重启恢复与生命周期](#35-重启恢复与生命周期)
  - [3.6 日志系统](#36-日志系统)
  - [3.7 Chat 会话与破坏性确认](#37-chat-会话与破坏性确认)
  - [3.8 内部工具过滤（MCP_HIDE_INTERNAL_TOOLS）](#38-内部工具过滤mcp_hide_internal_tools)
- [四、工具实现（按通信类型分组）](#四工具实现按通信类型分组)
  - [4.1 工程管理](#41-工程管理)
  - [4.2 仿真器件（协议 v3）](#42-仿真器件协议-v3)
  - [4.3 仿真](#43-仿真)
  - [4.4 导出与模型 / 软 IP](#44-导出与模型--软-ip)
  - [4.5 工作区 / 原理图扩展](#45-工作区--原理图扩展)
  - [4.6 图表](#46-图表)
  - [4.7 ANSYS HFSS / CST / LASPCEM](#47-ansys-hfss--cst--laspcem)
  - [4.8 启动 / 诊断](#48-启动--诊断)
  - [4.9 图片 / 文档](#49-图片--文档)
  - [4.10 独立仿真工具（固定目录 exe）](#410-独立仿真工具固定目录-exe)
  - [4.11 微波计算（本地纯计算，不走 gRPC/COM）](#411-微波计算本地纯计算不走-grpccom)
  - [4.12 建模（MODELING=70）](#412-建模modeling70)
  - [4.13 工具设计动机与数据依赖](#413-工具设计动机与数据依赖)
- [五、Resources（13 个）](#五resources13-个)
  - [1. `edi://service/overview` — 服务概览](#1-ediserviceoverview--服务概览)
  - [2. `edi://service/status` — 实时运行时状态](#2-ediservicestatus--实时运行时状态)
  - [3. `edi://projects` — 工作区工程目录](#3-ediprojects--工作区工程目录)
  - [4. `edi://reference/simulation-components` — 仿真器件参数参考](#4-edireferencesimulation-components--仿真器件参数参考)
  - [5. `edi://reference/operation-guide` — 操作安全约束](#5-edireferenceoperation-guide--操作安全约束)
  - [6. `edi://reference/error-codes` — 错误码词典](#6-edireferenceerror-codes--错误码词典)
  - [7. `edi://reference/tr-simulation-guide` — TR 仿真指标与链路字段](#7-edireferencetr-simulation-guide--tr-仿真指标与链路字段)
  - [8. `edi://reference/turbocharts-guide` — RAW 转图说明](#8-edireferenceturbocharts-guide--raw-转图说明)
  - [9. `edi://reference/{mixer,tr,netlist,report,xy}-guide` — exe 说明文档原文](#9-edireferencemixertrnetlistreportxy-guide--exe-说明文档原文)
- [六、Prompts（8 个）](#六prompts8-个)
  - [1. `inspect_edi_project` — 工程只读检查](#1-inspect_edi_project--工程只读检查)
  - [2. `run_and_review_simulation` — 仿真执行 + 日志分析](#2-run_and_review_simulation--仿真执行--日志分析)
  - [3. `configure_simulation_component` — 配置仿真器件](#3-configure_simulation_component--配置仿真器件)
  - [4. `create_simulation_report` — 生成仿真报告](#4-create_simulation_report--生成仿真报告)
  - [5. `troubleshoot_edi_error` — 诊断调用错误](#5-troubleshoot_edi_error--诊断调用错误)
  - [6. `select_component` — 器件选型（含替换闭环）](#6-select_component--器件选型含替换闭环)
  - [7. `analyze_signal_chain` — 信号链分析](#7-analyze_signal_chain--信号链分析)
  - [8. `run_aedt_laspcem_compare` — AEDT/LASPCEM 同模型求解对比](#8-run_aedt_laspcem_compare--aedtlaspcem-同模型求解对比)
- [七、工具注册与开发约束](#七工具注册与开发约束)
  - [Development guide](#development-guide)

<!-- END DOCUMENT TOC -->

## 一、底层通信原理

### 1.1 通信类型总览

MCP 工具使用下列九种实现方式。一个工具可能组合多种方式。当前工具清单见 [TOOL_INDEX.md](./TOOL_INDEX.md)。

| 类型 | 核心实现 | 说明 |
|---|---|---|
| gRPC 远程调用 | `servers/eda/grpc_client.py` | 操作 EDI 工程、器件和模型，统一走 `call_grpc()` |
| 本地文件读取 | `servers/eda/project_reader.py` | 读 `.epp` 工程磁盘文件、网表、EDI 日志和参数目录 |
| 内存服务 | `simulation.py` / `describe_tool.py` | 读取任务注册表、通道状态、工具注册表 |
| subprocess 命令行 | `turbocharts/` / `simulation_tool/` | 调 TurboCharts、独立仿真 exe，或启动 EDI |
| COM（ANSYS HFSS） | `ansys/` | AEDT 工程开关、退出和求解 |
| CST 官方 API | `cst/cst_api.py` | 求解、导出和结果查询 |
| LASPCEM | `laspcem/` | GUI 内嵌 Python 和 subprocess |
| 图片 / 文档 | `multimodal_vision/` | 视觉分析、图片显示、文档预览 |
| 本地纯计算 | `microwave/` · `rf_analysis/` | 传输线、功分器、滤波器、混频杂散和动态范围等计算 |

### 1.2 gRPC 异步调用模型

EDI 的 `ExternalCall` 服务及 `EventType` 枚举定义在 [ecserver.proto](../proto/ecserver.proto)。完整协议见 [gRPC 接口调用说明](../proto/grpc接口调用.md)。

```proto
service ExternalCall {
  rpc PerformAction(Request) returns (Response) {}          // 提交任务
  rpc FetchEvent(FetchEventRequest) returns (stream Event) {} // 流式拉取结果
}
```

核心设计是 **异步任务模型**：`PerformAction` 只负责受理任务（返回 `code=0` 表示已受理），最终结果通过 `FetchEvent` 的流式通道异步推送。

#### 统一入口 call_grpc()

所有 gRPC 工具都调用同一个函数，唯一区别是 `task_type` 枚举值和 `payload` 字典：

```python
def call_grpc(
    task_type: int,        # ecserver_pb2 枚举值（如 OPEN_PROJECT=1）
    payload: dict,         # 任务参数（project_path, instance_name 等）
    timeout_seconds: int,  # 总超时秒数
    max_timeout_seconds: int = 3600,
    task_id: str | None = None,
    client_uuid: str | None = None,
    on_event: Callable | None = None,  # 异步任务的增量回调
) -> dict:
```

#### 串行锁

EDA 操作必须串行化——同时打开工程又执行仿真会导致状态冲突。`_EDA_LOCK = threading.RLock()` 是有超时的可重入锁：

```python
acquired = _EDA_LOCK.acquire(timeout=timeout_seconds)
if not acquired:
    return _terminal_result(success=False, status="QUEUE_TIMEOUT", ...)
try:
    return _call_grpc_unlocked(...)
finally:
    _EDA_LOCK.release()
```

#### 调用顺序：先订阅后提交

EDI 服务要求 FetchEvent 必须在 PerformAction 之前建立，否则返回 "external handler not ready"。MCP 侧严格遵循：

```
1. stub.FetchEvent(client_uuid) → 建立流式订阅
2. stub.PerformAction(request)  → 提交任务
3. 消费事件流                   → 等待终态
```

第 1、2 步都受剩余的 `timeout_seconds` 约束。

#### 响应校验（三重回显）

`PerformAction` 返回后，MCP 对回显进行三重校验：

```python
if response.code != 0:
    return REJECTED       # EDI 未受理
if response.client_uuid != client_uuid:
    return PROTOCOL_MISMATCH
if response.task_id != task_id:
    return PROTOCOL_MISMATCH
if response.event_type not in (EVENT_TYPE_UNSPECIFIED, task_type):
    return PROTOCOL_MISMATCH
```

#### 消费事件流

三重筛选（`client_uuid + task_id + event_type` 全部匹配才处理），增量收集 `ads_output` 日志（不 strip、不覆写），累积 `latest_details`（后到覆盖同名字段），触发 `on_event` 回调：

```python
for event in event_stream:
    if event.client_uuid != client_uuid: continue
    if event.task_id != task_id: continue
    if event.event_type != task_type: continue

    details, parse_error = _parse_payload_json(event.payload_json)
    chunk = details.get("ads_output", "")
    if chunk:
        ads_output_chunks.append(chunk)   # 原样追加
    for key, value in details.items():
        if key != "ads_output":
            latest_details[key] = value

    if event.status == RESULT_STATUS_SUCCESS:
        if parse_error:
            return PROTOCOL_MISMATCH   # SUCCESS 的 JSON 必须可解析
        return SUCCESS
    if event.status == RESULT_STATUS_FAILED:
        return FAILED

return STREAM_DISCONNECTED   # 流结束但无终态
```

#### 异常处理

| gRPC 错误码 | MCP 返回 |
|---|---|
| `DEADLINE_EXCEEDED` | `status: "TIMEOUT"`，保留已收日志 |
| 流建立后断连 | `status: "STREAM_DISCONNECTED"`，保留已收日志 |
| 流建立前断连 | `status: "GRPC_UNAVAILABLE"`，message 提示「手动启动 EDI 软件后重试」 |
| `RESOURCE_EXHAUSTED` | `status: "PAYLOAD_TOO_LARGE"`（消息 >256MB） |

#### 返回结构

```python
{
    "success": bool,         # 是否成功
    "completed": bool,       # 是否已到终态
    "status": str,           # 终态标识
    "message": str,          # 描述
    "project_path": str,     # 工程路径
    "result_path": str,      # 结果路径（如 RAW 文件）
    "ads_output": str,       # 增量拼接的完整仿真器日志
    "log_complete": bool,    # 日志是否完整接收
    "details": dict,         # 原始 payload 字段
}
```

### 1.3 异步任务模型与队列

#### Async task queues

#### 通用 TaskRunner

HFSS 和 CST 各用一个 `TaskRunner` 实例（单 worker 线程池与内部锁）。EDA 仿真有独立队列和任务注册表，用于处理 gRPC 回调、`ACCEPTED` 状态和增量日志。

- 提交返回 `task_id`；队列满 → 有界拒绝（`QUEUE_FULL` / `TASK_LIMIT_REACHED`）
- 单实例工具策略按软件分：**HFSS 用 `require_idle=True`（忙就拒，不排队）**；**CST 不用 `require_idle`（忙则排队）**
- 容量按条目数判满（`len(_tasks) >= max_tasks`，含已完成未过期的）
- 完成后保留 `ttl_seconds`（默认 2h）供查询，过期清理；`max_run_seconds` 兜底防卡死

#### 三套队列

| 队列 | 实现 | 容量 | 忙时行为 | 状态机 |
|---|---|---|---|---|
| EDA 仿真 | `simulation.py` `_sim_tasks` + `_SIM_EXECUTOR(1)` | 在途上限 8（`>=8` → `SIMULATION_QUEUE_FULL`） | 排队（FIFO） | QUEUED→ACCEPTED→RUNNING→SUCCEEDED/FAILED |
| HFSS | `task_runner.py` `hfss_runner` | `max_tasks=50` | **拒绝**（`ANALYSIS_BUSY`） | QUEUED→RUNNING→SUCCEEDED/FAILED |
| CST | `cst_runner` | `max_tasks=50` | **排队** | QUEUED→RUNNING→SUCCEEDED/FAILED |

> 三种工具三种策略，对应各自软件约束：AEDT 是单实例桌面（只能跑一个求解 → 忙就拒）；CST 批量导出可排队；EDA 有自己的队列上限。统一到「返回语义 + 错误码」即可，不强行合并实现。

#### EDA 异步仿真

```
start_simulation_async()
  ├─ 创建 task 记录（task_id, client_uuid, status=QUEUED）
  ├─ 检查队列上限（最多 8 个，原子检查+插入）
  ├─ submit 到 ThreadPoolExecutor(max_workers=1)
  └─ 立即返回 task_id

后台线程 _run_sim_task():
  ├─ call_grpc(SIMULATE_PROJECT, on_event=_handle_sim_event)
  ├─ on_event 回调更新 _sim_tasks[task_id] 的 status/log_chunks/result_path
  └─ 最终: task["result"] = 完整结果, task["finished_at"] = 时间戳
```

**线程安全**：`_sim_lock`（`threading.Lock`）保护 `_sim_tasks` 字典；`_get_task_snapshot()` 在锁内创建浅拷贝，写入方改原字典、读取方看快照，避免并发修改。

### 1.4 本地文件读取

这些工具不经过 gRPC，直接读磁盘上的 `.epp` 工程文件。核心实现在 `servers/eda/project_reader.py`。

#### .epp 工程格式

`.epp` 不是单个文件，而是一个目录：

```
ProjectName/
  ProjectName.epp          ← 标记文件（内容固定为 "EDI-PROJECT"）
  project/
    metadata.ep             ← S-expression 格式元数据
  schematics/
    schematics.ep           ← 原理图列表
    main/
      schematic.ep          ← main 原理图（S-expression 格式）
  netlist.log               ← ADS 网表
  history/
    result.raw              ← 仿真结果
```

#### S-expression 解析器

`parse_sexp(text)` 是递归下降解析器，处理 EDI 使用的 Lisp 风格格式：

```
(block
  (source "EDI")
  (component uuid-001
    (type "ResG")
    (name "R1")
    (component_uuid "model-123")
    (pin 1)
    (pin 2)
    (paramsinfo "{\"R\":{\"Value\":\"50\",\"CurrentUnit\":\"Ohm\"}}")
  )
)
```

解析器状态机：跳过空白 → `'('` 递归解析子表达式 → `'"'` 读引号字符串（处理 `\"`/`\n`/`\t` 转义）→ 其他读裸词。

**关键安全措施**：`ProjectReader.read_schematic(name)` 拒绝 `..` 和路径分隔符：

```python
if ".." in name or "/" in name or "\\" in name:
    return None
```

#### paramsinfo 解析

原理图里的 `(paramsinfo "...")` 节点包含 JSON 格式参数信息，两种结构：

- **普通参数**：`{"Value": "50", "CurrentUnit": "Ohm", "Tunable": "false"}`
- **Var 变量**：`{"Initial": "29", "Max": "", "Min": "", "Status": "Disable"}`

`parse_paramsinfo(raw)` 统一为小写 key 字典；`parse_components()` 提取所有 `(component ...)` 节点并解析参数，返回值直接含已解析的 `paramsinfo`——下游不应再次调用 `parse_paramsinfo`。

#### 本地读取工具

| 工具 | 读取内容 | 特点 |
|---|---|---|
| `list_epp_projects` | 文件夹扫描 | `rglob("*.epp")`，最多 1000 个，返回名称/路径/大小 |
| `get_project_summary` | metadata + schematics + netlist + RAW | 聚合元数据、原理图路径、元件总数、仿真器件实例、最新 RAW |
| `analyze_variables` | 所有原理图 | 识别 Var 定义 → 找引用 → 列 Sweep 配置 |

### 1.5 subprocess 命令行

#### TurboCharts

`turbocharts_app.exe` 是 EDI 套件的命令行工具，把 ADS RAW 转成曲线图和 CSV。MCP 通过 `subprocess.run` 调用，串行信号量保护（一次只跑一个实例）：

```python
_TURBOCHARTS_SEMAPHORE = threading.BoundedSemaphore(1)

def run_turbocharts(command, timeout_seconds=120):
    with _TURBOCHARTS_SEMAPHORE:
        return subprocess.run(list(command), capture_output=True, text=True,
                              timeout=timeout_seconds, creationflags=CREATE_NO_WINDOW)
```

命令行构造（`turbocharts_convert`）：

```python
cmd = [TURBOCHARTS_PATH, "--raw", raw_path, "--img", output_path, "--type", chart_type]
if csv_path:   cmd.extend(["--csv", csv_path])
if linename:   cmd.extend(["--linename", linename])
if dependency: cmd.extend(["--dependcy", dependency])  # 程序参数名就是 --dependcy（少一个 n）
if ac_config:  cmd.extend(["--ac", ac_config])
```

关键点：`--dependcy` 是真实参数名（非拼写错误）；MCP 校验 `output_path` 扩展名（PNG/JPG/BMP/SVG）；`timeout_seconds` 范围 1-600。

#### RAW 曲线查询（list_result_curves）

调引擎 `--curve-info` 原生列出「依赖 → 曲线名 + 可用单位」，透传引擎 JSON（`{依赖: [{曲线: [单位]}]}`），不再手写解析 RAW 头。`detect_chart_type` 读 Plotname 补 chart_type（SP/HB/XDB），并按类型附 unit_notes（HB 下 db/phase/imag/mag 会被引擎静默回退成 dBm，只有 dBm_/real_ 出真图）。

#### 仿真结果对比（compare_simulation_results）

对比 2-8 个 RAW 同一条曲线：逐 RAW 导出临时 CSV → 读取 x/y → 对齐（`intersection` 取交集 / `interpolation` 以 reference_index 插值）→ 计算差异指标 → Matplotlib 叠图 → 可选导出 CSV。`chart_type` 默认空 = 从第一个 RAW 的 Plotname 自动识别（SP/HB/XDB），识别不出回退 SP 并告警。

#### EDI 启动（launch_edi）

TCP 检查 gRPC 端口是否就绪 → 已运行跳过 → `subprocess.Popen([EDI.exe], cwd=EDI目录)` → 轮询 TCP 等待就绪（默认 30 秒）。

### 1.6 COM 与 CST 接口

#### ANSYS HFSS（COM 附着）

核心在 `servers/ansys/config.py`。通过 Windows COM 附着到已运行的 AEDT 或启动新实例：

```python
_COM_PROGIDS = ("AnsoftHfss.HfssScriptInterface", "Ansoft.ElectronicsDesktop")

def _attach_aedt():
    for progid in _COM_PROGIDS:
        try:
            app = GetActiveObject(progid)
            return app, app.GetAppDesktop()
        except Exception:
            continue
    raise RuntimeError("GetActiveObject failed")
```

每个 COM 调用在独立 `pythoncom.CoInitialize()` / `CoUninitialize()` 上下文执行。`_find_aedt()` 搜索路径：环境变量 `AEDT_PATH` → 注册表 → 默认目录（`C:\Program Files\AnsysEM\` 按版本排序取最新）。

**锁文件管理**：AEDT 打开工程创建 `.aedt.lock`（内有一行 `DesktopProcessID=<pid>`）。清理策略：PID 存活 → 拒绝删除；PID 不在进程列表 → 安全删除残留锁；无法解析 → 保留。

#### CST 官方 Python 接口

CST 工具不走 ANSYS COM，用 CST 官方接口（`servers/cst/cst_api.py`，注册表定位安装路径）：

| 模块 | 性质 | 用途 |
|---|---|---|
| `cst.interface` | COM 自动化（连接/启动 CST） | `connect_to_any_or_new()`、`run_solver`、`execute_vba_code` 导远场 |
| `cst.results` | 只读结果 API（无会话） | `ProjectFile(...).get_3d()` 读结果树、判断已求解、读 S 参数 |

求解与远场导出共用全局串行队列 `cst_runner`（CST 一次只能跑一个会话）。

---

## 二、公有设置与公有方法

共享配置、响应函数、指标与 HTTP 就绪状态放在 `servers/common/`。任务队列和跨引擎历史放在 `servers/tasks/`，MCP 参数校验、协议兼容和进程访问控制放在 `servers/protocol/`。`servers/tooling/registry_server.py` 是工具和 HTTP 路由的注册入口，工具目录、分类、运行条件及参数 schema 也在 `servers/tooling/`。Touchstone 读取、对齐和重归一化由 `servers/rf_analysis/snp_compare.py` 提供，供结果对比和规格验收共用。

### 2.1 配置统一（Settings）

所有环境变量收敛到 `servers/common/settings.py` → `Settings` dataclass（`frozen=True` + `@lru_cache` 单例）。其他模块通过 `get_settings()` 读取，不再直接 `os.getenv()`。字段名小写下划线，大小写不敏感匹配环境变量（`eda_grpc_server` ↔ `EDA_GRPC_SERVER`）。

启动时 `start_servers.py` 调用 `settings.validate()` 做业务级格式校验（不阻断启动，仅打印警告）：gRPC 地址 host:port 格式、端口范围、传输方式合法性、监听地址格式。

**常用字段清单**（完整字段及默认值以 `servers/common/settings.py` 为准）：

| 字段 | 默认 | 作用 |
|---|---|---|
| `eda_grpc_server` | `127.0.0.1:50055` | EDI gRPC 地址 |
| `mcp_port` | `50026` | HTTP 服务端口 |
| `mcp_transport` | `streamable-http` | `streamable-http` / `stdio` |
| `mcp_stateless_http` | `True` | 无状态 HTTP（多客户端） |
| `mcp_allowed_processes` | `hermes_cli.main,edi-agent-service.exe` | 进程白名单（逗号分隔，默认写死在 settings.py，置空关闭） |
| `mcp_bind_host` | `127.0.0.1` | 监听地址（`0.0.0.0` = 远程） |
| `mcp_extra_allowed_hosts` | 空 | 手工补 allowed_hosts（看到 421 才需配） |
| `mcp_probe_enabled` | `True` | 进程探针中间件开关 |
| `mcp_hide_internal_tools` | `0` | 0 = 全量暴露（默认）；1 = 下架内部 gRPC/仿真工具（`registry_server._INTERNAL_*`）；2 = 只保留内部工具 + 无依赖计算工具；3 = 下架软 IP + LASPCEM |
| `edi_path` / `turbocharts_path` / `aedt_path` | 空 | 空 = 自动检测 |
| `edi_log_dir` | 空 | EDI 日志目录（空 = 自动检测，EDI 根下 logs） |
| `mcp_result_dir` | 空 | 默认产物目录（空 = 系统临时目录 `%TEMP%/mcp_result`） |
| `mcp_task_history_path` | 空 | 跨引擎任务历史 SQLite 路径，空时使用默认用户数据目录 |
| `llm_api_key` / `llm_base_url` / `llm_model` | 空 | Chat 的 LLM 配置 |
| `vision_*` | 空 | 视觉分析（独立于 Chat） |

### 2.2 公有方法（utils.py）

跨模块复用的校验/响应/地址工具，都在 `servers/common/utils.py`：

| 函数 | 作用 |
|---|---|
| `validate_file(path, extensions)` | 文件存在 + 扩展名校验，返回错误信息或空串 |
| `require_file(path, extensions)` | 同上，返回 `(path, err)` 二元组供工具入口直接 return |
| `require_nonempty(value, error_code)` | 非空字符串校验，返回 `(value, err)` |
| `require_position(position)` | 坐标 `{x, y}` 有限数值校验 |
| `require_uuid(value)` | UUID 格式校验（`Uuid::isValid`） |
| `is_network_path(path)` / `tcp_port_open(host, port)` | 网络路径检测 / TCP 端口探测 |
| `decode_local_text(raw)` | 本地文本解码：**BOM → cp936 优先 → utf-8 兜底**（GBK 源不静默错字） |
| `error_response(code, message, retryable)` | 统一错误信封（`success:false` + `error_code` + `hint`） |
| `submitted_response(task_id, status)` | 异步任务提交响应（`success:true` + `task_id` + `hint:poll`） |
| `queue_full_response(code, retryable)` | 队列满响应（`hint:retry_safe`） |
| `result_dir()` / `default_result_path()` / `result_subdir()` | 默认产物目录三件套（目录 / 带时间戳文件名 / 带时间戳子目录，毫秒+序号不覆盖） |
| `prune_empty_default_dirs(fn)` | 工具装饰器：本次调用失败时回收它刚建的**空**默认产物目录（见 2.5） |
| `build_artifact(type_, path, generated_by)` | 产物统一格式（见 2.5） |
| `build_file_link(path, label)` | 产物的 `file_uri`、可用的 `download_url` 和 Markdown 链接 |
| `get_server_base_url()` / `set_server_address()` | 运行时地址（Host 推导，见 3.1） |
| `local_host_names()` / `build_transport_security()` | 远程 Host 枚举 + 传输安全（见 3.1） |
| `registered_tools(mcp)` | 读已注册工具列表 |
| `server_uptime_seconds()` | 服务运行时长 |

### 2.3 错误码体系

两层语义：

| 层级 | 字段 | 来源 | 示例 |
|---|---|---|---|
| MCP 本地校验 | `error_code` | `error_response()` / `_param_error()` | `INVALID_PARAMETERS`、`COMPONENT_NOT_FOUND`、`CLEAR_CONFIRMATION_REQUIRED` |
| gRPC 通信层 | `status` | `_terminal_result()` | `SUCCEEDED`、`TIMEOUT`、`GRPC_UNAVAILABLE`、`PROTOCOL_MISMATCH` |

`error_code` 表示**已知错误类型**（AI 可据此修正参数重试）；`status` 表示**通信终态**（指示是否需人工介入）。

`hint` 是机器可读动作指令（agent 优先读它，不做布尔推断）：

| status | hint | 含义 |
|---|---|---|
| SUCCEEDED | `ok` | 成功 |
| FAILED | `task_failed` | EDI 业务失败（工具没坏） |
| TIMEOUT / STREAM_DISCONNECTED | `outcome_unknown` | 结果未知，别当失败、别自动重试非幂等 |
| GRPC_UNAVAILABLE | `service_unavailable` | EDI 没起，先 `launch_edi` 再试 |
| QUEUE_TIMEOUT | `busy` | 排队超时，稍后重试 |

### 2.4 返回字段语义 — outcome_known / task_success

gRPC 层通过 `_terminal_result()` 统一构建返回，关键字段：

```
completed       MCP 侧任务是否结束（线程退出、超时、断连都是 completed=True）
outcome_known   是否收到 EDI 最终事件（SUCCEEDED 或 FAILED）
task_success    仅 outcome_known=True 时有意义；None = EDI 实际状态未知
hint            由 status 派生的动作指令
```

语义矩阵：

| 状态 | success | outcome_known | task_success |
|---|---|---|---|
| SUCCEEDED | True | True | True |
| FAILED（EDI） | False | True | False |
| REJECTED | False | True | False |
| TIMEOUT / STREAM_DISCONNECTED / GRPC_UNAVAILABLE | False | False | None |

`_run_sim_task()` 不覆盖 gRPC 层已算的 `task_success`，只在字段缺失时从 `outcome_known` 和 `status` 推导。

### 2.5 产物统一格式（artifacts）

所有文件生成工具返回统一的 `artifacts` 数组：

```json
{
  "artifacts": [
    {"type": "image", "path": "C:/.../sp.png", "name": "sp.png", "generated_by": "turbocharts_convert"}
  ],
  "message": "曲线图已生成。"
}
```

适用工具：`turbocharts_convert`、`capture_schematic`、`compare_simulation_results`。`message` 用「已生成」不用「已显示」——MCP 不保证客户端渲染成功。

### 2.6 参数校验分层与参数目录

#### Parameter validation

#### 五层校验

AI 的请求经过 5 层校验才能到 EDI 服务端，每层拦截不同类别的错误：

```
Chat _validate()           空字符串拒绝、project_path/task_id 自动补齐
  ↓
工具函数入口              路径校验（require_file + resolve）
  ↓
_prepare_parameters()      类型/单位/权限/wire 名/别名冲突（MCP 本地）
  ↓
call_grpc()                JSON 序列化、超时控制、锁获取
  ↓
EDI gRPC 服务             最终业务校验和执行
```

#### 参数目录与 11 步校验管线

参数目录 `simulation_component_catalog.json`（v2.0.0）是 MCP 层对 EDI 参数知识的本地编码——不替代 EDI 校验，而是让 **MCP 本地完成大部分校验**，减少无效 gRPC 调用。设计动机：AI 友好（schema 返回类型/单位/权限）、校验前置（90% 参数错误本地拦截）、权限控制（`BandwidthForNoise` 标记不可设）、wire 透明（公开名 `Freq` → 线名 `Freq[1]`）。

`_prepare_parameters()` 是仿真器件工具共享的 11 步校验管线，任何一步失败返回带 `error_code` 的结构化错误：

```
1. 类型检查         parameters 必须是 dict
2. 空值检查         create 允许空字典；update 必须非空
3. 控件存在         检查 component_type 在 catalog 中
4. 参数名解析       先查固定参数 → 再匹配动态模式 Freq[{n}]/Order[{n}]
5. 权限检查         create_allowed / update_allowed
6. 值结构检查       每个参数值必须是 {"value": ..., "unit": ...}
7. value 存在       不能为 null、数组、对象或空字符串
8. 值类型校验       number: 拒绝 NaN/Infinity；integer: 拒绝 1.5；string: 原样透传
9. 枚举校验         如 CalcS 只能 "yes"/"no"
10. 单位检查        required → 必须有 unit；forbidden → 不能有 unit
11. 别名冲突        如 Freq + Freq[1] → 都映射到 Freq[1] → 报错
输出: wire_params   如 Freq → Freq[1]（公开名→线名转换）
```

**动态参数模式**：`Freq[{index}]` / `Order[{index}]` 正则匹配 1-32 组；快捷名 `Freq`（→ `Freq[1]`）与显式 `Freq[2]` 同时出现时第 11 步检测重复。连续量参数（`Freq`、`Start/Stop/Step` 等）`value_type=string` 允许变量引用（如 `"FREQ"` 跟随扫频），仅离散量保持 `integer`。

---

## 三、特殊机制

### 3.1 远程访问

#### Remote access

MCP 服务默认只监听本机 `127.0.0.1:50026`；加 `--host 0.0.0.0` 监听所有网卡。远程模式要打通三个环节：

#### ① 监听地址（`--host`）

`main()` 加 `--host`（默认仍是 `127.0.0.1`，本机零变化）；`settings.py` 加 `mcp_bind_host`；`uvicorn.run(host=host)`。

#### ② transport_security：非环回一律 421

FastMCP 只在构造时 host ∈ 环回才自动填 `allowed_hosts`；本仓在 import 期构造 FastMCP，`start_servers.py` 是构造后才改 `mcp.settings.host` → **该字段不会重算**，导致非环回访问被 `421 Invalid Host header` 拒绝（实测只加 `--host` 也连不上）。

修法：在 `mcp.streamable_http_app()` **之前**显式重建 `transport_security`：

```python
# servers/common/utils.py
def local_host_names() -> list[str]:
    """环回 + 全部网卡 IP（psutil）+ 主机名/FQDN（含大小写）。"""
    # getaddrinfo(gethostname) 会漏网卡，必须用 psutil.net_if_addrs()

def build_transport_security(extra_hosts=()):
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,   # 绝不关闭
        allowed_hosts=patterns,                  # 裸名 + 裸名:* 两种模式
    )

# start_servers.py —— 必须在 streamable_http_app() 之前
if not is_loopback_host(host) or extra_hosts:
    mcp.settings.transport_security = build_transport_security(extra_hosts)
```

**必须守的两条**：① 不要关 `enable_dns_rebinding_protection`（关了伪造 `Host: evil.com` 会被放行）；② 枚举必须完整（`getaddrinfo(gethostname)` 会漏 VPN 网卡，且只列 IP 时主机名访问被 421）→ 用 psutil + 带主机名，留 `MCP_EXTRA_ALLOWED_HOSTS` 兜底。**排查口诀：看到 421 就把客户端用的 IP/主机名补进白名单。**

#### ③ 产物链接地址：按请求 Host 推导

`get_server_base_url()` 把 `0.0.0.0` 强映射成 `127.0.0.1` → 远程主机的产物链接会指向它自己的 localhost。修法：用 `ContextVar` 记录当前请求的 `Host`，产物链接按它推导：

```python
# servers/common/utils.py
_request_base_url: ContextVar[str] = ContextVar("mcp_request_base_url", default="")

def get_server_base_url() -> str:
    base = _request_base_url.get()          # 优先请求 Host
    if base: return base
    public_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    return f"http://{public_host}:{port}"   # 无上下文回落到启动地址

# start_servers.py —— 允许列表内的 Host 才采信（防伪造）
class RequestBaseURLMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        host = request.headers.get("host", "")
        if host and len(host) <= 255 and host_without_port(host).lower() in self._allowed:
            set_request_base_url(f"{request.url.scheme or 'http'}://{host}")
        return await call_next(request)
```

**为什么必须校验 Host**：`Host` 是客户端自己写的，伪造 `Host: evil.example.com` 会把产物链接污染成 `http://evil.com/...`（等于把下载权递出去）。所以只有 Host ∈ 本机允许列表才写进上下文，否则回落。

**已知限制**：异步任务在 `TaskRunner` 的 `ThreadPoolExecutor` worker 里跑，**contextvar 是空的**（不像 `anyio.to_thread` 会复制 context）→ 异步产物链接会回落 `127.0.0.1`。将来做「异步任务自动注册链接」需补 `MCP_PUBLIC_BASE_URL` 兜底。

### 3.2 进程白名单

#### Local process access

MCP 服务默认只监听本机，通过进程白名单实现「只放行指定 agent 进程、拒绝其它进程」。核心在 `servers/protocol/process_guard.py`，接线在 `start_servers.py`。

**机制**：反查「连接由哪个进程发起」。OS 的 TCP 连接表记录每条连接的 owning PID，客户端无法伪造：

```
请求 → 来源端口(request.client.port) → psutil.net_connections 反查 PID → exe 路径 + 命令行 → 按白名单条目类型匹配 → 放行 / 403
```

**核心函数**（`servers/protocol/process_guard.py`）：
- `find_client_process(client_port, server_port)`：遍历 `psutil.net_connections(kind="inet")`，找 `raddr.port == server_port 且 laddr.port == client_port` 的已建立连接，返回 `(exe 完整路径, 命令行)`。
- `resolve_client_process(...)`：带 60s TTL 缓存的查询（keep-alive 复用端口时避免每次扫全表）。
- `ProcessProbeMiddleware`：探针，只打印来源进程（`exe=` + `cmd=`），不拦截。
- `ProcessWhitelistMiddleware`：白名单拦截，命中放行、未命中 403。

进程可识别但未匹配时返回 `MCP_CLIENT_NOT_ALLOWED`，无法识别时返回 `MCP_CLIENT_UNIDENTIFIED`。两类 403 都带服务生成的 `request_id` 和同值的 `X-Request-ID` 响应头。用该 ID 找到服务日志中的对应记录。就绪检查只描述服务状态和 EDI 连通性，当前客户端的接入情况以 `/mcp` 响应为准。

**接线**：默认 `hermes_cli.main,edi-agent-service.exe` 写死在 `servers/common/settings.py`（`MCP_ALLOWED_PROCESSES` 可覆盖、置空关闭）。本机模式且白名单有值 → 挂 `ProcessWhitelistMiddleware`；白名单置空或**远程模式（`--host` 非环回，白名单自动忽略）** → 挂 `ProcessProbeMiddleware`。远程反查不到来源进程（客户端源端口不在本机 TCP 表），若仍启用会把所有远程请求拦成 403。

**匹配规则**：每条白名单条目**精确对应进程身份，不做裸子串/后缀匹配**——路径型条目（含 `/`）= exe 路径精确相等或目录前缀；关键词型 = 完整命令行 token 或 exe basename。反查不到来源进程 → 默认拒绝（`fail_open=False`）。

**路径豁免** `_PROTECTED_PREFIXES = ("/mcp",)`：只对 `/mcp`（agent 直连的 MCP 端点）做白名单校验；`/ui` `/chat` `/tools/list` `/upload`（浏览器访问）和 `/health` `/ready` `/metrics`（诊断）放行。

**安全边界**：连接来源 PID 由 OS 查询，但进程名和命令行匹配只用于约束接入、减少误连接，不是用户身份认证，也不提供同机同账户进程之间的强隔离。白名单置空或非环回部署时不提供这层拦截；Host 校验、来源探针和工具过滤也各自只有文档所述作用，不能合并解释为账号权限系统。调用方及文件访问边界见 [HTTP 文档](HTTP_API.md#security-boundaries)。

### 3.3 产物传输

#### Artifact delivery

仿真结果、截图、报告都生成在引擎机，远程客户端要能拿到文件本身（而非只有引擎机路径）。

| 产物 | 现状 | 远程可用 |
|---|---|---|
| `show_image` ≤10MB | base64 内嵌 `ImageContent` | ✅ |
| `show_image` >10MB | 返回引擎机本地路径 | ❌ |
| `open_document` link | 生成受支持文档的 `/documents/{token}` HTTP 链接 | 用请求 Host 推导的 URL |
| 带 `download_url` 的工具产物 | 使用工具返回的 HTTP 下载地址 | 用 `download_url`，`file://` 只适合在引擎机打开 |
| `.snp` / `.raw` / 其他产物 | `fetch_artifact(file_path)` 生成下载链接 | 用返回的 `url` |

`fetch_artifact(file_path)` 接收引擎机上已存在的文件路径，支持任意扩展名。它复用 `/documents/{token}`，返回 `url`、`file_name`、`size_bytes` 和 `sha256`。客户端可用文件大小和 SHA-256 核对下载产物。URL 的主机地址按 §3.1 推导。

`/documents/{token}` 和 `/images/{token}` 的 token 由绝对路径经过 URL 编码得到。链接没有内置过期时间，也无需在服务内存中保留注册状态。文件删除或移动后，原地址会返回 404。`Cache-Control` 控制浏览器缓存。下载路由没有身份校验，适用范围和响应见 [HTTP 接口文档](./HTTP_API.md)。

### 3.4 并发与排队

并发锁一览：

| 资源 | 锁类型 | 原因 |
|---|---|---|
| EDA gRPC 操作 | `threading.RLock` 全局锁 | EDI 进程同一时间只能做一件事 |
| 异步仿真任务（EDA） | `threading.Lock` | 保护 `_sim_tasks` 字典 |
| CST / HFSS 任务队列 | `TaskRunner`（单 worker） | CST/AEDT 单实例，同时只能跑一个 |
| TurboCharts 进程 | `BoundedSemaphore(1)` | 一次只能跑一个实例 |
| ANSYS COM 操作 | `threading.RLock` | 保护 AEDT COM 对象 |
| Chat 会话 | `threading.Lock` / `asyncio.Lock` | 保护 `_sessions` 字典、同会话串行 |
| 图片 token | `threading.RLock` | 保护 `_IMAGE_TOKENS` 字典 |
| 慢同步工具（`turbocharts_convert` / `compare_simulation_results`） | `per_tool_mutex`（各一把 `threading.Lock`） | offload 后同类工具串行，防并发争用共享资源 |

#### 同步工具统一 offload（已实现）

FastMCP 对**同步工具**是直接调用（无 `to_thread`）→ 工具跑在**事件循环线程**上，执行期间整个服务停摆：产物下载、`/health`/`/ready`、其它会话的轮询全部排队。实测 `turbocharts_convert`（1.6s）期间探活从 3ms 涨到 1344ms。

**实现**：在 `servers/__init__.py` monkeypatch `Tool.run`，所有同步工具在 MCP 调用时整段丢到工作线程（`anyio.to_thread.run_sync` + 子线程 `asyncio.run` 驱动），事件循环立即回来接单；工具函数本身保持 sync（直接调用仍返回 dict，Python API 不变）。异步任务不受影响（worker 在 `ThreadPoolExecutor` 里）。

**配套加锁**：offload 后同类工具并发会争用共享资源（turbocharts 子进程、Matplotlib 全局状态）。`servers/common/utils.py` 的 `per_tool_mutex` 装饰器给 `turbocharts_convert` / `compare_simulation_results` 各加一把独立锁，同类工具互斥、不同工具互不阻塞（实测不锁时并发 2 个 turbocharts 耗时 3.7×）。

### 3.5 重启恢复与生命周期

#### Task recovery

- `/ready` 和 `/health` 从同一 ASGI 应用读取 `mcp_ready`。初始化中都返回 503，完成后都返回 200。EDI 离线时，`/ready` 返回 `grpc=offline`，`/health` 返回 `status=degraded`。
- 优雅关闭：SIGINT/SIGTERM → 停止接收新请求 → 退出进程
- 生命周期日志：`MCP_STARTING` → `MCP_READY` → `MCP_STOPPING` → `MCP_STOPPED`
- 旧 session_id 返回 `Session not found`，客户端重新 initialize
- 实时任务仍存于各引擎的内存队列。重启后，原引擎查询旧 `task_id` 返回 `TASK_NOT_FOUND`；`list_simulation_history` 可查询已记录的任务摘要、终态和产物路径。
- 不自动生成文件、不自动修改工程、不自动重放工具调用

`TaskRunner` 在公开异步任务入队、开跑、取消和结束时写入历史，独立的 EDI 异步队列也记录 `SUBMITTING` 和 `ACCEPTED`。SQLite 索引按引擎和任务 ID 更新，最多保留最近 2,000 条，最多为每笔任务保存 30 个产物路径。状态从业务返回中提取，支持记录部分成功的后处理产物。原进程的 PID 和启动时间用于判断旧任务是否仍有进程负责。进程已退出时，最后记录为排队的任务显示 `QUEUE_INTERRUPTED`，已进入引擎提交或执行阶段的任务显示 `TRACKING_INTERRUPTED`。同时保留原始阶段和中断原因。写入失败记服务日志，求解继续运行。`MCP_TASK_HISTORY_PATH` 可用于为不同服务实例指定存储文件。

### 3.6 日志系统

#### Service logs

所有模块统一 `logging.getLogger(__name__)`，输出到 `%TEMP%/edi/data/log/edi_mcp_YYYYMM.log`（RotatingFileHandler，10MB × 5 备份）。

| 模块 | Logger | 记录内容 |
|---|---|---|
| `start_servers` | `edi_mcp` | 生命周期 STARTING → READY → STOPPING → STOPPED |
| `grpc_client` | `eda.grpc_client` | SUBSCRIBING → ACCEPTED → SUCCEEDED/FAILED/TIMEOUT |
| `simulation` | `eda.simulation` | 任务创建 + 完成/异常 + outcome_known |
| `turbocharts` | `turbocharts` | 命令行执行 + return_code + 耗时 |
| `vision` | `multimodal.analyze` | API 状态码 + 模型名 + 图片大小 + 耗时 |
| `chat_service` | `chat_service` | request_id + 工具名 + 脱敏参数 + 耗时 |

Chat 工具调用日志对路径做脱敏（只记文件名），不暴露用户目录结构。

### 3.7 Chat 会话与破坏性确认

#### 会话管理

`ChatSession` 记录消息历史、当前工程、最近扫描目录、仿真任务等上下文。会话 TTL 2 小时，全局上限 100 个，每 5 分钟清理。同 session 并发请求串行化（`asyncio.Lock`，10 秒超时）。

#### 工具目录与模型请求

工具页和 Chat 侧栏首屏使用精简的分组目录。工具页展开卡片时才通过 `/tools/detail` 取说明，同一页内复用加载结果。

Chat 按明确的工具名和能力关键词选择首轮工具定义，同时提供 `describe_tool`。发现的候选工具和结果中的 `next_actions` 会扩充下一轮工具集。模型请求尚未提供定义的已注册工具时，先返回 `TOOL_NOT_OFFERED` 并在下一轮补入定义。无法明确匹配时沿用完整工具集，确认流程和工具过滤仍适用。

#### 破坏性工具确认门

注册时标记破坏性工具，参数感知确认：

| 工具 | 确认条件 |
|---|---|
| `delete_component_from_schematic` / `replace_schematic_components_from_csv` / `replace_port_component` | 无条件确认 |
| `close_edi_project` | `need_save=true` 时确认 |

Chat 层拦截 → 保存 `PendingAction` → 展示操作摘要 → 用户明确回复「确认」才执行 → 一次确认执行一次，5 分钟过期 → 执行时用原始保存参数（防模型篡改）。

#### 默认值透明

产生输出文件（截图/图表/报告）或采用默认值时，先告知用户输出位置/默认值并询问是否调整。内置 Chat system prompt 规则 11 强制执行；外部 agent 通过 FastMCP `instructions` 下发同一规则；`edi://reference/operation-guide` Resource 也列出该规则。

### 3.8 内部工具过滤（MCP_HIDE_INTERNAL_TOOLS）

按版本/部署「下架」一部分内部工具，对智能体**彻底不可见**（连名字都感知不到），代码保留、可逆。

- 开关：`.env` 的 `MCP_HIDE_INTERNAL_TOOLS`：
  - `0` = 全量暴露（默认）；
  - `1` = 下架内部项（黑名单）；
  - `2` = 保留内部工具、无依赖计算工具和通用查询（白名单）；
  - `3` = 下架软 IP（design_chip）+ LASPCEM 电磁仿真工具（其余含内部 gRPC 工具保留）。
- `servers/tooling/tool_catalog.py` 集中维护可见性、客户端短名、读写和确认标记、运行条件及任务历史归属。工具分组沿用 `servers/tooling/tool_classify.py` 的模块映射。Mode 3 按 LASPCEM 分组过滤，批量求解自动随分组下架。
- `servers/tooling/registry_server.py` 在注册并注入 schema 后用 `tool_visible` 应用过滤策略；配套 prompt 和 resource 的列表仍各自维护。`scripts/gen_tool_index.py` 使用从注册元数据派生的集合生成各模式索引。历史与运行条件只查询当前可见的引擎或工具。

**不可见覆盖的面**：`tools/list`、`describe_tool("")`（含「相似名建议」，`registered_tools` 已 pop 掉故不会漏名）、`describe_tool("名字")` 返回「不存在」、按名调用返回「不存在」、Chat 工具集、`instructions`（已改成不枚举工具名）。

修改工具可见性时更新 `tool_catalog.py` 的记录。`tests/test_internal_tools.py` 与 `tests/test_instructions.py` 验证过滤模式、工具发现和提示中的可见性口径。

---

## 四、工具实现（按通信类型分组）

底层通信模型见第一章，本节按工具列出各工具的 EventType / payload / 关键实现点。

### 4.1 工程管理

#### EDI project management

| 工具 | EventType | 通信 | 说明 |
|---|---|---|---|
| `create_project` | CREATE_PROJECT(23) | gRPC | `name` + 可选 `author`/父目录，创建 .epp 工程（不打开、不显示向导） |
| `open_edi_project` | OPEN_PROJECT(1) | gRPC | `project_path`；已有工程窗口时复用 |
| `close_edi_project` | CLOSE_PROJECT(8) | gRPC | `project_path`, `need_save` 可选保存 |
| `list_schematic_components` | LIST_SCHEMATIC_COMPONENTS(18) | gRPC | 返回原理图全部器件及完整参数（比本地读实时） |
| `get_schematic_component_info` | GET_SCHEMATIC_COMPONENT_INFO(19) | gRPC | `project_path`, `instance_name`（单个或列表）查器件参数与几何 |
| `get_components_static_params` | — | gRPC→MMS | 转发到 `POST /api/v1/components/static-params/`，查重量/尺寸/封装/厂商 |
| `batch_query_component_rf_params` | BATCH_QUERY_COMPONENT | gRPC→MMS | 按型号批量查询，按输入顺序对齐、未命中补 null |
| `list_epp_projects` | — | 本地 | `rglob("*.epp")` 扫描 |
| `get_project_summary` | — | 本地 | 聚合元数据/原理图路径/元件总数/仿真器件实例/最新 RAW |
| `analyze_variables` | — | 本地 | Var 定义 + 引用 + Sweep 配置 |

### 4.2 仿真器件（协议 v3）

#### Simulation components

> **数据源区分**：`get_simulation_component_schema` 读**本地磁盘**（catalog，EDI 未保存的改动不反映）；
> 其余工具走 **gRPC 实时**（操作 EDI 内存态，改完要在 EDI 里保存才落盘）。
> 原则：「看器件有哪些参数/内部名」用磁盘读，「实时操作 EDI 里的器件」用 gRPC。

| 工具 | EventType | 关键实现 |
|---|---|---|
| `update_components_from_schematic` | UPDATE(15) | **三路类型推断**（见下），无条件执行完整校验 + wire 转换 |
| `delete_component_from_schematic` | DELETE(12) | 不做本地预检查，直接由 EDI 按 instance_name 执行 |
| `set_component_active_state` | SET_ACTIVE_STATE(14) | 状态规范化 `.strip().upper()`，确定性设置（幂等） |
| `replace_port_component` | REPLACE_PORT_COMPONENT(16) | TermG/P_nToneG 替换，保留连线，Chat 层需确认 |
| `attach_out_component` | ATTACH_OUT_COMPONENT(17) | 自动判断引脚朝向 → 计算放置位置 → 顺时针四方向检测重叠 → 器件+网线同一撤销组 |
| `get_simulation_component_schema` | — | 读 catalog，与 `edi://reference/simulation-components` 同源 |
| `load_schematic_from_file` | LOAD_SCHEMATIC_FROM_FILE | 从 .ep 文件整体替换原理图 |
| `update_schematic_components_transform` | UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM(64) | 批量几何：uuid/instance_name 定位 → 整批校验（任一项非法则整批不改）→ 一个撤销组 + 保存，保存失败回滚；位置按 12.5 网格吸附，`rotation_deg` 归一化到 [0,360) |

**update 三路类型推断**：

```python
explicit_type = component_type.strip() if component_type else ""
component, _ = _find_component_by_instance(project_path, instance_name)
actual_type = component.get("type", "") if component else ""

if actual_type:                       # 磁盘找到了实例
    if explicit_type and explicit_type != actual_type:
        return COMPONENT_TYPE_MISMATCH
    ct = actual_type
elif explicit_type:                   # 磁盘没有，用户提供（如 EDI 新建未保存）
    ct = explicit_type
else:                                 # 两者都没有
    return COMPONENT_TYPE_REQUIRED
```

**典型流程**：① `list_schematic_components`（gRPC 实时，拿实例名+参数）→ ② `get_simulation_component_schema`（查可写参数/权限）→ ③ `update_components_from_schematic`（改参数）→ ④ `list_schematic_components` / `get_schematic_component_info`（确认）→ ⑤ 在 EDI 里保存。

**一句话选型**：实时读器件参数 → `list_schematic_components`；查参数 Schema/权限 → `get_simulation_component_schema`；实时看 EDI 状态 → `list_schematic_components` / `get_schematic_component_info`；改/删器件 → `update_components_from_schematic` / `delete_component_from_schematic`。

### 4.3 仿真

#### EDI simulations

- `start_simulation_async`：异步启动（见 1.3 异步任务模型），立即返回 `task_id`
- `get_simulation_async_status` / `get_simulation_async_result` 读取 `_sim_tasks`。`log_mode=none` 跳过日志复制；`delta` 和 `tail` 用累计字符偏移定位所需分片。EDI 终态日志替换实时日志时，增量查询会返回新的游标和 `log_reset`。
- `list_eda_tasks`：列出当前异步任务，按状态过滤
- `simulate_netlist`：校验 `netlist_path` 存在 → `call_grpc(SIMULATE_NETLIST)` → EDI 复制网表到临时目录 → 执行 ADS → 复制 `result.raw` 到 `history/` → 清理临时目录

### 4.4 导出与模型 / 软 IP

#### Design export and models

| 工具 | EventType | MCP 层校验 |
|---|---|---|
| `export_project_netlist` | VIEW_PROJECT_NETLIST(3) | 仅校验 `project_path` |
| `capture_schematic` | CAPTURE_SCHEMATIC(7) | 校验 `output_path` 扩展名（PNG/JPG/BMP/SVG）+ resolve |
| `replace_schematic_components_from_csv` | MODEL_REPLACE(6) | `csv_path` 存在且后缀 `.csv` |
| `get_model_category_params` | GET_MODEL_CATEGORY_PARAMS(24) | 无业务参数 |
| `search_public_models` / `search_personal_models` | SEARCH_*_MODELS(25/26) | `sub_type` 非空；`filters` 原样转发 |
| `export_schematic_components_to_csv` | EXPORT_SCHEMATIC_COMPONENTS_TO_CSV(40) | `csv_path` 非空 |
| `get_signal_chain` | — | 本地解析网表，节点接力追踪信号链路（源→负载），方向 forward/backward |
| `design_chip` | DESIGN_SOFT_IP(48) | `description` + `save_path` 非空 + 可选 `freq`/`bandwidth` |
| `design_schematic_topology` | DESIGN_SCHEMATIC_TOPOLOGY(47) | `requirement` 自然语言非空；服务端据此在当前工作区**创建并打开**新工程 |

### 4.5 工作区 / 原理图扩展

#### Workspace and schematic

| 工具 | EventType | MCP 层校验 |
|---|---|---|
| `list_ideal_components` | LIST_IDEAL_COMPONENTS(27) | 无业务参数 |
| `create_workspace` / `switch_workspace` | CREATE/SWITCH_WORKSPACE(28/29) | `path` 非空 |
| `add_performance_component` | ADD_PERFORMANCE_COMPONENT(31) | `component_uuid` 非空 + `position` 有限数值 |
| `add_ideal_component` | ADD_IDEAL_COMPONENT(32) | `component_type` 非空 + `position` 校验 |
| `clear_schematic` | CLEAR_SCHEMATIC(33) | `confirm_clear=true` 双重确认 |
| `add_wire` | ADD_WIRE(34) | 5 字段必填 + `pin_index` 0~2147483647 |
| `get_current_workspace_path` | GET_CURRENT_WORKSPACE(35) | 无业务参数 |
| `get_current_workspace_summary` | GET_CURRENT_WORKSPACE_SUMMARY(68) | 无业务参数；`details` 补 `models_flat` / `epp_count` / `model_count` |

### 4.6 图表

#### RAW charts

| 工具 | 通信 | 关键实现 |
|---|---|---|
| `list_result_curves` | subprocess | 调引擎 `--curve-info` 透传曲线+单位（不再手写解析 RAW 头），`detect_chart_type` 补 chart_type + unit_notes |
| `turbocharts_convert` | subprocess | `run_turbocharts()` 串行信号量，`--linename`/`--dependcy`（真实参数名少一个 n）；chart_type 留空调 list_result_curves 自动推断 |
| `compare_simulation_results` | subprocess | 2-8 个 RAW 对比，alignment=intersection/interpolation，Matplotlib 叠图 |

### 4.7 ANSYS HFSS / CST / LASPCEM

#### HFSS and CST engines

| 工具 | 通信 | 关键实现 |
|---|---|---|
| `launch_aedt` | COM | 已运行返回状态；否则 subprocess 启动 → 轮询 COM 就绪 |
| `open_hfss_project` | COM | 清理失效锁 → COM 附着 OpenProject / subprocess 启动 |
| `close_hfss_project` | COM | 只走 COM `CloseProject`（可选 Save），**不杀进程**；成败按事后核对 `open_projects`/锁判定；`COM_UNAVAILABLE`/`AEDT_NOT_RUNNING`/`MULTI_INSTANCE_UNSUPPORTED` 明确分错，硬杀入口交给 `quit_aedt(force=True)` |
| `quit_aedt` | COM + 进程 | 退出 AEDT 程序：COM `QuitApplication` → `WM_CLOSE` → 仍不退 `STILL_RUNNING`；`force=True` 需配 `confirm=True` 才 `taskkill /F`（`scope=all`），有工程打开时 `data_loss_risk=true` |
| `get_hfss_project_info` | COM | 读 GetProjectList / GetActiveProject / GetActiveDesign |
| `start_hfss_analysis_async` | COM | `hfss_runner.submit(require_idle=True)` 忙则拒绝 |
| `get_hfss_analysis_status` | 内存 | 读 hfss_runner.snapshot，可选 refresh_from_aedt |
| `get_hfss_solve_logs` | 内存 | Message Manager 实时泵（`GetMessages` 每 0.8s × 4 level × 3 scope，去重后进 `_HFSS_MSG_BUFFERS[log_token]`）+ Analyze 后整体补一遍；只给日志不判成败 |
| `cst_solve_async` / `cst_solve_query` | CST 会话 | `cst.interface` run_solver，`cst_runner` 排队 |
| `cst_export_snp` | CST 无会话 | `cst.results` 读 S 参数导出 Touchstone |
| `cst_export_farfield` / `cst_export_farfield_query` | 混合 | `cst.results` 检测已求解 + `cst.interface` execute_vba 导远场 |
| `cst_open_project` | CST 无会话 | 解包归档 `.cst`（`cst.interface`），只打开不求解 |
| `cst_get_model_info` | CST 无会话 | 读模型状态：是否已解 / 已解包、端口数、有无远场监视器 |
| `cst_list_results` | CST 无会话 | `cst.results` 遍历结果树与监视器（2020 需对 `1D Results` 做包含匹配） |
| `cst_plot_farfield` | subprocess | 远场 ASCII → 指定切面（`phi=0` 等）的极坐标/直角图 |
| `cst_task_list` | 内存 | 列出全部 CST 异步任务（求解 + 导出）及状态 |
| `cst_task_cancel` | 内存 + 进程 | 标记 CANCELLED 并尽力终止 python worker；CST 引擎进程未必立即释放 |
| `hfss_task_list` | 内存 | 读 `hfss_runner` 全部任务（task_id / status / op / design / setup / elapsed） |
| `hfss_task_cancel` | 内存 | 只把任务标记 CANCELLED —— AEDT 的 `Analyze()` 不可打断，求解仍跑完但结果不再记录 |

#### LASPCEM 脚本与任务

##### LASPCEM scripts and tasks

**LASPCEM**：没有 COM / gRPC / socket 控制通道，唯一入口是命令行 `laspcem /session <脚本>`
（等价 GUI 的 Run Script），脚本由服务端生成，`FEMAnalyze` 会拉起 `mpiexec + phofem.exe`。
**单工程独占**：GUI 正开着该 `.sem` 时后台求解/导出必 `PROJECT_IN_USE`（秒失败）—— 先求解再开 GUI。

| 工具 | 通信 | 关键实现 |
|---|---|---|
| `launch_laspcem` | subprocess | `Popen(laspcem.exe)`；路径按 `LASPCEM_PATH` → 注册表卸载项 → `.sem` 关联逐级探测 |
| `open_laspcem_project` | subprocess | `laspcem.exe "<工程>"`（等价双击 .sem） |
| `close_laspcem_project` | 进程管理 | 按 `sem_path` 匹配 GUI 实例并终止。默认排除 `/session` 脚本实例，详见工具契约 |
| `get_laspcem_setup` | 文件解析 | 读 `.sem` 的 setup / 解算算法 / 扫参设置 |
| `export_laspcem_snp` | session 脚本 | 只导已求解工程（未解回 `SOLVE_REQUIRED`）；产物按端口数落成 `.s<N>p` |
| `build_laspcem_report` | session 脚本 | 求解后建报告（`then_report` 链路的一环） |
| `laspcem_task_list` | 内存 | 后台任务（operation / phase / steps / 耗时） |
| `laspcem_task_cancel` | 内存 + 进程 | 求解 / 导出 / 建报告任一阶段都能取消 |
| `laspcem_cleanup_orphans` | 进程 | 清理残留 GUI / mpiexec / phofem / MPI 代理 |

### 4.8 启动 / 诊断

#### Startup and diagnostics

| 工具 | 通信 | 关键实现 |
|---|---|---|
| `launch_edi` | subprocess | TCP 检查 gRPC 就绪 → 已运行跳过 → Popen EDI → 轮询就绪（30s） |
| `get_service_status` | 内存 | gRPC channel 缓存 + queue busy 标志，只读不占槽位 |
| `check_tool_readiness` | 本地探测 | 按工具检查所需的引擎、可执行程序及队列。复用已有路径和连接探测，许可证、COM 会话等留待执行确认 |
| `list_simulation_history` | SQLite | 跨引擎过滤和分页，汇总任务状态、时间、失败原因和已报告的产物路径 |
| `get_service_logs` | 本地 | 读 EDI 日志目录，统计 ERROR/WARN/异常堆栈 |

### 4.9 图片 / 文档

#### Images and documents

- **`show_image`**：`_validate_image_path`（resolve 防 `..` 遍历、拒网络路径、扩展名白名单）→ ≤10MB 内嵌 `ImageContent`，>10MB 只返回本地路径。
- **`analyze_image`**：调第三方视觉模型。三项配置全非空即开启；`BoundedSemaphore(2)` 并发控制；system prompt 防图片提示注入；日志不记 Base64/API Key/分析内容；返回 `content_is_untrusted: true`。
- **`open_document`** 使用 `mode="link"` 生成 `/documents/{token}` 链接，有效性取决于原路径上的文件是否仍可访问。`mode="local"` 通过 `os.startfile()` 打开。支持十种文档格式，拒绝 UNC 路径，响应带 `nosniff` 头。

### 4.10 独立仿真工具（固定目录 exe）

#### Standalone simulation programs

工具调用 EDI 安装目录 `simulation_tool/` 下的独立 exe（`settings.simulation_tool_dir`，
空 = 从 exe/源码目录往上找 EDI 根再拼 `simulation_tool`，找不到回退 `C:\Program Files (x86)\EDI`）。
这些 exe 的 stdout 使用**单行 UTF-8 JSON**，
退出码 0/1 ⇒ 判成败看退出码 + JSON 里的 `success`/`errors`（与 turbocharts 的 rc 恒 0 不同）。

| 工具 | exe | 通信 | 说明 |
|---|---|---|---|
| `export_simulation_report` | `simulation_report/Report_Exporter.exe` | 子进程 | 报告 JSON → `document.pdf` / `document.docx` / `report.json`；图片路径转绝对后再交给 exe（见 `report_export.py:_absolutize_images`） |
| `run_tr_simulation` | `tr_simulation/TR_Simulator.exe` | 子进程 + gRPC | 网表 → 路径分析 → 开关状态/参数注入 → ADS 仿真 → 结果提取，返回各链路 `electrical_parameters`（可直接喂给上表报告工具） |
| `run_mixer_simulation` | `mixer_simulation/mixer_simulation.exe` | 子进程 + gRPC | 支持整数 `control`、移相器和独立扫 LO。包装层在写参数表前预检控制项、LO 扫频条件和网表实例，exe 执行寻路、频率规划、仿真和 14 项指标汇总 |
| `draw_chart` | `simulation_report/drawtool.exe` | 子进程 | XY 数据绘图：写 JSON 配置（chart_type/series/marks/标题）→ 折线图/箭头图 PNG/JPG（固定 1600×1000） |
| `find_netlist_paths` | `tr_simulation/Netlist_Pathfinder.exe` | 子进程 | 拓扑寻路（**仅 TR 链路**）：端口对 → 全部信号路径 + 每条路径的开关目标 Bits；`max_paths`/`max_states`/`timeout` 控预算，超预算该对 `status=incomplete` |

#### 混频预检与任务

##### Mixer preflight and tasks

混频结果目录在参数预检通过后分配。指定目录已存在时，包装层在同一级原子创建独立的运行目录，并基于该目录解析结果和收集产物。成功或失败的复跑都保留原目录。

`preflight_mixer_simulation` 与同步和异步入口共用参数表、网表校验。预检单独报告 EDI 端口、混频程序文件、ADS 安装探测和未完成的环境检查。频率规划由混频程序在执行时完成。

`start_mixer_simulation_async` 复用 `TaskRunner` 的单 worker 队列和同步入口的互斥锁。任务元数据保存提交标识和参数指纹，提交锁内完成去重和入队。排队取消在任务锁内确认状态，避免与 worker 取任务竞争。异步任务保存在当前进程，结束后保留两小时。

`get_mixer_simulation_status` 默认返回状态和数量摘要，`detail="full"` 可读取内存中的原始结果。实时查询未命中时，用同一个任务 ID 走混频历史查询，保留排队中断和执行跟踪中断的区别。

### 4.11 微波计算（本地纯计算，不走 gRPC/COM）

#### Microwave and RF calculations

微波工具不走 gRPC / COM / subprocess，是进程内纯数值解算（numpy + scipy），返回数据在顶层（无任务信封，`details` 为 `null`）。算法脚本与 MCP 封装同包（`servers/microwave/`，阶数评估在 `filter_order/` 子包），频率参数对外统一 GHz、内部转 Hz。

| 工具 | 通信 | 关键实现 |
|---|---|---|
| `calculate_transline` | 本地 | KiCad 传输线闭式（微带/带状/GCPW/同轴），阻抗 ↔ 线宽互算 |
| `design_wilkinson` | 本地 | Chebyshev 变阻综合，微带尺寸委托 `calculate_transline` |
| `filter_order_lowpass` | 本地 | 广义切比雪夫综合（Cameron N+2）+ SLSQP 零点优化 |
| `filter_order_highpass` | 本地 | 同低通，Ω=f_p/f 映射（阻带在下侧） |
| `filter_order_bandpass` | 本地 | 广义切比雪夫带通综合（Cameron N+2）+ SLSQP 零点优化（零点可在两侧） |
| `filter_order_bandstop` | 本地 | 倒数变换法复用低通核心（物理阶数 = 2N） |
| `wilkinson_marchand_order` | 本地 | Chebyshev 变阻公式 + 单节三端口精确校验 |
| `design_matching_network` | 本地 | L 型两元件匹配（实阻抗→实阻抗），给低通（串 L 并 C）/ 高通（串 C 并 L）两解；串联接低阻侧、并联接高阻侧 |
| `calculate_cascade` | 本地 | Friis 级联 NF + 级联增益；OP1dB / OIP3 用输入参考级联，**只有每级都给了对应字段**才算 |
| `calculate_rf_dynamic_range` | 本地 | 灵敏度 S（NF + 带宽 + 要求 SNR）与压缩受限动态范围 DR（S 到 P1dB 的区间） |
| `analyze_mixer_spur` | 本地 | 枚举 m×源 ± n×LO（m+n≤max_order），与目标输出频带（接收=IF、发射=RF）重叠即碰撞；多路 Mixer 支持全通过 / 任一通过 |

#### Touchstone 对比与规格验收

##### Touchstone comparison and verification

`compare_snp` 读取多份 Touchstone 文件，按频率对齐后比较 S 参数。需要统一参考阻抗时，
先使用文件的参考阻抗或传入的端口阻抗数据做重归一化，再计算差值与生成图表。

`check_snp_spec` 直接消费共享 Touchstone 解析结果，按 S 参数、频段和门限验收。双端口输入按 `S11、S21、S12、S22` 读取，转换到统一的输出端口、输入端口顺序。验收采用文件参考阻抗和幅度 dB，带边按相邻采样点插值，频带不完整时返回数据不足。[IBIS Touchstone 规范](https://ibis.org/touchstone_ver2.1/touchstone_ver2_1.pdf#page=15)

### 4.12 建模（MODELING=70）

#### Device modeling

性能模型拟合/建模：给定器件型号 + 测量数据文件（.sNp / .csv），EDI 端拟合出可用的本地性能模型（落到 `library_path/cmp/<uuid>/`）。全部走 `MODELING=70` gRPC，payload 里带 `action` 区分操作（capabilities / get / input_spec / run / status / cancel）。`run` 是长任务（默认 3600s），走后台线程 + 任务注册表；job 按 `client_uuid` 隔离（status / cancel 都要用发起 run 的那个 uuid）。

| 工具 | 通信 | 关键实现 |
|---|---|---|
| `modeling_capabilities` | gRPC(MODELING) | 返回器件总类/子类、模型类型（fitting/parametric）、参数 schema；默认裁掉 67KB 的 parameter_schema |
| `modeling_get` | gRPC(MODELING) | 查器件型号建模属性（default_symbol_uuid、参数结构 Name/Unit/Value） |
| `modeling_get_input_spec` | gRPC(MODELING) | 查建模需要哪些数据文件（available_data）与约束 |
| `modeling_run` | gRPC(MODELING) + 内存 | 异步提交建模（长任务）；防抖指纹 + client_uuid 落盘索引 |
| `modeling_status` | 内存 + gRPC | 查进度（progress/log_tail）；本地没有时用落盘索引里的 client_uuid 去 EDI 接回 |
| `modeling_list_tasks` | 内存 | 列出本进程建模任务，按状态过滤 |
| `modeling_cancel` | gRPC(MODELING) | 用发起 run 的 client_uuid 发 action=cancel（绕过全局串行锁） |

### 4.13 工具设计动机与数据依赖

从「为什么需要这个工具」的视角说明每个工具的设计动机、解决的问题、与其它工具的数据依赖（谁提供输入、输出供谁）。

#### 工程管理

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `list_epp_projects` | AI 不知道工作区有哪些工程，一切操作的入口 | —（入口） | 几乎所有需要 `project_path` 的工具 |
| `create_project` | 新建工程（不显示向导） | — | 后续打开/仿真的前提 |
| `open_edi_project` | gRPC 操作要求工程已在 EDI 打开 | `list_epp_projects` | 仿真/器件/截图/网表 |
| `close_edi_project` | 释放 EDI 资源、落盘保存 | `list_epp_projects` | —（收尾） |
| `list_schematic_components` | 本地读磁盘看不到 EDI 未保存修改和运行态 | 已打开工程 | LLM 判断器件实时状态 |
| `get_schematic_component_info` | 按实例名查器件参数与几何（实时，可传列表） | `list_schematic_components` | LLM 查器件详情 |
| `get_project_summary` | 一次看全工程概览，避免零散多轮查询 | —（本地读） | LLM 了解全貌、报告 |
| `analyze_variables` | EDA 参数化设计依赖 Var/Sweep，需理解变量关系 | —（本地读） | LLM 理解参数化设计 |
| `get_components_static_params` | 查器件物理固有参数（重量/尺寸/封装/厂商） | 选型列表 | LLM 查器件物理属性 |
| `batch_query_component_rf_params` | 按型号批量确认模型是否存在（选型前置） | —（型号列表） | 选型时确认型号有效性 |

#### 仿真器件

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `get_simulation_component_schema` | AI 不知道器件支持哪些参数/单位/权限 | —（读 catalog） | create/update 参数校验 |
| `update_components_from_schematic` | 修改器件参数 | list_schematic_components（instance_name）+ schema（校验） | — |
| `delete_component_from_schematic` | 删除不需要的器件 | list_schematic_components（instance_name） | — |
| `set_component_active_state` | 仿真时临时禁用/短路器件（不改参数） | list_schematic_components（instance_name） | — |
| `replace_port_component` | 端口类型切换（TermG↔P_nToneG）保留连线 | list_schematic_components（instance_name） | — |
| `attach_out_component` | 给器件引脚挂 Out 器件观察输出 | list_schematic_components（instance_name） | — |
| `load_schematic_from_file` | 用现成 .ep 文件整体替换原理图 | 现成 .ep 文件 | — |

#### 仿真

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `start_simulation_async` | 长仿真不能同步阻塞 | open_edi_project | get_status/result |
| `get_simulation_async_status` | 查进度和实时日志 | start（task_id） | LLM 判断进度 |
| `get_simulation_async_result` | 取最终结果和完整日志 | start（task_id） | list_result_curves / 报告 |
| `list_eda_tasks` | 看有哪些仿真在跑/排队 | — | LLM 判断仿真状态 |
| `simulate_netlist` | 不打开工程直接仿真网表 | export_project_netlist（netlist 文件） | list_result_curves / 报告 |

#### 导出与分析

##### Netlists and signal paths

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `export_project_netlist` | 查看/导出工程网表 | open_edi_project | simulate_netlist |
| `capture_schematic` | 截图原理图供分析/报告 | open_edi_project | 报告、show_image |
| `export_schematic_components_to_csv` | 生成模型替换用的器件 CSV | project_path | replace_schematic_components_from_csv |
| `get_signal_chain` | 理解信号从源到负载 | 网表 | — |

#### 模型库 / 原理图库

##### Model and schematic libraries

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `replace_schematic_components_from_csv` | 批量替换元件模型（CSV 驱动） | CSV 文件 | — |
| `get_model_category_params` | 了解模型库分类和参数 | —（模型服务） | search_*_models 前置 |
| `search_public_models` / `search_personal_models` | 从公共/个人模型库选型 | sub_type | 选型、add_performance_component |
| `add_performance_component` | 把模型库 Component 放进原理图 | 模型库 Component UUID | — |
#### 软 IP

##### Soft IP design

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `design_chip` | 按需求设计芯片并生成 AEDT 模型 | description + save_path（+可选 freq/bandwidth） | — |

#### 工作区 / 原理图扩展

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `create_workspace` / `switch_workspace` | 新建/切换工作区 | — | get_current_workspace_path |
| `get_current_workspace_path` | 确定当前工作区（唯一事实来源） | — | edi://projects Resource |
| `list_ideal_components` | 知道有哪些内置器件 | — | add_ideal_component |
| `add_ideal_component` | 按坐标放内置器件 | list_ideal_components | — |
| `clear_schematic` | 清空原理图重建 | 工程路径 | — |
| `add_wire` | 手动连线 | list_schematic_components | — |

#### 启动 / 诊断

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `launch_edi` | 确保 EDI 在运行（gRPC 可用） | — | 所有 gRPC 工具前提 |
| `get_service_status` | 诊断 gRPC 通道/队列健康 | — | 诊断 |
| `get_service_logs` | 诊断 EDI 服务运行异常 | 日志目录 | LLM 诊断 |

#### 图表

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `list_result_curves` | RAW 曲线名难猜，画图前先解析 | result.raw | turbocharts_convert / compare |
| `turbocharts_convert` | RAW → 曲线图/CSV | list_result_curves（曲线名） | 报告 |
| `compare_simulation_results` | 对比多个仿真的同一条曲线 | list_result_curves + 多个 result.raw | — |

#### ANSYS HFSS / CST / LASPCEM

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `launch_aedt` | 确保 AEDT 运行 | — | ANSYS 其它工具前提 |
| `open_hfss_project` | 打开 HFSS 工程 | launch_aedt | start_hfss_analysis_async |
| `close_hfss_project` | 关闭工程释放锁 | 工程名/路径 | — |
| `get_hfss_project_info` | 只读查 AEDT 项目/设计 | AEDT 运行 | LLM 了解 AEDT 状态 |
| `start_hfss_analysis_async` | 异步跑 HFSS 仿真 | open_hfss_project | get_hfss_analysis_status |
| `get_hfss_analysis_status` | 查 HFSS 仿真状态 | start（task_id） | LLM 判断进度 |
| `get_hfss_solve_logs` | 读求解过程日志（文件日志 + Message Manager） | start（task_id） | LLM 判断「跑到哪了/为什么失败」 |
| `cst_solve_async` / `cst_solve_query` | 电磁求解（异步） | .cst 模型 | cst_export_* |
| `cst_export_snp` / `cst_export_farfield` | 导出 S 参数/远场 | 已求解 .cst | 画图/分析 |

#### 独立仿真

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `export_simulation_report` | 不依赖 HTTP 渲染服务也能出正式 PDF/DOCX 报告 | 报告 JSON（可由 `run_tr_simulation` 产出的 results 直接拼） | `open_document` / 客户端下载 |
| `run_tr_simulation` | 把"TR 链路仿真"做成一条固定代码路径（不调 AI、不需要 Agent 会话） | EPP 工程 + 链路 JSON + EDI(gRPC 50055) + ADS 许可 | `export_simulation_report`（电参数）/ 结果目录（CSV/PNG） |

#### 图片 / 文档

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `show_image` | 把本地图片返回客户端渲染 | — | 查看截图 |
| `analyze_image` | 让视觉模型理解图片 | —（图片路径） | 分析截图 |
| `open_document` | PDF/DOCX 需要预览/系统打开 | 报告 | LLM 查看报告 |

#### 建模

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `modeling_capabilities` | AI 不知道能建哪些器件/模型类型 | — | modeling_get / input_spec / run 前置 |
| `modeling_get` | 查器件型号建模属性（默认符号等） | general_type / sub_type | modeling_run（symbol_uuid / parameters） |
| `modeling_get_input_spec` | 查建模要哪些数据文件 | general_type / sub_type | modeling_run（modeling_config） |
| `modeling_run` | 把测量数据拟合成模型 | capabilities/get/input_spec 的输出 | modeling_status |
| `modeling_status` | 查建模进度/结果（含拟合误差） | run（task_id） | LLM 判断结果 |
| `modeling_list_tasks` | 看有哪些建模任务在跑 | — | LLM 判断状态 |
| `modeling_cancel` | 取消长建模 | run（task_id） | — |

#### 微波 / 射频计算

| 工具 | 动机 | 依赖（输入来自） | 被依赖（输出供） |
|---|---|---|---|
| `calculate_transline` | 传输线阻抗 ↔ 线宽互算 | 基板参数 | design_wilkinson |
| `design_wilkinson` / `design_matching_network` | 功分器尺寸 / L 型匹配合成 | h/er/f0 或 阻抗+频率 | — |
| `filter_order_lowpass` / `_highpass` / `_bandpass` / `_bandstop` | 评估滤波器需要几阶 | 频率 + 抑制指标 | — |
| `wilkinson_marchand_order` | 估计功分器/巴伦节数 | 频率比 + 隔离度 | — |
| `calculate_cascade` / `calculate_rf_dynamic_range` / `analyze_mixer_spur` | 链路级联/动态范围/杂散分析 | 链路参数 | — |

#### 工具发现与参数说明

##### Tool discovery and schemas

`describe_tool` 从当前可见的工具注册表提取公开 schema、完整 docstring 和示例。
传确切工具名时直接返回详情，传能力关键词时按关键词检索候选，传空名称时按领域列出工具。
参数表和示例供调用方构造请求，运行依赖则由 `check_tool_readiness` 单独检查。

---

## 五、Resources（13 个）

Resource 是**只读上下文/参考资料**，客户端通过 `resources/list` → `resources/read` 访问。固定 URI、无参数、返回 JSON 或 Markdown。

注册机制：`servers/resources_prompts/` 内 `@mcp.resource(uri, name, title, description, mime_type)` 装饰器定义，`registry_server.py` 的 `import servers.resources_prompts` 触发注册。其中 7 个在 `resources_prompts/` 包内，另 6 个由业务包自带（turbocharts 1 + simulation_tool 5）。

### 1. `edi://service/overview` — 服务概览

- **用途**：让 LLM 一次性了解服务能力、版本、安全规则，作为会话开场上下文。
- **干什么**：返回服务元信息（版本号、协议版本、gRPC 目标、工作区状态、安全规则标志）。
- **怎么实现**：纯静态组装，读 `SERVER_VERSION`、`EDA_GRPC_SERVER` 常量拼 dict。**不含任何密钥/路径敏感信息**（有测试断言 `sk-`、`API_KEY` 不出现）。

### 2. `edi://service/status` — 实时运行时状态

- **用途**：诊断 gRPC 通道健康度、队列占用、工具集指纹。
- **干什么**：返回 `grpc_target` / `channel_state` / `channel_cached` / `queue_locked` / `tool_count` / `tools_hash`。
- **怎么实现**：与 `get_service_status` 共享数据源——`get_cached_channel()` + `channel_ready_future` 探测状态，`is_queue_busy()` 读执行槽占用；`tools_hash` 是版本指纹（md5(sorted 名)[:8]），算法与 `/ready` 一致。

### 3. `edi://projects` — 工作区工程目录

- **用途**：让 LLM 无需翻文件系统就知道「工作区有哪些工程」。
- **干什么**：返回 `workspace` + `projects_dir` + `total` + 精简 `projects` 列表（每工程只有 name/path/size）。
- **怎么实现**：`_current_workspace()` 调 `GET_CURRENT_WORKSPACE` 拿目录，再 `list_epp_projects` 扫描——不本地猜测路径，接口返回什么就用什么。失败时返回空清单 + `warning`。

### 4. `edi://reference/simulation-components` — 仿真器件参数参考

- **用途**：SP/HB/XDB 器件的参数 Schema 参考（公开参数名、gRPC 名、值类型、单位、权限）。
- **怎么实现**：直接 `return _load_catalog()`，与 `get_simulation_component_schema` 同源，**不维护两套定义**。

### 5. `edi://reference/operation-guide` — 操作安全约束

- **用途**：给 LLM 的操作「红线」，防止破坏性/危险操作。
- **干什么**：返回 Markdown 安全规则清单（TIMEOUT 后禁止自动重试创建/导入、clear_before_import 双重确认、不猜路径、产生输出文件先告知用户等）。
- **怎么实现**：硬编码 Markdown 返回（`text/markdown`），与工具 docstring、错误码词典口径一致。

### 6. `edi://reference/error-codes` — 错误码词典

- **用途**：让 LLM 根据 gRPC 返回的 status 选择正确重试/排查策略。
- **干什么**：返回状态码 → 含义 → 建议动作对照表（SUCCEEDED/FAILED/REJECTED/QUEUE_TIMEOUT/TIMEOUT/STREAM_DISCONNECTED/GRPC_UNAVAILABLE/PAYLOAD_TOO_LARGE/PROTOCOL_MISMATCH/TASK_NOT_FOUND）+ 重试原则。
- **核心原则**：TIMEOUT/STREAM_DISCONNECTED 时 `outcome_known=false` 别假设失败；非幂等禁止自动重试；查询类可安全重试一次。

### 7. `edi://reference/tr-simulation-guide` — TR 仿真指标与链路字段

- **用途**：`run_tr_simulation` 之前查 23 个指标的字段名、单位、实现方式与 13 个链路字段。
- **怎么实现**：`resources_reference.py` 从 `tr_simulation.py` 的 `TR_CONTRACT_VERSION` / `_INDICATOR_CATALOG` / `_INDICATOR_REQUIRES` / `_LINK_FIELDS` 动态拼 Markdown，与工具校验同源，不维护两套定义。

### 8. `edi://reference/turbocharts-guide` — RAW 转图说明

- **用途**：`turbocharts_convert` / `list_result_curves` 之前的参考——参数怎么传、曲线名（`--linename`）单位与线段名怎么写。
- **怎么实现**：`servers/turbocharts/resource.py` 直接读引擎自带《RAW 转图像工具使用说明.txt》**原文**（不复制内容，引擎升级换文件即生效）；文件缺失返回带路径与单位要点的提示，不抛异常。

### 9. `edi://reference/{mixer,tr,netlist,report,xy}-guide` — exe 说明文档原文

- **用途**：5 个独立仿真 exe 的参数表/使用说明原文（混频链路 / TR 收发链路 / 网表寻路 / 报告导出 / XY 绘图），打包成 exe 后 agent 也能读全文。
- **怎么实现**：`servers/simulation_tool/resource.py` 一张 `_GUIDES` 表循环注册，直接读 `servers/simulation_tool/*.md` **原文**（单一事实源，不复制内容）；文件缺失返回兜底提示不抛异常。

## 六、Prompts（8 个）

Prompt 是**可复用工作流模板**，客户端通过 `prompts/list` → `prompts/get` 访问。带参数（如 `project_path`），返回 `[{"role": "user", "content": "..."}]` 给 LLM 的步骤指令。

设计原则：Prompt 只返回消息模板不直接执行工具；非法参数直接拒绝不静默回退；仿真 Prompt 含轮询限制（最多查一次、间隔 ≥10s、单次最多 3 次）；核心工作流只靠 Tools 也能完成（Resource 是增强不是依赖）。

### 1. `inspect_edi_project` — 工程只读检查

只读查看工程全貌，不改工程、不启动仿真。按 `detail_level` 分档引导 `get_project_summary` → `analyze_variables` → `list_schematic_components`。

### 2. `run_and_review_simulation` — 仿真执行 + 日志分析

默认异步流程（`start_simulation_async` → 查一次状态 → `get_simulation_async_result`），含「不紧密轮询、单次最多 3 次」限流；`analyze_log=True` 时分析 `ads_output`。

### 3. `configure_simulation_component` — 配置仿真器件

create/update 两条分支：先查 Schema → 映射需求为合法参数 → 用户确认 → 调 create/update。强调「参数名必须与 Schema 一致、不编造」。

### 4. `create_simulation_report` — 生成仿真报告

固定 10 步模板：确认输出目录 → 查工程 → 查已有结果（不自动重跑）→ 列曲线 → 转图 → 截原理图 → 整理 spec_table/components → 调 `export_simulation_report`。

### 5. `troubleshoot_edi_error` — 诊断调用错误

读 `edi://reference/error-codes` → 查 `get_service_status` → 按 status 分支给建议（TIMEOUT 不重试、GRPC_UNAVAILABLE 启动 EDI、QUEUE_TIMEOUT 查长任务、REJECTED 修参数）。

### 6. `select_component` — 器件选型（含替换闭环）

8 步闭环：`get_model_category_params` 确认子类 → **依次**搜公共/个人库（gRPC 串行不并行）→ 提取过滤 → `get_components_static_params` 查厂商/尺寸 → 对比表 → 推荐 → 确认后取 original 三列 → 生成 CSV 调 `replace_schematic_components_from_csv`。重点标注字段映射（`model_uuid` → `component_uuids`；`component_type/instance_name/model_id` → CSV 列），防 LLM 编造。

### 7. `analyze_signal_chain` — 信号链分析

步骤 0 若跑过抗烧毁先 `export_project_netlist` 刷新网表（防 PowerPin 污染）→ `get_signal_chain` 追踪 → 逐级说明器件作用 → 处理 warning → 结合 result.raw 说明功率。

### 8. `run_aedt_laspcem_compare` — AEDT/LASPCEM 同模型求解对比

8 步联动：`import_aedt_as_sem` 生成 .sem → `run_laspcem_solve_async(then_export=true)` 求解并导出 → `laspcem_solve_query` 有界轮询 → `open_hfss_project` → `start_hfss_analysis_async` + 轮询 → `export_hfss_snp` → `compare_snp`（带 `z0_csv` 让 LASPCEM 侧按端口阻抗重归一化）→ 汇报曲线图 + 关键频点数值表 + 差值统计。强调先重归一化再比较、不要为看结果提前开 LASPCEM GUI。





## 七、工具注册与开发约束

### Development guide

开发环境、启动、测试和打包命令统一见 [README](../README.md)。本节说明扩展服务时必须同步的契约与机制；按业务包 `__init__.py` 的职责说明选择模块，避免把业务代码放入公共目录。

#### 新增或修改工具

1. 在对应业务模块定义 `@mcp.tool()` 工具，docstring 首行写清能力和重要边界，`Args` 补齐每个参数说明。结构化输入优先使用公开参数模型；涉及开放字典时仍需说明嵌套字段、条件必填和可照抄的示例。
2. 在 `servers/tooling/registry_server.py` 导入模块触发注册；需要包级公共入口时更新业务包的导出。新增共享元数据在 `servers/tooling/tool_catalog.py` 登记，包括可见性、中文名、读写与确认标记、运行条件和任务历史归属；分组由 `tool_classify.py` 维护。Chat 工具映射来自注册表，不另写一份工具字典。
3. 工具的状态和返回值沿用[字段语义](#24-返回字段语义--outcome_known--task_success)与[产物约定](#25-产物统一格式artifacts)。失败保留诊断原因、重试条件与下一步动作；任务受理不等于完成，超时不等于引擎明确失败。重启后的查询按[持久化任务历史](#task-recovery)处理，不能写成“一律 TASK_NOT_FOUND”。
4. 同步工具发现示例与 HTTP 请求示例：`servers/tooling/describe_tool.py`、`scripts/http_tool_examples.py`。字段业务补充维护在 `scripts/http_tool_notes.py`，类型、默认值和必填标记仍来自 schema。需要跨字段规则和返回说明时，在 `TOOLS_API.md` 对应章节补充，保持工具名标题锚点稳定。
5. 更新 `tests/test_tool_registry.py` 的预期工具面及相应业务回归测试。按实际业务确认工具可用模式、MCP-only/Chat 可见性、破坏性确认和参数校验，不通过放宽断言掩盖契约变化。
6. 新增工具标题或修改工具元数据后重新生成文档，再运行全量回归与提交检查：

```powershell
uv run python scripts/gen_tool_index.py
uv run python scripts/gen_http_tool_params.py
uv run pytest -q
uv run python scripts/precommit_check.py
```

生成器覆盖工具索引、参数表和 Postman 请求集合。新增参数、重命名或删工具时，维护对应示例与业务补充，不能只修改生成文档。Resources、Prompts 与工具可见性有各自的登记位置，修改工具时一并核对关联入口。

#### 更新 gRPC 协议

在仓库根目录更新 `proto/ecserver.proto` 后重新生成：

```powershell
uv run python -m grpc_tools.protoc -I proto --python_out=proto --grpc_python_out=proto proto/ecserver.proto
```

检查生成的 `ecserver_pb2_grpc.py` 使用包内导入 `from proto import ecserver_pb2`，并验证源码启动与冻结包导入。协议枚举、工具参数模型和 EDI 客户端版本必须配套；调用顺序、事件回显校验及日志追加规则沿用[统一 gRPC 通信层](#12-grpc-异步调用模型)。

#### 运行与兼容性约束

- 主服务依赖按 `pyproject.toml` 和锁文件管理；CST worker 使用宿主自带解释器，语法和依赖必须兼容宿主版本，不能按主服务的 Python 版本直接复制代码。Win7 维护独立冻结环境，依赖和补丁统一以[部署手册](WIN7部署与启动手册.md)为准。
- gRPC 串行锁、异步队列、TurboCharts 信号量与同步工具 offload 沿用[并发与排队](#34-并发与排队)。新增耗时同步入口必须核对事件循环是否会被阻塞。CST/HFSS/LASPCEM 复用任务框架，EDI 异步队列保留自身事件和增量日志语义。
- COM 操作保持初始化、锁文件和权限规则；存活 PID 的工程锁不能当残留文件删除。涉及保存确认或用户修改的对话框不得自动关闭。CST 求解与导出遵守既有串行队列及会话生命周期。
- stdio 模式不能把日志写到 stdout；模块统一使用 `logging.getLogger(__name__)`。工具与子进程异常保留原始诊断，日志不输出密钥；生命周期及请求追踪沿用[日志系统](#service-logs)。
- 图片、报告和 RAW 等文件路径均属于服务所在机器。返回 `artifacts` 与下载入口，由客户端决定展示；视觉分析会向第三方发送图片，只在明确请求该能力时执行。

#### 构建与验收约束

冻结入口 `edi_entry.py` 同时服务主进程及 `--com-child`，增加启动逻辑时验证 HFSS 子进程路径。目录型产物必须保留 `_internal`，不单独分发 EXE；原生 DLL 不随意启用 UPX。Matplotlib 的 Agg 后端要在导入 pyplot 前设置；精简依赖时需实际验证间接导入，不能误排除 `unittest` 等运行依赖。

运行构建脚本中的敏感配置过滤、体积检查和 EXE 冒烟，不用旧包体积或工具数量替代本次结果。发布时检查目标模式 `/ready` 的工具数、指纹及初始化状态。源码包、普通冻结包和 Win7 冻结包分别验证；仅有 mock 单测通过不等于引擎联调通过。

引擎相关改动需在实际引擎上确认执行结果及产物：模型信息与导出结果一致，图表与源数据一致，任务取消如实区分“已发请求”和“确认停止”，失败应返回可诊断原因。当前待实施能力与安全待办统一见[审查报告](审查报告.md#十二功能改进与安全待办)。
