# EDI gRPC MCP HTTP 接口文档

本文档说明 EDI gRPC MCP 服务暴露的全部 HTTP 路由的**请求体、响应体**,以及每个接口在**成功 / 失败各种情况**下的返回。

- [Postman 请求集合](./EDI_MCP.postman_collection.json) 可直接导入，包含连通性检查、握手、全部 123 个工具的分组请求和参数错误示例。
- [工具接口与参数参考](TOOLS_API.md) 收录源码注册的全部 123 个工具。展开对应章节开头的 **HTTP 参数表**，可查类型、必填项、默认值、嵌套字段及适用示例。
- [MCP 调试步骤](#postman-and-mcp) 说明请求头、请求体顺序和结果判读。

> 默认地址 `http://127.0.0.1:50026`。默认只监听本机;加 `--host 0.0.0.0`(或设 `MCP_BIND_HOST=0.0.0.0`)可监听所有网卡(远程访问,见下节「访问控制与远程部署」)。
>
> 进程白名单仅作用于 `/mcp`。局域网部署的访问范围见下节。
>
> 下文工具数量示例采用源码 `0.1.13`、`MCP_HIDE_INTERNAL_TOOLS=0` 的完整注册表。冻结包和过滤模式以实际 `/ready` 为准，见 [分模式工具索引](./TOOL_INDEX_FILTERED.md)。

---

<!-- BEGIN DOCUMENT TOC -->
## 目录

- [路由总览](#路由总览)
- [访问控制与远程部署(先读)](#访问控制与远程部署先读)
  - [当前安全边界](#当前安全边界)
- [远程排障速查(现象 → 原因 → 处置)](#远程排障速查现象--原因--处置)
- [1. GET /health — 健康检查](#1-get-health--健康检查)
- [2. GET /ready — 就绪检查](#2-get-ready--就绪检查)
- [3. GET /ui(及 /)— 聊天界面](#3-get-ui及--聊天界面)
- [4. GET /tools/list — 工具列表](#4-get-toolslist--工具列表)
- [4.1 GET /tools — 工具浏览器页面](#41-get-tools--工具浏览器页面)
- [4.2 GET /tools/grouped — 分组工具 JSON](#42-get-toolsgrouped--分组工具-json)
- [4.3 GET /tools/detail — 单工具说明](#43-get-toolsdetail--单工具说明)
- [5. POST /chat — 聊天](#5-post-chat--聊天)
  - [请求校验失败(HTTP 400)](#请求校验失败http-400)
  - [正常响应(HTTP 200)](#正常响应http-200)
  - [业务失败情况(HTTP 200,`success: false`)](#业务失败情况http-200success-false)
  - [破坏性操作确认(HTTP 200,`success: true`)](#破坏性操作确认http-200success-true)
- [6. POST /upload — 文件上传](#6-post-upload--文件上传)
- [7. GET /images/{token} — 图片访问](#7-get-imagestoken--图片访问)
- [8. GET /documents/{token} — 文档/产物访问](#8-get-documentstoken--文档产物访问)
- [9. POST /mcp — MCP 协议端点](#9-post-mcp--mcp-协议端点)
  - [Postman and MCP](#postman-and-mcp)
  - [9.2 常用方法与参数位置](#92-常用方法与参数位置)
  - [9.3 如何判断请求是否成功](#93-如何判断请求是否成功)
- [10. GET /metrics — 运行时指标](#10-get-metrics--运行时指标)
- [附:统一返回字段说明(gRPC 工具)](#附统一返回字段说明grpc-工具)

<!-- END DOCUMENT TOC -->

## 路由总览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查(进程 + gRPC + TurboCharts + 独立仿真 exe) |
| GET | `/ready` | 就绪检查(初始化完成返回 200,否则 503) |
| GET | `/` | 与 `/ui` 相同,聊天界面 |
| GET | `/ui` | 内置聊天界面(HTML 单页应用) |
| GET | `/tools` | 工具浏览器页面(按引擎/领域分组,点击看用法) |
| GET | `/tools/list` | 已注册 MCP 工具名称 + 描述列表 |
| GET | `/tools/grouped` | 按引擎与领域分组的工具目录，可省略完整说明 |
| GET | `/tools/detail` | 读取一个可见工具的说明 |
| POST | `/chat` | 聊天(LLM 多轮工具调用闭环) |
| POST | `/upload` | 文件上传（multipart/form-data，上限 100 MiB） |
| GET | `/images/{token}` | 图片访问(token = urlencode 路径,**永久有效**) |
| GET | `/documents/{token}` | 文档/产物下载(token = urlencode 路径,**永久有效**) |
| GET | `/metrics` | 运行时指标(Prometheus 格式) |
| POST | `/mcp` | MCP Streamable HTTP 端点，接收 JSON-RPC 请求及通知 |
| GET / DELETE | `/mcp` | GET 返回 405，DELETE 用于支持会话的部署结束会话 |

---

## 访问控制与远程部署(先读)

**鉴权现状**:本服务**没有 token / 账号体系**,唯一接入控制是进程白名单 `MCP_ALLOWED_PROCESSES` —— 同机 TCP 反查来源进程,精确匹配命中放行,否则 **403**。默认值 `hermes_cli.main,edi-agent-service.exe`(写死在 settings.py);**显式置空 = 不拦截**(此时挂 `ProcessProbeMiddleware`:只打印来源进程,并对每条 `/mcp` 请求做一次 `psutil.net_connections()` 全表扫描)。

| 路由 | 是否受白名单保护 | 说明 |
|---|---|---|
| `/mcp` | ✅ **唯一受保护** | 接入被拒时返回 403、`error_code` 和 `request_id`。来源进程详情留在服务日志中 |
| `/health`、`/ready`、`/metrics` | ❌ | 诊断路径,放行 |
| `/ui`、`/`、`/tools`、`/tools/list`、`/tools/grouped`、`/tools/detail` | ❌ | 浏览器界面与当前可见工具的目录和说明 |
| `POST /upload`、`POST /chat` | ❌ | 放行(LLM 端点、上传端点均无鉴权) |
| `GET /images/{token}`、`GET /documents/{token}` | ❌ | 下载路由不校验身份。调试时使用工具返回的 URL，只在已获准访问该服务和文件的环境使用 |

**远程 / 局域网访问(非 `127.0.0.1`)**:启动时加 **`--host 0.0.0.0`**(或设 `MCP_BIND_HOST=0.0.0.0`)即可,其余自动处理:

1. **Host 允许列表自动重建**:SDK 的 DNS-rebinding 校验默认只放行环回,非环回访问会被 `421 Invalid Host header` 拒绝。本服务在构造 app 前显式重建允许列表 = **本机全部网卡 IP + 主机名/FQDN(含大小写)+ 非环回 IPv6 + `MCP_EXTRA_ALLOWED_HOSTS`**。
   - 自动枚举覆盖不到的地址(典型:**反代域名**)才需要往 `MCP_EXTRA_ALLOWED_HOSTS` 补一条(逗号分隔)。
2. **进程白名单在远程模式自动忽略**:远程客户端反查不到来源进程,若仍启用会把所有请求拦成 403。`--host 0.0.0.0` 下自动忽略 `MCP_ALLOWED_PROCESSES` → 按上表**等于没有任何接入控制**(探针 `MCP_PROBE_ENABLED` 默认开,作为唯一的「谁在连」线索)。
3. **产物链接按请求 Host 生成**:`RequestBaseURLMiddleware` 把「允许列表内的 Host」写进 contextvar,`get_server_base_url()` 内部优先用它 → 主机用什么地址连,链接就是什么地址。
4. ⚠️ **异步任务里的产物链接仍指向 `127.0.0.1`**:异步任务线程池不继承请求上下文,`get_server_base_url()` 回落到启动时确定的地址(`0.0.0.0`/`::` 映射回 `127.0.0.1`)。**没有 `MCP_PUBLIC_BASE_URL` 之类的兜底**(未实现)——反代/端口映射场景下,异步任务注册的链接会失效。

> SDK 的 Host 校验只作用于 `/mcp`。部署时按上表在网络或反代层控制其余路由的访问范围。
>
> **鉴权本期不做**(内网直接访问)→ 远程 = **无鉴权开放**。

### 当前安全边界

#### Security boundaries

| 边界 | 当前行为与使用约束 |
|---|---|
| 连接身份 | 未提供账号、Bearer token、软件授权或客户端证书体系。本机 `/mcp` 的进程白名单约束来源进程，不构成同机同账户的强身份隔离；非环回模式忽略该白名单 |
| Host 校验 | MCP 的 Host 允许列表用于 DNS rebinding 防护，不是用户鉴权，也不保护所有自定义 HTTP 路由 |
| 工具可见性 | `MCP_HIDE_INTERNAL_TOOLS` 决定实例暴露的工具面，不是按调用者分配权限 |
| 产物链接 | 图片和文档 token 编码服务机路径，无签名、不过期；文件可访问性取决于路径及服务账户权限。下载路由不校验调用者身份，不把持有 URL 解释为身份认证 |
| 执行和文件权限 | 服务与引擎按运行账户权限访问工程、产物及可执行程序。调用中的路径和安装配置应来自获准使用的环境；GUI/COM 引擎还依赖可用的交互桌面会话 |
| Chat 确认 | Chat 的破坏性操作确认保护其自身交互流程；MCP 直连调用不经过同一确认对话，调用方仍需核对目标工程与操作范围 |
| 接入治理 | 来源探针和审计日志记录本服务能看到的连接与调用；不负责阻止客户端连接其他 MCP 服务。客户端配置及部署目录权限由使用环境管理 |

当前部署沿用可信本机／内网直接访问的约定。尚未实施的路径约束、依赖完整性、部署授权和审计增强统一在[审查报告](审查报告.md#十二功能改进与安全待办)跟踪；它们不能作为现有防护能力承诺。机制见[本机进程访问控制](IMPLEMENTATION.md#local-process-access)。

需要排查实现时，可查[远程访问](IMPLEMENTATION.md#remote-access)、
[本机进程访问控制](IMPLEMENTATION.md#local-process-access)和[产物传输](IMPLEMENTATION.md#artifact-delivery)。

---

## 远程排障速查(现象 → 原因 → 处置)

| 现象 | 原因 | 处置 |
|---|---|---|
| 从别的机器调 `/mcp` 返回 **421 `Invalid Host header`** | 客户端用的 `Host` **不在**允许列表 —— 典型是**反代域名**或自动枚举不到的地址 | 先看 `/ready` 的 `bind_host` / `allowed_hosts`(**若 `allowed_hosts=3` 说明还是环回模式**或没传 `--host`);确属枚举不到的名字再补 `MCP_EXTRA_ALLOWED_HOSTS`。该 Host 校验**只作用于 `/mcp`** |
| `/mcp` 返回 **403** 与 `MCP_CLIENT_NOT_ALLOWED` | 客户端进程未匹配接入配置 | 使用获准的本机客户端，或让管理员在服务日志中查找 `request_id` |
| `/mcp` 返回 **403** 与 `MCP_CLIENT_UNIDENTIFIED` | 服务无法确定本机连接对应的进程 | 核对客户端和服务的连接方式，按 `request_id` 查看服务日志 |
| 本机 `curl` 正常、**别的机器连不上** | 服务仍绑在 `127.0.0.1` | 加 `--host 0.0.0.0`(或 `MCP_BIND_HOST=0.0.0.0`) |
| **`/ready` 里 `allowed_hosts` 恒为 `3`** | 环回模式(SDK 默认只给 3 条),或没传 `--host` | 带 `--host 0.0.0.0` 重启;启动日志会打印 `Bind: 0.0.0.0:PORT` + `Hosts: N allowed pattern(s)` |
| 远程已连上,但**产物链接指向 `127.0.0.1`** | 客户端用了不在允许列表的地址(链接按设计回落),或**异步任务**里注册的链接(无请求上下文) | 确认 `/ready` 的 `allowed_hosts` > 3;异步任务产物用 `fetch_artifact` 重新注册 |
| 连不上但端口看着开着 | 防火墙未放行 | 放行入站 TCP `MCP_PORT`(默认 50026) |
| MCP 已就绪，依赖 EDI 的工具不可用 | EDI gRPC 端口不通 | 查看 `/ready` 的 `grpc` 或 `/health` 的 `eda_grpc_ready`，确认 EDI 已启动 |
| `/health` 或 `/ready` 比 `/tools/list` 慢 | 就绪后每次请求都会发起一次 EDI TCP 探测，建连预算为 150 毫秒 | 用响应中的 `grpc` 或 `eda_grpc_ready` 确认 EDI 连通性 |
| 产物链接打开 **404** | 文件已删除、移动或改名，或链接中的路径无效 | 确认产物的实际位置，再用新路径调用 `fetch_artifact` 或 `open_document(mode="link")` |
| 大文件下载中断后想续传 | —— | 支持 **`Range`**(实测返回 **206**) |
| 一边跑任务一边下载/探活都卡住 | 同步工具占用了事件循环(服务被冻结) | 见 `docs/IMPLEMENTATION.md` 三、特殊机制(3.4 并发与排队) |
| 客户端报超时但服务端还在跑 | 客户端 read 超时比工具耗时短 | 长任务改走**异步**接口(`start_*` → 轮询) |
| 服务重启后原引擎接口查不到旧 `task_id` | 实时任务状态保存在进程内存 | 用 `list_simulation_history(task_id=...)` 查询持久化摘要、产物路径和最后记录的阶段。原进程退出时，历史区分 `QUEUE_INTERRUPTED` 与 `TRACKING_INTERRUPTED`。 |

> 远程排障核心场景见上表;完整机制见 `docs/IMPLEMENTATION.md` 三、特殊机制。

## 1. GET /health — 健康检查

**用途**:确认服务进程存活,以及 EDI gRPC、TurboCharts、独立仿真 exe 是否就绪。

**请求**:无参数。

**成功响应**(HTTP 200):
```json
{
    "status": "ok",
    "version": "0.1.13",
    "mcp_ready": true,
    "eda_grpc_ready": true,
    "turbocharts_ready": true,
    "mixer_simulation_ready": true,
    "simulation_tool_ready": true,
    "eda_grpc_server": "127.0.0.1:50055",
    "tool_count": 123,
    "tools_hash": "deae4368"
}
```

| 字段 | 说明 |
|---|---|
| `status` | `"ok"`(gRPC 在线)/ `"degraded"`(gRPC 离线,服务本身仍存活) |
| `mcp_ready` | MCP 是否完成初始化，与 `/ready` 使用同一状态 |
| `eda_grpc_ready` | EDI gRPC 端口是否连通 |
| `turbocharts_ready` | TurboCharts 可执行文件是否存在 |
| `mixer_simulation_ready` | `mixer_simulation.exe` 是否存在 |
| `simulation_tool_ready` | `Report_Exporter.exe`、`TR_Simulator.exe` 和 `mixer_simulation.exe` 是否都存在 |
| `tool_count` / `tools_hash` | 已注册工具数 / 工具名排序后 md5 前 8 位 |

MCP 初始化中返回 HTTP 503。初始化完成后返回 HTTP 200，EDI 离线时 `status=degraded`。

---

## 2. GET /ready — 就绪检查

**用途**:确认服务是否已完成初始化,供负载均衡 / 客户端判断是否可接收请求。

**请求**:无参数。

**成功响应**(HTTP 200,已就绪):
```json
{
    "status": "ready",
    "mcp_ready": true,
    "transport": "streamable-http",
    "stateless": true,
    "version": "0.1.13",
    "grpc": "online",
    "tool_count": 123,
    "tools_hash": "deae4368",
    "started_at": 1750000000.0,
    "bind_host": "127.0.0.1",
    "allowed_hosts": 3
}
```

| 字段 | 说明 |
|---|---|
| `mcp_ready` | MCP 是否完成初始化。EDI 离线时仍可为 `true` |
| `grpc` | EDI gRPC 端口连通性:`"online"` / `"offline"` |
| `tool_count` / `tools_hash` | 工具数 + 工具集指纹(远程排障:两端工具集是否一致) |
| `bind_host` | 实际监听地址(`127.0.0.1` = 仅本机;`0.0.0.0` = 远程) |
| `allowed_hosts` | 生效的 Host 允许条目数(**环回模式恒为 3**;远程模式 > 3,报 421 时先看这个) |

`/ready` 和 `/health` 在初始化中返回相同的 HTTP 503 响应。
```json
{
    "status": "starting",
    "mcp_ready": false,
    "message": "MCP 服务正在初始化，请稍后重试"
}
```

| 情况 | HTTP 状态码 | `status` |
|---|---|---|
| 已初始化完成 | 200 | `"ready"` |
| 正在初始化 | 503 | `"starting"` |

---

## 3. GET /ui(及 /)— 聊天界面

**用途**:返回内置聊天前端页面(单页应用)。`/` 与 `/ui` 等价。

**请求**:无参数。

**成功响应**:`Content-Type: text/html`,返回聊天界面 HTML。

**失败响应**(HTTP 404):HTML 文件缺失时返回 `<h2>chat_client.html not found</h2>`。

---

## 4. GET /tools/list — 工具列表

**用途**:返回所有已注册 MCP 工具的名称和描述。

**请求**:无参数。

**成功响应**(HTTP 200):
```json
[
    {"name": "list_epp_projects", "description": "扫描指定文件夹中的 .epp 工程文件。"},
    {"name": "open_edi_project", "description": "打开一个.epp 工程..."}
]
```

---

## 4.1 GET /tools — 工具浏览器页面

**用途**:返回工具浏览器前端页面(按引擎/领域分组,点击看用法)。

**请求**:无参数。

**成功响应**:`Content-Type: text/html`,返回 `tool_browser.html`;缺失时 404 返回 `<h2>tool_browser.html not found</h2>`。

---

## 4.2 GET /tools/grouped — 分组工具 JSON

按引擎和领域返回工具目录，并附只读和破坏性标注。

默认 `include_usage=true`，每个工具保留完整 `usage`，兼容原客户端。工具页与 Chat 侧栏首屏使用 `GET /tools/grouped?include_usage=false`，每项返回 `name`、`label`、`description`、`readonly`、`destructive`。`include_usage` 只接受 `true` 或 `false`，其他值返回 HTTP 400。

**成功响应**（HTTP 200，`groups` 仅展示一个分组示例）。

```json
{
    "total": 123,
    "groups": [
        {
            "group": "EDI · gRPC",
            "domains": [
                {
                    "domain": "工程管理",
                    "tools": [
                        {
                            "name": "create_project",
                            "description": "创建新的 EDI 工程...",
                            "usage": "完整 docstring...",
                            "readonly": false,
                            "destructive": false
                        }
                    ]
                }
            ]
        }
    ]
}
```

> 一级分组顺序固定:`EDI · gRPC → 独立仿真工具 → ANSYS HFSS → CST → LASPCEM → 本地纯计算 → 图表/图片/文档 → 自描述`;匹配不到的工具归入「其他」。

---

## 4.3 GET /tools/detail — 单工具说明

| 查询参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `name` | string | 是 | 当前部署中的准确工具名。服务会去掉首尾空格 |

`GET /tools/detail?name=get_mixer_simulation_status` 返回 `{ "name": "get_mixer_simulation_status", "usage": "完整工具说明" }`。缺少或传入空白 `name` 返回 HTTP 400。工具未注册或被当前部署模式过滤时返回 HTTP 404。需要机器可读参数时调用 `tools/list` 读取 `inputSchema`，需要说明和示例时调用 `describe_tool`。

---

## 5. POST /chat — 聊天

**用途**:核心聊天接口,由 LLM 驱动多轮工具调用闭环。

消息里有明确的工具名或能力关键词时，Chat 首轮只发送匹配工具及 `describe_tool` 的参数定义。工具说明中的候选项、工具返回的 `next_actions` 或模型请求的其他已启用工具可扩充下一轮工具集。意图不明确时仍发送完整工具集。

**请求体**(`Content-Type: application/json`):
```json
{
    "session_id": "a1b2c3d4e5f6",
    "message": "帮我扫描 C:/Projects 下的工程"
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `session_id` | string | 否 | 会话 ID;传空字符串或省略则自动新建会话 |
| `message` | string | 是 | 用户消息,不能为空 |

### 请求校验失败(HTTP 400)

| 情况 | 响应 |
|---|---|
| 请求体不是合法 JSON | `{"error": "invalid JSON body"}` |
| 请求体不是对象 | `{"error": "body must be an object"}` |
| `session_id` 不是字符串 | `{"error": "session_id must be a string"}` |
| `message` 不是字符串 | `{"error": "message must be a string"}` |
| `message` 为空(去空格后) | `{"error": "message required"}` |

### 正常响应(HTTP 200)

成功或业务失败都返回 200,通过 `success` 字段区分:
```json
{
    "success": true,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "找到 3 个工程:demo1.epp, demo2.epp, test.epp",
    "activities": [
        {
            "tool": "list_epp_projects",
            "label": "扫描工程",
            "status": "success",
            "duration_ms": 123.4,
            "summary": "找到 3 个工程",
            "args": {"folder_path": "C:/Projects"},
            "result": {
                "success": true,
                "folder": "C:/Projects",
                "total": 3,
                "projects": [
                    {"name": "demo1", "path": "C:/Projects/demo1.epp", "size": 0},
                    {"name": "demo2", "path": "C:/Projects/demo2.epp", "size": 0},
                    {"name": "test", "path": "C:/Projects/test.epp", "size": 0}
                ]
            },
            "error": ""
        }
    ],
    "context": {
        "current_project_name": null,
        "simulation_task_id": null,
        "simulation_status": null,
        "simulation_ads_output_tail": "",
        "simulation_log_complete": false
    },
    "media": []
}
```

### 业务失败情况(HTTP 200,`success: false`)

以下情况都返回 HTTP 200,但 `success: false`,通过 `reply` 说明原因。完整响应结构统一为 `{success, session_id, request_id, reply, activities, context, media}`。

**① session_id 过长(>128 字符)**
```json
{
    "success": false,
    "session_id": "",
    "request_id": "8a7df01a1028",
    "reply": "session_id 过长。",
    "activities": [],
    "context": {},
    "media": []
}
```

**② 消息过长(>20000 字符)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "消息过长(最大 20000 字符)。",
    "activities": [],
    "context": {},
    "media": []
}
```

**③ 会话锁超时(上一条消息还在处理中)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "当前会话正在处理上一条请求,请稍后重试。",
    "activities": [],
    "context": {},
    "media": []
}
```

**④ LLM 未配置(缺少 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "Chat 不可用。请在 .env 中配置 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。",
    "activities": [],
    "context": {},
    "media": []
}
```

**⑤ LLM 返回非 200(如模型名无效、请求格式错误)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "LLM 调用失败: 400: {\"error\":{\"message\":\"Model Not Exist\",\"type\":\"invalid_request_error\"}}",
    "activities": [],
    "context": {},
    "media": []
}
```

**⑥ 模型一次请求的工具过多(>8 个)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "模型一次请求了过多操作(9 个),已停止。",
    "activities": [],
    "context": {},
    "media": []
}
```

**⑦ 工具调用轮数超限(>5 轮)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "工具调用轮数超过上限(5 轮),请简化你的问题或补充必要信息。",
    "activities": [
        {"tool": "list_epp_projects", "label": "扫描工程", "status": "success", "duration_ms": 120.5, "summary": "找到 3 个工程", "args": {}, "result": {}, "error": ""}
    ],
    "context": {},
    "media": []
}
```

**⑧ 模型接口连接失败(网络异常、超时等)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "模型接口连接失败: ConnectError",
    "activities": [],
    "context": {},
    "media": []
}
```

**⑨ 服务内部异常(未预期的异常)**
```json
{
    "success": false,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "聊天服务内部错误,请重试。",
    "activities": [],
    "context": {},
    "media": []
}
```

### 破坏性操作确认(HTTP 200,`success: true`)

请求删除/替换/覆盖等破坏性操作时,不会立即执行,而是返回确认提示:
```json
{
    "success": true,
    "session_id": "a1b2c3d4e5f6",
    "request_id": "8a7df01a1028",
    "reply": "⚠️ **确认操作**\n\n从工程中删除器件 R1 及其连接线。此操作无法由 MCP 自动恢复。\n\n回复 **确认** 继续,或回复 **取消** 放弃。",
    "activities": [],
    "context": {
        "current_project_name": "demo",
        "simulation_task_id": null,
        "simulation_status": null,
        "simulation_ads_output_tail": "",
        "simulation_log_complete": false
    },
    "media": []
}
```
用户回复「确认」后才真正执行。

---

## 6. POST /upload — 文件上传

**用途**:上传文件到临时目录,返回本地路径供 Chat 工具(如 `analyze_image`)使用。

**请求体**(`Content-Type: multipart/form-data`):
- 必填表单字段 `file`，类型为 File。在 Postman 选择 **Body → form-data**，把 `file` 的字段类型切换为 **File** 并选取文件。由客户端生成含 boundary 的 `Content-Type`。

**成功响应**(HTTP 200):
```json
{
    "success": true,
    "file_path": "D:/edi-data/uploads/a1b2c3d4_report.pdf",
    "file_name": "report.pdf",
    "file_size": 12345
}
```

**失败响应**:
| 情况 | HTTP 状态码 | 响应 |
|---|---|---|
| 未提供 `file` 字段 | 400 | `{"error": "no file"}` |
| 文件超过 100 MiB（104857600 字节） | 413 | `{"error": "file too large"}` |
| 保存异常 | 500 | `{"success": false, "error": "<异常信息>"}` |

> 文件保存在服务结果目录的 `uploads/` 下，可用 `MCP_RESULT_DIR` 配置结果目录。上传时清理超过 7 天的旧文件。后续工具调用使用响应里的 `file_path`，它是服务所在机器上的绝对路径。

---

## 7. GET /images/{token} — 图片访问

**用途**:通过 Token 访问本地图片(由 `show_image` / `capture_schematic` 等注册)。

**Token 机制**:token 就是 **urlencode 的绝对路径**(如 `C%3A%5Cfoo%5Cbar.png`),由路径确定性生成,**无状态、不签名、不过期** —— 路径不变就永久有效,文件移动/改名后自然失效(404)。`Cache-Control: max-age=600` 只是浏览器缓存提示,**不是 token 过期时间**。

**请求**：必填路径参数 `token`。在 Postman 中直接粘贴工具返回的图片 URL，并用 **Send and Download** 保存响应文件。

**成功响应**:`Content-Type: image/*`,返回图片二进制;响应头含 `Cache-Control: private, max-age=600` 与 `X-Content-Type-Options: nosniff`。

**失败响应**:
| 情况 | HTTP 状态码 | 响应 |
|---|---|---|
| Token 无法解回有效路径 | 404 | `{"error": "not found or expired"}` |
| 图片文件已被删除/改名 | 404 | `{"error": "file gone"}` |

---

## 8. GET /documents/{token} — 文档/产物访问

**用途**:通过 Token 访问本地文档(由 `open_document` 注册)或任意产物文件(由 `fetch_artifact` 注册)。

**Token 机制**:同 `/images/{token}` —— urlencode 的绝对路径,**无状态、不签名、不过期**。

| 参数 | 位置 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `token` | path | string | 是 | 使用工具返回的完整产物 URL，保留其中的编码 |
| `disposition` | query | string | 否 | `inline` 预览或 `attachment` 下载。省略时按文件类型选择 |
| `Range` | header | string | 否 | 按字节取文件片段，例如 `bytes=0-1023`。有效范围返回 HTTP 206 |

**成功响应**按文件类型设置 `Content-Type`。`open_document(mode="link")` 默认对 PDF 使用 `inline`，其他支持的格式使用 `attachment`，也可以传 `disposition` 覆盖。`fetch_artifact` 返回下载地址。

**失败响应**:
| 情况 | HTTP 状态码 | 响应 |
|---|---|---|
| Token 无法解回有效路径 | 404 | `{"error": "not found or expired"}` |
| 文件已被删除/改名 | 404 | `{"error": "file gone"}` |

---

## 9. POST /mcp — MCP 协议端点

### Postman and MCP

导入 [Postman 集合](./EDI_MCP.postman_collection.json)，把集合变量 `baseUrl` 改成服务地址，例如 `http://127.0.0.1:50026`，末尾不加 `/mcp`。按集合顺序检查就绪、初始化、发送初始化通知，再列出或调用工具。集合会保存初始化协商得到的版本和可选会话 ID。调试目标或服务实例变更后，重新运行初始化。

手动创建请求时，选择 `POST {{baseUrl}}/mcp`，在 **Body → raw → JSON** 填入单个 JSON-RPC 对象。工具参数全部放到 `params.arguments` 内。路径参数指服务所在机器上的路径，Windows 可写 `D:/Projects/demo/demo.epp` 或使用 JSON 转义的反斜杠。

| 请求头 | 何时发送 | 值 |
|---|---|---|
| `Content-Type` | 每个 POST | `application/json` |
| `Accept` | 每个 POST | `application/json, text/event-stream` |
| `MCP-Protocol-Version` | 初始化成功后的请求 | `initialize` 响应的 `result.protocolVersion` |
| `Mcp-Session-Id` | 服务器在初始化响应返回该头时 | 原样回传该响应头。默认无状态部署通常没有该头 |

[Streamable HTTP 传输规范](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) · [MCP 生命周期](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle)

**1. 初始化**。发送以下请求并记录响应协商出的版本。如果响应为 SSE，从 `data:` 事件中读取 JSON。

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "initialize",
  "params": {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "Postman", "version": "1.0"}
  }
}
```

**2. 发送初始化通知**。从这一步开始带上协商后的请求头。成功返回 HTTP 202 空响应。

```json
{"jsonrpc":"2.0","method":"notifications/initialized"}
```

**3. 列工具及 schema**。读取 `result.tools[].name`、`description`、`inputSchema` 和可选的 `annotations`。若响应有 `result.nextCursor`，下一页传 `params.cursor`。`GET /tools/list` 适合快速看工具名和说明，参数 schema 用这里的 JSON-RPC 方法取。

```json
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
```

**4. 查单工具说明**。例如查询混频仿真，返回参数表、业务说明与示例。需要查某工具在当前机器上的运行条件时，改用 `check_tool_readiness`，参数是 `tool_name`。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {"name": "describe_tool", "arguments": {"name": "run_mixer_simulation"}}
}
```

**5. 调用工具**。以下传输线计算可用于验证调用链，无需 EDI 工程。参数见 [calculate_transline](./TOOLS_API.md#calculate_transline)。

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "method": "tools/call",
  "params": {
    "name": "calculate_transline",
    "arguments": {"transline_type": "microstrip", "er": 4.4, "freq": 2.45, "z0": 50, "h": 0.8}
  }
}
```

### 9.2 常用方法与参数位置

| `method` | `params` | 说明 |
|---|---|---|
| `initialize` | `protocolVersion`、`capabilities`、`clientInfo` | 协商版本和能力 |
| `notifications/initialized` | 省略 | 通知不带 `id` |
| `ping` | 可省略 | 检查 MCP 层能否应答 |
| `tools/list` | 可选 `cursor` | 查可见工具和输入 schema |
| `tools/call` | `name`、`arguments` | `name` 为准确工具名。无参数时传 `{}` |
| `resources/list` | 可选 `cursor` | 列出 Resource |
| `resources/read` | `uri` 为字符串 | 例如 `edi://reference/mixer-simulator-guide` |
| `prompts/list` | 可选 `cursor` | 列出 Prompt |
| `prompts/get` | `name`，可选 `arguments` 对象 | Prompt 参数值为字符串，具体名称以 `prompts/list` 返回为准 |

要测混频方案时，先按 [preflight_mixer_simulation](./TOOLS_API.md#preflight_mixer_simulation)
填写 `project` 的 `name`、`epp` 和 `links`，包括服务机 `.epp` 路径、链路和本振等参数。
项目必填字段和指标条件由工具的业务校验判定。预检不启动求解。
确认前置条件后可改调 [start_mixer_simulation_async](./TOOLS_API.md#start_mixer_simulation_async)。
从提交结果读取 `task_id`，用下面的请求轮询。默认 `detail="summary"`，需要完整结果且
`result_available=true` 时改用 `detail="full"`。详见
[get_mixer_simulation_status](./TOOLS_API.md#get_mixer_simulation_status)：

```json
{
  "jsonrpc": "2.0",
  "id": 5,
  "method": "tools/call",
  "params": {
    "name": "get_mixer_simulation_status",
    "arguments": {"task_id": "<上一步返回的 task_id>", "detail": "summary"}
  }
}
```

### 9.3 如何判断请求是否成功

| 现象 | 检查位置 |
|---|---|
| HTTP 200 且返回 SSE | 读取对应 JSON-RPC `id` 的 `data:` 事件，再查看其中的 `result` 或 `error` |
| HTTP 200 且 JSON-RPC 有 `error` | 协议层失败。若 `error.code=-32601`，核对 `method`，工具名应写在 `tools/call.params.name` |
| HTTP 200 且 `result.isError=true` | 工具调用失败。先查 `result.structuredContent` 的 `error_code`、`message`、`retryable`，可选的 `next_actions` 给出后续工具和参数 |
| HTTP 200 且 `result.isError` 为 `false` 或省略 | 读取 `result.structuredContent` 或 `result.content`。提交成功的异步任务仍需按 `task_id` 查终态 |
| HTTP 403，`error="forbidden"` | 进程接入检查拒绝，工具未执行。按响应的 `request_id` 或 `X-Request-ID` 到服务日志确认，并使用获准客户端 |
| HTTP 405 | 确认工具请求用了 POST。服务的 GET 不提供独立 SSE 流 |
| HTTP 406 / 415 | 核对 `Accept` 是否包含两种媒体类型，以及 POST 的 `Content-Type` 是否为 JSON |
| HTTP 421 | 核对目标地址和有效 Host 配置，见[远程访问机制](IMPLEMENTATION.md#remote-access) |

`/ready` 的 `mcp_ready` 表示服务已完成初始化，`/health` 的 `eda_grpc_ready` 表示 EDI 端口连通。能否调用工具以 `/mcp` 实际响应为准。Postman 访问本机部署时仍受已有进程接入策略约束。

---

## 10. GET /metrics — 运行时指标

**用途**:输出 Prometheus 格式的运行时指标,供监控系统(Prometheus / Grafana)抓取。

工具计数包含直连 MCP 和聊天调用。直连 MCP 中已注册工具的参数拒绝、业务失败和执行异常均计为失败。调用耗时包含参数校验及工具执行等待。

**请求**:无参数。

**成功响应**(HTTP 200,`Content-Type: text/plain`):
```
# HELP edi_tool_calls_total 工具调用总次数
# TYPE edi_tool_calls_total counter
edi_tool_calls_total{tool="list_epp_projects"} 5

# HELP edi_tool_errors_total 工具调用失败次数
# TYPE edi_tool_errors_total counter
edi_tool_errors_total{tool="list_epp_projects"} 0

# HELP edi_tool_duration_ms_sum 工具调用总耗时(毫秒)
# TYPE edi_tool_duration_ms_sum counter
edi_tool_duration_ms_sum{tool="list_epp_projects"} 1234

# HELP edi_sim_tasks 当前异步仿真任务数
# TYPE edi_sim_tasks gauge
edi_sim_tasks 1

# HELP edi_uptime_seconds 服务运行时长(秒)
# TYPE edi_uptime_seconds gauge
edi_uptime_seconds 3600
```

**指标说明**:
| 指标 | 类型 | 含义 |
|---|---|---|
| `edi_tool_calls_total` | counter | 各工具调用总次数(label `tool`) |
| `edi_tool_errors_total` | counter | 各工具调用失败次数 |
| `edi_tool_duration_ms_sum` | counter | 各工具调用总耗时(毫秒) |
| `edi_sim_tasks` | gauge | 当前异步仿真任务数 |
| `edi_uptime_seconds` | gauge | 服务运行时长(秒) |

---

## 附:统一返回字段说明(gRPC 工具)

经 `/mcp` 调用的 EDI gRPC 任务返回下列信封字段。列表工具及其他业务字段按各工具契约读取。详见 [TOOLS_API.md](./TOOLS_API.md#grpc-工具统一返回格式)。

```json
{
    "success": true,
    "completed": true,
    "outcome_known": true,
    "task_success": true,
    "status": "SUCCEEDED",
    "message": "...",
    "project_path": "...",
    "result_path": "...",
    "ads_output": "...",
    "log_complete": true,
    "details": {}
}
```
