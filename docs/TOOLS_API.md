# EDI gRPC MCP API 参考

> 所有函数均可通过 `from servers.xxx import func` 直接调用，无需启动 MCP 服务。
>
> 相关文档：[HTTP_API.md](./HTTP_API.md)（HTTP 路由）、[IMPLEMENTATION.md](./IMPLEMENTATION.md)（实现原理）。

每个工具章节开头可展开 **HTTP 参数表与请求示例**。将完整 JSON 作为 `POST /mcp` 的请求体，
初始化和请求头见 [Postman 调试步骤](HTTP_API.md#postman-and-mcp)。示例中的工程及文件路径
应替换为服务所在机器可访问的路径，实例名、UUID、任务 ID 按实际数据填写。会写入工程、
调用求解器或终止进程的示例请在测试环境逐条执行。

参数填入 `tools/call.params.arguments`，
必填、默认值与 JSON 类型来自公开的 `inputSchema`。嵌套字段的必填标记适用于所在对象。
跨字段条件、动态参数和业务校验见表内说明及下方工具契约。部署模式会影响工具可见性，
联调时以目标服务 `tools/list` 返回的工具和 `inputSchema` 为准。
维护时运行 `uv run python scripts/gen_http_tool_params.py` 同步更新参数表与
[Postman 集合](./EDI_MCP.postman_collection.json)，两者复用同一份请求示例。

维护或排障时可直接查[参数校验分层](IMPLEMENTATION.md#parameter-validation)、
[异步任务模型](IMPLEMENTATION.md#async-task-queues)及
[重启后的任务恢复](IMPLEMENTATION.md#task-recovery)。

```python
# 安装
pip install edi-grpc-mcp

# 使用
from servers.eda.project_manage import list_epp_projects
```

---

## 目录

- **[工程管理（10 个）](#工程管理10-个)**：创建 / 扫描 / 打开 / 关闭工程、查询器件、分析变量
- **[仿真（5 个）](#仿真5-个)**：同步 / 异步仿真、网表仿真、任务查询
- **[导出与分析（4 个）](#导出与分析4-个)**：导出网表、截图原理图、器件 CSV、信号链路追踪
- **[模型库 / 原理图库（6 个）](#模型库--原理图库6-个)**：模型替换、模型分类/查询/搜索、性能器件放置、拓扑设计
- **[建模（7 个）](#建模7-个)**：能力发现、属性查询、数据规范、拟合提交（异步）、进度/结果、任务列表、取消
- **[软 IP（1 个）](#软-ip1-个)**：按设计描述下载芯片模型
- **[微波计算（8 个）](#微波计算8-个)**：传输线特性阻抗 / 线宽计算、多级威尔金森功分器设计、L 型匹配网络合成、滤波器阶数评估（高通/低通/带通/带阻）、功分器/巴伦节数（本地纯计算，无任务信封）
- **[射频链路计算（5 个）](#射频链路计算5-个)**：级联计算、混频杂散、动态范围、Touchstone 对比与规格验收
- **[工作区（4 个）](#工作区4-个)**：创建 / 切换 / 查询当前工作区
- **[原理图扩展（8 个）](#原理图扩展8-个)**：内置器件、清空原理图、增删连线、器件变换、布局
- **[启动 / 诊断（5 个）](#启动--诊断5-个)**：启动 EDI、服务诊断、按工具检查运行条件、跨引擎仿真历史、日志读取
- **[ANSYS HFSS（11 个）](#ansys-hfss11-个)**：AEDT 工程开关、退出、HFSS 异步仿真、子任务查询与取消
- **[CST 电磁仿真（12 个）](#cst-电磁仿真12-个)**：异步求解 .cst、导出 S 参数 / 远场方向图
- **[LASPCEM 电磁仿真（13 个）](#laspcem-电磁仿真13-个)**：启动 LASPCEM、打开 .sem 工程、aedt 转 sem、异步求解（可带导出/建报告后处理，支持多 design 批量）、任务查询与取消、同步导出 S 参数 / 建报告、读取求解设置
- **[图表（3 个）](#图表3-个)**：RAW 曲线解析、转图、结果对比
- **[图片（2 个）](#图片2-个)**：显示图片、视觉分析
- **[仿真器件管理（7 个）](#仿真器件管理7-个-协议-v3)**：器件 Schema、参数更新、删除、状态、端口替换、Out 器件、原理图加载
- **[Resources & Prompts](#resources--prompts)**：只读资源 + 可复用工作流
- **[文档（2 个）](#文档2-个)**：打开本地文档、下载任意产物
- **[独立仿真工具（9 个）](#独立仿真工具9-个)**：报告导出、TR 链路仿真、混频预检和仿真任务、XY 绘图、网表寻路
- **[工具自描述](#工具自描述)**：工具、能力关键词与调用示例
- **[辅助](#辅助)**：Chat 上下文
- **[gRPC 工具统一返回格式](#grpc-工具统一返回格式)**：gRPC 工具的返回结构 + status 语义

---

## 工程管理（10 个）

### `list_epp_projects`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `folder_path` | `string` | 是 | — | 要扫描的文件夹绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "list_epp_projects",
    "arguments": {
      "folder_path": "D:/MCP-Sandbox/edi"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import list_epp_projects

list_epp_projects(folder_path: str) -> dict
```

扫描文件夹中所有 `.epp` 工程文件。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `folder_path` | str | 是 | 要扫描的文件夹绝对路径 |

返回：
```python
{
    "success": True,
    "folder": "C:/Users/JGL/EDI-Workspace",
    "total": 3,
    "projects": [
        {"name": "demo1", "path": "C:/Users/JGL/EDI-Workspace/demo1.epp", "size": 0},
    ]
}
```

---

### `create_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `name` | `string` | 是 | — | 工程名（必填，合法的 Windows 文件名）。 |
| `author` | `string` | 否 | `""` | 作者（可选，空则默认 bm）。 |
| `path` | `string` | 否 | `""` | 工程父目录（可选，空则用工作区 projects 目录；**必须已存在**）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待时间，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "create_project",
    "arguments": {
      "name": "PostmanDemo",
      "path": "D:/MCP-Sandbox/edi"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import create_project

create_project(name: str, author: str = "", path: str = "", timeout_seconds: int = 60) -> dict
```

创建新的 EDI 工程（不显示创建向导、不自动打开）。工程文件路径为 `<path>/<name>/<name>.epp`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `name` | str | 是 | — | 工程名（合法 Windows 文件名） |
| `author` | str | 否 | "" | 作者（空则默认 bm） |
| `path` | str | 否 | "" | 工程父目录（空则用工作区 projects 目录） |
| `timeout_seconds` | int | 否 | 60 | 最长等待时间 |

返回（gRPC 统一结构，成功时 `details` 含 `project_path`）：
```python
{"success": True, "status": "SUCCEEDED", "details": {"project_path": "D:/projects/demo_project/demo_project.epp"}}
```

---

### `open_edi_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | EDA 服务所在机器上的 .epp 工程文件绝对路径。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待时间，默认 60 秒。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "open_edi_project",
    "arguments": {
      "project_path": "C:/Users/<user>/EDI-Workspace/projects/11/11.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import open_edi_project

open_edi_project(project_path: str, timeout_seconds: int = 60) -> dict
```

打开 `.epp` 工程。通过 gRPC 调用 EDI 服务。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数（上限 300） |

返回：
```python
{
    "success": True,
    "completed": True,
    "status": "SUCCEEDED",
    "message": "OPEN_PROJECT 成功",
    "project_path": "C:/Projects/test/test.epp",
    "details": {"project_path": "C:/Projects/test/test.epp"}
}
```

---

### `close_edi_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | EDA 服务所在机器上的 .epp 工程文件绝对路径。 |
| `need_save` | `boolean` | 否 | `false` | 关闭前是否保存工程，默认 False。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待时间，默认 60 秒。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "close_edi_project",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "need_save": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import close_edi_project

close_edi_project(project_path: str, need_save: bool = False, timeout_seconds: int = 60) -> dict
```

关闭 `.epp` 工程。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `need_save` | bool | 否 | False | 关闭前是否保存 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `list_schematic_components`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `timeout_seconds` | `integer` | 否 | `60` | 单次调用的最长等待秒数，默认 60。 |
| `summary_only` | `boolean` | 否 | `false` | True 时每项只保留标量字段（instance_name/component_type/active_state/state 以及 rotation_deg/mirrored_*），裁掉 parameters 与 position/pins（dict/list），省上下文； 需要坐标或引脚时不要用它，改用 limit 分页。 |
| `limit` | `integer` | 否 | `50` | 只返回前 N 个器件，默认 50；0 = 全部。截断时顶层 truncated=true。 |
| `offset` | `integer` | 否 | `0` | 从第几个器件开始返回，默认 0；配合 limit 翻页（顶层 total 是总数）。 例：limit=50, offset=50 取第二页。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "list_schematic_components",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "summary_only": true,
      "limit": 20,
      "offset": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import list_schematic_components

list_schematic_components(project_path: str, timeout_seconds: int = 60, summary_only: bool = False, limit: int = 50, offset: int = 0) -> dict
```

列出当前原理图上存在的所有器件及器件对应参数，参数包括器件属性和位置几何信息（电阻值、位置坐标、引脚索引和引脚相对坐标、旋转角度、水平/垂直镜像等），比本地文件读取更实时，能看到 EDI 未保存的修改和运行态（active_state/state）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |
| `summary_only` | bool | 否 | False | 每项只留标量字段（instance_name/component_type/active_state/state 及 rotation_deg/mirrored_*），裁掉 parameters 与 position/pins；需要坐标或引脚时改用 limit 分页 |
| `limit` | int | 否 | 50 | 每页条数；0 = 全部 |
| `offset` | int | 否 | 0 | 从第几个器件开始返回，配合 limit 翻页 |

返回（2026-11-30 起：列表与分页字段都在**顶层**，`details` 不再承担业务数据）：
```python
{
    "success": True,
    "status": "SUCCEEDED",
    "total": 5, "offset": 0, "limit": 50, "returned": 5, "truncated": False,
    "components": [
        {"instance_name": "R1", "component_type": "R",
         "general_type": "", "sub_type": "",
         "active_state": 0, "state": "NORMAL",
         "uuid": "...", "component_uuid": "",
         "position": {"x": 1125, "y": 412.5},
         "rotation_deg": 90,
         "mirrored_horizontal": False, "mirrored_vertical": False,
         "pins": [{"index": 0, "local_position": {"x": 0, "y": 0},
                   "position": {"x": 1125, "y": 412.5}, "uuid": "..."}],
         "parameters": {...}}
    ]
}
```

属性与几何来自同一次 `LIST_SCHEMATIC_COMPONENTS`（不再逐器件补查）。`Var` / `Sweep` / `SParameter` / `HB(XDB)` / 形状类（`EBOND_ShapeJedec`）等非图形器件本来就没有引脚，`pins` 返回 `[]` 属正常，不代表数据缺失；判断几何是否完整看 `position`。

---

### `get_schematic_component_info`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `instance_name` | `string / string[]` | 是 | — | 器件实例名（如 "R1"）或实例名列表，取自 list_schematic_components 返回。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_schematic_component_info",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "instance_name": [
        "R1",
        "R2"
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import get_schematic_component_info

get_schematic_component_info(project_path: str, instance_name: str | list[str], timeout_seconds: int = 60) -> dict
```

按实例名查询器件参数与几何（器件属性 + 位置/旋转/镜像/引脚），实时，含未保存修改和 active_state/state。支持单个名称，也支持名称列表批量查询。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `instance_name` | str \| list[str] | 是 | — | 器件实例名（如 "R1"）或实例名列表，取自 list_schematic_components 返回 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

返回（2026-11-30 起业务字段在**顶层**，`details` 不再承载）：
```python
{
    "success": True,
    "status": "SUCCEEDED",
    "component": {
        "instance_name": "R1", "component_type": "R",
        "general_type": "", "sub_type": "",
        "active_state": 0, "state": "NORMAL", "parameters": {...},
        "position": {"x": 100, "y": 200}, "rotation_deg": 0,
        "mirrored_horizontal": false, "mirrored_vertical": false, "pins": [...]
    }
}
```

传 `instance_name` 为列表时返回 `{"components": [...], "total": N}`（元素结构与 `component` 一致，结果与请求顺序一致）；**任一实例不存在则整批失败**（`message` 会指出是哪个实例）。批量没有分页，每器件约 1.2 KB，一次建议不超过 10–20 个，全量请用 `list_schematic_components` 分页。

---

### `get_components_static_params`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `component_uuids` | `string[]` | 是 | — | 器件 UUID 数组（从 get_schematic_component_info 返回的 component_uuid 获得）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

> 将示例 UUID 换成 get_schematic_component_info 返回的 component_uuid。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_components_static_params",
    "arguments": {
      "component_uuids": [
        "11111111-1111-4111-8111-111111111111"
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import get_components_static_params

get_components_static_params(
    component_uuids: list[str],
    timeout_seconds: int = 60,
) -> dict
```

查询器件的重量、尺寸、封装、所属厂商、成本等。传入参数 `component_uuids` 从 `get_schematic_component_info` 接口返回的 `component_uuid` 获得，内部转成 `original_uuids` 后转发到 `POST /api/v1/components/static-params/`，返回上游完整响应（code/message/data）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `component_uuids` | list | 是 | — | 器件 UUID 数组（从 get_schematic_component_info 返回的 component_uuid 获得） |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

返回（gRPC 统一结构，业务字段在 `details` 中）：

```python
{
    "success": True,
    "status": "SUCCEEDED",
    "details": {
        "code": 200,
        "message": "器件固有参数获取成功",
        "data": [{"模型id": "...", "重量": "", "尺寸": "...", "封装": "", "所属厂商": "...", "成本": ""}, ...]
    }
}
```

`data` 与请求 UUID 顺序一一对应，未命中的 UUID 保留为 `null`。

---

### `batch_query_component_rf_params`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_name_list` | `string[]` | 是 | — | 器件型号字符串数组（如 "MAAD_008866"，非空，每个元素非空字符串，顺序和重复项保留）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "batch_query_component_rf_params",
    "arguments": {
      "model_name_list": [
        "MAAD_008866"
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import batch_query_component_rf_params

batch_query_component_rf_params(
    model_name_list: list[str],
    timeout_seconds: int = 60,
) -> dict
```

按器件型号字符串列表批量查询模型的频率、增益、回波损耗、抑制、P-1、Psat、隔离、插损、衰减等信息，返回对齐到输入顺序的结果。器件型号串数组（如 HGC259、NC10424C_812），来源二选一：① 选型阶段 `search_public_models` / `search_personal_models` 返回的 `model_name`；② 工程内已有的性能器件 `list_schematic_components` 返回的 `component_type`，仅当该器件 `component_uuid` 非空。内置/仿真器件（TermG、P_nToneG、SParameter、Var、Sweep、XDB、Out）的 `component_type` 是类型名不是型号，传入后只会进 missing，不要用它们。只接受型号串，不接受 UUID（按 UUID 查固有参数用 `get_components_static_params`）。不需要打开工程，也不需要 `project_path`。gRPC 服务将请求转发到 `POST /api/v1/models/manage/batch_query_component/`。

下游模型服务只返回命中的型号且不保序。本工具会将返回的 `data` 按输入 `model_name_list` 顺序对齐：未命中的型号补 `null` 占位，并在 `missing` 中列出未命中的型号。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `model_name_list` | list | 是 | — | 器件型号字符串数组（如 `"MAAD_008866"`），顺序和重复项保留 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

返回（gRPC 统一结构，业务字段在 `details` 中）：

```python
{
    "success": True,
    "status": "SUCCEEDED",
    "details": {
        "code": 200,
        "message": "器件批量查询成功",
        "data": [
            {"model": "MAAD_008866", "manufacturer": "MACOM", "type": "...", "specs": "...", "description": "..."},
            null
        ],
        "missing": ["未命中的型号"]
    }
}
```

`data` 与输入 `model_name_list` 顺序一一对应，未命中项为 `null`；`missing` 列出未命中的型号。

---

### `get_project_summary`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `include_latest_result` | `boolean` | 否 | `true` | 是否包含最近仿真结果信息（False 时 latest_result 为 null）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_project_summary",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "include_latest_result": true
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import get_project_summary

get_project_summary(
    project_path: str,
    include_latest_result: bool = True,
) -> dict
```

获取 `.epp` 工程概览（元数据、原理图文件路径、最近结果）。不再解析原理图（components/simulation 已移除）。

字段语义：
- `project.name` 取自工程内嵌元数据（`project/metadata.ep`），可能与磁盘目录名不同；拼路径/定位目录用 `project.project_dir_name`。元数据缺失时所有字段为空串并附 warning。
- `latest_result`：未查询（`include_latest_result=false`）为 `null`；查询了但没有 `.raw` 为 `{"path": "", "exists": false, "size": 0}`；文件 0 字节时 `exists=false` 并附 warning。选择顺序为 `history/*.raw` 优先，其次工程内其他 `.raw`，排除 `model/` 目录与隐藏文件。
- `warnings` 为结构化列表，每项 `{"code", "message", "path"?}`；`code` 取值：`METADATA_MISSING`、`NO_SCHEMATIC`、`RESULT_EMPTY`（带 `path`）。`success=true` 也可能带 warning。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `include_latest_result` | bool | 否 | True | 是否包含最近仿真结果（false 时为 `null`） |

返回：
```python
{
    "success": True,
    "project": {"project_id": "...", "name": "demo", "project_dir_name": "demo", "author": ""},
    "schematics": {"total": 1, "paths": ["D:/.../schematics/main/schematic.ep"]},
    "latest_result": {"path": "D:/.../result.raw", "exists": True, "size": 2048},
    "warnings": []
}
```

---

### `analyze_variables`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "analyze_variables",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.project_manage import analyze_variables

analyze_variables(project_path: str) -> dict
```

分析工程中的 Var 变量定义、其他元件对变量的引用、Sweep 扫描配置。

引用判定：变量名作为**标识符出现在任意参数表达式**里即算引用（如 `P[1]=polar(dbmtow(Pwr_IN),0)`、`Bits=itob(int(X1))`），不限于 `Freq[1]` 这类字段；引号内字面量（如 `Bits="000000"`）不算引用。变量的状态取器件级 `active_state`/`state`，参数内恒为 `Disable` 的 `Status` 不再返回。

返回：
```python
{
    "variables": [{"name": "Var1", "parameter": "Pwr_IN", "initial": "-30",
                   "min": "", "max": "", "tunable": False,
                   "active_state": 0, "state": "NORMAL"}],
    "references": [{"variable": "Pwr_IN", "component": "PORT1",
                    "component_type": "P_nToneG", "parameter": "P[1]"}],
    "sweeps": [{"sweep": "Sweep1", "variable": "Freq", "start": "8", "stop": "12",
                "step": "0.1", "targets": ["SP1"]}]
}
```

---

## 仿真（5 个）


### `start_simulation_async`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | EDA 服务所在机器上的 .epp 工程文件绝对路径。 |
| `log_source` | `string` | 否 | `"mcp_client"` | 调用方日志标识。 |
| `timeout_seconds` | `integer` | 否 | `600` | 最长等待秒数，默认 600。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "start_simulation_async",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "log_source": "postman"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation import start_simulation_async

start_simulation_async(project_path: str, log_source: str = "mcp_client", timeout_seconds: int = 600) -> dict
```

**异步启动**仿真，立即返回 `task_id`。通过以下工具查询进度和结果。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `log_source` | str | 否 | "mcp_client" | 日志来源标识 |
| `timeout_seconds` | int | 否 | 600 | 后台任务最长等待秒数 |

返回：
```python
{
    "success": True,
    "task_id": "a1b2c3d4...",
    "client_uuid": "e5f6...",
    "status": "QUEUED",
    "message": "仿真任务已创建"
}
```

---

### `get_simulation_async_status`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | 异步仿真任务 ID（由异步启动接口返回）。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。 短仿真可以用它一次拿到终态；长仿真仍应轮询。 |
| `log_mode` | `string` | 否 | `"full"` | full 返回累计日志（默认），none 仅查状态，tail 返回最后 2000 个字符， delta 从游标读取最多 16000 个字符。只查进度推荐 none。；可选 `"full"`、`"none"`、`"tail"`、`"delta"` |
| `log_cursor` | `string / null` | 否 | `null` | delta 模式下沿用上一次响应的 next_log_cursor。首次读取省略该参数。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_simulation_async_status",
    "arguments": {
      "task_id": "<task_id>",
      "log_mode": "none"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation import get_simulation_async_status

get_simulation_async_status(task_id: str, wait_seconds: int = 0, *,
                            log_mode: str = "full", log_cursor: str | None = None) -> dict
```

查询异步仿真任务状态和已实时接收的 `ads_output` 日志。运行中即可查询。
`success` 反映仿真业务结果（与 `get_simulation_async_result` 一致）：运行中为 true；终态时等于 `task_success`（结果未知如 TIMEOUT 时为 false）。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | str | 是 | `start_simulation_async` 返回的 task_id |
| `wait_seconds` | int | 否 | 等待终态的上限（秒），默认 0 立即返回，限制在 0–120 秒 |
| `log_mode` | str | 否 | `full` 返回累计日志（默认），`none` 只查状态，`tail` 返回最后 2000 个字符，`delta` 每次读取最多 16000 个字符 |
| `log_cursor` | str | 否 | `delta` 模式沿用同一任务上次响应的 `next_log_cursor`；首次请求省略 |

只查进度时传 `log_mode="none"`，此时 `ads_output` 为空字符串。持续读取日志时传 `log_mode="delta"`，把响应中的 `next_log_cursor` 原样传入下一次请求。`log_has_more=true` 表示当前还有日志可读。EDI 的终态日志替换了此前的内容时，响应会将 `log_reset` 设为 `true`，客户端须用本页重新开始收集。完整日志可用 `get_simulation_async_result` 获取。

返回：
```python
{
    "success": True,
    "completed": False,
    "task_id": "a1b2...",
    "status": "RUNNING",
    "ads_output": "Parsing netlist...\n",
    "log_complete": False,
    "project_path": "C:/Projects/test/test.epp",
    "result_path": "",
    "started_at": 1750000000.0
}
```

---

### `get_simulation_async_result`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | 异步仿真任务 ID（由异步启动接口返回）。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_simulation_async_result",
    "arguments": {
      "task_id": "<EDI 仿真 task_id>"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation import get_simulation_async_result

get_simulation_async_result(task_id: str) -> dict
```

获取仿真最终结果。运行中返回当前部分日志，完成后返回完整 `ads_output`。
`success` 反映仿真业务结果：SUCCEEDED 为 true；FAILED/TIMEOUT/断连 为 false（权威细粒度信号看 `task_success` / `outcome_known`）。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | str | 是 | `start_simulation_async` 返回的 task_id |

运行中返回：
```python
{"success": True, "completed": False, "status": "RUNNING", "ads_output": "..."}
```

完成后返回（成功）：
```python
{
    "success": True, "completed": True,
    "status": "SUCCEEDED",
    "project_path": "...",
    "result_path": ".../history/result.raw",
    "ads_output": "完整日志...",
    "log_complete": True
}
```

完成但失败 / 超时 / 断连时 `success` 为 `false`：`FAILED` → `task_success=false, outcome_known=true`；`TIMEOUT`/`STREAM_DISCONNECTED` → `task_success=null, outcome_known=false`。

超时或断连时，状态和结果接口会透传 `retryable=false` 与 `next_actions`，可按给出的参数检查 EDI 连通性和相关 MCP 日志。任务已过期或服务重启时，`TASK_NOT_FOUND` 返回已知任务的查询入口。

---

### `simulate_netlist`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `netlist_path` | `string` | 是 | — | 网表文件路径（如 C:/test/netlist.log）。 |
| `timeout_seconds` | `integer` | 否 | `600` | 最长等待秒数，默认 600。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "simulate_netlist",
    "arguments": {
      "netlist_path": "D:/MCP-Sandbox/edi/demo/netlist.log"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation import simulate_netlist

simulate_netlist(netlist_path: str, timeout_seconds: int = 600) -> dict
```

仿真指定网表文件，返回 RAW 结果和仿真器输出日志。服务端自动复制网表→仿真→归档→清理。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `netlist_path` | str | 是 | — | 网表文件路径（必须已存在） |
| `timeout_seconds` | int | 否 | 600 | 最长等待秒数 |

返回：
```python
{
    "success": True,
    "status": "SUCCEEDED",
    "result_path": "C:/test/history/result.raw",
    "ads_output": "ADS simulator output...",
    "details": {"netlist_path": "C:/test/netlist.log"}
}
```

---

### `list_eda_tasks`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `status` | `string` | 否 | `""` | 按状态过滤，为空返回全部。 可选：QUEUED / QUEUE_TIMEOUT / ACCEPTED / RUNNING / SUCCEEDED / FAILED / TIMEOUT / STREAM_DISCONNECTED / REJECTED / PROTOCOL_MISMATCH / GRPC_UNAVAILABLE。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "list_eda_tasks",
    "arguments": {
      "status": "RUNNING"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation import list_eda_tasks

list_eda_tasks(status: str = "") -> dict
```

列出当前 MCP 进程中已提交的异步仿真任务。可按状态过滤。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `status` | str | 否 | "" | 按状态过滤：QUEUED / RUNNING / SUCCEEDED / FAILED / TIMEOUT 等 |

返回：
```python
{"success": True, "total": 2, "tasks": [
    {"task_id": "abc123", "status": "RUNNING", "project_path": "...", ...}
]}
```

---

## 导出与分析（4 个）

### `export_project_netlist`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | EDA 服务所在机器上的 .epp 工程文件绝对路径。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待时间，默认 60 秒。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "export_project_netlist",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.design_export import export_project_netlist

export_project_netlist(project_path: str, timeout_seconds: int = 60) -> dict
```

查看/导出 `.epp` 工程的网表，返回网表文件路径。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `capture_schematic`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | EDI 服务所在机器上的 .epp 工程文件绝对路径。 |
| `output_path` | `string` | 否 | `""` | 输出图片路径，支持 PNG/JPG 等；留空则落到默认产物目录（<result_dir>/capture_schematic_<时间戳>.png）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待时间，默认 60 秒。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "capture_schematic",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.design_export import capture_schematic

capture_schematic(project_path: str, output_path: str = "", timeout_seconds: int = 60) -> dict
```

截取原理图为图片（PNG/JPG 等）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `output_path` | str | 否 | 默认产物目录 | 输出图片路径；留空落到 `<result_dir>/capture_schematic_<时间戳>.png` |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `export_schematic_components_to_csv`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `csv_path` | `string` | 否 | `""` | CSV 输出文件路径；留空则落到默认产物目录（<result_dir>/export_schematic_components_to_csv_<时间戳>.csv）。父目录必须已存在。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "export_schematic_components_to_csv",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.design_export import export_schematic_components_to_csv

export_schematic_components_to_csv(project_path: str, csv_path: str = "", timeout_seconds: int = 60) -> dict
```

将工程原理图中的有效器件信息导出为 CSV，用于器件替换和 replace_schematic_components_from_csv 接口配对使用，不单独使用。导出列为 original_model_type/name/id 与 alternative_model_type/name/id（后三列留空），供 replace_schematic_components_from_csv 后续模型替换填写。仿真控制器、端口、变量等 EXCLUDED_TYPES 不导出。csv_path 未以 .csv 结尾时服务端自动追加后缀；父目录必须已存在。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `csv_path` | str | 否 | 默认产物目录 | CSV 输出文件路径；留空落到 `<result_dir>/export_schematic_components_to_csv_<时间戳>.csv` |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `get_signal_chain`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `start_component` | `string` | 否 | `""` | 起始器件实例名，留空自动找激励源（无激励源则取第一个端口）。 |
| `max_depth` | `integer` | 否 | `40` | 最大追踪深度，默认 40（防环路死循环）。 |
| `timeout_seconds` | `integer` | 否 | `60` | gRPC 网表导出超时，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_signal_chain",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.signal_chain import get_signal_chain

get_signal_chain(project_path: str, start_component: str = "",
                 max_depth: int = 40, timeout_seconds: int = 60) -> dict
```

追踪工程原理图的信号链路（节点接力算法，从源到负载）。读取网表，按「节点↔器件交替接力」追踪信号流方向。v1 只返回链路结构（器件序列/角色/分支数），不含增益/插损等规格。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `start_component` | str | 否 | "" | 起始器件实例名，留空自动找激励源（无激励源则取第一个端口） |
| `max_depth` | int | 否 | 40 | 最大追踪深度（防环路死循环） |
| `timeout_seconds` | int | 否 | 60 | gRPC 网表导出超时 |

返回：
```python
{
    "success": True,
    "start": "PORT1",
    "chain": [
        {"instance": "PORT1", "type": "Port", "role": "source", "model": ""},
        {"instance": "NC10355C_29311", "type": "AmplifierDevice", "role": "device", "model": "NC10355C_2931"},
        {"instance": "TermG2", "type": "Port", "role": "load", "model": ""},
    ],
    "branch_count": 0,
    "truncated": False,
    "warning": "",
    "skipped_lines": 8,
}
```

---

## 模型库 / 原理图库（6 个）

### `replace_schematic_components_from_csv`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | EDA 服务所在机器上的 .epp 工程文件绝对路径。 |
| `input_csv_path` | `string` | 是 | — | 模型替换 CSV 文件绝对路径（输入，读取此 CSV）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待时间，默认 60 秒。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "replace_schematic_components_from_csv",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "input_csv_path": "D:/MCP-Sandbox/edi/model-replacements.csv"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.model_replace import replace_schematic_components_from_csv

replace_schematic_components_from_csv(project_path: str, input_csv_path: str, timeout_seconds: int = 60) -> dict
```

按 CSV 批量替换元件模型。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `input_csv_path` | str | 是 | — | 输入 CSV 文件的绝对路径 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `get_model_category_params`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |
| `categories_only` | `boolean` | 否 | `true` | 默认 True——每个子类只保留标量字段（子类id/子类名称/总类id/总类名称）， 裁掉容器字段（参数列表，约 42KB 大头）。需要完整参数列表时显式传 False。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_model_category_params",
    "arguments": {
      "categories_only": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.model_library import get_model_category_params

get_model_category_params(timeout_seconds: int = 60, categories_only: bool = True) -> dict
```

获取模型库子类。默认仅返回子类和总类的 ID 与名称，传 `categories_only=False` 获取完整参数定义。可直接调用，无需打开工程。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |
| `categories_only` | bool | 否 | True | 是否仅返回分类字段 |

---

### `search_public_models`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sub_type` | `string` | 是 | — | 模型子类 ID（非空字符串，如 "61"）。 |
| `filters` | `object[]` | 否 | — | 过滤条件数组。每个元素为 {"key": "<参数id>", "min": 数值, "max": 数值}，key 取 get_model_category_params 返回的参数 id（如增益的 id 是 "gain"），min/max 二选一或都用（闭区间，单位见参数定义）。 示例：筛选增益≥20dB → [{"key": "gain", "min": 20}]； 叠加频段 → [{"key": "gain", "min": 20}, {"key": "min_freq", "min": 27000}] |
| `filters[].key` | `string / null` | 否 | `null` | 参数 id（get_model_category_params 返回，如 gain / min_freq） |
| `filters[].min` | `number / null` | 否 | `null` | 下限（闭区间，含边界；与 max 二选一或都用） |
| `filters[].max` | `number / null` | 否 | `null` | 上限（闭区间，含边界） |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |
| `limit` | `integer` | 否 | `50` | 只返回前 N 条结果，默认 50；0 = 不限制（可能数百条 / MB 级响应）。截断时 details.truncated=true，details.count 为命中总数。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "search_public_models",
    "arguments": {
      "sub_type": "62",
      "filters": [
        {
          "key": "gain",
          "min": 20
        }
      ],
      "limit": 10
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.model_library import search_public_models

search_public_models(sub_type: str, filters: list | None = None, timeout_seconds: int = 60, limit: int = 50) -> dict
```

按子类查询公共模型库。`filters` 每项使用 `key` 和 `min`、`max` 中的至少一个。`key` 取自 `get_model_category_params(categories_only=False)` 返回的参数 ID。截断时 `details.truncated=true`，`details.count` 为命中总数。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sub_type` | str | 是 | — | 模型子类 ID（如 "61"） |
| `filters` | list | 否 | None | 过滤条件，例如 `[{"key": "gain", "min": 20}]` |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |
| `limit` | int | 否 | 50 | 最多返回的结果数，0 表示不限 |

---

### `search_personal_models`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sub_type` | `string` | 是 | — | 模型子类 ID（非空字符串，如 "61"）。 |
| `filters` | `object[]` | 否 | — | 过滤条件数组。每个元素为 {"key": "<参数id>", "min": 数值, "max": 数值}，key 取 get_model_category_params 返回的参数 id（如增益的 id 是 "gain"），min/max 二选一或都用（闭区间，单位见参数定义）。 示例：筛选增益≥20dB → [{"key": "gain", "min": 20}]； 叠加频段 → [{"key": "gain", "min": 20}, {"key": "min_freq", "min": 27000}] |
| `filters[].key` | `string / null` | 否 | `null` | 参数 id（get_model_category_params 返回，如 gain / min_freq） |
| `filters[].min` | `number / null` | 否 | `null` | 下限（闭区间，含边界；与 max 二选一或都用） |
| `filters[].max` | `number / null` | 否 | `null` | 上限（闭区间，含边界） |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |
| `limit` | `integer` | 否 | `50` | 只返回前 N 条结果，默认 50；0 = 不限制（可能数百条 / MB 级响应）。截断时 details.truncated=true，details.count 为命中总数。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "search_personal_models",
    "arguments": {
      "sub_type": "62",
      "limit": 5
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.model_library import search_personal_models

search_personal_models(sub_type: str, filters: list | None = None, timeout_seconds: int = 60, limit: int = 50) -> dict
```

按子类查询个人模型库。参数与返回结构同 `search_public_models`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sub_type` | str | 是 | — | 模型子类 ID（如 "61"） |
| `filters` | list | 否 | None | 过滤条件，格式同公共模型查询 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |
| `limit` | int | 否 | 50 | 最多返回的结果数，0 表示不限 |

---

### `add_performance_component`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `component_uuid` | `string` | 是 | — | 性能模型 UUID（非空字符串，从 get_current_workspace_summary 返回获取）。 |
| `position` | `object` | 是 | — | 原理图场景坐标（不是毫米、不是截图像素）。 |
| `position.x` | `number / null` | 否 | `null` | X 坐标（数值，场景值） |
| `position.y` | `number / null` | 否 | `null` | Y 坐标（数值，场景值） |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

> 将示例 UUID 换成当前工作区摘要中的性能模型 UUID。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "add_performance_component",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "component_uuid": "11111111-1111-4111-8111-111111111111",
      "position": {
        "x": 200,
        "y": 100
      }
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.model_library import add_performance_component

add_performance_component(project_path: str, component_uuid: str, position: dict, timeout_seconds: int = 120) -> dict
```

按指定坐标新增性能模型器件，只放置器件，不修改器件属性。`component_uuid` 必须是 `get_current_workspace_summary` 接口返回的性能模型的 uuid，坐标会吸附到网格。只放置器件、不修改器件属性，不自动下载模型、不设置参数、不避让重叠、不返回实例名。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `component_uuid` | str | 是 | — | 性能模型 UUID（从 get_current_workspace_summary 返回获取） |
| `position` | dict | 是 | — | 场景坐标 `{"x": .., "y": ..}` |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

---

### `design_schematic_topology`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `requirement` | `string` | 是 | — | 自然语言需求描述（非空字符串）。 |
| `project_name` | `string` | 否 | `""` | 可选的工程名（不传则由服务端按需求自动命名）。 |
| `timeout_seconds` | `integer` | 否 | `600` | 最长等待秒数，默认 600（含拓扑生成 + 下载 + 模型库扫描）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "design_schematic_topology",
    "arguments": {
      "requirement": "设计一个 Ka 波段八通道 TR 组件的收发链路"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.model_library import design_schematic_topology

design_schematic_topology(requirement: str, project_name: str = "", timeout_seconds: int = 600) -> dict
```

按自然语言需求设计电路拓扑（收发组件、滤波器、天线等），在当前工作区新建并打开工程。
生成后建议核对工程是否与需求一致：比对 `details.component_count` / `schematic_id`，或读工程目录里的 `拓扑描述.txt`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `requirement` | str | 是 | — | 自然语言需求（非空） |
| `project_name` | str | 否 | "" | 工程名，留空由服务端按需求命名 |
| `timeout_seconds` | int | 否 | 600 | 最长等待秒数，涵盖拓扑生成、下载和模型库扫描 |

返回（gRPC 统一结构，业务字段在 `details` 中）：

```python
{"success": True, "status": "SUCCEEDED", "task_success": True, "message": "在线链路工程已打开",
 "details": {"component_count": 198, "net_segment_count": 228,
             "project_name": "KuKa波段双频TR组件_理想",
             "schematic_id": "f5289ae1-e330-4a70-be09-5f97e3b8c50a", "status": "SUCCESS"}}
```

⚠️ 已知口径：① `details.project_name` 回**基名**——同名工程第二次调用时真实目录会变成 `..._2`（只有 `project_path` 是准的）；② 每次调用都**新建工程目录**，无「复用已有工程」选项。

---

## 建模（7 个）

全部走 `EventType.MODELING = 70`，payload 里 `action` 区分动作（capabilities / get / input_spec / run / status / cancel）。
`run` 是长任务（默认 3600s、上限 86400s），在服务端后台线程里跑，不占调用方的请求。

> 四条真机实测约定（2026-11-27，EDI 2020）：
> 1. 事件 status 是 `ResultStatus.Name()` 的全名（`RESULT_STATUS_RUNNING` / `..._SUCCESS` / `..._FAILED`），不是裸 `RUNNING`；
> 2. EDI 的 job 按 `client_uuid` 隔离 —— `status` / `cancel` 都必须用**发起 run 的那个 client_uuid**。实测：换新 uuid 查 status，运行中/已完成都回 `modeling job not found`；换新 uuid 发 cancel 会静默失效（任务照跑完）。所以提交时把 `task_id → client_uuid` 落盘到 `%LOCALAPPDATA%\edi-mcp\modeling_jobs.json`（最多 200 条），服务重启后仍能接回 job；
> 3. 成功判据 = 终态事件 SUCCESS **且** payload `state == "success"`；终态 payload 还带 `progress` / `log`（`#progress`、`#fitness` 行）/ `error`（拟合误差）/ `model_json`；
> 4. 同一个 `client_uuid` 只允许**一个** FetchEvent 消费流 —— run 的流开着时再为 cancel 建第二个流会收不到任何事件（实测卡满 30s 报 `DEADLINE_EXCEEDED`，而取消其实已生效）。所以 cancel 只发 `PerformAction`，结果由 run 的终态事件带回。

### `modeling_capabilities`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `include_parameter_schema` | `boolean` | 否 | `false` | 是否返回 parameter_schema（按总类名的属性/单位表），默认 False。 |
| `general_type` | `integer / null` | 否 | `null` | 只看某个总类（如 29）；只影响 sub_type_map/schema 的裁剪，不影响都返回的 actions。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_capabilities",
    "arguments": {
      "general_type": 29,
      "include_parameter_schema": true
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.modeling import modeling_capabilities

modeling_capabilities(include_parameter_schema: bool = False, general_type: int | None = None) -> dict
```

发现建模能力：器件总类/子类、模型类型（fitting / parametric）、参数 schema。默认**不返回** `parameter_schema`——原始返回 171KB，其中 schema 占 67KB。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `include_parameter_schema` | bool | 否 | False | 是否返回 `parameter_schema`（按总类名的属性/单位表） |
| `general_type` | int | 否 | — | 只看某一总类（同时把 schema 裁到该类） |

返回（实测 29/62）：

```python
{"success": True, "details": {
  "actions": ["capabilities", "get", "input_spec", "run", "status", "cancel"],
  "model_types": ["fitting", "parametric"],
  "general_type_map": {"29": "放大器(低噪声放大器)", "3": "数控衰减器", ...},
  "sub_type_map": {"62": {"name": "低噪声放大器", "general_type": 29}, ...},
  "sub_types_by_general": {"29": ["62", "124"]},
  "category_count": 30, "parameter_schema_omitted": True,
  "parameter_schema_hint": "要参数结构请再调一次 ..."}}
```

⚠️ `capabilities` 里登记的子类（如 124 理想放大器）不代表当前 EDI 构建真的能建：实测对 124 调 `get`/`input_spec`/`run` 一律 `invalid model category/subtype`。

### `modeling_get`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `general_type` | `integer` | 是 | — | 器件总类 ID（来自 modeling_capabilities，如 29=放大器）。 |
| `sub_type` | `integer` | 是 | — | 器件子类 ID（如 62=低噪声放大器）。 |
| `model_type` | `string` | 否 | `"fitting"` | fitting 或 parametric，默认 fitting。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_get",
    "arguments": {
      "general_type": 29,
      "sub_type": 62,
      "model_type": "fitting"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
modeling_get(general_type: int, sub_type: int, model_type: str = "fitting") -> dict
```

查器件型号的建模属性：`default_symbol_uuid`、`parameters`（每项 `Name` / `Unit` / `OptionalUnits` / `Value`）、`is_ideal_model`。
实测参数形如 `{"min_freq": {"Name": "最小工作频率", "Unit": "GHz", "Value": ""}, ...}`。

### `modeling_get_input_spec`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `general_type` | `integer` | 是 | — | 器件总类 ID。 |
| `sub_type` | `integer` | 是 | — | 器件子类 ID。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_get_input_spec",
    "arguments": {
      "general_type": 29,
      "sub_type": 62
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
modeling_get_input_spec(general_type: int, sub_type: int) -> dict
```

查"要准备哪些数据文件"：`available_data`（数据键 / 格式 / 是否必填 / 模板 / `json_path`）、`constraints`（11 条）、`modeling_config_templates`（linear / nonlinear 两份）、`run_fields`。
实测 29/62 → `S-Param`(.sNp)、`P1dB`(.csv)、`NF`(.csv) 三项全必填；总类 44 的 `S-Param` / `IMT` 必须用 `Files` 对象。

### `modeling_run`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_type` | `string` | 是 | — | fitting（拟合，必须给 modeling_config）或 parametric；按 modeling_get 的结果填。 |
| `library_path` | `string` | 是 | — | 目标模型库的绝对目录（必须已存在，如 .../libraries/local/Example.V.1.0.lib）。 |
| `name` | `string` | 是 | — | 模型名（字母开头，只含字母/数字/下划线；不能与库中同名同版本重复）。 |
| `version` | `string` | 是 | — | 版本号，如 "1.0.0"。 |
| `general_type` | `integer` | 是 | — | 器件总类 ID。 |
| `sub_type` | `integer` | 是 | — | 器件子类 ID（必须属于该总类）。 |
| `modeling_config` | `object / null` | 否 | `null` | 拟合配置，形如 {"Type": "nonlinear", "Algorithm": {"name": "IAPEO", "pop-size": 5, "max-iter": 10, "num-process": 1}, "Datas": [{"ID": "product0", "productName": "批次1", "S-Param": ["C:/.../x.s2p"], "P1dB": ["C:/.../x.csv"], "NF": ["C:/.../x.csv"], "Temp": [25], "Bits": [], "Power": []}]}。 fitting 必填；参数化/理想件可省略。 |
| `symbol_uuid` | `string` | 否 | `""` | 图标 UUID，省略时 EDI 用 default_symbol_uuid。 |
| `parameters` | `object / null` | 否 | `null` | 模型属性值，形如 {"min_freq": {"Value": "1", "Unit": "GHz"}, ...}。 |
| `snp_networks` | `object[] / null` | 否 | `null` | 仅参数化支持的可选 SNP 子网络列表。 |
| `timeout_seconds` | `integer` | 否 | `3600` | 建模最长秒数（1-86400），默认 3600。 |
| `project_name` | `string` | 否 | `""` | 可选的工程名（可以为空）。 |

**请求体示例**

> 先用 modeling_get_input_spec 核对实际型号需要的数据与算法配置，并确认目标库已存在。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_run",
    "arguments": {
      "model_type": "fitting",
      "library_path": "D:/MCP-Sandbox/eda-models/Postman.V.1.0.lib",
      "name": "PostmanLna",
      "version": "1.0.0",
      "general_type": 29,
      "sub_type": 62,
      "modeling_config": {
        "Type": "nonlinear",
        "Algorithm": {
          "name": "IAPEO",
          "pop-size": 5,
          "max-iter": 10,
          "num-process": 1
        },
        "Datas": [
          {
            "ID": "product0",
            "productName": "LNA demo",
            "S-Param": [
              "D:/MCP-Sandbox/measurements/lna.s2p"
            ],
            "P1dB": [
              "D:/MCP-Sandbox/measurements/lna_p1db.csv"
            ],
            "NF": [
              "D:/MCP-Sandbox/measurements/lna_nf.csv"
            ],
            "Temp": [
              25
            ],
            "Bits": [],
            "Power": []
          }
        ]
      }
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
提交建模任务（异步），立即返回 task_id，用 modeling_status 查进度、modeling_cancel 取消。

    用法："把这些测量数据拟合成 LNA 模型"、"建模，超时 1 小时"

    防抖（30s 窗口）：同一请求（model_type/library_path/name/version/general_type/sub_type/
    modeling_config/symbol_uuid/parameters/snp_networks 全一致）在「排队/运行中」时一律复用原
    task_id；「已成功」的只在提交后 30s 内复用（挡超时重发与连点），超过 30s 再提按新任务处理。
    命中防抖时返回 deduplicated=true，不会跑第二次拟合。已 FAILED / CANCELLED 的允许重新提交。

    建模第四步：把 modeling_get 拿到的 symbol_uuid/parameters、modeling_get_input_spec 要求的
    modeling_config（Type/Algorithm/Datas[]，Datas 每项带 S-Param/P1dB/NF 等文件绝对路径）填进来。
    成功后 modeling_status 返回 component_path / component_uuid / model_json 和拟合误差 `fitness_error`。

    Args:
        model_type: fitting（拟合，必须给 modeling_config）或 parametric；按 modeling_get 的结果填。
        library_path: 目标模型库的绝对目录（必须已存在，如 .../libraries/local/Example.V.1.0.lib）。
        name: 模型名（字母开头，只含字母/数字/下划线；不能与库中同名同版本重复）。
        version: 版本号，如 "1.0.0"。
        general_type: 器件总类 ID。
        sub_type: 器件子类 ID（必须属于该总类）。
        modeling_config: 拟合配置，形如 {"Type": "nonlinear", "Algorithm": {"name": "IAPEO",
            "pop-size": 5, "max-iter": 10, "num-process": 1}, "Datas": [{"ID": "product0",
            "productName": "批次1", "S-Param": ["C:/.../x.s2p"], "P1dB": ["C:/.../x.csv"],
            "NF": ["C:/.../x.csv"], "Temp": [25], "Bits": [], "Power": []}]}。
            fitting 必填；参数化/理想件可省略。
        symbol_uuid: 图标 UUID，省略时 EDI 用 default_symbol_uuid。
        parameters: 模型属性值，形如 {"min_freq": {"Value": "1", "Unit": "GHz"}, ...}。
        snp_networks: 仅参数化支持的可选 SNP 子网络列表。
        timeout_seconds: 建模最长秒数（1-86400），默认 3600。
        project_name: 可选的工程名（可以为空）。

    Returns:
        {"success": True, "task_id": "abc123...", "status": "QUEUED", "hint": "poll",
         "deduplicated": False}
        命中防抖时：{"success": True, "deduplicated": True, "task_id": "<原 task_id>",
                    "status": "RUNNING", "hint": "poll"}

    示例（官方案例数据，1 批次 3 温度 LNA 拟合）：

        modeling_run(
            model_type="fitting",
            library_path="D:/EDI/data/EDI-Workspace/data/libraries/local/Example.V.1.0.lib",
            name="LNA_Fit_1", version="1.0.0", general_type=29, sub_type=62,
            parameters={"min_freq": {"Value": "0.5", "Unit": "GHz"},
                        "max_freq": {"Value": "18", "Unit": "GHz"}},
            modeling_config={
                "Type": "nonlinear",
                "Algorithm": {"name": "IAPEO", "pop-size": 5, "max-iter": 10, "num-process": 1},
                "Datas": [{"ID": "ID01", "productName": "批次1",
                           "S-Param": ["D:/.../ID01_Temp25.s2p"],
                           "P1dB": ["D:/.../ID01_Temp25_P1dB.csv"],
                           "NF": ["D:/.../ID01_Temp25_NF.csv"],
                           "Temp": [25], "Bits": [], "Power": []}]})
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
modeling_run(model_type: str, library_path: str, name: str, version: str,
             general_type: int, sub_type: int,
             modeling_config: dict | None = None, symbol_uuid: str = "",
             parameters: dict | None = None, snp_networks: list | None = None,
             timeout_seconds: int = 3600, project_name: str = "") -> dict
```

提交建模任务（异步），立即返回 `task_id`。`fitting` 必须给非空 `modeling_config`（实测缺它 EDI 直接回 `fitting requires modeling_config`）；参数化/理想件可省略。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `model_type` | str | 是 | — | `fitting` / `parametric` |
| `library_path` | str | 是 | — | 已存在的**完整**模型库绝对目录（如 `.../libraries/local/Example.V.1.0.lib`）。⚠️ 手工新建的"只放 library.ep + 空 cmp"目录会被 EDI 判 `Directory is not a library element of type library`；要建新库就整库复制一份再改名字 |
| `name` | str | 是 | — | 字母开头，只含字母/数字/下划线；不能与库中同名同版本重复 |
| `version` | str | 是 | — | 如 `1.0.0` |
| `general_type` / `sub_type` | int | 是 | — | 总类 / 子类 ID（子类必须属于该总类） |
| `modeling_config` | dict | fitting 必填 | — | `{Type, Algorithm, Datas[]}`；Datas 每项带 `S-Param` / `P1dB` / `NF` 等绝对路径 |
| `symbol_uuid` | str | 否 | `""` | 省略时用 `modeling_get` 的 `default_symbol_uuid` |
| `parameters` | dict | 否 | — | `{"min_freq": {"Value": "1", "Unit": "GHz"}}` |
| `snp_networks` | list | 否 | — | 仅参数化的可选 SNP 子网络 |
| `timeout_seconds` | int | 否 | 3600 | 1–86400 |
| `project_name` | str | 否 | "" | 可选的工程名（透传给 EDI；为空不传） |

返回：`{"success": True, "task_id": "...", "status": "QUEUED", "hint": "poll", "deduplicated": False}`

**防抖（30s 窗口）**：同一请求（`model_type` / `library_path` / `name` / `version` / `general_type` / `sub_type` / `modeling_config` / `symbol_uuid` / `parameters` / `snp_networks` 全一致，JSON 键排序后比对）在「排队中 / 运行中」时**一律复用**原 `task_id`；「已成功」的只在**提交后 30s 内**复用。命中时回 `deduplicated: true` + 原 `task_id` + `dedupe_window_seconds`，不会再往 EDI 提第二次（客户端超时重发、agent 连点都只得到一个任务和一个模型）。已 `FAILED` / `CANCELLED` 的允许重新提交——那是重试，不是重复创建。

### `modeling_status`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | modeling_run 返回的 task_id（也是 EDI 侧的 job_id）。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回；clamp 到 [0, 120]。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_status",
    "arguments": {
      "task_id": "<建模 task_id>",
      "wait_seconds": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
modeling_status(task_id: str, wait_seconds: int = 0) -> dict
```

查进度 / 结果。进度来自 EDI 中间事件（`progress` 百分比 + `#progress`/`#fitness` 日志尾部）。

返回（成功）：

```python
{"success": True, "completed": True, "status": "SUCCEEDED", "state": "success",
 "progress": 100, "component_uuid": "8400b39a-...",
 "component_path": "C:/.../Example.V.1.0.lib/cmp/8400b39a-...",
 "model_json": "C:/.../cmp/8400b39a-.../dep/LNA_Fit_1.json",
 "fitness_error": 0.119376, "log_tail": "#progress 100.0",
 "links": {"model_json": {"path": "...", "markdown_link": "[...](...)"}}}
```

运行中返回 `completed: false` + `status` / `progress` / `log_tail`；失败返回 `success: false` + `message` + `log_tail`；取消后 `status: "CANCELLED"`。
本地任务表在内存里，服务重启即丢；丢了会拿落盘索引里的 `client_uuid` 去 EDI 接回（`source: "edi+disk"`、`recovered_from: "job_index"`，运行中给 `state="running"` + 日志，已完成给完整终态含 `component_uuid` / `model_json` / `fitness_error`）；索引里也没有的 `task_id` 直接 `TASK_NOT_FOUND`，不拿新 uuid 白问一趟。

### `modeling_list_tasks`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `status` | `string` | 否 | `""` | 按状态过滤，为空返回全部。可选 QUEUED / ACCEPTED / RUNNING / SUCCEEDED / FAILED / CANCELLED / TIMEOUT / REJECTED 等。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_list_tasks",
    "arguments": {
      "status": "RUNNING"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
modeling_list_tasks(status: str = "") -> dict
```

列出本进程的建模任务（`task_id` / `status` / `progress` / `name` / `general_type` / `sub_type` / 时间戳），可按状态过滤；服务重启即清空。

### `modeling_cancel`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | modeling_run 返回的 task_id（即 EDI 侧的 job_id）。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "modeling_cancel",
    "arguments": {
      "task_id": "<建模 task_id>"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
modeling_cancel(task_id: str) -> dict
```

取消建模任务：用任务记录里 **run 的 client_uuid** 发 `action=cancel`（走独立 channel，绕过全局 `_EDA_LOCK`，否则 run 持锁期间 cancel 排不进去）。

- 已取消：`{"success": True, "completed": True, "deduplicated": False, "status": "CANCELLED", "message": "已取消（EDI 侧 modeling cancelled）"}`（run 的终态事件通常 0.1–0.5s 内到，本工具最多等 5s）；
- **返回契约**：`modeling_cancel` 的每条成功返回都带 `deduplicated`（`true` = 命中防抖/重复取消、本次没下发；`false` = 本次真下发），agent 可直接据此区分；
- **重复取消（幂等）**：任务已是 `CANCELLED` → 直接回同一终态 + `deduplicated: true`，不再下发；取消请求**30s 窗口内**已下发、终态未回 → 回 `CANCEL_REQUESTED` + `deduplicated: true`，不重复下发；超过 30s 仍在跑（上次取消可能丢了）才允许再发一次；
- 5s 内没等到终态：`{"status": "CANCEL_REQUESTED", "hint": "poll"}`，继续用 `modeling_status` 跟；
- 任务已结束：`TASK_ALREADY_FINISHED`；取消晚了一步（提交时任务已收尾）：`MODELING_CANCEL_TOO_LATE`；本地无此任务：`TASK_NOT_FOUND`（取消需要本地记录的 client_uuid）；EDI 拒绝：`MODELING_CANCEL_FAILED`。

⚠️ 历史坑：早先版本用新 uuid 发 cancel，EDI 回 `modeling job not found` 却返回 `success: true`，任务照常跑完并生成了模型 —— 已是"假成功"，别再用那种写法。

---

## 软 IP（1 个）

### `design_chip`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `description` | `string` | 是 | — | 模型设计需求（非空字符串），写清电路类型（带通/低通滤波器、天线、负载…）与指标（中心频率、相对带宽、截止频率）。 |
| `save_path` | `string` | 否 | `""` | 目标文件完整路径（如 D:/soft-ip/PCB.aedt）；留空则落到默认产物目录（<result_dir>/design_chip_<时间戳>.aedt）。 |
| `freq` | `number / null` | 否 | `null` | 可选中心频率（大于 0 的有限数值，按 GHz 理解）；未提供时服务端按该软 IP 插值范围中点补齐。 |
| `bandwidth` | `number / null` | 否 | `null` | 可选相对带宽，单位 %（如 5 = 5%）；未提供时同上。注意：部分软 IP 该参数必填（不给会 FAILED「缺少相对带宽」）；超出有效范围也会 FAILED。 |
| `timeout_seconds` | `integer` | 否 | `600` | 最长等待秒数，默认 600。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "design_chip",
    "arguments": {
      "description": "2阶PCB带通",
      "save_path": "C:/Users/<user>/edi_tmp/chip.aedt",
      "freq": 16.675535
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.soft_ip import design_chip

design_chip(description: str, save_path: str = "", freq: float | None = None,
            bandwidth: float | None = None, timeout_seconds: int = 600) -> dict
```

按用户输入的指标设计芯片电路（天线、滤波器、负载等），生成对应的 AEDT 模型文件，落到 `save_path` 指定路径。阶数/拓扑/指标由所选模型自身决定，本工具不校验指标、也不回模型名。描述写不中 → `FAILED`「指定分类下未找到该描述的模型」。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `description` | str | 是 | — | 模型设计需求（非空）：电路类型（带通/低通滤波器、天线、负载…）+ 指标 |
| `save_path` | str | 否 | 默认产物目录 | 目标文件完整路径（如 `D:/soft-ip/PCB.aedt`）；留空落到 `<result_dir>/design_chip_<时间戳>.aedt` |
| `freq` | float | 否 | None | 可选中心频率（>0，GHz）；未提供时服务端按该软 IP 插值范围中点补齐 |
| `bandwidth` | float | 否 | None | 可选**相对带宽，单位 %**（5 = 5%）；未提供时同上。⚠️ 部分软 IP **必填**（不给 → `FAILED`「缺少相对带宽（bandwidth,单位:%）」）；超出有效范围（实测带通模板 **[1.2267, 6.27922]%，与 freq 无关**：20/25/30 GHz 同区间）也会 `FAILED` |
| `timeout_seconds` | int | 否 | 600 | 最长等待秒数 |

返回（gRPC 统一结构）：`{"success": true, "status": "SUCCEEDED", "details": {"description": "...", "freq": 20, "bandwidth": 6, "save_path": "D:/soft-ip/BPF_20G.aedt", "status": "MODEL_DESIGN_COMPLETED"}}`。

⚠️ **产物路径读 `details.save_path`**（`result_path` 恒为空串）；`details` 只回 `description/freq/bandwidth/save_path/status`。

---

## 工作区（4 个）

### `create_workspace`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `path` | `string` | 是 | — | 工作区目录绝对路径（非空字符串，不是 .epp 文件）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "create_workspace",
    "arguments": {
      "path": "D:/MCP-Sandbox/edi-workspace"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.workspace_ops import create_workspace

create_workspace(path: str, timeout_seconds: int = 60) -> dict
```

创建一个新的工作区，不自动切换。路径无效、已有合法工作区或目标目录非空时失败。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `path` | str | 是 | — | 工作区目录绝对路径 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `switch_workspace`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `path` | `string` | 是 | — | 工作区目录绝对路径（非空字符串）。 |
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "switch_workspace",
    "arguments": {
      "path": "D:/MCP-Sandbox/edi-workspace"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.workspace_ops import switch_workspace

switch_workspace(path: str, timeout_seconds: int = 60) -> dict
```

立即切换当前工作区，当前正在进行的任务要及时关闭保存，避免丢失。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `path` | str | 是 | — | 工作区目录绝对路径 |
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `get_current_workspace_path`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_current_workspace_path",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.workspace_ops import get_current_workspace_path

get_current_workspace_path(timeout_seconds: int = 60) -> dict
```

查询程序当前实际加载的工作区目录。只读查询，不修改状态。`switch_workspace` 立即生效，本工具返回的就是切换后的当前工作区。成功时 `details` 含 `workspace_path`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `get_current_workspace_summary`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_current_workspace_summary",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.workspace_ops import get_current_workspace_summary

get_current_workspace_summary(timeout_seconds: int = 60) -> dict
```

获取当前工作区概要：工作区内全部 `.epp` 工程路径 + 本地性能模型（uuid / 子类型 / 型号名称）。只读查询，不需要 `project_path`，也不需要打开工程，但需要 EDI 在线。

`details` 字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `workspace_path` | str | 当前工作区目录 |
| `epp_files` | list[str] | 工作区内全部 `.epp` 工程文件路径 |
| `models` | dict | 服务端原样结构：`{子类型名: [{uuid, name}]}`，仅含 `config.ini` 的 `sub_types` 能匹配到名称的性能模型 |
| `models_flat` | list[dict] | 由 `models` 摊平：`[{sub_type, uuid, name}]`，取单个模型信息时用这个 |
| `epp_count` / `model_count` | int | 工程数 / 模型数 |

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

## 原理图扩展（8 个）

### `list_ideal_components`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `timeout_seconds` | `integer` | 否 | `60` | 最长等待秒数，默认 60。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "list_ideal_components",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import list_ideal_components

list_ideal_components(timeout_seconds: int = 60) -> dict
```

列出内置器件类型及其简要说明。数据读取 ComponentToolBar 的 `symbolDescriptionMap`，不需要打开工程。每项含 `component_type` 和 `description`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `timeout_seconds` | int | 否 | 60 | 最长等待秒数 |

---

### `add_ideal_component`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `component_type` | `string` | 是 | — | 内置器件类型名，必须来自 list_ideal_components 返回（非空、区分大小写，如 "R"）。 |
| `position` | `object` | 是 | — | 原理图场景坐标（不是毫米、不是截图像素）。 |
| `position.x` | `number / null` | 否 | `null` | X 坐标（数值，场景值） |
| `position.y` | `number / null` | 否 | `null` | Y 坐标（数值，场景值） |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "add_ideal_component",
    "arguments": {
      "project_path": "C:/Users/<user>/EDA-PMDS-Workspace/projects/11/11.epp",
      "component_type": "P_nToneG",
      "position": {
        "x": 0,
        "y": 0
      }
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import add_ideal_component

add_ideal_component(project_path: str, component_type: str, position: dict, timeout_seconds: int = 120) -> dict
```

按指定坐标新增内置器件，只放置器件，不修改器件属性。严格按场景坐标放置，不做网格吸附、自动排布或重叠避让。`component_type` 必须是 `list_ideal_components` 接口返回数据中存在的 component_type（区分大小写）。只放置器件、不修改器件属性，后续参数设置用 `update_components_from_schematic`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `component_type` | str | 是 | — | 器件工厂注册类型名（如 "R"） |
| `position` | dict | 是 | — | 场景坐标 `{"x": .., "y": ..}` |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

---

### `clear_schematic`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `confirm_clear` | `boolean` | 否 | `false` | 必须显式传 True 才会执行（双重确认）。 |
| `timeout_seconds` | `integer` | 否 | `300` | 最长等待秒数，默认 300。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> 会清空指定工程的原理图。仅对已备份的测试工程使用确认参数。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "clear_schematic",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "confirm_clear": true
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import clear_schematic

clear_schematic(project_path: str, confirm_clear: bool = False, timeout_seconds: int = 300) -> dict
```

清空工程原理图中的全部器件和网段并保存（破坏性操作）。会删除全部器件（含控制器、Var、Out）、独立文本以及全部网段、连线和连接点。需显式传 `confirm_clear=True` 才会执行（双重确认）；调用即表示确认，不额外弹确认框。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `confirm_clear` | bool | 否 | False | 必须显式 True 才执行 |
| `timeout_seconds` | int | 否 | 300 | 最长等待秒数 |

---

### `add_wire`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `first_instance_name` | `string` | 是 | — | 第一个器件的实例名（非空字符串）。 |
| `first_pin_index` | `integer` | 是 | — | 第一个器件的引脚编号（0 开始的整数）。 |
| `second_instance_name` | `string` | 是 | — | 第二个器件的实例名（非空字符串）。 |
| `second_pin_index` | `integer` | 是 | — | 第二个器件的引脚编号（0 开始的整数）。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "add_wire",
    "arguments": {
      "project_path": "C:/path/11.epp",
      "first_instance_name": "PORT1",
      "first_pin_index": 0,
      "second_instance_name": "AMP1",
      "second_pin_index": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import add_wire

add_wire(project_path: str, first_instance_name: str, first_pin_index: int, second_instance_name: str, second_pin_index: int, timeout_seconds: int = 120) -> dict
```

连接两个器件的指定引脚，按需创建或合并网段并保存。器件引脚可以在 list_schematic_components 和 get_schematic_component_info 获取。`pin_index` 是 0 开始的内部引脚编号（非界面端口名称），范围 0~2147483647。拒绝同一引脚自连接。新增连线及网段合并作为可撤销操作，提交后保存工程。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `first_instance_name` | str | 是 | — | 第一个器件实例名 |
| `first_pin_index` | int | 是 | — | 第一个器件引脚编号（0 开始） |
| `second_instance_name` | str | 是 | — | 第二个器件实例名 |
| `second_pin_index` | int | 是 | — | 第二个器件引脚编号（0 开始） |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

### `delete_wire`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `first_instance_name` | `string` | 是 | — | 第一个器件的实例名（非空字符串）。 |
| `first_pin_index` | `integer` | 是 | — | 第一个器件的引脚编号（0 开始的整数）。 |
| `second_instance_name` | `string` | 是 | — | 第二个器件的实例名（非空字符串）。 |
| `second_pin_index` | `integer` | 是 | — | 第二个器件的引脚编号（0 开始的整数）。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "delete_wire",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "first_instance_name": "R1",
      "first_pin_index": 0,
      "second_instance_name": "R2",
      "second_pin_index": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import delete_wire

delete_wire(project_path: str, first_instance_name: str, first_pin_index: int, second_instance_name: str, second_pin_index: int, timeout_seconds: int = 120) -> dict
```

删除两个器件指定引脚之间的直连线段，保留器件和其余连线（gRPC 枚举 `72`）。字段与校验同 `add_wire`（两端可互换）。只删除两个引脚间唯一的直连线段；同属一个网段但没有直连、或存在多条直连无法唯一定位时任务失败且不改动工程。删除后按需拆分网段并保存，保存失败则撤销。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `first_instance_name` | str | 是 | — | 第一个器件实例名 |
| `first_pin_index` | int | 是 | — | 第一个器件引脚编号（0 开始） |
| `second_instance_name` | str | 是 | — | 第二个器件实例名 |
| `second_pin_index` | int | 是 | — | 第二个器件引脚编号（0 开始） |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

### `update_schematic_components_transform`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `components` | `object[]` | 是 | — | 非空数组，每项 {uuid?, instance_name?, position?, rotation_deg?, mirrored_horizontal?, mirrored_vertical?}。 每项至少提供 uuid 或 instance_name，且至少一个变换字段。 |
| `components[].uuid` | `string / null` | 否 | `null` | 器件 uuid（与 instance_name 至少给一个） |
| `components[].instance_name` | `string / null` | 否 | `null` | 器件实例名（如 "R1"）；与 uuid 至少给一个 |
| `components[].position` | `object / null` | 否 | `null` | 目标绝对坐标 {x, y}；按 12.5 网格吸附 |
| `components[].position.x` | `number / null` | 否 | `null` | X 坐标（数值，场景值） |
| `components[].position.y` | `number / null` | 否 | `null` | Y 坐标（数值，场景值） |
| `components[].rotation_deg` | `integer / number / null` | 否 | `null` | 目标绝对旋转角（度），归一化到 [0, 360)；450 等效 90，-90 等效 270 |
| `components[].mirrored_horizontal` | `boolean / null` | 否 | `null` | 目标绝对状态：水平镜像 |
| `components[].mirrored_vertical` | `boolean / null` | 否 | `null` | 目标绝对状态：垂直镜像 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "update_schematic_components_transform",
    "arguments": {
      "project_path": "C:/Users/<user>/EDI-Workspace/projects/11/11.epp",
      "components": [
        {
          "instance_name": "TermG2",
          "position": {
            "x": 1400,
            "y": 125
          },
          "rotation_deg": 90
        },
        {
          "uuid": "11111111-1111-4111-8111-111111111111",
          "mirrored_horizontal": true
        },
        {
          "instance_name": "SP1",
          "rotation_deg": 180
        }
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import update_schematic_components_transform

update_schematic_components_transform(project_path: str, components: list[dict], timeout_seconds: int = 120) -> dict
```

批量设置原理图器件的位置、旋转角度和镜像状态（gRPC 枚举 `64`）。按实例 `uuid` 或 `instance_name` 定位，`position` / `rotation_deg` / `mirrored_horizontal` / `mirrored_vertical` 均为目标绝对状态，省略字段保持原值；整批校验，任一项非法整批不修改，有改动时形成一个撤销操作并保存。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `components` | list | 是 | — | 非空数组，每项 `{uuid?, instance_name?, position?, rotation_deg?, mirrored_horizontal?, mirrored_vertical?}`；每项至少提供 `uuid` 或 `instance_name`，且至少一个变换字段 |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

返回：`{"success": true, "project_path": "...", "components": [...], "total": N}`（2026-11-30 ENV-1：业务数据在顶层，`details` 不再承载）。

### `get_schematic_layout_endpoints`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_schematic_layout_endpoints",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import get_schematic_layout_endpoints

get_schematic_layout_endpoints(project_path: str, timeout_seconds: int = 120) -> dict
```

获取原理图每条链路的可选布局端点（TermG / P_nToneG 器件），为 `run_schematic_layout` 提供起点候选（gRPC 枚举 `71` 的 `action=get`）。只分析链路和端点，不修改器件位置、不修改连线、不保存工程。链路划分与正式布局同算法，返回的 `chain_index` 可直接用于后续 `run`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

返回：`{"success": true, "action": "get", "chains": [{"chain_index": 1, "endpoint_instance_names": [...]}], "total": N, "runnable": true}`。`total` 等于服务端的 `chain_count`，`action` 原样回传，`runnable` 表示「存在可布局链路且每条链路都有端点候选」。`runnable=false` 时一定带 `warning`：有链路缺端点时另带 `chains_without_endpoints`（无候选的 `chain_index` 列表）；`chain_count=0`（原理图没有可布局链路）时 `chains` 为空数组并给出「无法执行 run」的提示。

### `run_schematic_layout`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `chains` | `object[]` | 是 | — | 非空数组，每项 {chain_index: 整数≥1, endpoint_instance_name: 非空字符串}； 必须覆盖全部链路、chain_index 不重复。 |
| `timeout_seconds` | `integer` | 否 | `300` | 最长等待秒数，默认 300，上限 1800（布局可能较慢）。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> 示例为单链路工程。多链路时以 get_schematic_layout_endpoints 的结果填全 chains。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "run_schematic_layout",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "chains": [
        {
          "chain_index": 1,
          "endpoint_instance_name": "TermG2"
        }
      ]
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
按指定端点执行原理图优化布局（器件重排布 + 网络重布线 + 保存工程）。

    用法："按这几条链路的端点把原理图布局优化一下"

    先调 get_schematic_layout_endpoints 拿到每条链路的端点候选，再为每条链路指定一个端点，
    把 {chain_index, endpoint_instance_name} 传进来。chains 必须覆盖原理图全部链路，
    chain_index 不能重复；端点名称匹配不区分大小写，返回规范实例名。

    Args:
        project_path: .epp 工程文件绝对路径。
        chains: 非空数组，每项 {chain_index: 整数≥1, endpoint_instance_name: 非空字符串}；
            必须覆盖全部链路、chain_index 不重复。
        timeout_seconds: 最长等待秒数，默认 300，上限 1800（布局可能较慢）。

    Returns:
        成功时顶层含 chains（每条 {chain_index, endpoint_instance_name} 为实际采用的规范实例名）、
        total（=chain_count）与 action。gRPC 统一返回结构。
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.schematic_ops import run_schematic_layout

run_schematic_layout(project_path: str, chains: list[dict], timeout_seconds: int = 300) -> dict
```

按指定端点执行原理图优化布局（器件重排布 + 网络重布线 + 保存工程；gRPC 枚举 `71` 的 `action=run`）。先 `get_schematic_layout_endpoints` 拿端点候选，再为每条链路指定一个端点。`chains` 必须覆盖全部链路、`chain_index` 不重复；端点名不区分大小写，返回规范实例名。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 文件绝对路径 |
| `chains` | list | 是 | — | 非空数组，每项 `{chain_index: 整数≥1, endpoint_instance_name: 非空字符串}` |
| `timeout_seconds` | int | 否 | 300 | 最长等待秒数（上限 1800） |

返回：`{"success": true, "action": "run", "chains": [{"chain_index": 1, "endpoint_instance_name": "Term1"}], "total": N}`。`total` 等于本次布局使用的 `chain_count`，`chains` 是服务端规范化后的实际起点实例名。

---

## 启动 / 诊断（5 个）

### `launch_edi`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `edi_path` | `string` | 否 | `""` | EDI.exe 路径，默认使用配置的 EDI_PATH。 |
| `wait_for_grpc` | `boolean` | 否 | `true` | 是否等待 gRPC 服务端口就绪，默认 True。 |
| `timeout_seconds` | `integer` | 否 | `30` | 等待 gRPC 就绪的超时秒数，默认 30 秒。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "launch_edi",
    "arguments": {
      "wait_for_grpc": true,
      "timeout_seconds": 30
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.edi_launcher import launch_edi

launch_edi(edi_path: str = "", wait_for_grpc: bool = True, timeout_seconds: int = 30) -> dict
```

启动 EDI 客户端并等待 gRPC 就绪。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `edi_path` | str | 否 | .env 配置 | EDI.exe 路径 |
| `wait_for_grpc` | bool | 否 | True | 是否等待 gRPC 端口就绪 |
| `timeout_seconds` | int | 否 | 30 | 等待超时秒数 |

---

### `get_service_status`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `tool_name` | `string` | 否 | `""` | 留空查询 EDI gRPC 状态。填写已注册工具名时返回 check_tool_readiness 的检查结果。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_service_status",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.edi_launcher import get_service_status

get_service_status(tool_name: str = "") -> dict
```

返回 EDI gRPC 通道状态和队列占用信息（只读，不占执行槽位），用于诊断通道是否健康、是否有任务在排队。
填入 `tool_name` 可查询指定工具的运行条件，返回结构与 `check_tool_readiness` 一致。省略参数时返回下面的 EDI 状态。

返回：
```python
{"grpc_target": "127.0.0.1:50055", "channel_state": "ready/unhealthy/unknown",
 "channel_cached": True, "queue_locked": False, "max_receive_mb": 256}
```

---

### `check_tool_readiness`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `tool_name` | `string` | 是 | — | 当前服务注册的准确工具名，例如 run_mixer_simulation 或 cst_solve_async。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "check_tool_readiness",
    "arguments": {
      "tool_name": "run_mixer_simulation"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

`check_tool_readiness(tool_name="start_mixer_simulation_async")` 检查当前已注册工具的默认运行条件。混频仿真会检查 EDI gRPC、混频程序、ADS 安装候选和许可是否待确认。异步入口还返回队列占用和上限。HFSS、CST、LASPCEM 和其他工具按照各自的运行依赖检查。

| 顶层 `status` | `ready` | 含义 |
|---|---|---|
| `ready` | `true` | 已定义的运行条件满足。具体参数和工程数据由执行入口校验。 |
| `blocked` | `false` | 已发现缺失的依赖，例如 EDI 离线或程序路径不存在。 |
| `busy` | `false` | 运行队列当前拒绝新任务。 |
| `unverified` | `null` | 仍有运行条件需要确认，例如求解许可证或 COM 会话。 |

`checks[]` 的单项状态另有 `ok` 和 `info`，并返回原因，适用时带 `path`、`target`、`active`、`limit` 或 `hint`。查询只检查选定工具，读取现场状态并按需探测 EDI 通道，不启动 EDA 软件或求解，不占用求解许可。`run_mixer_simulation` 的工程级检查可继续用 `preflight_mixer_simulation`。

### `list_simulation_history`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `engine` | `string` | 否 | `""` | 引擎名称，留空返回当前可见的全部引擎：edi、hfss、cst、laspcem、mixer。；可选 `""`、`"edi"`、`"hfss"`、`"cst"`、`"laspcem"`、`"mixer"` |
| `status` | `string` | 否 | `""` | 留空不限。支持 QUEUED、SUBMITTING、ACCEPTED、RUNNING、SUCCEEDED、FAILED、CANCELLED、TIMEOUT、UNKNOWN、QUEUE_INTERRUPTED、TRACKING_INTERRUPTED。 |
| `task_id` | `string` | 否 | `""` | 可选，只查与此 ID 精确匹配的任务。 |
| `limit` | `integer` | 否 | `20` | 每页条数，1–100，默认 20。 |
| `offset` | `integer` | 否 | `0` | 跳过的条数，默认 0，从最近提交的任务开始。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "list_simulation_history",
    "arguments": {
      "engine": "mixer",
      "limit": 10
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
list_simulation_history(engine="", status="", task_id="", limit=20, offset=0)
```

默认按提交时间倒序返回近期的 EDI/ADS、HFSS、CST、LASPCEM 和混频异步任务。`engine` 可选 `edi`、`hfss`、`cst`、`laspcem`、`mixer`。`status` 可选 `QUEUED`、`SUBMITTING`、`ACCEPTED`、`RUNNING`、`SUCCEEDED`、`FAILED`、`CANCELLED`、`TIMEOUT`、`UNKNOWN`、`QUEUE_INTERRUPTED`、`TRACKING_INTERRUPTED`。`task_id` 支持精确查询，`limit` 为 1–100，`offset` 用于分页。

返回 `total` 和 `tasks[]`，每项含引擎、任务 ID、操作、项目路径、时间、`status`、`source_status`、`outcome_known` 和 `artifact_paths`。产物路径来自任务已报告的结果，下载已有文件用 `fetch_artifact`。历史索引只保存接入此功能后提交的异步任务摘要，任务历史由当前服务的工具过滤模式限制。

原服务进程退出时，已记下的终态仍可查询。对于未完成任务，`reason_code=SERVICE_PROCESS_EXITED`，`source_status` 保留最后记录的状态：

| 历史状态 | 含义 |
|---|---|
| `QUEUE_INTERRUPTED` | 排队中断。最后记录是 `QUEUED`，未记录到执行开始。 |
| `TRACKING_INTERRUPTED` | 执行跟踪中断。最后记录是 `SUBMITTING`、`ACCEPTED` 或 `RUNNING`。决定重跑前先核对求解器和产物。 |

两种中断都保留 `outcome_known=false`。如果无法读取原进程状态，则保留最后记录的状态并带 `reason_code=SERVICE_PROCESS_UNVERIFIED`。

默认保存最近 2,000 条到 `%LOCALAPPDATA%/edi-mcp/task_history.sqlite3`，可设 `MCP_TASK_HISTORY_PATH`。历史索引只负责查询，任务不会因查询或重启自动重跑。历史不可读时返回 `TASK_HISTORY_UNAVAILABLE`。

---

### `get_service_logs`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `lines` | `integer` | 否 | `50` | 返回最后 N 行（默认 50，范围 1-500）。 |
| `keyword` | `string` | 否 | `""` | 关键词过滤（空则不过滤，大小写不敏感）。 |
| `level` | `string` | 否 | `""` | 日志级别过滤（DEBUG / INFO / WARN / ERROR，空则不过滤）。 |
| `source` | `string` | 否 | `"edi"` | `edi`（EDI 客户端日志，默认）或 `mcp`（MCP 服务日志）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_service_logs",
    "arguments": {
      "source": "mcp",
      "lines": 30,
      "level": "WARN"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.edi_launcher import get_service_logs

get_service_logs(lines: int = 50, keyword: str = "", level: str = "", source: str = "edi") -> dict
```

读取日志，检查运行异常。支持按关键词/级别过滤，并统计 ERROR / WARN / 异常堆栈。

⚠️ `source` 区分两份**不同**的日志，别混：
- `edi`（默认）：EDI **软件客户端**日志（`<EDI 根>/logs/{eda,edi}_YYYY-MM-DD.log`），是工作区扫描/建工程/求解这类 GUI 侧记录。
- `mcp`：**本 MCP 服务进程**日志（`%TEMP%/edi/data/log/edi_mcp_YYYYMM.log`），工具的 ERROR/WARN、启动自检、exe 调用 rc 都在这里 —— 排查"MCP 工具为什么失败"必须用这个。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `lines` | int | 否 | 50 | 返回最后 N 行（1-500） |
| `keyword` | str | 否 | "" | 关键词过滤（大小写不敏感） |
| `level` | str | 否 | "" | 级别过滤（DEBUG/INFO/WARN/ERROR） |
| `source` | str | 否 | "edi" | `edi` = EDI 客户端日志；`mcp` = MCP 服务日志 |

返回：
```python
{
    "success": True,
    "log_file": "<EDI 根>/logs/eda_YYYY-MM-DD.log",
    "total_lines": 1280,
    "matched_lines": 42,
    "lines": ["...", "..."],
    "error_count": 5,
    "warning_count": 8,
    "exception_lines": ["Traceback ...", "..."],
    "message": "日志共 1280 行，发现 5 个错误、8 个警告。",
}
```

日志路径由 `.env` 的 `EDI_LOG_DIR` 配置，默认空 = 自动检测（EDI 根下 `logs`，往上找 EDI 根）。

---

## ANSYS HFSS（11 个）

### `open_hfss_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .aedt 项目文件绝对路径。 |
| `aedt_path` | `string` | 否 | `""` | AEDT（ansysedt.exe）路径，默认自动检测。 |
| `timeout_seconds` | `integer` | 否 | `30` | 等待工程打开的超时秒数，默认 30（1-300）。到点后还会再核 3 次（间隔 2s）， 期间打开则回 `status="opened_after_timeout"`。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "open_hfss_project",
    "arguments": {
      "project_path": "C:/Users/<user>/Desktop/demo.aedt"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.project_manage import open_hfss_project

open_hfss_project(project_path: str, aedt_path: str = "", timeout_seconds: int = 30) -> dict
```

启动 AEDT 并打开 .aedt 项目（COM 附着优先，subprocess 单次启动兜底）。流程：检查锁文件 → 清理失效锁 → COM 附着打开或 subprocess 启动 → 轮询确认工程打开。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | .aedt/.aedtz 文件绝对路径 |
| `aedt_path` | str | 否 | 自动检测 | ansysedt.exe 路径 |
| `timeout_seconds` | int | 否 | 30 | 等待超时秒数（1-120） |

返回：`{"success": true, "status": "opened/already_open", "project_opened": true, "method": "com/subprocess", "duration_s": 1.2}`；失败 `{"success": false, "status": "invalid_path"/"aedt_not_found"/"project_locked"/"com_open_failed", "message": "..."}`

### `close_hfss_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_name` | `string` | 否 | `""` | 项目名，为空关闭活动项目。 |
| `project_path` | `string` | 否 | `""` | 项目路径，用于只读检测与锁清理（为空时从 COM 的 `GetPath()` 回填）。 |
| `save_before_close` | `boolean` | 否 | `false` | 关闭前保存（只读工程会跳过并告警）。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> 示例关闭指定测试工程且不保存。执行前确认未保存改动已妥善处理。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "close_hfss_project",
    "arguments": {
      "project_name": "demo",
      "project_path": "D:/MCP-Sandbox/hfss/demo.aedt",
      "save_before_close": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.project_manage import close_hfss_project

close_hfss_project(project_name: str = "", project_path: str = "", save_before_close: bool = False) -> dict
```

关闭 AEDT **工程**（File → Close Project）：不退出 AEDT、绝不杀进程。
用于「关掉这个工程、AEDT 还要继续用别的工程」/「只释放某个工程的占用或锁」/「关闭前按 COM 语义保存」。
要退出 AEDT 程序用 `quit_aedt`；要硬杀进程用 `quit_aedt(force=True, confirm=True)`；要打开工程用 `open_hfss_project`。
不传 `project_name` 时关**当前活动工程**。

关键语义：
- **成败判据是事后核对**（`CloseProject` 后再看 `GetProjectList()` / 锁文件），不是 COM 有没有抛异常：AEDT 收尾阶段抛 `DISP_E_EXCEPTION` 时工程往往已关掉，此时返回 `success=true` + `closed_despite_exception=true`。
- `project_name` 不在已打开列表 → `NO_SUCH_PROJECT`；`COM 附着失败` → `COM_UNAVAILABLE`；AEDT 没跑 → `AEDT_NOT_RUNNING`；≥2 个 AEDT 实例 → `MULTI_INSTANCE_UNSUPPORTED`；COM 30s 不返回 → `AEDT_NOT_RESPONDING`。
- `project_path` 为空时用 COM 的 `GetPath()` 回填，用于只读检测与锁清理。
- 工程文件只读时 `readonly_project_file=true` + `warnings` 要求转告用户（AEDT 保存会弹「写入文件失败」框）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_name` | str | 否 | "" | 项目名，为空关闭活动项目 |
| `project_path` | str | 否 | "" | 项目路径，用于只读检测与锁清理 |
| `save_before_close` | bool | 否 | False | 关闭前保存（只读工程跳过并告警） |

返回：`{"success": true, "method": "com", "project_closed": true, "message": "已关闭: demo", "open_projects_after": [], "readonly_project_file": false, "lock_path": "...", "lock_exists_after": false, "warnings": []}`

### `quit_aedt`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `force` | `boolean` | 否 | `false` | True = 直接 `taskkill /F`（丢未保存改动、关掉该实例所有工程）；需配合 `confirm`。 |
| `confirm` | `boolean` | 否 | `false` | 二次确认闸门；`force=True` 或「目标 AEDT 不是本服务启动的」时必须为 True。 |
| `timeout_seconds` | `integer` | 否 | `10` | 等待 AEDT 退出的秒数，默认 10（5–120）。被 COM 挡住时 AEDT 不会自己退， 等满即自动强杀；嫌慢可再调小。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> 此示例适用于由服务启动的 AEDT。退出影响该 AEDT 实例中的所有工程。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "quit_aedt",
    "arguments": {
      "force": false,
      "confirm": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.project_manage import quit_aedt

quit_aedt(force: bool = False, confirm: bool = False, timeout_seconds: int = 10) -> dict
```

退出 AEDT **程序**（关掉整个 AEDT 窗口、收掉进程）：不是关工程。
用于「工程已关、AEDT 停在空窗口要收掉」/「释放 AEDT 的内存或许可证」/「实例卡死（未响应）且内容可丢弃」。
只关某个工程用 `close_hfss_project`（进程保留）；硬杀必须 `force=True`+`confirm=True`（会终止机器上**所有** ansysedt.exe）。

**`confirm` 有两个用处**：① `force=True` 必须配 `confirm=True`；② 目标实例**不是本服务启动的**（用户手开/别的工具开）时默认回 `CONFIRM_REQUIRED`（附 PID、`open_projects`），要 `confirm=True` 才退 —— 避免替别人关掉他正在用的 AEDT。本服务自己启动的实例无需确认。

顺序：COM `QuitApplication` → 给主窗发 `WM_CLOSE`（等同点 X）→ 只剩 `-Embedding` 辅助进程时**自动清理**（无窗口、无工程，`method` 会带 `+helper_cleanup`）→ 仍不退出回 `STILL_RUNNING`（**不自己硬杀**）。

`force=True`（需 `confirm`）走 `taskkill /F`，会**多轮重试**（`-Embedding` 会以新 PID 再生）；若服务的令牌权限不足会明确回 `PERMISSION_DENIED` + `pids_left`（提示以管理员运行服务或手工结束），而不是笼统的 `KILL_FAILED`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `force` | bool | 否 | False | True = 直接 `taskkill /F`；**必须同时传 `confirm=True`**，否则回 `CONFIRM_REQUIRED` |
| `confirm` | bool | 否 | False | 二次确认闸门：`force=True` 或「目标 AEDT 不是本服务启动的」时必须为 True |
| `timeout_seconds` | int | 否 | 10 | 等待 AEDT 退出的秒数（5–120） |

返回：`{"success": true, "status": "quit", "method": "com", "pids_before": [12345], "pids_after": [], "open_projects_before": [], "data_loss_risk": false, "warnings": []}`

### `launch_aedt`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `aedt_path` | `string` | 否 | `""` | AEDT（ansysedt.exe）路径，默认自动检测（注册表/默认目录）。 |
| `timeout_seconds` | `integer` | 否 | `30` | 等待 COM 就绪的超时秒数，默认 30（1-120）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "launch_aedt",
    "arguments": {
      "timeout_seconds": 30
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.project_manage import launch_aedt

launch_aedt(aedt_path: str = "", timeout_seconds: int = 30) -> dict
```

启动 AEDT（不打开项目）。已运行时仅返回状态。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `aedt_path` | str | 否 | 自动检测 | ansysedt.exe 路径 |
| `timeout_seconds` | int | 否 | 30 | 等待超时秒数 |

返回：`{"success": true, "status": "started"/"already_running", "com_ready": true, "pid": 12345, "pids": [12345, 12346], "message": "..."}`

- `started` 与 `already_running` **两个分支都会按 `timeout_seconds` 等 COM 就绪**，并都返回 `pid` / `pids`。
- `pids` 是列表：AEDT 启动后会 re-exec 出子进程，单 `pid` 会漏掉另一个。
- `success=true` 只代表**进程层面**完成（ansysedt.exe 在跑）；能不能用 COM 要看 `com_ready`。

### `get_hfss_project_info`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

无工具参数，发送 `"arguments": {}` 即可。

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_hfss_project_info",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.project_manage import get_hfss_project_info

get_hfss_project_info() -> dict
```

查询当前 AEDT 项目信息（纯查询，不启动 AEDT）。

返回：`{"success": True, "aedt_running": True, "pids": [...], "open_projects": [...], "active_project": "...", "active_design": "..."}`

2026-11-26 增补**版本自证**字段（双版本机器上"查询全部未响应"多为 COM 版本失配）：
`aedt_version`（连到的实例版本）、`com_progid_used`（实际 Dispatch 的 ProgID）、
`curver_progid` / `curver_version`（裸 ProgID 走注册表 CurVer 指向的版本）、
`version_mismatch`（两者不一致）、`modal_dialogs`（探测到的 AEDT 模态框标题）。
失败时不再一律 `AEDT_NOT_RESPONDING`，按 `com_reason` 分档：
`AEDT_VERSION_MISMATCH` / `AEDT_PERMISSION_MISMATCH` / `AEDT_SHELL_ONLY` / `AEDT_NOT_RUNNING` / `AEDT_NOT_RESPONDING`
（错误响应里 `com_reason` / `modal_dialogs` / `curver_version` 等附加字段统一在 `details` 下）。

### `export_hfss_snp`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .aedt 项目文件绝对路径。 |
| `design_name` | `string` | 是 | — | HFSS 设计名（如 "HFSSDesign1"）。 |
| `setup_name` | `string` | 是 | — | Analysis Setup 名（如 "Setup1"）。 |
| `sweep_name` | `string` | 否 | `"Sweep"` | 扫频名（如 "Sweep"）。必填：AEDT 2020 的自适应解 （"Setup : LastAdaptive"）导出不稳定，传空会直接报错。 |
| `output_path` | `string` | 否 | `""` | 输出路径；留空则落到默认产物目录（<result_dir>/export_hfss_snp_<时间戳>.sNp， 与 export_laspcem_snp / cst_export_snp 口径一致）。 |
| `port_count` | `integer` | 否 | `0` | 端口数（决定 .sNp 后缀）；0 = 自动探测，探测失败按 2。 |
| `overwrite` | `boolean` | 否 | `false` | 显式给定的 output_path 已存在时是否允许覆盖，默认 False （返回 `OUTPUT_ALREADY_EXISTS`；之前是静默覆盖）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "export_hfss_snp",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/hfss/demo.aedt",
      "design_name": "HFSSDesign1",
      "setup_name": "Setup1",
      "sweep_name": "Sweep"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.run_analysis import export_hfss_snp

export_hfss_snp(project_path, design_name, setup_name, sweep_name="Sweep",
                output_path="", port_count=0, overwrite=False) -> dict
```

导出已求解的 S 参数为 Touchstone（隔离子进程执行）。返回：
`{"success": true, "snp_path": "...s2p", "size_bytes": 33125, "port_count": 2,
"port_count_source": "content", "solution": "Setup1 : Sweep", "result_verified": true,
"evidence_mode": "sweep", "evidence_setup_numbers": ["63", "66"],
"evidence_sweep_solution_found": true,
"solution_mtime": 1795678493.3, "solution_age_seconds": 12.4}`

产物统一口径：成功时还带 `artifacts` + `build_file_link` 的 `file_uri` / `download_url` / `markdown_link`（远程可直接下载，与 CST 导出同口径）。

- `overwrite=False`（默认）：显式给的 `output_path` 已存在 → `OUTPUT_ALREADY_EXISTS` + `suggested_path`；
  不传 `output_path` 时默认落 MCP_RESULT_DIR（`<result_dir>/export_hfss_snp_<时间戳>.sNp`，自带时间戳不会撞名）。
  2026-11-26 之前是**静默覆盖**。
- `result_verified=True` 的含义是「**导出前预检通过**（结果目录里有带 `Success 1` 的求解记录）」，
  不是「这次导出的数据被校验过」；证据强弱看 `evidence_mode` / `evidence_sweep_solution_found`。
- `warnings` 恒为列表（无告警 = `[]`）：旧解、结果目录混着多个 setup 号、只有自适应 pass 没看到
  扫频解产物都会在这里出现。
- `solution_age_seconds` 很大 ⇒ 导出的是**旧解**（本次没有重新求解）。
- `port_count_source` ∈ `content`（文件列数推断）/ `argument`（入参）/ `default`（兜底 2）。
- **证据质量不再被一句 `result_verified=true` 盖住**（2026-12）：`evidence_mode` 说明证据形态
  （`sweep` / `adaptive_only` / `unknown`）；`evidence_setup_numbers` 是结果目录里出现过的 setup 号，
  多于一个时 `warnings` 会提示「无法确认哪份属于本 setup」；`evidence_sweep_solution_found` 表示有没有
  看到扫频解产物（`*_SOL*.sd`）。证据超过 24 h 也会在 `warnings` 里标「旧解」。
- `NO_SWEEP_DATA`：该 setup 是单频求解（无 sweep），没有扫频 S 参数可导 —— 与 `SOLVE_REQUIRED`
  （有 sweep 但没求解记录）分开报。预检读的是**磁盘上的 .aedt**，刚在 GUI 改过 setup 记得先保存。

### `start_hfss_analysis_async`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .aedt 项目文件绝对路径。 |
| `design_name` | `string` | 是 | — | HFSS 设计名（如 "HFSSDesign1"）。 |
| `setup_name` | `string` | 是 | — | 该设计下的 Analysis Setup 名（如 "Setup1"）。 |
| `save_before_run` | `boolean` | 否 | `true` | 求解前是否保存工程，默认 True。 |
| `close_aedt_when_done` | `boolean` | 否 | `true` | 求解结束后是否退出 AEDT 进程，默认 True。连续跑多个 setup 时传 False 可以复用同一个 AEDT（省掉每次 ~27s 冷启动）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "start_hfss_analysis_async",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/hfss/demo.aedt",
      "design_name": "HFSSDesign1",
      "setup_name": "Setup1",
      "save_before_run": false,
      "close_aedt_when_done": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.run_analysis import start_hfss_analysis_async

start_hfss_analysis_async(project_path: str, design_name: str, setup_name: str,
                          save_before_run: bool = True,
                          close_aedt_when_done: bool = True) -> dict
```

异步启动 HFSS Setup 仿真，立即返回 task_id。

**求解结束会收掉 AEDT 进程**（避免桌面留一个空窗口），但只在「没有别的活儿」时：

- 这个 AEDT 还开着别的工程 → 保留不动；
- 调用方传 `close_aedt_when_done=False` → 保留不动（连续跑多个 setup 复用同一实例）；
- 不是本服务启动的实例（用户手开的 AEDT）→ 一律不动（`quit_aedt` 的 `CONFIRM_REQUIRED` 闸门）。

是否真退了看 `get_hfss_analysis_status` 的 `aedt_process_closed` / `aedt_close{reason}`。
收尾顺序是 **Save → CloseProject → 关挡路弹框 → quit_aedt**：先把工程关掉、再把
`Show Queued Simulations` 这类进度弹框关掉（白名单只含进度框，保存确认框不碰），AEDT 才能
干净退出。否则 `QuitApplication` 会被弹框堵住，等满超时后强杀（`auto_forced=true`）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | .aedt 文件绝对路径 |
| `design_name` | str | 是 | — | 设计名称 |
| `setup_name` | str | 是 | — | Setup 名称 |
| `save_before_run` | bool | 否 | True | 仿真前保存 |
| `close_aedt_when_done` | bool | 否 | True | 求解结束后退出 AEDT 进程；连续跑多个 setup 时传 False 复用同一实例 |

返回：`{"success": true, "task_id": "hfss-xxx", "status": "QUEUED", ...}`；失败 `{"success": false, "status": "aedt_not_running"/"project_not_open"/"design_not_found"/"setup_not_found"/"analysis_busy"}`

### `get_hfss_analysis_status`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | start_hfss_analysis_async 返回的 task_id。 |
| `refresh_from_aedt` | `boolean` | 否 | `false` | 是否实时访问 AEDT 刷新仿真运行状态，默认 False。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。 短任务（已完成的仿真）可以一次拿到终态；长仿真仍应轮询。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_hfss_analysis_status",
    "arguments": {
      "task_id": "<HFSS 求解 task_id>",
      "wait_seconds": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.run_analysis import get_hfss_analysis_status

get_hfss_analysis_status(task_id: str, refresh_from_aedt: bool = False,
                         wait_seconds: int = 0) -> dict
```

查询 HFSS 异步仿真状态（默认只读本地，不访问 AEDT）。**仿真成败以这里为准**，不要看日志文本。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `task_id` | str | 是 | — | `start_hfss_analysis_async` 返回的 task_id |
| `refresh_from_aedt` | bool | 否 | False | 是否实时查询 AEDT 仿真状态 |
| `wait_seconds` | int | 否 | 0 | 阻塞等待上限（clamp 0-120），短任务可一次拿到终态 |

返回：

```json
{"success": true, "task_id": "hfss-xxx", "status": "SUCCEEDED", "completed": true,
 "task_success": true, "outcome_known": true, "result_verified": true,
 "sweep_confirmed": true,
 "result_directory": "...\\CPW_SL.aedtresults",
 "aedt_process_closed": true,
 "aedt_close": {"attempted": true, "closed": true, "status": "quit", "method": "com",
                "auto_forced": false, "reason": "",
                "dialogs_closed": ["Show Queued Simulations"],
                "project_closed_before_quit": true},
 "error": null}
```

- `aedt_process_closed` / `aedt_close`：求解结束后 AEDT 有没有被收掉；没退时 `aedt_close.reason` 说明原因
  （还开着别的工程 / 调用方要求保留 / 不是本服务启动的实例）。
- `sweep_confirmed`：扫频数据是否被证实（**三态**）——`mode=sweep` 时 True/False（有 `*_SU.txt` 或
  `*_SOL*.sd` 才算 True）、`mode=adaptive_only`（单频）恒 False、`mode=unknown` 为 None。
  仅 `sweep` 且 False 时任务按 UNKNOWN 处理（扫频未证实，不判死不谎报）。
- `su_evidence.evidence_kind`：证据形态 `su_txt`（离散/Auto 扫频频点记录）/ `pass_su`（自适应 pass）/
  `sweep_sd`（扫频解产物）/ `none`；`su_evidence.in_window` 表示是否按本次求解窗口过滤。
- `solution_reused` / `solution_unconfirmed`：窗口内无新记录时，区分「复用了已有解」与
  「历史有解但无法确认这轮是否重算」（后者 → `outcome_known=false` 按 UNKNOWN）。
- 任务不存在：`{"success": false, "error_code": "TASK_NOT_FOUND", "status": "UNKNOWN"}`。

### `get_hfss_solve_logs`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | start_hfss_analysis_async 返回的 task_id。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回；clamp 到 [0, 120]。 仅当任务仍在 RUNNING 且还没有任何消息时才等；一旦有内容、或任务结束就提前返回。 |
| `max_messages` | `integer` | 否 | `200` | 返回最近多少条，默认 200；0 = 全部（`message_total` 是总数， 截断时 `messages_truncated=true`）。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_hfss_solve_logs",
    "arguments": {
      "task_id": "<HFSS 求解 task_id>",
      "max_messages": 50
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.run_analysis import get_hfss_solve_logs

get_hfss_solve_logs(task_id: str, wait_seconds: int = 0, max_messages: int = 200) -> dict
```

取某个 HFSS 异步任务的 **AEDT Message Manager 日志**（就是 AEDT GUI 消息窗口里那份文本）。

- 求解期间每 0.8 s 收一轮（`GetMessages`，4 个 level × 3 个 scope），实时增量；
  Analyze 结束后再整体收一遍。
- 同一批消息会在多个 scope/level 里重复出现 ⇒ 按「去时间戳 / 线程号」归一后的文本去重，
  **不做任何内容筛选**：AEDT 给什么就返回什么。
- 不采 hf3d / mesher 文件日志（那些是求解器的调试输出，不是 GUI 消息）。
- 缓冲对每个任务保留 2 小时（与 TaskRunner 的 ttl 默认值一致，按最后一次活动计时）。

⚠️ **本工具只给日志，不判断求解成败**：`status` / `completed` 是 TaskRunner 的任务状态；
真正的结果判定用 `get_hfss_analysis_status`（`task_success` / `result_verified` / `outcome_known`）。
日志里出现什么字样都不代表任务成功或失败。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `task_id` | str | 是 | — | `start_hfss_analysis_async` 返回的 task_id |
| `wait_seconds` | int | 否 | 0 | 阻塞上限（clamp 0-120）；只在任务 RUNNING 且还没有消息时等，一有内容或任务结束就提前返回 |
| `max_messages` | int | 否 | 200 | 返回**最近**多少条；0 = 全部（截断时 `messages_truncated=true`，`message_total` 是总数） |

返回：

```json
{"success": true, "task_id": "hfss-xxx", "status": "SUCCEEDED", "completed": true,
 "messages": ["Project: CPW_SL, Design: HFSSDesign1 (DrivenModal), [info] Interpolating frequency sweep complete. Converged. (4:16:21 下午 12月 04, 2026)",
              "Project: CPW_SL, Design: HFSSDesign1, [info] Normal completion of simulation on server: Local Machine. (4:16:21 下午 12月 04, 2026)"],
 "message_total": 4, "message_count": 4, "messages_truncated": false,
 "messages_dropped": 0,
 "warnings": [], "message": "共 4 条 Message Manager 消息（本次返回 4 条，已收尾）"}
```

- 缓冲对每个任务最多留 **2000 条**（环形丢最旧的），丢掉多少用 `messages_dropped` 如实返回。

- `warnings` 只说明**消息来源**（没读到任何消息、COM 实时线程没拿到接口、缓冲已过期/服务重启过），
  与求解结果无关。
- 任务不存在/已过期：`{"success": false, "error_code": "TASK_NOT_FOUND"}`。

### `hfss_task_list`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

无工具参数，发送 `"arguments": {}` 即可。

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "hfss_task_list",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.tasks import hfss_task_list

hfss_task_list() -> dict
```

列出当前所有 HFSS 异步任务及状态，无需参数直接调。查单个任务进度用 `get_hfss_analysis_status`。

返回：`{"success": true, "tasks": [{"task_id", "status", "op", "project_path", "design_name", "setup_name", "started_at", "elapsed_seconds"}], "total": N}`

---

### `hfss_task_cancel`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | hfss_task_list 或 start_hfss_analysis_async 返回的 task_id。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "hfss_task_cancel",
    "arguments": {
      "task_id": "<HFSS 求解 task_id>"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.ansys.tasks import hfss_task_cancel

hfss_task_cancel(task_id: str) -> dict
```

⚠️ 取消一个 HFSS 异步任务（尽力终止运行中的仿真）。运行中的求解由 AEDT COM 的 `Analyze()` 阻塞执行、无法真正打断 —— 取消只把任务标记为 CANCELLED（与 FAILED 区分），后台求解仍会跑完但结果不再记录。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `task_id` | str | 是 | — | `hfss_task_list` 或 `start_hfss_analysis_async` 返回的 task_id |

返回：`{"success": true/false, "cancelled": true/false, "reason": "..."}`

---

## CST 电磁仿真（12 个）

> 历史异步 S 参数导出接口于 2026-12-02 下线，当前使用同步的 `cst_export_snp`。
>
> **两条共性约束**（2026-11-27 起在入口统一拦截，CST 侧 8 个带 `model_path` 的工具一致）：
> ① `model_path` 必须**纯 ASCII**——CST 自带库按 ANSI 路径查文件，路径含中文/全角字符时
> open/solve/export 报 `does not exist`、info/list 读空（旧版这里还会回 `success: true`），
> 现在统一回 `error_code: NON_ASCII_PATH`，hint 指向"拷到纯英文目录再调"；
> ② `cst_export_farfield` 对**已求解但结果树里没有远场结果**（`monitors` 为空）的模型
> 直接回 `NO_FARFIELD_MONITOR`，不提交任务，避免白跑一次 solver 占满 CST 单会话。
> 未求解的模型仍按设计「先求解再导出」；若求解后发现结果树里没有远场结果，
> `cst_export_farfield_query` 会回 `solved_now: true` + `solve_seconds` +
> `need_farfield_monitor: true`，message 写明「已先求解（N s）后发现不能导出远场方向图」，
> 原因照「通常意味着没配监视器、也可能是未生效/未被结果树收录」陈述，不做绝对判断；
> 不再只给一个空列表。

### `cst_solve_async`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_path` | `string` | 是 | — | .cst 模型文件绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_solve_async",
    "arguments": {
      "model_path": "C:/Users/<user>/Desktop/CST/demo_horn_24GHz.cst"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.cst import cst_solve_async

cst_solve_async(model_path: str) -> dict
```

异步求解 CST 模型（.cst），立即返回 task_id。求解在后台单 worker 串行执行（一次性会话：连接 → run_solver → 保存 → 关闭）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `model_path` | str | 是 | — | .cst 模型文件绝对路径 |

返回：`{"success": true, "task_id": "cst-a1b2...", "status": "QUEUED"}`；队列满 `{"success": false, "error_code": "CST_QUEUE_FULL"}`。

### `cst_solve_query`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | cst_solve_async 返回的 task_id。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。 短任务（导出、已完成的求解）可以用它一次拿到终态；长求解仍应轮询。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_solve_query",
    "arguments": {
      "task_id": "<CST 求解 task_id>",
      "wait_seconds": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.cst import cst_solve_query

cst_solve_query(task_id: str, wait_seconds: int = 0) -> dict
```

查询 CST 求解任务：返回进度，完成时附带 model_path。一次调用同时拿到进度和结果。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | str | 是 | `cst_solve_async` 返回的 task_id |
| `wait_seconds` | int | 否 | 等待终态的上限（秒），默认 0 立即返回，限制在 0–120 秒 |

返回（完成）：`{"success": true, "completed": true, "status": "SUCCEEDED", "model_path": "C:/.../xxx.cst"}`；运行中 `{"success": true, "completed": false, "status": "RUNNING"}`；失败 `{"success": false, "error_code": "CST_SOLVE_FAILED"}`。

### `cst_export_snp`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_path` | `string` | 是 | — | .cst 模型文件绝对路径（需已求解，存在 S 参数结果）。 |
| `output_dir` | `string` | 否 | `""` | 导出目录；空则落到默认产物目录（<result_dir>/cst_export_snp_<时间戳>/）。 |
| `port_count` | `integer / null` | 否 | `null` | 端口数（None 则自动从结果推断）。 |
| `ref_z` | `number` | 否 | `50.0` | 端口参考阻抗 Ω，写入 Touchstone 文件头 R 行；模型端口非 50Ω 时传对应值，默认 50。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_export_snp",
    "arguments": {
      "model_path": "D:/MCP-Sandbox/cst/demo.cst",
      "ref_z": 50
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.cst import cst_export_snp

cst_export_snp(model_path: str, output_dir: str = "", port_count: int | None = None, ref_z: float = 50.0) -> dict
```

导出 CST 模型的 S 参数为 Touchstone .sNp 文件（需先求解）。无会话直接读结果。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `model_path` | str | 是 | — | .cst 模型文件绝对路径（需已求解） |
| `output_dir` | str | 否 | 默认产物目录 | 导出目录；留空落到 `<result_dir>/cst_export_snp_<时间戳>/` |
| `port_count` | int | 否 | None | 端口数（None 自动推断） |
| `ref_z` | float | 否 | 50.0 | 写入 Touchstone 选项行 `R` 字段的参考阻抗（Ω）。模型采用其他参考阻抗时传对应值 |

返回：`{"success": true, "snp_path": "C:/.../xxx.s2p", "artifacts": [{"type": "snp", "path": "C:/.../xxx.s2p", "name": "xxx.s2p", "generated_by": "cst_export_snp"}], "file_uri": "file:///...", "download_url": "...", "markdown_link": "..."}`；失败 `{"success": false, "error_code": "CST_EXPORT_FAILED"}`。语义区分：从未求解（结果树为空）报 `CST_SOLVE_REQUIRED`、求解了但没 S 参数结果报 `NO_S_PARAMETER_RESULTS`——前者先 `cst_solve_async` 解完再导，后者查端口/结果是否真配了 S 参数。与其余产物类工具同口径：`artifacts` + `build_file_link` 的可点链接（远程可直接下载）。

### `cst_export_farfield`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_path` | `string` | 是 | — | .cst 模型文件绝对路径（模型需配置 farfield 监视器）。 |
| `output_dir` | `string` | 否 | `""` | 导出目录；空则落到默认产物目录（<result_dir>/cst_export_farfield_<时间戳>/）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_export_farfield",
    "arguments": {
      "model_path": "D:/MCP-Sandbox/cst/demo.cst"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.cst import cst_export_farfield

cst_export_farfield(model_path: str, output_dir: str = "") -> dict
```

导出 CST 模型的远场方向图为 ASCII .txt（自动判断是否已求解）。无会话检测结果树，已有远场结果则直接导出；否则先 run_solver 求解再导出。任务异步串行执行，通过 cst_export_farfield_query 查询。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `model_path` | str | 是 | — | .cst 模型文件绝对路径（模型需配置 farfield 监视器） |
| `output_dir` | str | 否 | 默认产物目录 | 导出目录；留空落到 `<result_dir>/cst_export_farfield_<时间戳>/` |

返回：`{"success": true, "task_id": "cst-a1b2...", "status": "QUEUED"}`；队列满 `{"success": false, "error_code": "CST_QUEUE_FULL"}`。

### `cst_export_farfield_query`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | cst_export_farfield 返回的 task_id。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。 短任务（导出）可以一次拿到终态。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_export_farfield_query",
    "arguments": {
      "task_id": "<CST 远场导出 task_id>",
      "wait_seconds": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.cst import cst_export_farfield_query

cst_export_farfield_query(task_id: str, wait_seconds: int = 0) -> dict
```

查询远场导出任务：返回进度，完成时附带 farfield_txts + artifacts 与可点链接。一次调用同时拿到进度和结果。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | str | 是 | `cst_export_farfield` 返回的 task_id |
| `wait_seconds` | int | 否 | 等待终态的上限（秒），默认 0 立即返回，限制在 0–120 秒 |

返回（完成）：`{"success": true, "completed": true, "status": "SUCCEEDED", "farfield_txts": ["C:/.../farfield (...).txt"], "artifacts": [{"type": "farfield_txt", "path": "...", "generated_by": "cst_export_farfield"}], "file_uri": "file:///...", "download_url": "...", "markdown_link": "...", "solved_now": false, "solve_seconds": 0.0}`；运行中 `{"success": true, "completed": false, "status": "RUNNING"}`；失败 `{"success": false, "error_code": "CST_EXPORT_FARFIELD_FAILED"}`。`artifacts` 逐文件一条，链接指向第一个 txt。`farfield_txts` 为空时 `solved_now` 说明本次有没有先跑求解（`true` = 已求解但导不出，`need_farfield_monitor` 同时为 `true`）。

---

### `cst_open_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_path` | `string` | 是 | — | .cst 模型文件绝对路径（归档文件也行）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_open_project",
    "arguments": {
      "model_path": "D:/MCP-Sandbox/cst/demo.cst"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

打开并保存 CST 模型（= 解包归档文件），不求解。

```python
cst_open_project(model_path: string) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `model_path` | string | 是 | .cst 模型文件绝对路径（归档文件也行）。 |

example: `{"model_path": "<string>"}`

### `cst_get_model_info`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_path` | `string` | 是 | — | .cst 模型文件绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_get_model_info",
    "arguments": {
      "model_path": "D:/MCP-Sandbox/cst/demo.cst"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

只读查看 CST 模型状态：是否已解、是否解包、端口数、远场监视器有无。

```python
cst_get_model_info(model_path: string) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `model_path` | string | 是 | .cst 模型文件绝对路径。 |

example: `{"model_path": "<string>"}`

### `cst_scan_folder`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `folder_path` | `string` | 是 | — | 要扫描的目录绝对路径，或单个 .cst 文件绝对路径。 |
| `timeout_seconds` | `integer` | 否 | `120` | 单模型体检超时（秒），默认 120。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_scan_folder",
    "arguments": {
      "folder_path": "D:/MCP-Sandbox/cst"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

批量体检 .cst 模型（传目录扫全部，或传单个文件只扫那一个；只读、不解算、不开会话），一次返回求解/端口/监视器状态。

```python
cst_scan_folder(folder_path: string, timeout_seconds: integer = 120) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `folder_path` | string | 是 | 要扫描的目录绝对路径，或单个 .cst 文件绝对路径。 |
| `timeout_seconds` | integer | 否 | 单模型体检超时（秒），默认 120。 |

example: `{"folder_path": "<string>"}`

### `cst_list_results`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `model_path` | `string` | 是 | — | .cst 模型文件绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_list_results",
    "arguments": {
      "model_path": "D:/MCP-Sandbox/cst/demo.cst"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

列出 CST 模型结果树里的全部条目（S 参数 / 远场等）与监视器。

```python
cst_list_results(model_path: string) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `model_path` | string | 是 | .cst 模型文件绝对路径。 |

example: `{"model_path": "<string>"}`

### `cst_plot_farfield`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `txt_path` | `string` | 是 | — | 远场 txt 绝对路径（cst_export_farfield 返回的 farfield_txts 之一）。 |
| `cut` | `string` | 否 | `"phi=0"` | 切面，格式 phi=0 或 theta=0（默认 phi=0）。 |
| `output_dir` | `string` | 否 | `""` | 图片输出目录；空则落到默认产物目录（<result_dir>/cst_plot_farfield_<时间戳>/）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_plot_farfield",
    "arguments": {
      "txt_path": "D:/MCP-Sandbox/artifacts/farfield.txt",
      "cut": "phi=0"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

把 CST 远场 ASCII .txt 画成方向图（极坐标切面 + 直角曲线各一张 PNG）。

```python
cst_plot_farfield(txt_path: string, cut: string = "phi=0", output_dir: string = "") -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `txt_path` | string | 是 | 远场 txt 绝对路径（cst_export_farfield 返回的 farfield_txts 之一）。 |
| `cut` | string | 否 | 切面，格式 phi=0 或 theta=0（默认 phi=0）。 |
| `output_dir` | string | 否 | 图片输出目录；空则落到默认产物目录（<result_dir>/cst_plot_farfield_<时间戳>/）。 |

example: `{"txt_path": "<string>"}`

### `cst_task_list`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

无工具参数，发送 `"arguments": {}` 即可。

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_task_list",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

列出当前所有 CST 异步任务（求解 / 导出）及状态。

```python
cst_task_list() -> dict
```

### `cst_task_cancel`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | cst_task_list 或各 cst_*_async 返回的 task_id。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cst_task_cancel",
    "arguments": {
      "task_id": "<CST 任务 task_id>"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

⚠️ 取消一个 CST 异步任务（会终止运行中的求解）。

```python
cst_task_cancel(task_id: string) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | string | 是 | cst_task_list 或各 cst_*_async 返回的 task_id。 |

example: `{"task_id": "<string>"}`

## LASPCEM 电磁仿真（13 个）

> LASPCEM（西安电子科技大学国产电磁仿真平台）无 COM/gRPC 接口，程序化入口是 GUI 内嵌 Python 脚本（`app`/`cem`/`report`/`viewer` 全局对象），用 `laspcem /session <脚本>` 执行（会弹 GUI，需要可见桌面会话）。
>
> `laspcem_solve_query` 的**顶层 `status`** 自 2026-11-27 起与 CST/EDI 的 `*_query` 对齐：
> 任务不存在 → `UNKNOWN`；被取消 → `CANCELLED`；业务失败（求解/导出/建报告任一步失败，
> 即使任务本身记为 SUCCEEDED）→ `FAILED`，原始任务态留在 `details.task_status`。
> 按 `status` 判断的调用方不会再拿到 `None`。
>
> **实测要点（2026-11-12，BuildNo 28167，2 端口 CPW 模型）**
> - `cem.FEMAnalyze` 是**异步**的：调用立即返回，真正求解在 GUI 里跑 `mpiexec + phofem`，结果由 GUI 自己写回 `.sem`。脚本里**不能**跟 `SaveAs`/`app.Exit()`（会把求解器掐死）。
> - 脚本首行必须是 `#Version Information:` + `app.SetScriptVersion(...)`，否则宿主拒绝执行；给脚本套 `try/except` 日志包装会导致求解不启动。
> - setup 名传**显示名**（`.sem` 里存的是 `Setup1(FEM)`，API 要用 `Setup1`）。
> - 判定"求解完成"看**求解器进程**：见过 `mpiexec/phofem` → 等它们退出且 `.sem` 安静 15 s。只看解序号不行（同一 setup 重解是**覆盖**，不新增序号）。
> - 工程已有解且模型没变化时，LASPCEM 会跳过重算（Message: `already calculated`）——正常行为，本组工具**不提供强制重解**；需要重算就让模型真的变化。
> - 实测耗时：一次完整求解 ≈ **220 s**；未求解工程"求解→导出" ≈ **238 s**；已求解工程导出 **2–5 s**。
>
> **并发限制：单工程独占，没有 attach 通道（2026-11-25 真机实测 → 现象 + 根因）**
> - **现象**：GUI 里已经打开某个 `.sem` 时，`run_laspcem_solve_async` / `export_laspcem_snp` / `build_laspcem_report` 一律回 `PROJECT_IN_USE`（"工程已被 LASPCEM 实例占用（PID xxx），无法求解"），且是 **0.1 s 级**的前置校验拒绝——不进队列、不烧时间、不留半成品，不是超时也不是求解失败。
> - **根因 1（产品侧，不在本仓）**：LASPCEM 对外**没有任何控制/投递接口**——进程不监听端口（`netstat -ano` 查不到该 PID 的 socket）、无 COM、无 gRPC、无命名管道控制通道；唯一程序化入口就是"起一个 `laspcem /session <脚本>` 进程，由脚本自己 open 工程"。
> - **根因 2（数据保护）**：`.sem` 是单文件工程，GUI 打开时写字面锁 `~$<工程名>.lock`（0 字节，与 `.sem` 同目录），求解/导出脚本也要以独占方式打开同一文件写中间数据与结果，两个进程同持必然互相踩 → 后到者被拒。
> - **因此"打开"与"工具求解"是同一 `.sem` 上的互斥关系**：GUI 开着看 → 后台求解/导出必 `PROJECT_IN_USE`；求解在跑 → 同一工程也打不开 GUI。人工操作不受影响（在已开的 GUI 里点求解仍是同一进程自己算）。
> - **正确顺序**：先 `run_laspcem_solve_async`（可带 `then_export` / `then_report`）→ 跑完再 `open_laspcem_project` 看结果。若已开着 GUI 又想跑工具求解，只有两条路：`close_laspcem_project` 关实例（等价关窗口，`force=false` 不强杀），或在 GUI 内手动求解。
> - **能力边界**：要做到"打开着由工具接着算"，前提是 LASPCEM 侧提供 attach/服务化接口（COM、本地 socket、named pipe 任一）；在此之前工具层只能自己起进程独占，无法附着到已开实例（对比：AEDT 有 COM，`open_hfss_project` 才能做到"COM 附着优先、失败才起新进程"）。

### `launch_laspcem`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `laspcem_path` | `string` | 否 | `""` | laspcem.exe 路径，默认自动检测（LASPCEM_PATH → 注册表卸载项 → 注册表 .sem 关联）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "launch_laspcem",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.laspcem.launcher import launch_laspcem

launch_laspcem(laspcem_path: str = "") -> dict
```

启动 LASPCEM 软件。已运行时返回状态，不重复启动。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `laspcem_path` | str | 否 | 自动检测 | laspcem.exe 路径（LASPCEM_PATH → 注册表卸载项 → 注册表 .sem 关联） |

返回：`{"success": true, "started": bool, "already_running": bool, "exe": "...", "message": "..."}`。

### `open_laspcem_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 是 | — | .sem 工程文件绝对路径。 |
| `laspcem_path` | `string` | 否 | `""` | laspcem.exe 路径，默认自动检测。 |
| `force_new_instance` | `boolean` | 否 | `false` | 该工程已在某实例中打开时也强制再起一个新实例（默认 False）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "open_laspcem_project",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem",
      "force_new_instance": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.laspcem.launcher import open_laspcem_project

open_laspcem_project(sem_path: str, laspcem_path: str = "", force_new_instance: bool = False) -> dict
```

在 LASPCEM 中打开 .sem 工程（等价于双击 .sem）。LASPCEM 无进程间投递，带文件启动一律新起 GUI 实例，故本工具做同工程去重：目标 .sem 已在某实例命令行里则复用；`force_new_instance=True` 强制新开。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 是 | — | .sem 文件绝对路径 |
| `laspcem_path` | str | 否 | 自动检测 | laspcem.exe 路径 |
| `force_new_instance` | bool | 否 | False | 该工程已打开时也强制再起新实例 |

返回：`{"success": true, "exe": "...", "project": "...", "reused_existing": bool, "new_instance": bool, "pid": int|null, "alive_after_3s": true, "running_instances": [pid,...], "message": "..."}`。

> 新起实例后会等 **3 s** 复查存活：进程已退出 ⇒ `LAUNCH_EXITED`（带 `pid`/`exit_code`），不再"起了就当打开了"。这个校验只覆盖 3 s，之后自退仍无感知。

### `close_laspcem_project`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 是 | — | .sem 工程文件绝对路径。**不要求文件仍然存在** —— 工程被删/改名后 LASPCEM 实例的 cmdline 仍可能指向原路径，这种残留更要能关掉。 |
| `force` | `boolean` | 否 | `false` | True 时 terminate 超时后再 kill；默认只 terminate 并等 5 s。 |
| `include_script_sessions` | `boolean` | 否 | `false` | True 时把 `laspcem.exe /session <脚本>` 起的实例也算进来。 这类实例 cmdline 里只有脚本路径、没有 .sem（服务端求解/导出就是这么起的）， 按工程路径匹配不到，实测只能强杀。默认 False = 不动它们（避免误关 别人手工开的窗口）。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "close_laspcem_project",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem",
      "force": false,
      "include_script_sessions": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

关闭在 LASPCEM 中打开某个 `.sem` 的 GUI 实例（等价于关窗口）。

```python
close_laspcem_project(sem_path: str, force: bool = False, include_script_sessions: bool = False) -> dict
# → {"success": true, "project": "...", "closed": [29792], "remaining": [], "message": "..."}
```

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 是 | — | `.sem` 绝对路径。工程删除或改名后仍可按原路径定位残留实例 |
| `force` | bool | 否 | False | terminate 超时后再 kill，默认只 terminate 并等 5 s |
| `include_script_sessions` | bool | 否 | False | 将通过 `/session` 启动的脚本实例也纳入处理。这类实例的命令行只有脚本路径，无法按 `sem_path` 限定，开启前需核对影响范围 |

- 按 **cmdline 里的工程路径**匹配实例（LASPCEM 没有进程间 IPC，只能这样定位）。
- 工程被 GUI 打开期间，`export_laspcem_snp` / `build_laspcem_report` 一律回 `PROJECT_IN_USE`；
  调本工具关掉后立刻可用，不必等进程自然退出。
- `closed=[]` 表示当前没有实例打开该工程，**不算失败**（`success=true`、`remaining=[]`）。

### `run_laspcem_solve`（内部实现，非 MCP 工具）

> 求解对外**只提供异步工具** `run_laspcem_solve_async`（见下一节）。本函数是内部实现：
> 异步队列、`export_laspcem_snp`、`build_laspcem_report` 都复用它，下列判据/返回字段同样适用于
> 异步任务完成后的 `solve_result`。
>
> **`script_exit_code` 不是成败判据**：`export_laspcem_snp` / `import_aedt_as_sem` 返回的
> `script_exit_code` 是 `laspcem.exe /session <脚本>` 这个进程的退出码 —— 脚本宿主在末尾执行
> `app.Exit()` 后**恒为 1**（实测导出 91 行数据、导入 2 个 design 时都是 `script_exit_code=1`）。
> 判断成败看 `success`、产物是否存在与 `data_rows`。键名 2026-12 由 `exit_code` 改成
> `script_exit_code` 就是为了不再被当成失败信号；`build_laspcem_report` 的返回体同样已改名。

```python
from servers.laspcem.launcher import run_laspcem_solve

run_laspcem_solve(sem_path: str, setup_name: str = "", timeout_seconds: int = 7200, close_gui: bool = True,
                  stall_seconds: float = 900.0, file_quiet_seconds: float = 300.0) -> dict
```

对 .sem 工程跑 FEM 求解：非阻塞启动脚本（`app.Open` → `SetSelectionMode` → `cem.FEMAnalyze`），**轮询求解器进程**直到跑完，再按需关闭本次拉起的 GUI；结果自动写回 `.sem`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 是 | — | .sem 文件绝对路径 |
| `setup_name` | str | 否 | 自动探测 | setup 名；探测到 `Setup1(FEM)` 会剥成显示名 `Setup1` 再传给 API |
| `timeout_seconds` | int | 否 | 7200 | 最长等待秒数（小件约 100–220 s，大件往上加；**无代码上限** —— LASPCEM 的 TaskRunner 没设 `max_run_seconds`，不像 HFSS/CST 有 7200 硬上限） |
| `close_gui` | bool | 否 | True | 求解结束后是否关掉本次拉起的 GUI 实例 |
| `stall_seconds` | float | 否 | 900 | 卡死判定：求解器还在、但日志/工程文件这么久没写入 ⇒ `SOLVE_STALLED`；0 = 关闭 |
| `file_quiet_seconds` | float | 否 | 300 | CPU 在涨但文件这么久没写 ⇒ 开始怀疑自旋，累计到 `stall_seconds` 判 `cpu_spin_no_io` |

返回：`{"success": true, "solved": true, "saw_solver": true, "solver_seconds": 216.9, "solver_processes": [...], "sem_size_before": 260979, "sem_size_after": 6169622, "orphan_solvers": [], "script_log": "...", "message": "..."}`

卡死证据（`SOLVE_STALLED` 时在顶层）：`stall_reason`（`no_progress` = 日志/工程都没进展；`cpu_spin_no_io` = CPU 一直满烧但零 I/O）、`cpu_spin_seconds`、`solver_rank_expected` / `solver_rank_actual`（mpiexec `-n N` 与实际 `phofem` 进程数；actual < expected ⇒ MPI rank 没起齐，rank0 在集合通信里自旋，这是 `cpu_spin_no_io` 的典型根因）。

失败码：`SETUP_NAME_UNKNOWN`（`.sem` 里探测不到 setup 名、已退用 `"Setup1"` 且没跑出求解器 —— 根因通常是名字不对导致静默空转；返回体带 `setup_name` / `setup_name_source=fallback_default`，请显式传 setup_name）、`SETUP_NOT_FOUND`（显式传的 setup_name 在 .sem 里不存在，调用前就拦下）、`SOLVE_NOT_TRIGGERED`（脚本跑完但没出现求解器；`skipped_likely=true` 表示工程已有解、大概率被 LASPCEM 跳过）、`SOLVE_INCOMPLETE`（`Design_*.log` 里没有 `successfully finished` **但本次有扫频产物**：跑完没收敛/结果残缺，重跑白等，故 `retryable=false`）、`SOLVER_EXITED_EARLY`（**求解器在自适应阶段被提前终止**：停在 `port_adaptive_2d`/`adaptive_3d`/`mesh_build`、本次 `Design_POST` 零产物；`retryable=true`，异步链会自动按 `retry_attempts` 重跑。注意 `finished=false` 也算 —— 日志只写半截就死、且零产物时归到这里，而不是 `SOLVE_INCOMPLETE`）、`SOLVE_NOT_SAVED`（求解跑完、补了 SaveAs 后顶层 .sem 仍无解记录）、`SOLVE_STALLED`（求解器还在但日志/工程 `stall_seconds` 秒没写入；`stall_reason=cpu_spin_no_io` 表示 CPU 满烧却零 I/O —— 实测 `mpiexec -n 2` 只起 1 个 rank 时 rank0 在 MPI 集合通信里死等，任务会无限 RUNNING。判卡死前会先结束求解器 + MPI 代理）、`SOLVE_TIMEOUT`、`PROJECT_IN_USE`（该 .sem 已被别的实例打开）、`INVALID_PATH`。

证据字段：`setup_name` + `setup_name_source`（`explicit` / `detected` / `fallback_default`）、`saw_solver`、`solver_seconds`、`solver_processes`、`sem_size_before/after`、`solve_log`（最新 `Design_*.log` 路径）、`solve_log_finished`（True/False/null）、`persist`（补保存的结果，`null` 表示 GUI 自己写回了）、`stale_lock_removed`、`orphan_solvers`。

阶段诊断（失败时全在**顶层**）：`stage`（`port_adaptive_2d`/`adaptive_3d`/`mesh_build`/`freq_sweep`/`unknown`；`mesh_build` 对应 `laspcem /background … Design_MESH.py` 那种启动形态）、`early_exit`、`last_solver_cmdline`、`adapt_2d_iterations`、`adapt_3d_iterations`、`post_dir_files`（**本次**新增/改写的产物数，早退判据用它）、`post_dir_files_total`（目录里全部文件数，含老工程遗留）、`post_has_design_net`、`post_has_fresh_design_net`。
> `stage="unknown"` 的兜底：cmdline 没有任何特征、2D/3D 轮数都还是 0、且求解日志没能确认
> `successfully finished` 时，也按早退处理（`SOLVER_EXITED_EARLY`，会重试）—— 否则这类
> "求解器刚起来就崩"的运行会落 `SOLVE_NOT_SAVED` 且不重试。
>
> 注意 `post_dir_files` 是**增量**口径：已求解的工程本来就有 8 个 `Design_POST` 文件，若按总数算，"自适应阶段被掐"会被误判成"跑完没保存"从而不重试（实测三个工程都是 8）。

落盘细节：`cem.FEMAnalyze` 的结果有时只写进 `<工程名>/1_Result/` 的工作副本，顶层 `.sem` 仍是求解前状态。工具在 `is_solved` 仍为 false 时会自动补一次 `app.Open + app.SaveAs` 把结果合并回去（约 5 s），合并后仍无解才报 `SOLVE_NOT_SAVED`。

**失败回滚**：补保存前会先留 `.sem` 的字节快照；合并后仍判"无解"就把快照写回（`persist.rolled_back=true`），避免早退那次的半成品网格污染原工程（实测会把 337 KB 写成 395 KB 且仍无解，下次还得 Redo Mesh）。

### 异步求解（大模型用这组）

LASPCEM 求解在 GUI 里跑，大模型可能几十分钟到几小时。同步的 `run_laspcem_solve` 会一直占住
MCP 请求，容易客户端超时；异步组把它丢进后台**单 worker 串行队列**（`servers/tasks/task_runner.py`），
立即返回 `task_id`。

```python
run_laspcem_solve_async(sem_path: str, setup_name: str = "", timeout_seconds: int = 7200,
                        stall_seconds: int = 900,
                        then_export: bool = False, then_report: bool = False,
                        export_path: str = "", report_name: str = "Sparameter_1",
                        port_count: int = 0) -> dict
# → {"success": true, "task_id": "a1b2c3d4e5f6", "status": "QUEUED",
#    "steps": ["solve", "export"], "hint": "poll", "sem_path": "..."}
# then_export / then_report：**由服务端串**——求解完成后自动接着导出 / 建报告，
# 调用方只提交一次、只查一个 task_id，不需要自己按顺序调工具。

laspcem_solve_query(task_id: str) -> dict
# 运行中 → {"status": "RUNNING", "completed": false, "phase": "solving"|"exporting"|"reporting",
#           "steps": [{"name": "solve", "status": "RUNNING"}, {"name": "export", "status": "PENDING"}],
#           "elapsed_seconds": 88.0, "adapt_iterations": 10,
#           "last_log_line": "@0.0-Iter6: Solving 1 out of 1 frequencies @"}
# 完成   → {"status": "SUCCEEDED", "completed": true, "phase": "done",
#           "solve_result": {...}, "export_result": {...}, "report_result": {...}}
# 失败   → error_code = 失败那一步的错误码（SOLVE_STALLED / EXPORT_NO_OUTPUT …），
#           已完成步骤的结果仍然带回（例如 solve_result 成功 + export_result 失败）

laspcem_task_cancel(task_id: str) -> dict
# 排队中 → 直接标记 CANCELLED；运行中 → 置取消信号（等待循环立刻收手、跳过补保存）
# + 终止该工程的 LASPCEM GUI 和它的 mpiexec/phofem/hydra_pmi_proxy
# → 之后 laspcem_solve_query 返回 error_code = "TASK_CANCELLED"

laspcem_task_list() -> dict
# {"count": n, "tasks": [{"task_id","status","operation","sem_path","steps",
#                          "created_at","started_at","finished_at","error","phase"}]}
```

要点：
- **单 worker 串行**：同时提交多个只会排队，不会起多个 LASPCEM 抢同一工程/CPU。
- 求解与导出都走同一条队列（串行），互不抢占；`laspcem_task_list` 的 `operation` 字段区分 `solve`/`export`。
- 参数校验（路径、`setup_name` 是否存在）在**提交时同步做**，`INVALID_PATH` / `SETUP_NOT_FOUND` 立即返回，不进队列、不占 worker。
- **取消不会引发额外动作**：取消信号让 `_wait_for_solve` 立刻返回，`run_laspcem_solve` 跳过补保存（否则会再起一个 GUI 去 SaveAs），并连带杀掉 `mpiexec / phofem / hydra_pmi_proxy`（Intel MPI 代理 cmdline 里没有工程路径，会一直占住结果目录句柄，删目录报 "Device or resource busy"）。实测取消 4.2 s、清理 1.0 s、进程残留为空、结果目录可删。
- 任务状态机 `QUEUED → RUNNING → SUCCEEDED/FAILED/CANCELLED`，完成后保留 6 小时（TTL）；**服务重启后任务表丢失**（返回 `TASK_NOT_FOUND`）。
- **卡死检测**：求解器还在，但「日志不增长 + `.sem` 不变 + 求解器 CPU 时间不涨」持续 `stall_seconds`（默认 900 s）⇒ 报 `SOLVE_STALLED` 并结束求解器。CPU 时间是关键判据 —— 插值扫频阶段不写日志但 CPU 在跑（实测 80–140 s 无日志增长）。
- **进度查询**：`laspcem_solve_query` 运行中回传 `elapsed_seconds` / `adapt_iterations`（`HOFEM_adapt_itr*.log` 计数）/ `last_log_line`（`Prog.log` 末行）。
- 任务进入终态后，取消信号/进程句柄会从内存表里回收（长跑服务不会只增不减）。
- ⚠️ `TaskRunner` 的 worker 线程是非 daemon：**服务重启/停止会被仍在跑的任务拖住**，重启前先 `laspcem_solve_cancel` 或等任务结束。
- 后台任务里跑的仍是同步 `run_laspcem_solve`，所以它自带的判据（`saw_solver` / `solve_log_finished` / 补保存 / 锁清理）全部照旧。

### `laspcem_cleanup_orphans`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 否 | `""` | 只清理这个工程的残留；留空 = 清理所有「能判定归属、且不属于在跑任务」的进程。 |
| `dry_run` | `boolean` | 否 | `false` | True 只报告要杀谁、不动手（建议先跑一次看清）。 |
| `include_unattributed` | `boolean` | 否 | `false` | True 时连**判定不出归属**的 `laspcem.exe` 也清（cmdline 里没有 工程路径的实例，例如 `open_laspcem_project` 起的、LASPCEM re-exec 后丢掉参数的）。 默认 False：用户自己 File→Open 打开的窗口 cmdline 同样是纯 `laspcem.exe`， 默认保守跳过；确认没有人工窗口时再开这个开关。 |

**请求体示例**

> 此请求只预览该测试工程的残留进程，dry_run=true 不终止进程。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "laspcem_cleanup_orphans",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem",
      "dry_run": true,
      "include_unattributed": false
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

服务重启/强杀后内存任务表已丢失（`laspcem_task_cancel` 拿不到 task_id），残留的 GUI / `mpiexec` /
`phofem` / `hydra_pmi_proxy` 会一直占 CPU 和结果目录句柄。本工具按**工程归属**定位并终止它们。

```python
laspcem_cleanup_orphans(sem_path: str = "", dry_run: bool = False,
                        include_unattributed: bool = False) -> dict
# → {"success": true, "dry_run": false,
#    "killed":  [{"pid": 31932, "name": "phofem.exe", "sem_path": "...", "reason": "terminated"}],
#    "skipped": [{"pid": 12852, "name": "laspcem.exe", "sem_path": "",
#                 "reason": "cmdline 无工程路径（可能 /session 脚本已删），保守跳过"}],
#    "active_sems": []}
```

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 否 | `""` | 只清这个工程的残留；留空 = 清所有「能判定归属、且不属于在跑任务」的进程 |
| `dry_run` | bool | 否 | False | True 只报告不动手（建议先跑一次看清） |
| `include_unattributed` | bool | 否 | False | True 时连**判不出归属**的 `laspcem.exe` 也清。默认 False —— 自己 `File→Open` 打开的窗口 cmdline 同样是纯 `laspcem.exe`，默认保守跳过 |

**归属怎么判**（决定谁进 `killed`）：
1. cmdline 能直接读到 `.sem`（GUI 带工程打开）⇒ 按工程匹配；
2. `/session <临时脚本>` 形态 ⇒ 读脚本内容反查 `.sem`；
3. `mpiexec` / `phofem` / `hydra_pmi_proxy` 的 cmdline **通常不含工程路径**（实测 `phofem Design ADAPTIVE-MESH`）
   ⇒ 无在跑任务时当孤儿清掉；有在跑任务时跳过并**记录**到 `skipped`（不静默）；
4. 判不出归属的 `laspcem.exe` ⇒ 默认只记 `skipped`，`include_unattributed=True` 才清。

`killed[].reason` 口径：`dry_run=true` 时一律是 `"dry_run"`（只是预览，什么都没杀）；
真清时才写 `"terminated"` 或 `"显式要求清理无归属实例（include_unattributed）"`。

**不会误杀活任务**：属于 `active_sems`（有未结束后台任务）的工程一律跳过，要停走 `laspcem_task_cancel`。

### `export_laspcem_snp`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 是 | — | .sem 工程文件绝对路径。 |
| `output_path` | `string` | 否 | `""` | 输出路径（可写 .s2p/.sNp）；空则落到默认产物目录。实际后缀由端口数决定。 |
| `setup_name` | `string` | 否 | `""` | setup 名；默认从 .sem 探测（求解过的是 Setup1(FEM) 这种，带算法后缀）。 |
| `solution_name` | `string` | 否 | `""` | 解名称；默认 = 算法_<setup 基名>（如 FEM_Setup1）。 |
| `sweeping_parameters` | `object<string, any[]>` | 否 | — | 扫参变量，形如 {"L1": ["nominal", 140, 150]}；不传则按工程变量取标称值 |
| `timeout_seconds` | `integer` | 否 | `120` | 导出阶段最长等待秒数，默认 120（正常 8–11 s；旧默认 600 与 MCP 客户端 超时同值，会让调用方先超时、拿不到工具自己的错误码）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "export_laspcem_snp",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem"
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
导出 .sem 工程的 S 参数为 Touchstone 文件（后缀按端口数落成标准 .s<S>p）。

    **只导已求解的工程**：没求解就立刻返回 `SOLVE_REQUIRED`（不起 GUI、不阻塞），
    提示调用方提交 `run_laspcem_solve_async(then_export=True)` —— 求解与导出由服务端串起来。
    产物按端口数命名（2 端口 → `.s2p`）。LASPCEM 自己会把请求名里的 "snp" 替成 "s2p"、
    扩展名却留 `.sNp`，所以导出成功后工具会把它改名成标准 `.s2p/.s4p`（原路径记在 `renamed_from`）。

    ⚠️ 不做「强制重解」：LASPCEM 对模型未变化的工程会跳过重算，这是正常行为。
    需要重算就让模型真的变化（改变量/几何）。

    用法：导出这个工程的 S 参数；把 C:/demo.sem 的 S 参数导成 Touchstone

    Args:
        sem_path: .sem 工程文件绝对路径。
        output_path: 输出路径（可写 .s2p/.sNp）；空则落到默认产物目录。实际后缀由端口数决定。
        setup_name: setup 名；默认从 .sem 探测（求解过的是 Setup1(FEM) 这种，带算法后缀）。
        solution_name: 解名称；默认 = 算法_<setup 基名>（如 FEM_Setup1）。
        sweeping_parameters: 扫参变量 {变量名: ['nominal',...]}，默认按工程变量取标称值。
        timeout_seconds: 导出阶段最长等待秒数，默认 120（正常 8–11 s；旧默认 600 与 MCP 客户端
            超时同值，会让调用方先超时、拿不到工具自己的错误码）。

    Returns:
        {"success": True, "output_path": "...s2p", "requested_output_path": "...",
         "exported": True, "setup_name": "Setup1(FEM)", "solution_name": "FEM_Setup1",
         "solved_first": bool, "attempts": ["export-only"], "script_exit_code": int,
         "warning"/"note": str, "message": "..."}
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

> **只导已求解的工程**：没求解就立刻返回 `SOLVE_REQUIRED`（0.1 s，不起 GUI、不阻塞）。
> 要"先求解再导出"，用 `run_laspcem_solve_async(…, then_export=True)`，服务端会自动串起来。


```python
from servers.laspcem.launcher import export_laspcem_snp

export_laspcem_snp(sem_path: str, output_path: str = "", setup_name: str = "", solution_name: str = "",
                   sweeping_parameters: dict | None = None,
                   timeout_seconds: int = 120) -> dict
```

导出 S 参数为 Touchstone 文件。**没有解记录就先自动求解**（等求解器真跑完）再导出；已经有解就直接导出。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 是 | — | .sem 文件绝对路径 |
| `output_path` | str | 否 | 默认产物目录 | 输出路径；留空落到 `<result_dir>/export_laspcem_snp_<时间戳>.sNp`；`N` 按端口数落地（2 端口 → `.s2p`） |
| `setup_name` | str | 否 | 自动探测 | setup 名（显示名） |
| `solution_name` | str | 否 | `算法_<setup基名>` | 解名，如 `FEM_Setup1`（不是 `.sem` 里的内部 id `FEM_1`） |
| `sweeping_parameters` | dict | 否 | 自动抽变量 | `{变量: ['nominal', ...]}` |
| `timeout_seconds` | int | 否 | 120 | **导出阶段**最长等待秒数（正常 8–11 s；旧默认 600 与 MCP 客户端超时同值，会让调用方先超时、拿不到工具自己的错误码） |

返回：`{"success": true, "output_path": "...s2p", "requested_output_path": "...sNp", "exported": true,
"artifacts": [{"type": "snp", "path": "...s2p", "generated_by": "export_laspcem_snp"}], "file_uri": "file:///...", "download_url": "...", "markdown_link": "...", "setup_name": "Setup1(FEM)", "solution_name": "FEM_Setup1", "solved_first": bool, "elapsed_seconds": 5.1, "script_exit_code": 1, "renamed_from": "...sNp", "script_log": "...", "message": "..."}`

> `script_exit_code` 是脚本宿主的进程返回码，`app.Exit()` 后**恒为 1**，不代表成败（见上文说明）。
> 产物若被 LASPCEM 落成非标准后缀 `*.sNp`，工具会改名成 `.s2p/.s4p`，原路径记在 `renamed_from`。

要点与失败码：
- **产物按端口数命名**：请求 `x.sNp`，2 端口工程落地 `x.s2p`；`output_path` 给实际文件，`requested_output_path` 保留请求原样。
- **旧文件不算数**：导出前给已有同名产物拍指纹，只认被本次改写过的文件（否则错解名也会"秒成功"）。
- **解名运行时核对**：脚本先调 `report.GetAllSolution()` 拿 LASPCEM 的真实解名；推测名（`算法_<setup基名>`）
  不在其中就自动改用返回的第一个并在日志里写 `SOLUTION_FALLBACK`，返回体的 `solution_name` /
  `solution_candidates` 也以它为准 —— 由此避免「setup 叫 `RF` 而拿 `FEM_Setup1` 去导」这类静默失败。
- **`EXPORT_NO_SOLUTION`**：`GetAllSolution()` 返回空（工程没有可用解）时立即失败，不再白等满 `timeout_seconds`。
- `SOLVE_REQUIRED`（工程未求解；返回体带 `suggested` = 建议的求解任务参数、`running_solve_task` = 该工程已在跑的任务 id）、`EXPORT_EMPTY`（产物只有表头、0 行数值）、`EXPORT_NO_OUTPUT`、`PROJECT_IN_USE`、`SETUP_NOT_FOUND`。
- **`EXPORT_STALLED`**：脚本日志长时间无新增、也没有产物 ⇒ 判定 GUI 卡在模态框（实测：输出目录不存在时 LASPCEM 弹窗等人，旧版会白等到超时，调用方只看到 MCP 超时）。停滞阈值取 `min(60 s, timeout_seconds/2)`（窗口被缩到 30 s 时也能触发）。返回体带 `wait_reason`（`no_output`/`script_failed`/`exited`/`stalled`/`timeout`）。
- **输出目录自动创建**：`output_path` 的父目录不存在时会先 `mkdir -p`；建不出来/不可写直接 `INVALID_PATH`，**不启动 GUI**（这是上面那次挂死的根因）。
- **结果目录审计**：成功/失败返回体都带 `results_dir_before` / `results_dir_after`（`{exists, files, bytes}`）与 `results_dir_changed`，可据此判断“这次调用有没有动结果目录”。
- **结果失效快速失败**：`is_solved=True` 但结果目录为空时，等待窗口自动缩到 **30 s**（默认 600 s），返回 `EXPORT_NO_OUTPUT` 并指出"疑似结果已失效（GUI Message 面板实测 error 892，旧版报 167）"，实测 32 s 返回（原 92 s）。
- **结果目录（`<工程名>/1_Result`）不是硬门槛**：实测 BGA 工程把结果目录删掉后仍能导出（`.sem` 自带结果数据，打开工程时目录会被重建，4.2 s 出 91 行）。所以只在返回里记 `results_present_before`，真正导不出来由 `EXPORT_NO_OUTPUT` 兜底。
- 成功时带 `data_rows`（数出来的数据行数，本次实测 91 行）与 `sweeping_parameters_auto`；自动探测不到设计变量时返回 `warning`。

### `build_laspcem_report`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 是 | — | .sem 工程文件绝对路径。 |
| `setup_name` | `string` | 否 | `""` | setup 名；默认从 .sem 自动探测（求解过的是 Setup1(FEM) 这种）。 |
| `report_name` | `string` | 否 | `"Sparameter_1"` | 报告名，默认 "Sparameter_1"。 |
| `solution_name` | `string` | 否 | `""` | 解名称；默认 = 算法_<setup 基名>（如 FEM_Setup1）。 |
| `timeout_seconds` | `integer` | 否 | `600` | 建报告阶段最长等待秒数，默认 600。 |
| `port_count` | `integer` | 否 | `0` | 端口数（决定画哪些 S(i,j)）；0 = 自动（看同目录 Touchstone 后缀，兜底 2）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "build_laspcem_report",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem",
      "report_name": "PostmanSParameters"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

> 同导出：**只对已求解工程生效**，未求解立刻 `SOLVE_REQUIRED`；
> 要"先求解再建报告"，用 `run_laspcem_solve_async(…, then_report=True)`。


```python
from servers.laspcem.launcher import build_laspcem_report

build_laspcem_report(sem_path: str, setup_name: str = "", report_name: str = "Sparameter_1",
                     solution_name: str = "", timeout_seconds: int = 600,
                     port_count: int = 0) -> dict
```

给**已求解**的 .sem 工程建 S 参数网络报告（`report.CreateNetworkPlot` + `SaveAs`）；未求解立刻返回 `SOLVE_REQUIRED`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 是 | — | .sem 文件绝对路径 |
| `setup_name` | str | 否 | 自动探测 | setup 名（显示名） |
| `report_name` | str | 否 | Sparameter_1 | 报告名 |
| `solution_name` | str | 否 | `算法_<setup基名>` | 解名 |
| `timeout_seconds` | int | 否 | 600 | 建报告阶段最长等待秒数 |
| `port_count` | int | 否 | 0（自动） | 端口数 → 决定画哪些 S(i,j)；自动时看同目录 Touchstone 后缀，兜底 2 |

返回：`{"success": true, "report_name": "Sparameter_1", "verified": true, "elapsed_seconds": 3.1, "script_exit_code": 1,
"artifacts": [{"type": "report", "path": "<.sem 工程>", "generated_by": "build_laspcem_report"}], "file_uri": "file:///...", "download_url": "...", "markdown_link": "...", "script_log": "...", "message": "..."}`
> 报告没有独立文件（建在 .sem 工程内部），产物挂在 `.sem` 上（可下载后用 LASPCEM 打开看报告）。
`verified=true` 表示工程确实被 `SaveAs` 改写过（报告已落盘），不代表报告内容已校验。

> ⚠️ **`success` / `verified=true` 只说明「报告对象已写进工程」，不代表工程里有可用的仿真结果**。
> 2026-11-13 实测（Horn 副本，结果失效即 GUI 面板 error 892）：`build_laspcem_report` **3.4 s 成功**，
> 而同工程的 `export_laspcem_snp` **30.4 s 失败**（`EXPORT_NO_OUTPUT`）—— 建报告只写对象、不读结果，
> 所以两者结论相反是正常的。要判断结果是否可用，看 `export_laspcem_snp` 或 `results_dir`。

**`verified=false` 就是失败**（`script_exit_code` 恒为 1，不是判据）：脚本执行了但工程没被改写时返回
`REPORT_NOT_VERIFIED`（`success=false`、`retryable=true`，`details` 带 `verified` / `script_exit_code` /
`report_name` / `port_count` 与 `script_output`）。其余失败码：`REPORT_TIMEOUT`（等满 `timeout_seconds`
仍未见改写）、`SOLVE_REQUIRED`（工程未求解）、`PROJECT_IN_USE`、`SETUP_NOT_FOUND`。

### `import_aedt_as_sem`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `aedt_path` | `string` | 是 | — | 源 `.aedt` 文件绝对路径。 |
| `output_dir` | `string` | 否 | `""` | `.sem` 输出目录，默认与 `.aedt` 同目录。 |
| `ansys_version` | `string` | 否 | `"2020.2"` | 源文件 ANSYS 版本，默认 "2020.2"。 |
| `with_geometry_parameters` | `boolean` | 否 | `true` | 是否带上几何参数（默认 True）。 |
| `delete_operand_parts` | `boolean` | 否 | `true` | 是否删除布尔运算的 operand 体（默认 True）。 |
| `delete_coordinate_systems` | `boolean` | 否 | `false` | 是否删除坐标系（默认 False）。 |
| `background` | `boolean` | 否 | `true` | 后台导入（异步，默认 True）。 |
| `compatible` | `boolean` | 否 | `true` | 兼容模式（默认 True）。 |
| `timeout_seconds` | `integer` | 否 | `900` | 等 `.sem` 出现的最长秒数，默认 900。 |
| `settle_seconds` | `integer` | 否 | `8` | 多设计导出的收尾窗口：出现过 .sem 后连续这么多秒没有新 design 落地才算导完 （默认 8 s；单个 design 的 aedt 也可以传 0 求最快返回）。 |
| `expected_designs` | `integer` | 否 | `0` | 该 `.aedt` 有几个 design；0 = 自动从 `.aedt` 里扫（启发式，二进制文件靠 ASCII 串数 `DesignName`，可能数错）。确认过个数就直接传，返回体 `design_count_source` 会标明用的是 `caller` 还是 `aedt_scan`。 **多设计**：一次 Import 会把 aedt 里**所有 design** 都导成各自的 `.sem` （实测 5 个 design 8 秒内连出 5 份），全部产物在 `sem_paths` 里，`sem_path` 是第一个。 |

**请求体示例**

> 将 ansys_version 改为源 AEDT 文件对应的版本。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "import_aedt_as_sem",
    "arguments": {
      "aedt_path": "D:/MCP-Sandbox/hfss/demo.aedt",
      "output_dir": "D:/MCP-Sandbox/laspcem",
      "ansys_version": "2020.2"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.laspcem.launcher import import_aedt_as_sem

import_aedt_as_sem(aedt_path: str, output_dir: str = "", ansys_version: str = "2020.2",
                    with_geometry_parameters: bool = True, delete_operand_parts: bool = True,
                    delete_coordinate_systems: bool = False, background: bool = True,
                    compatible: bool = True, timeout_seconds: int = 900,
                    settle_seconds: int = 8, expected_designs: int = 0) -> dict
```

把 ANSYS HFSS `.aedt` 导入 LASPCEM 并生成 `.sem` 工程（等价 GUI 的 Import）。脚本照抄录制：`app.New(0)` → 关掉空的 `Untitled 0` → `aedt.Import({...})`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `aedt_path` | str | 是 | — | 源 `.aedt` 绝对路径 |
| `output_dir` | str | 否 | 与 aedt 同目录 | `.sem` 输出目录 |
| `ansys_version` | str | 否 | `2020.2` | 源文件 ANSYS 版本 |
| `with_geometry_parameters` | bool | 否 | True | 带上几何参数 |
| `delete_operand_parts` | bool | 否 | True | 删除布尔运算 operand 体 |
| `delete_coordinate_systems` | bool | 否 | False | 删除坐标系 |
| `background` | bool | 否 | True | 后台导入（异步） |
| `compatible` | bool | 否 | True | 兼容模式 |
| `timeout_seconds` | int | 否 | 900 | 等 `.sem` 出现的最长秒数 |
| `expected_designs` | int | 否 | 0 | 该 `.aedt` 有几个 design；0 = 自动从 `.aedt` 里扫（启发式：数 `DesignName=`，二进制文件靠 ASCII 串，可能数错）。确认过个数就直接传，返回体 `design_count_source` 标明用的是 `caller` 还是 `aedt_scan` |
| `settle_seconds` | int | 否 | 8 | 收尾稳定窗口：凑齐 design 数后，连续这么多秒没有新 `.sem` 落地才算导完。单设计自动降到 2 s。返回体里 `settle_window_used` 是**实际生效**的窗口（multi-design 时 `min(settle,2)`），`settle_stall_timeout_seconds` 是"凑不齐就放弃"的停滞阈值（`max(4×settle,30)`） |

> **一个 aedt 里有多个 design 时，一次 Import 会把它们全部导成各自的 `.sem`**
> （实测 5 个 design 在 8 秒内连出 `-ATT0dB.sem` … `-ATT4dB.sem`）。
> 全部产物在 `sem_paths`（`sem_count` 为个数），`sem_path` 是第一个。
> 数量对账：`expected_designs`（从 `.aedt` 里数出的 design 数）/ `received_designs`（实收 `.sem` 数）。
> 收工按**数量**判：expected 已知时没凑够不会按 settle 收手（避免慢 design 落地间隔 >8 s 被 `_terminate` 掐掉），
> 但仍受 `timeout_seconds` 与"长时间无新文件（≥max(4×settle,30)s）"兜底；少收时返回体带
> `warning`（"只收到 N 个 .sem"），不再静默。
> `setup_candidates` / `setup_name` 在 `.sem` 里锚不到 setup 名（名字不叫 `Setup*`，如 `RF`）时
> 会回源 `.aedt` 的 SolveSetups 块名。

要点：
- `background=True` 时导入是**异步**的 —— 工具轮询 `output_dir` 里**新出现/被改写**的 `.sem`，拿到文件后关闭 GUI，不按输入文件名硬推（`CPWG-1.aedt` 实测产出 `CPWG-1-HFSSDesign1.sem`，名字来自 aedt 内的 design 名）。
- 返回里带 `is_solved` / `setup_name` / `setup_candidates`，新导入的工程应为 `is_solved=false`，正好可以接着调 `export_laspcem_snp`（会自动先求解）。
- **自动清理副产物**：导入会生成同名建模脚本 `<工程名>.py`（如 `TSV_SL-HFSSDesign1.py`），工具在拿到 `.sem` 后删除**本次生成**的那份（回传 `removed_scripts`）；用户原有的同名/其它 `.py` 不动。同时清掉残留锁 `~$<工程名>.lock`（`stale_lock_removed`）。
- 失败码：`IMPORT_NO_OUTPUT`（没产出 `.sem`）、`INVALID_PATH`、`IMPORT_FAILED`。

### `get_laspcem_setup`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 是 | — | .sem 工程文件绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_laspcem_setup",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

> 除求解设置外，还回传**工程状态三态**与结果目录审计（只读）：
> `state` = `solved_ok`（解记录+结果都在，可直接导出）/ `results_missing`（有解记录但结果被删，
> 导出会失败并报 error 167）/ `unsolved`（没求解），并给出 `next_action` 与 `hint`。
> 实测 BGA 工程：`{"state": "results_missing", "results_present": false, "next_action": "run_laspcem_solve_async"}`。


```python
from servers.laspcem.launcher import get_laspcem_setup

get_laspcem_setup(sem_path: str) -> dict
```

读取 .sem 工程当前配置的求解设置参数（cem.EditSolution 那套键，约 64 个），直接从二进制文件提取，无需打开 LASPCEM。double 型字段（扫频 RangeStart/RangeEnd/RangeStep、Frequency）在 .sem 记录里只有引用序号、无数值，
**直接从 `setup` 里省略**（不再给恒 null 的键）并列入 `unresolved_double_keys`；需要扫频实际范围请用 `sweep`。

补充两个可用的替代口径（都是落盘事实）：
- `setup_name` / `setup_candidates`：`.sem` 里能锚定就用锚定值；setup 名不叫 `Setup*`（实测 `RF`）时回落到
  结果目录的 `1_Result/RecordID.log`（`RF:*:FEM:*:1`）。
- `sweep`：实测扫频概况 —— `sweep_total` / `sweep_done` / `sweep_first_mhz` / `sweep_last_completed_mhz`（最后**已完成**频点）/ `sweep_end_mhz`（扫频上界，只有 `sweep_range_complete=true` 时才给值）/ `sweep_range_complete`，
  来源 `1_Result/Design_POST/Design.net`（求解前退化为 `samplepoints_*.spt` 的点数）。
  这里**只放 `sweep*` 字段**：`post_dir_files` 属求解失败诊断（且是"本次增量"口径），放进 sweep 会被误读。
  实测 407 点 / 0.001–20 GHz，弥补 RangeStart/End/Step 读不出的缺口。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `sem_path` | str | 是 | — | .sem 文件绝对路径 |

返回：`{"success": true, "sem_path": "...", "setup": {...}, "count": N, "resolved_count": M, "unresolved_double_keys": [...], "warning"?: "..."}`。
`count` = 尝试解析的键总数（`_SETUP_KEYS` 长度），`resolved_count` = `setup` 里真正取到值的键数；两者之差就是省略/缺失的键。

### 实测案例：`CPW_SL.aedt` → `.sem` → 求解（2026-11-25，可复现）

源文件：`C:\Users\JGL\Desktop\CPW_SL.aedt`（312,666 B，`Design = HFSSDesign1`，`SolutionType=DrivenModal`，
`Setup1` 中心频率 5 GHz，扫频点见下方 `.sd` 记录：1 / 3.25 / 5.5 / 10 GHz）。
环境：AEDT `C:\Program Files\AnsysEM\AnsysEM20.2\Win64\ansysedt.exe`（2020 R2）、
LASPCEM `D:\LASPCEM_2026\bin\laspcem.exe`。

1. `import_aedt_as_sem("C:\Users\JGL\Desktop\CPW_SL.aedt")` → `C:\Users\JGL\Desktop\CPW_SL-HFSSDesign1.sem`
   （260,979 B，**14.5 s**），`is_solved=false`，`setup_name="Setup1(FEM)"`、`setup_candidates=["Setup1(FEM)","Setup1"]`；
   自动删掉 `~$CPW_SL-HFSSDesign1.lock` 与 `CPW_SL-HFSSDesign1.py`。注意 `script_exit_code=1` 与 `success=true` 并存是常态。
2. `open_laspcem_project` → 新起 GUI 实例（`running_instances=[11304]`，`reused_existing=false`）；
   cmdline = `laspcem.exe ...\CPW_SL-HFSSDesign1.sem`，2 min 后落字面锁 `~$CPW_SL-HFSSDesign1.lock`。
3. 此时 `run_laspcem_solve_async(sem_path, then_export=true)` → **0.13 s 回 `PROJECT_IN_USE`**（PID 11304），
   solve=FAILED、export=PENDING —— 即本节开头「并发限制」。正确顺序是**先求解、后开 GUI**；
   或先 `close_laspcem_project` 再求解。
4. HFSS 侧 `open_hfss_project` 冷启动 **146.6 s** 后返回 `OPEN_TIMEOUT`（`lock_present=true`、
   `lock_pid=48984` = 自己刚起的进程，属自锁）；`get_hfss_project_info` 显示 `open_projects=["CPW_SL"]`、
   `active_design="HFSSDesign1"`、`com_available=true` → **工程其实已打开，不要重试**（重试会多起实例）。
5. `start_hfss_analysis_async(project_path, "HFSSDesign1", "Setup1")` **16 s** 结束却报
   `status=UNKNOWN` / `result_verified=false` / `aedt_refresh_error=GetAppDesktop.AreThereSimulationsRunning`；
   磁盘证据证明求解成功：`CPW_SL.aedtresults/HFSSDesign1.results/current.ngmesh`（1901 tets）、
   `DV312_S61_V303_F334_SU.txt` 内 `Success 1`、`HFSSDesign1.asol_priv` 末尾
   `M(VID=312, Ver=258, File='DV312_SOL61_M0_V336.sd')` + `SolverUsage` 四个频点。
   → 判成败看 `<工程>.aedtresults/<Design>.results/` 里的求解记录：`*_SU.txt`（离散/Auto
   扫频的频点记录）或 `*.su`（自适应 pass 记录）里有 `Success 1` 即算成功；别把 UNKNOWN
   当失败重跑。
   > 2026-12 更正：早期版本只认 `*_SU.txt`，导致 Fast 扫频（软 IP 模板）和单频求解恒判
   > FAILED。落盘形态取决于 **SetupType + sweep Type**，与 AEDT 版本无关（同为 HFSS2019
   > 内核）：`HfssDriven` + `Discrete` → 每个离散频点一份 `*_SU.txt`；`HfssDrivenAuto`
   > （扫频类型写在 setup 级，实测 `Type='Interpolating'`，1–50 GHz/501 点）→ 也落
   > `*_SU.txt`（真机 14 份、共用同一收敛网格）；`HfssDriven` + `Fast` / `Interpolating`
   > → 只落自适应 pass 的 `*.su`。
   > 样本提醒：上述结论来自少数工程，同一软 IP 模板派生的多份工程（同 design ID / 同
   > setup 号）只算一个独立样本，别把「某台机跑过的形态」当成机器属性。
   >
   > 次级坑：求解成功后本服务会自动收掉 AEDT，而 `export_hfss_snp` 需要 AEDT 在跑 →
   > 先 `open_hfss_project` 再导出（否则回 `AEDT_NOT_RUNNING` + `suggested`）。
   >
   > 模板侧 workaround（真机实验矩阵 2026-12）：同一模板把扫频从 `Fast` 改成
   > `Discrete`（三个频点）后，`start_hfss_analysis_async` → `export_hfss_snp` 全链通过
   > （每离散频点落一份 `*_SU.txt`）。代价是逐点求解、1281 点会时间爆炸 —— 只适合验证，
   > 不适合生产；回归用例工程 `work/BPF5_SWEEP_DISC.aedt`。
   > `Fast` / `Interpolating` 是否落 `*_SOL*.sd` 尚未真机确认，因此这类 setup 若只见到
   > `*.su`，任务按「结局未确认」处理（`sweep_confirmed=false` → `status=UNKNOWN`），
   > 既不判死也不报成功。

---

### `run_laspcem_solve_async`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_path` | `string` | 是 | — | `.sem` 工程绝对路径。 |
| `setup_name` | `string` | 否 | `""` | 求解 setup 名；留空自动探测。传错名字会**立刻**返回 SETUP_NOT_FOUND（不进队列）。 |
| `timeout_seconds` | `integer` | 否 | `7200` | 求解超时（后台线程内生效）。 |
| `stall_seconds` | `integer` | 否 | `900` | 卡死判定：求解器还在、但日志/工程文件这么久没写入 ⇒ SOLVE_STALLED；0 = 关闭。 CPU 满烧但零 I/O（自旋/MPI 死等）也算卡死，判据见 file_quiet_seconds。 |
| `file_quiet_seconds` | `integer` | 否 | `300` | CPU 在涨但文件这么久（默认 300 s）没写 ⇒ 开始怀疑自旋，累计到 stall_seconds 判 `cpu_spin_no_io`。调小更早发现卡死，调大更宽容（长模态/超大网格）。 |
| `then_export` | `boolean` | 否 | `false` | 求解完成后自动导出 sNp（服务端执行，结果在 `export_result`）。 |
| `then_report` | `boolean` | 否 | `false` | 求解完成后自动建报告（结果在 `report_result`）。 |
| `export_path` | `string` | 否 | `""` | 指定 sNp 输出路径；留空落到默认产物目录（<result_dir>/export_laspcem_snp_<时间戳>.sNp，实际后缀按端口数 .s2p/.s4p）。 |
| `report_name` | `string` | 否 | `"Sparameter_1"` | 报告名，默认 Sparameter_1。 |
| `port_count` | `integer` | 否 | `0` | 报告曲线端口数；0 = 自动（按 sNp 后缀推断，兜底 2）。 |
| `retry_on_early_exit` | `boolean` | 否 | `true` | 求解器在自适应阶段被提前终止（`SOLVER_EXITED_EARLY`）时自动重跑 （默认 True）。实测这类中断模型/设置都没有报错，重跑通常能过。 |
| `retry_attempts` | `integer` | 否 | `2` | 最多重跑几次（默认 2，合计最多 3 次）。实测同一工程可能连续失败两次， 所以别设成 1。返回体 `solve_attempts` 是实际次数，`solve_result.attempts_history` 是触发重试的每次失败摘要（阶段/轮数/产物数/当时命令行；不含最终一次，最终结果见 `solve_result` 本身）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "run_laspcem_solve_async",
    "arguments": {
      "sem_path": "D:/MCP-Sandbox/laspcem/demo.sem",
      "then_export": true
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

提交 LASPCEM 求解任务（异步，立即返回 task_id）

```python
run_laspcem_solve_async(sem_path: string, setup_name: string = "", timeout_seconds: integer = 7200, stall_seconds: integer = 900, file_quiet_seconds: integer = 300, then_export: boolean = false, then_report: boolean = false, export_path: string = "", report_name: string = "Sparameter_1", port_count: integer = 0, retry_on_early_exit: boolean = true, retry_attempts: integer = 2) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `sem_path` | string | 是 | `.sem` 工程绝对路径。 |
| `setup_name` | string | 否 | 求解 setup 名；留空自动探测。传错名字会**立刻**返回 SETUP_NOT_FOUND（不进队列）。 |
| `timeout_seconds` | integer | 否 | 求解超时（后台线程内生效）。 |
| `stall_seconds` | integer | 否 | 卡死判定：求解器还在、但日志/工程文件这么久没写入 ⇒ SOLVE_STALLED；0 = 关闭。CPU 满烧但零 I/O（自旋/MPI 死等）也算，判据见 `file_quiet_seconds`。 |
| `file_quiet_seconds` | integer | 否 | CPU 在涨但文件这么久（默认 300 s）没写 ⇒ 开始怀疑自旋，累计到 `stall_seconds` 判 `cpu_spin_no_io`。调小更早发现卡死，调大更宽容（长模态/超大网格）。 |
| `then_export` | boolean | 否 | 求解完成后自动导出 sNp（服务端执行，结果在 `export_result`）。 |
| `then_report` | boolean | 否 | 求解完成后自动建报告（结果在 `report_result`）。 |
| `export_path` | string | 否 | 指定 sNp 输出路径；留空落到默认产物目录（`<result_dir>/export_laspcem_snp_<时间戳>.sNp`，实际后缀按端口数 .s2p/.s4p）。 |
| `report_name` | string | 否 | 报告名，默认 Sparameter_1。 |
| `port_count` | integer | 否 | 报告曲线端口数；0 = 自动（按 sNp 后缀推断，兜底 2）。 |
| `retry_on_early_exit` | boolean | 否 | 求解器在自适应阶段被提前终止（`SOLVER_EXITED_EARLY`）时自动重跑，默认 `true`。 |
| `retry_attempts` | integer | 否 | 最多重跑几次，默认 `2`（合计最多 3 次）。实测同一工程可能连续失败两次（ATT1dB 13:38 失败 → 13:39 重试又失败 → 14:00 第三次才过），别设成 1。返回体 `solve_attempts` = 实际次数（**恒存在**），`solve_result.attempts` 同值、`solve_result.attempts_history` = 每次失败的摘要（`attempt` / `stage` / 轮数 / `post_dir_files` / `last_solver_cmdline`），**没重试过时是空列表而不是缺键**。 |

example: `{"sem_path": "<string>", "then_export": true}`

### `run_laspcem_solve_batch_async`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `sem_paths` | `string[]` | 是 | — | `.sem` 绝对路径列表（≥1，重复项自动去重）。 |
| `setup_name` | `string` | 否 | `""` | setup 名；留空各自自动探测。显式传时**每个**工程都必须有这个 setup，否则立刻报错。 |
| `then_export` | `boolean` | 否 | `true` | 每个工程求解完成后自动导出 sNp（默认 True）。 |
| `export_dir` | `string` | 否 | `""` | sNp 输出目录；空 = 默认产物目录。非空时文件名取 `<sem 文件名>.s<N>p`。 |
| `timeout_seconds` | `integer` | 否 | `7200` | 单个工程求解超时。 |
| `stall_seconds` | `integer` | 否 | `900` | 单个工程卡死判定（0 = 关闭）。 |
| `file_quiet_seconds` | `integer` | 否 | `300` | CPU 在涨但文件这么久没写 ⇒ 开始算自旋，累计到 stall_seconds 判卡死。 |
| `retry_on_early_exit` | `boolean` | 否 | `true` | 求解器在自适应阶段被提前终止（SOLVER_EXITED_EARLY）时自动重跑。 |
| `retry_attempts` | `integer` | 否 | `2` | 最多重跑几次（默认 2，合计最多 3 次），策略同 run_laspcem_solve_async。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "run_laspcem_solve_batch_async",
    "arguments": {
      "sem_paths": [
        "D:/MCP-Sandbox/laspcem/demo.sem",
        "D:/MCP-Sandbox/laspcem/demo2.sem"
      ],
      "then_export": true
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

批量求解 + 导出：一次提交多个 `.sem`（典型来源是 `import_aedt_as_sem` 对多 design 的 `.aedt` 返回的 `sem_paths`），串行跑完逐个出 sNp。

```python
run_laspcem_solve_batch_async(sem_paths: list[string], setup_name: string = "", then_export: boolean = true, export_dir: string = "", timeout_seconds: integer = 7200, stall_seconds: integer = 900, file_quiet_seconds: integer = 300, retry_on_early_exit: boolean = true, retry_attempts: integer = 2) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `sem_paths` | list[string] | 是 | `.sem` 绝对路径列表（≥1，重复项自动去重；任一路径不存在 ⇒ 立刻 `INVALID_PATH`，不排队） |
| `setup_name` | string | 否 | setup 名；留空各自自动探测。显式传时**每个**工程都必须有这个 setup，否则立刻报错 |
| `then_export` | boolean | 否 | 每个工程求解完成后自动导出 sNp（默认 `true`） |
| `export_dir` | string | 否 | sNp 输出目录；空 = 默认产物目录。非空时文件名取 `<sem 文件名>.s<N>p` |
| `timeout_seconds` | integer | 否 | **单个工程**求解超时（不是整个批量） |
| `stall_seconds` | integer | 否 | **单个工程**卡死判定，0 = 关闭 |
| `file_quiet_seconds` | integer | 否 | CPU 在涨但文件这么久没写 ⇒ 开始算自旋，累计到 `stall_seconds` 判卡死 |
| `retry_on_early_exit` / `retry_attempts` | boolean / integer | 否 | 早退自动重跑策略，同 `run_laspcem_solve_async` |

返回（提交时）：`{"success": true, "task_id": "…", "status": "QUEUED", "total": 2, "sem_paths": [...], "steps": ["<design1>", "<design2>"]}`

查询（`laspcem_solve_query`）完成体：

```json
{"success": false, "status": "FAILED", "total": 2, "succeeded": 1, "failed": 1,
 "snp_paths": ["C:/.../d1.s2p"],
 "per_sem": [
   {"sem_path": "C:/.../d1.sem", "design": "d1", "success": true,  "snp_path": "C:/.../d1.s2p", "data_rows": 607, "error_code": null},
   {"sem_path": "C:/.../d2.sem", "design": "d2", "success": false, "snp_path": null, "error_code": "SOLVE_STALLED", "message": "求解卡住…"}
 ]}
```

- **部分成功**：`success=false` 但 `succeeded/failed` 与 `per_sem` 给足明细；顶层 `error_code` 取第一个失败项（或 `LASPCEM_BATCH_PARTIAL`），成功项的 sNp 已在 `snp_paths` 里，不会因为另一个 design 失败而丢。
- 运行中 `laspcem_solve_query` 的进度字段跟着**当前在跑的 design** 走，另有 `batch_index` 表示第几个。
- 批量内部逐个 `project_registry.acquire/release`，并发对相邻 design 调 `export_laspcem_snp` 仍会被 `PROJECT_IN_USE` 挡住，不会两个实例抢同一个 `.sem`。
- 单个工程仍走 `run_laspcem_solve_async` 的同一套判据（早退重试 / 补 SaveAs / 卡死清洗），没有第二份实现。

### `laspcem_solve_query`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | run_laspcem_solve_async 返回的 task_id。 |
| `wait_seconds` | `integer` | 否 | `0` | 阻塞等待上限（秒），默认 0 = 立即返回快照；会被 clamp 到 [0, 120]。 短求解（导出、已完成的求解）可以用它一次拿到终态；超过 120 s 的求解仍应轮询。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "laspcem_solve_query",
    "arguments": {
      "task_id": "<LASPCEM 求解 task_id>",
      "wait_seconds": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

查询 LASPCEM 求解任务（配合 run_laspcem_solve_async 的 task_id）。

```python
laspcem_solve_query(task_id: str, wait_seconds: int = 0) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | string | 是 | run_laspcem_solve_async 返回的 task_id。 |
| `wait_seconds` | int | 否 | 阻塞等待上限（秒），0 = 立即返回；clamp 到 [0, 120]。 |

example: `{"task_id": "<string>", "wait_seconds": 60}`

运行中除 `phase` / `elapsed_seconds` / `adapt_iterations` / `last_log_line` 外，还带三个「还在动吗」的判据
（光看 `last_log_line` 内容不变是看不出卡死的）：`log_age_seconds`（日志多久没写）、`sem_age_seconds`、
`solver_cpu_busy_pct`（≈100 且 `log_age_seconds` 很大 ⇒ 求解器在自旋，不是真在算）、
`solver_count` / `solver_cpu_seconds`、`solver_rank_expected` / `solver_rank_actual` / `solver_rank_mismatch`
（`mpiexec -n N` 与实际 `phofem` 进程数，不一致就是 MPI rank 没起齐）、`solver_mpi_parent_missing`
（`phofem` 还在但 `mpiexec` 已经没了 ⇒ 求解器成了孤儿，这时解析不到 `-n N`，只看 mismatch 会漏）。

还会带**扫频进度**
（来自 `1_Result/Design_POST/Design.net`，扫频阶段 `Prog.log` 不再前进，只有它还在长）：
`sweep_total` / `sweep_done` / `sweep_percent` / `sweep_first_mhz` / `sweep_last_completed_mhz` / `sweep_end_mhz` / `sweep_range_complete` / `sweep_source`。

### `laspcem_task_list`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

无工具参数，发送 `"arguments": {}` 即可。

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "laspcem_task_list",
    "arguments": {}
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

列出 LASPCEM 后台任务（含 operation=solve、phase、steps、状态与耗时）。

```python
laspcem_task_list() -> dict
```

`status` 是**按 steps 聚合的业务状态**，`runner_status` 才是任务体自身的执行态：
求解/导出失败时 `runner_status` 仍可能是 `SUCCEEDED`（任务体正常 return 了一个 `success=false` 的结果），
此时 `status=FAILED` 并带 `error_code` / `message`。
内存 state 被查询回收后，steps 从任务体返回值还原，不再退化成 `UNKNOWN → SUCCEEDED`。
`error_code` / `message` / `retryable` 是**固定字段**（未失败时为 `None`），扫表不用判空。

### `laspcem_task_cancel`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | run_laspcem_solve_async 返回的 task_id。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "laspcem_task_cancel",
    "arguments": {
      "task_id": "<LASPCEM 求解 task_id>"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

取消 LASPCEM 求解任务（求解/导出/建报告 任一阶段都能取消）。

```python
laspcem_task_cancel(task_id: string) -> dict
```

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `task_id` | string | 是 | run_laspcem_solve_async 返回的 task_id。 |

example: `{"task_id": "<string>"}`

---

## 微波计算（8 个）

> 本地纯计算。业务字段在顶层。数值问题见[审查报告第三节](./审查报告.md#三数值崩溃--静默错值p1已实测复现)。

### `calculate_transline`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `transline_type` | `string` | 是 | — | 传输线类型 microstrip / stripline / gcpw / coax。 |
| `er` | `number` | 是 | — | 相对介电常数（>0）。 |
| `freq` | `number` | 是 | — | 工作频率 GHz（>0）。 |
| `width` | `number / null` | 否 | `null` | 线宽 mm（算阻抗时提供，与 z0 二选一）。 |
| `z0` | `number / null` | 否 | `null` | 特性阻抗 ohm（算线宽时提供，与 width 二选一）。 |
| `h` | `number / null` | 否 | `null` | 基板厚度 mm（microstrip/stripline/gcpw 必填；coax 忽略）。 |
| `t` | `number` | 否 | `0.035` | 导体厚度 mm，默认 0.035。 |
| `gap` | `number / null` | 否 | `null` | 接地共面波导槽宽 mm（仅 gcpw）。 |
| `d_in` | `number / null` | 否 | `null` | 同轴内导体直径 mm（仅 coax）。 |
| `d_out` | `number / null` | 否 | `null` | 同轴外导体内径 mm（仅 coax）。 |
| `tand` | `number` | 否 | `0.0` | 损耗角正切，默认 0。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "calculate_transline",
    "arguments": {
      "transline_type": "microstrip",
      "er": 4.4,
      "freq": 2.45,
      "z0": 50,
      "h": 0.8
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.tools import calculate_transline

calculate_transline(transline_type: str, er: float, freq: float, width=None, z0=None, h=None,
                    t: float = 0.035, gap=None, d_in=None, d_out=None, tand: float = 0.0) -> dict
```

计算四种传输线的**特性阻抗或线宽**（给 `z0` 求 `width`，或给 `width` 求 `z0`）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `transline_type` | str | 是 | — | `microstrip` / `stripline` / `gcpw`（接地共面波导）/ `coax` |
| `er` | float | 是 | — | 介质相对介电常数 |
| `freq` | float | 是 | — | 频率（GHz） |
| `width` / `z0` | float | 否 | None | 二选一：给 `z0` 求线宽，或给线宽求 `z0` |
| `h` | float | 否 | None | 介质厚度（mm）；coax 用 `d_in`/`d_out` |
| `t` | float | 否 | 0.035 | 铜厚（mm）= 35 µm |
| `gap` | float | 否 | None | gcpw 槽宽 |
| `d_in` / `d_out` | float | 否 | None | coax 内/外径 |
| `tand` | float | 否 | 0.0 | 介质损耗角正切 |

实测：4 种线型**往返自洽**（给 `z0` → 取 `width` → 回代 `z0'`，偏差 **0.0000%**；coax 手算校核 50.03 Ω）。⚠️ 物理域校验：`er` 需 ≥ 1（gcpw 需 > 1，因 TE0 截止频率/介质损耗公式会除零）、coax 需 `d_in < d_out`（否则阻抗/损耗公式除零或为负）；其余参数仍只校验 `> 0`、**无物理下限**：`z0 = 1e-9` 也会 `success: true` 并回线宽 **9.08e10 mm**。

---

### `design_wilkinson`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `h_mm` | `number` | 是 | — | 基板厚度 mm（>0）。 |
| `er` | `number` | 是 | — | 相对介电常数（>0）。 |
| `f0_ghz` | `number` | 是 | — | 中心频率 GHz（>0）。 |
| `n_sections` | `integer` | 是 | — | 级数（每臂四分之一波长节数，>=1）。 |
| `z0` | `number` | 否 | `50.0` | 端口阻抗 ohm，默认 50。 |
| `fbw` | `number / null` | 否 | `null` | 相对带宽（如 1.0=100%），与 ripple_db 二选一；都不传则按默认回波损耗 20dB。 |
| `ripple_db` | `number / null` | 否 | `null` | 通带最小回波损耗 dB（Chebyshev 等波纹）；与 fbw 同时给时以 fbw 为准。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "design_wilkinson",
    "arguments": {
      "h_mm": 0.8,
      "er": 4.4,
      "f0_ghz": 2.45,
      "n_sections": 2,
      "ripple_db": 20
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.tools import design_wilkinson

design_wilkinson(h_mm: float, er: float, f0_ghz: float, n_sections: int,
                 z0: float = 50.0, fbw=None, ripple_db=None) -> dict
```

设计多级威尔金森功分器，输出各级微带线宽 / 线长与隔离电阻值（微带尺寸委托 `calculate_transline`，两者同源）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `h_mm` | float | 是 | — | 基板厚度（mm） |
| `er` | float | 是 | — | 基板介电常数 |
| `f0_ghz` | float | 是 | — | 中心频率（GHz） |
| `n_sections` | int | 是 | — | 级数（`n=1` 为经典 λ/4 单节） |
| `z0` | float | 否 | 50.0 | 系统阻抗（Ω） |
| `fbw` / `ripple_db` | float | 否 | None | 相对带宽 / 带内波纹；二者可互换推导 |

实测（独立节点法 S 参数解算复核）：臂阻抗 **Chebyshev 综合正确**（`n=2` 在 f0 恰好 −20.04 dB、`n=3` 在 f0 精确零点；`n=1` 回经典值 70.7 Ω / 100 Ω）。

返回键：`success / h_mm / er / f0_GHz / n_sections / z0 / fbw / ripple_db / warnings / lambda0_mm / arm_z_lines / sections[{section,z_arm,width_mm,length_mm,eeff}] / isolation_resistors`。

`ripple_db` 是**模型算出的带内最差回波损耗**（小反射近似；与精确等波纹级联链独立复核偏差 0.2~0.5 dB —— 窄带高回波损耗时偏乐观 ≤0.5 dB，钳位分支偏保守 ≈0.3 dB），**不是回显入参**。

⚠️ **参数自动钳位（2026-11-18 起显式告警，不再静默）**：两种钳位共用同一上限 `fbw=1.95`：

1. 请求优于该拓扑下限（偶模 2:1 变换器 DC 失配 ≈9.2 dB，等波纹解不存在）→ 带宽趋于无限，取上限并回写实际 RL；
2. 请求带宽超过 195% → 截断到 195% 并回写实际 RL。

`fbw` 与 `ripple_db` 同时给时**以 `fbw` 为准**，并在 `warnings` 里说明 `ripple_db` 被忽略。两种情况 `warnings` 都非空，agent 必须转告用户，不能只报 `success: true`。

⚠️ **已知缺陷 W-1**。`n ≥ 2` 时，启发式拟合的隔离电阻朝输出端递减。历史验证中，`n=2` 的带内最差隔离为 **−13.30 dB**，数值优化结果约为 **−20.97 dB**。`n=4/5/6/10` 同样递减。采用多节隔离电阻前需验证带内隔离。详见[审查报告第三节](./审查报告.md#三数值崩溃--静默错值p1已实测复现)。

---

### `filter_order_lowpass`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `f_p_ghz` | `number` | 是 | — | 通带截止频率 GHz（>0）。 |
| `stopband_specs` | `number[][]` | 是 | — | 阻带规范列表，每项 [f, A]（抑制点）或 [f_lo, f_hi, A]（抑制频段），频率 GHz、抑制 dB |
| `rl_db` | `number` | 否 | `-20.0` | 通带回波损耗 dB（负值），默认 -20。 |
| `q_unloaded` | `number / null` | 否 | `null` | 谐振器无载 Q 值（None=无损），默认 None。 |
| `max_notches` | `integer` | 否 | `4` | 最大有限传输零点对数，默认 4。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "filter_order_lowpass",
    "arguments": {
      "f_p_ghz": 1.0,
      "stopband_specs": [
        [
          2.0,
          40
        ],
        [
          3.0,
          40
        ]
      ],
      "rl_db": -20.0,
      "max_notches": 4
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.filter_order.tools import filter_order_lowpass

filter_order_lowpass(f_p_ghz: float, stopband_specs: list, rl_db: float = -20.0,
                     q_unloaded=None, max_notches: int = 4) -> dict
```

估计广义切比雪夫低通滤波器的**阶数与有限传输零点**（Cameron N+2 综合 + SLSQP 零点优化）。`stopband_specs` 每项 `[f, A]`（抑制点）或 `[f_lo, f_hi, A]`（抑制频段），频率 GHz、抑制 dB。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `f_p_ghz` | float | 是 | — | 通带截止频率（GHz） |
| `stopband_specs` | list | 是 | — | 阻带规范，每项 `[f, A]` 或 `[f_lo, f_hi, A]` |
| `rl_db` | float | 否 | -20.0 | 通带回波损耗（dB，负值） |
| `q_unloaded` | float | 否 | None | 谐振器无载 Q（None=无损） |
| `max_notches` | int | 否 | 4 | 最大有限传输零点对数 |

返回：`{"success": true, "N": 阶数, "notches": 零点对数, "notches_ghz": [...], "verify_rows": [...], "solutions": [...]}`。

实测锚点：`f_p_ghz=1`、`stopband_specs=[[2, 3, 40]]` → **N=5、1 对零点 @2GHz**。

---

### `filter_order_highpass`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `f_p_ghz` | `number` | 是 | — | 通带截止频率 GHz（阻带位于其下侧，>0）。 |
| `stopband_specs` | `number[][]` | 是 | — | 阻带规范列表，每项 [f, A]（抑制点）或 [f_lo, f_hi, A]（抑制频段），频率 GHz、抑制 dB |
| `rl_db` | `number` | 否 | `-20.0` | 通带回波损耗 dB（负值），默认 -20。 |
| `q_unloaded` | `number / null` | 否 | `null` | 谐振器无载 Q 值（None=无损），默认 None。 |
| `max_notches` | `integer` | 否 | `4` | 最大有限传输零点对数，默认 4。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "filter_order_highpass",
    "arguments": {
      "f_p_ghz": 1.0,
      "stopband_specs": [
        [
          0.3,
          0.5,
          40
        ]
      ],
      "rl_db": -20.0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.filter_order.tools import filter_order_highpass

filter_order_highpass(f_p_ghz: float, stopband_specs: list, rl_db: float = -20.0,
                      q_unloaded=None, max_notches: int = 4) -> dict
```

估计广义切比雪夫高通滤波器的阶数与有限传输零点。阻带位于 `f < f_p_ghz` 一侧，`stopband_specs` 各频率须 `< f_p_ghz`。参数与返回同 `filter_order_lowpass`。

实测锚点：`f_p_ghz=1`、`stopband_specs=[[0.3333, 0.5, 40]]` → **N=5、零点 @0.5GHz**（与低通 `[2, 3]` 原型互为镜像，零点互为倒数）。

---

### `filter_order_bandstop`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `f_s1_ghz` | `number` | 是 | — | 阻带下边频率 GHz（>0）。 |
| `f_s2_ghz` | `number` | 是 | — | 阻带上边频率 GHz（> f_s1_ghz）。 |
| `stopband_specs` | `number / number[][]` | 是 | — | 阻带抑制要求——浮点数 A（整个阻带抑制 ≥A dB）， 或列表 [[f, A]] / [[f_lo, f_hi, A]]（抑制点/子带，频率 GHz）。 |
| `passband_specs` | `number / number[][]` | 是 | — | 两侧通带要求：4 数值 [f_p1, A_p1, f_p2, A_p2]（下通带边 GHz/衰减 dB/上通带边 GHz/衰减 dB），或 2 对 [[f_p1, A_p1], [f_p2, A_p2]] |
| `rl_db` | `number` | 否 | `-20.0` | 通带回波损耗 dB（负值），默认 -20。 |
| `q_unloaded` | `number / null` | 否 | `null` | 谐振器无载 Q 值（None=无损），默认 None。 |
| `max_notches` | `integer` | 否 | `4` | 最大有限传输零点对数，默认 4。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "filter_order_bandstop",
    "arguments": {
      "f_s1_ghz": 2.1,
      "f_s2_ghz": 2.2,
      "stopband_specs": 20,
      "passband_specs": [
        2.0,
        1,
        2.3,
        1
      ],
      "q_unloaded": 500
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.filter_order.tools import filter_order_bandstop

filter_order_bandstop(f_s1_ghz: float, f_s2_ghz: float, stopband_specs: float | list,
                      passband_specs: list, rl_db: float = -20.0,
                      q_unloaded=None, max_notches: int = 4) -> dict
```

估计广义切比雪夫带阻滤波器的**原型阶数 N 与陷波零点对**（物理阶数 = 2N，倒数变换法复用低通核心）。`stopband_specs` 可为浮点（整个阻带抑制 dB）或列表 `[[f, A]]` / `[[f_lo, f_hi, A]]`；`passband_specs` 为 `[f_p1, A_p1, f_p2, A_p2]` 或 `[[f_p1, A_p1], [f_p2, A_p2]]`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `f_s1_ghz` / `f_s2_ghz` | float | 是 | — | 阻带下/上边（GHz），`f_s2 > f_s1` |
| `stopband_specs` | float \| list | 是 | — | 阻带抑制要求 |
| `passband_specs` | list | 是 | — | 两侧通带要求（`f_p1 < f_s1`、`f_p2 > f_s2`） |
| `rl_db` / `q_unloaded` / `max_notches` | — | 否 | — | 同低通 |

返回：`{"success": true, "N": 原型阶数, "order_bandstop": 2N, "notches": 零点对数, "notch_freq_pairs_ghz": [[下,上],...], "f0_ghz": 阻带中心, "fbw": 相对带宽, ...}`。

实测锚点：`f_s1=2.1, f_s2=2.2`、陷波≥20dB、两侧通带≤1dB、Q=500 → **N=3（物理阶数 6）、1 对陷波 @[2.100, 2.200]GHz**。

---

### `filter_order_bandpass`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `f_p1_ghz` | `number` | 是 | — | 通带下边频率 GHz（>0）。 |
| `f_p2_ghz` | `number` | 是 | — | 通带上边频率 GHz（> f_p1_ghz）。 |
| `stopband_specs` | `number[][]` | 是 | — | 阻带规范列表，每项 [f, A]（抑制点）或 [f_lo, f_hi, A]（抑制频段），频率 GHz、抑制 dB |
| `rl_db` | `number` | 否 | `-20.0` | 通带回波损耗 dB（负值），默认 -20。 |
| `q_unloaded` | `number / null` | 否 | `null` | 谐振器无载 Q 值（None=无损），默认 None。传值时按根左移模型计损耗 （d_loss=1/(q_unloaded*fbw)，通带中心插损约 4.343*N*d_loss）， pass_max_db 为通带内最大衰减（含该插损），阶数选择不受插损影响。 |
| `max_zeros` | `integer` | 否 | `4` | 最大有限传输零点数（**个数**，非对数）。注意别与低通/高通/带阻的 max_notches （零点**对**数）混用。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "filter_order_bandpass",
    "arguments": {
      "f_p1_ghz": 1.95,
      "f_p2_ghz": 2.05,
      "stopband_specs": [
        [
          1.85,
          35
        ],
        [
          2.2,
          25
        ]
      ],
      "q_unloaded": 500
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.filter_order.tools import filter_order_bandpass

filter_order_bandpass(f_p1_ghz: float, f_p2_ghz: float, stopband_specs: list,
                      rl_db: float = -20.0, q_unloaded=None, max_zeros: int = 4) -> dict
```

估计广义切比雪夫带通滤波器的**阶数 N 与有限传输零点**（Cameron N+2 综合 + SLSQP 零点优化）。引入传输零点 k 可降低所需阶数，但受工程约束 `k ≤ N/2`；枚举在该约束被违反时停止，原因写入返回的 `stop_note`。`stopband_specs` 每项 `[f, A]`（抑制点）或 `[f_lo, f_hi, A]`（抑制频段），须落在通带两侧。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `f_p1_ghz` / `f_p2_ghz` | float | 是 | — | 通带下/上边（GHz），`f_p2 > f_p1` |
| `stopband_specs` | list | 是 | — | 阻带规范，每项 `[f, A]` 或 `[f_lo, f_hi, A]`（须在通带两侧） |
| `rl_db` | float | 否 | -20.0 | 通带回波损耗（dB，负值） |
| `q_unloaded` | float | 否 | None | 谐振器无载 Q（None=无损） |
| `max_zeros` | int | 否 | 4 | 最大有限传输零点数（非对数） |

返回：`{"success": true, "N": 阶数, "k": 零点数, "zeros_ghz": [...], "f0_ghz": 中心频率, "fbw": 相对带宽, "passband_ripple_db": 通带纹波, "N_lower_bound_no_zeros": 无零点阶数下界, "stop_note": 枚举停止原因, "solutions": [{k, N, zeros_ghz, min_margin_db, ...}]}`。

实测锚点：`f_p1=1.95, f_p2=2.05`、阻带 `[[1.85, 35], [2.20, 25]]` → **N=4、k=0**（k=1 时同样 N=4 但阻带裕量更大；k=2 违反 `k ≤ N/2` 停止）。

---

### `wilkinson_marchand_order`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `ratio` | `number` | 是 | — | 频率比（高/低），>1。 |
| `rl_db` | `number` | 否 | `15.0` | 带边隔离度指标 dB，默认 15。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "wilkinson_marchand_order",
    "arguments": {
      "ratio": 6,
      "rl_db": 15
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.filter_order.tools import wilkinson_marchand_order

wilkinson_marchand_order(ratio: float, rl_db: float = 15.0) -> dict
```

估计 Wilkinson 功分器 / Marchand 巴伦的**节数**。切比雪夫变阻综合公式对 N≥2 有效；公式给出 N=1 时用单节三端口精确响应校验带边隔离度，达标则 N=1，否则升 N=2。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `ratio` | float | 是 | — | 频率比（高/低），>1 |
| `rl_db` | float | 否 | 15.0 | 带边隔离度指标（dB） |

返回：`{"success": true, "order": N}`。实测：频率比 6:1 → **3 节**。

---

### `design_matching_network`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `source_impedance_ohm` | `number` | 是 | — | 源阻抗实部（Ω，>0）。 |
| `load_impedance_ohm` | `number` | 是 | — | 负载阻抗实部（Ω，>0，≠ 源阻抗）。 |
| `freq_ghz` | `number` | 是 | — | 工作频率（GHz，>0）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "design_matching_network",
    "arguments": {
      "source_impedance_ohm": 50,
      "load_impedance_ohm": 100,
      "freq_ghz": 2.45
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.microwave.matching_network import design_matching_network

design_matching_network(source_impedance_ohm: float, load_impedance_ohm: float, freq_ghz: float) -> dict
```

L 型匹配网络合成：已知源/负载**实阻抗**与频率，给出两元件 L 匹配的两个解（低通：串 L 并 C；高通：串 C 并 L）。元件按「串联接低阻侧、并联接高阻侧」给出。带虚部的负载、π/T 三元件网络（需指定 Q）不支持。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `source_impedance_ohm` | float | 是 | — | 源阻抗实部（Ω，>0） |
| `load_impedance_ohm` | float | 是 | — | 负载阻抗实部（Ω，>0，≠ 源阻抗） |
| `freq_ghz` | float | 是 | — | 工作频率（GHz，>0） |

返回：`{"success": true, "q": ..., "solutions": [{"type": "low_pass"/"high_pass", "series": {"kind": "L"/"C", "value_si", "unit", "reactance_ohm", "side"}, "shunt": {"kind", "value_si", "unit", "susceptance_siemens", "side"}}]}`。

实测锚点：50Ω → 100Ω @ 2.4GHz ⇒ Q=1、串 X=50Ω、并 B=0.01S，低通/高通两解的 Z_in 均回到 50+j0。

---

## 射频链路计算（5 个）

纯本地计算：不走 gRPC(50055) / ADS / SimulationAgent(17866)，**EDI.exe 没起也能用**，返回里没有任务信封。
算法层是 `servers/c++demo/` 下 C++ 原版（`mixerspuranalyzer.cpp`、`rfdynamicrangecalculator.cpp`）的逐行 Python 移植，**语义以 C++ 为准**。

### `analyze_mixer_spur`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `mixers` | `object[]` | 是 | — | Mixer 数组（至少一个 enabled），每项 {name, enabled, relation, rf_center_mhz, rf_bandwidth_mhz, if_bandwidth_mhz, rf_power_dbm, lo_power_dbm}； relation 取 low_side/high_side（接收）或 sum/diff_lo/diff_if（发射）， 缺省随 direction 走（接收=low_side、发射=sum，与 C++ GUI 切方向后的默认项一致）。 其余缺省字段按说明文档补全（rf_center_mhz 1000、rf_bandwidth_mhz 0、 if_bandwidth_mhz 1、rf_power_dbm -10、lo_power_dbm 7）；补了哪些字段会写进 返回的 warnings。`rf_center_mhz` 必须 > 0、`enabled` 必须是布尔值； relation 显式传了与 direction 不匹配的值才报错。 |
| `mixers[].name` | `string / null` | 否 | `null` | 这路混频器的名字（结果里按它回显） |
| `mixers[].enabled` | `boolean / null` | 否 | `null` | 是否参与分析（至少一路 true） |
| `mixers[].relation` | `string / null` | 否 | `null` | 接收：low_side / high_side（缺省 low_side）；发射：sum / diff_lo / diff_if（缺省 sum） |
| `mixers[].rf_center_mhz` | `number / null` | 否 | `null` | RF 中心频率 MHz（>0，缺省 1000） |
| `mixers[].rf_bandwidth_mhz` | `number / null` | 否 | `null` | RF 带宽 MHz（缺省 0） |
| `mixers[].if_bandwidth_mhz` | `number / null` | 否 | `null` | IF 带宽 MHz（缺省 1） |
| `mixers[].rf_power_dbm` | `number / null` | 否 | `null` | RF 功率 dBm（缺省 -10） |
| `mixers[].lo_power_dbm` | `number / null` | 否 | `null` | LO 功率 dBm（缺省 7） |
| `if_candidates_mhz` | `number[]` | 是 | — | 主 IF 候选点数组（MHz，非空、严格升序，重复或乱序报错）。 |
| `max_order` | `integer` | 否 | `1` | 最大杂散阶次（m+n≤max_order），默认 1。 |
| `direction` | `string` | 否 | `"receive"` | receive（杂散源=RF、输出=IF）或 transmit（杂散源=IF、输出=RF）。 |
| `require_all_mixers` | `boolean` | 否 | `true` | 多 Mixer 判定规则，True=全部通过才通过、False=任一通过即通过。 |
| `chart_if_candidates_mhz` | `number[] / null` | 否 | `null` | 图表扫描点（可选，只收集通过点与范围、不存逐点明细）。 |
| `if_candidate_step_mhz` | `number` | 否 | `1.0` | 合并主通过范围用的步长（MHz），默认 1。 |
| `chart_candidate_step_mhz` | `number` | 否 | `1.0` | 合并图表范围用的步长（MHz），默认 1。 |
| `maximum_detail_count` | `integer` | 否 | `12` | 保留明细的候选点数量，默认 12（<0=全部、0=不保留）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "analyze_mixer_spur",
    "arguments": {
      "mixers": [
        {
          "name": "MIX1",
          "enabled": true,
          "relation": "low_side",
          "rf_center_mhz": 5000.0,
          "rf_bandwidth_mhz": 200.0,
          "if_bandwidth_mhz": 2.0,
          "rf_power_dbm": -10.0,
          "lo_power_dbm": 7.0
        }
      ],
      "if_candidates_mhz": [
        100.0,
        150.0,
        200.0
      ],
      "max_order": 3,
      "direction": "receive",
      "require_all_mixers": true,
      "chart_if_candidates_mhz": [
        100.0,
        110.0,
        120.0,
        130.0,
        140.0
      ],
      "if_candidate_step_mhz": 1.0,
      "chart_candidate_step_mhz": 10.0,
      "maximum_detail_count": 12
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.rf_analysis.mixer_spur import analyze_mixer_spur

analyze_mixer_spur(mixers: list, if_candidates_mhz: list, max_order: int = 1,
                   direction: str = "receive", require_all_mixers: bool = True,
                   chart_if_candidates_mhz: list | None = None,
                   if_candidate_step_mhz: float = 1.0,
                   chart_candidate_step_mhz: float = 1.0,
                   maximum_detail_count: int = 12) -> dict
```

枚举 `m×源频 ± n×LO`（`m,n≥0`、`m+n≤max_order`、排除目标混频产物本身），判断杂散频率范围是否与目标输出频带（接收=IF、发射=RF）重叠。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `mixers` | list[dict] | 是 | — | 至少一个 `enabled`，字段见下表 |
| `if_candidates_mhz` | list[float] | 是 | — | 主 IF 候选点（MHz），**严格升序**且不含重复（乱序/重复直接 `INVALID_PARAMETERS`） |
| `max_order` | int | 否 | 1 | 最大阶次（`m+n≤max_order`） |
| `direction` | str | 否 | receive | `receive`（杂散源=RF、输出=IF）/ `transmit` |
| `require_all_mixers` | bool | 否 | true | 多 Mixer 判定：全部通过 / 任一通过 |
| `chart_if_candidates_mhz` | list[float] | 否 | null | 图表扫描点（同样严格升序） |
| `if_candidate_step_mhz` / `chart_candidate_step_mhz` | float | 否 | 1.0 | 合并连续通过点成范围用的步长 |
| `maximum_detail_count` | int | 否 | 12 | 保留明细的候选点数（`<0` 全留、`0` 不留） |

`mixers[]` 字段（缺省按默认值补全，补了哪些会写进返回的 `warnings`）：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `name` | str | `""` | 标识，不参与计算 |
| `enabled` | bool | true | 必须是**真布尔**（`"false"` 字符串报错） |
| `relation` | str | 随 `direction`：receive=`low_side`、transmit=`sum` | 接收 `low_side/high_side`、发射 `sum/diff_lo/diff_if`；**显式传错才报错**（对齐 C++ GUI 切方向后的默认项） |
| `rf_center_mhz` | float | 1000.0 | 必须 **> 0** |
| `rf_bandwidth_mhz` / `if_bandwidth_mhz` | float | 0.0 / 1.0 | 允许 0（单频点） |
| `rf_power_dbm` / `lo_power_dbm` | float | −10 / 7 | 仅界面展示，**不参与**碰撞计算 |

返回：
```python
{
    "valid": True,                        # 只代表流程跑完，有没有通过点看下面那个列表
    "enabled_mixer_count": 1,
    "passed_if_candidates_mhz": [1000.0],
    "passed_if_ranges_mhz": [[1000.0, 1000.0]],
    "candidate_results": [                # 受 maximum_detail_count 限制
        {"if_center_mhz": 1000.0, "passed": True,
         "mixer_results": [{"mixer": {...}, "lo_center_mhz": 29000.0, "passed": True,
                            "error": "", "collisions": [{"m":0,"n":1,"sign":-1,
                                                         "min_mhz":500.0,"max_mhz":500.0}]}]},
    ],
    "chart_passed_if_candidates_mhz": [], "chart_passed_if_ranges_mhz": [],
    "detail_truncated": False,           # True = 明细被 maximum_detail_count 截断（另给一条 warning）
    "warnings": ["mixers[0] 未提供 relation，按 direction=receive 的缺省关系 low_side 计算"],
}
```

⚠️ 单 Mixer 的错误（负 LO、频率范围无效）落在该 Mixer 的 `error` 里，**不把 `valid` 拉成 false**。
⚠️ **明细截断会明确告知**：`candidate_results` 受 `maximum_detail_count` 限制，C++ 口径是 `<0`=全留、`0`=**按请求不保存（不算截断、不报警）**、`>0`=最多 N 条；
只有 `>0` 且没放全时返回 `detail_truncated: true` + 一条 warning。`passed_if_candidates_mhz` 永远完整，不会因截断而少点。
⚠️ **C++ 口径**：`absoluteRange` 把 `±X` 折成同一区间，所以 `m=0,n=1`（LO 自身泄漏）会出 `sign=±1` 两条 `min/max` 完全相同的明细——原版行为，**勿去重**（`tests/test_rf_tools.py::test_spur_lo_leakage_reported_for_both_signs_like_cpp` 锁着）。
⚠️ **两类诊断 warning（不改判定）**：① `require_all_mixers=false` 时，算不出来的 Mixer（负 LO / 频率范围无效）会点名——它按"不通过"计入"任一通过"，别误当该路无杂散；② 扫描步长小于候选点最小间隔时范围不会合并（容差 `step×1.01`），会按点各成一段。

实测锚点：RF 30 GHz / 带宽 200 MHz、`low_side`、order=3、IF 0.5~3 GHz → 6 点全通过（低边下 3 阶内只有 IF 谐波可能落带内，全通过是正常结果）；order=5、IF=15 GHz → 命中 `(0,1,±1)`、`(1,3,−1)`、`(2,3,−1)`。

---

### `calculate_rf_dynamic_range`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `noise_figure_db` | `number` | 是 | — | 链路等效总噪声系数（dB，≥0）。 |
| `input_p1dbm` | `number` | 是 | — | 输入 1dB 压缩点（dBm，可为负）。 |
| `bandwidth` | `number` | 是 | — | 等效噪声带宽数值（>0）。 |
| `bandwidth_unit` | `string` | 否 | `"mhz"` | 带宽单位 hz/khz/mhz/ghz（大小写不敏感、忽略两侧空格），省略或空串按 mhz。 |
| `required_snr_db` | `number` | 否 | `0.0` | 最低所需信噪比（dB，可为负），默认 0。 |
| `target_dynamic_range_db` | `number / null` | 否 | `null` | 目标动态范围（dB，可选），给了就输出 meets_target/margin_db/required_sensitivity_dbm。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "calculate_rf_dynamic_range",
    "arguments": {
      "noise_figure_db": 3.0,
      "input_p1dbm": -10.0,
      "bandwidth": 1.0,
      "bandwidth_unit": "mhz",
      "required_snr_db": 10.0,
      "target_dynamic_range_db": 60.0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.rf_analysis.rf_dynamic_range import calculate_rf_dynamic_range

calculate_rf_dynamic_range(noise_figure_db: float, input_p1dbm: float, bandwidth: float,
                           bandwidth_unit: str = "mhz", required_snr_db: float = 0.0,
                           target_dynamic_range_db: float | None = None) -> dict
```

`噪声底 = −174 + 10·log10(BW_Hz) + NF`；`灵敏度 = 噪声底 + 所需 SNR`；`动态范围 = P1dB − 灵敏度`。给 `target_dynamic_range_db` 时顺带做达标评价。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `noise_figure_db` | float | 是 | — | 链路等效总 NF（dB，**≥0**） |
| `input_p1dbm` | float | 是 | — | 输入 1 dB 压缩点（dBm，可负） |
| `bandwidth` | float | 是 | — | 等效噪声带宽数值（**> 0**） |
| `bandwidth_unit` | str | 否 | mhz | `hz/khz/mhz/ghz`，大小写不敏感、两侧空格会被去掉；**省略或空串按 `mhz`** |
| `required_snr_db` | float | 否 | 0.0 | 最低所需信噪比（dB，可为负） |
| `target_dynamic_range_db` | float | 否 | null | 目标动态范围（dB） |

返回：`{"success": true, "noise_floor_dbm", "sensitivity_dbm", "dynamic_range_db"}`；给了 target 再加 `meets_target / margin_db / required_sensitivity_dbm`（`required_sensitivity = P1dB − target`，`meets_target = margin ≥ 0`）。

实测锚点：NF=2 dB、P1dB=−20 dBm、BW=100 MHz、SNR=10 dB、target=60 dB → **−92 / −82 / 62 dB，margin 2 dB，达标**。

---

### `compare_snp`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `paths` | `string[]` | 是 | — | Touchstone 文件绝对路径列表（≥2 个）。 |
| `labels` | `string[] / null` | 否 | `null` | 图例名，与 paths 一一对应；缺省用文件名。 |
| `renormalize_to` | `number` | 否 | `0.0` | 目标参考阻抗（Ω）。>0 时先把每个文件从 ref_impedance（缺省用文件头 R 值） 重归一化到该值；0 = 不改口径（原样对比，残差里会包含口径差）。 |
| `ref_impedance` | `number[][] / null` | 否 | `null` | 各文件的原始参考阻抗，与 paths 一一对应；每项是标量、每端口一个值的列表， 或 None（该文件按文件头 R 处理，便于只覆盖其中一个）。 例如 LASPCEM 侧传 [[52.66, 45.05]]（取自 Design_POST/S_result.csv 的 Z0）。 |
| `z0_csv` | `string / null` | 否 | `null` | LASPCEM 的 S_result.csv 路径（可选）。提供后自动读端口阻抗，并把它作为「文件名含 laspcem」的文件的原始参考阻抗（重归一化用），省得手动从 CSV 抄 Z0。混比 HFSS 时， HFSS 文件头已带 50 不受影响；仍可用 ref_impedance 逐文件覆盖。 |
| `output_dir` | `string` | 否 | `""` | 输出目录；留空落到 <result_dir>/compare_snp_<时间戳>/。 |
| `title` | `string` | 否 | `""` | 图标题，缺省自动生成。 |
| `show_phase` | `boolean` | 否 | `false` | 是否额外输出相位对比图（compare_snp_phase.png），默认 False。 差异图（compare_snp_diff.png）总是输出：每个 Sij 一条 \|ΔS\|，基准是第一个文件。 |
| `ylim_db` | `number[] / null` | 否 | `null` | 幅值纵轴范围 [下限, 上限]（dB），同时作用于对比图与差值图；给定时优先于自动裁剪。 混用不同量级的面板（如 S21 挤在 −4…0、S11 到 −60）时建议不传，靠 auto_ylim 逐面板裁。 |
| `auto_ylim` | `boolean` | 否 | `true` | 默认 True —— 每个面板按 0.5%/99.5% 分位自动裁掉离群点（实测 1 MHz 首点 −160 dB 会把 S21 面板压成一条直线）。设 False 回到 matplotlib 自动缩放的老行为。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "compare_snp",
    "arguments": {
      "paths": [
        "D:/MCP-Sandbox/artifacts/hfss.s2p",
        "D:/MCP-Sandbox/artifacts/laspcem.s2p"
      ],
      "labels": [
        "HFSS",
        "LASPCEM"
      ],
      "renormalize_to": 50
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.rf_analysis.snp_compare_tool import compare_snp

compare_snp(paths: list, labels: list | None = None, renormalize_to: float = 0.0,
            ref_impedance: list | None = None, z0_csv: str | None = None,
            output_dir: str = "", title: str = "", show_phase: bool = False,
            ylim_db: list[float] | None = None, auto_ylim: bool = True) -> dict
```

把多个 Touchstone（.sNp/.s2p/…）对齐到同一频率网格，**按端口数 N 出全部 N² 个 S(i,j) 对比曲线**（N×N 子图）+ CSV + 差值统计。自动识别 MA/RI/DB 三种格式与频率单位；可选重归一化参考阻抗（HFSS 是 50 Ω，LASPCEM 按端口自身阻抗，直接比会假偏差 4–7 dB）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `paths` | list[str] | 是 | — | Touchstone 文件绝对路径（≥2） |
| `labels` | list[str] | 否 | 文件名 | 图例名，与 paths 一一对应 |
| `renormalize_to` | float | 否 | 0 | 目标参考阻抗（Ω）；>0 时先把每个文件从原始阻抗重归一化；0=不改口径 |
| `ref_impedance` | list | 否 | 文件头 R | 各文件原始参考阻抗（标量或每端口列表；None=按文件头） |
| `z0_csv` | str | 否 | null | LASPCEM 的 S_result.csv 路径，自动读端口阻抗并命中「文件名含 laspcem」的文件 |
| `output_dir` | str | 否 | 默认产物目录 | 输出目录 |
| `title` | str | 否 | 自动 | 图标题 |
| `show_phase` | bool | 否 | False | 额外输出相位对比图 `compare_snp_phase.png`（差值图恒出） |
| `ylim_db` | list[float] | 否 | null | 幅值纵轴 `[下限, 上限]`（dB），同时作用于对比图与差值图；给了就优先于自动裁剪 |
| `auto_ylim` | bool | 否 | True | 每个面板按 **0.5%/99.5% 分位**自动裁掉离群点。实测 LASPCEM 的 s2p 在 1 MHz 首点 S21 会掉到 −160 dB，自动缩放会把整个 S21 面板压成一条直线；设 False 回到老行为。差值图（|ΔS| 恒非负）的自动下限会抬到 **0**；想强制负轴请用 `ylim_db` |

返回：`{"success", "png_path", "csv_path", "points", "freq_range", "files[{path,label,nports,fmt,z0,renormalized_from}]", "diff"{S11,S12,…: {label:{mean_db,max_db}}}, "ylim_db", "auto_ylim", "ylim_applied"{Sij:[lo,hi]}, "ylim_applied_diff", "warnings"}`。

---

### `check_snp_spec`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `path` | `string` | 是 | — | S 参数 Touchstone 文件的绝对路径，例如 .s1p、.s2p 或 .s4p。 |
| `rules` | `object[]` | 是 | — | 1 到 100 条限值。每条包含 output_port、input_port、start_ghz、stop_ghz、operator 和 limit_db。 |
| `rules[].output_port` | `integer` | 是 | — | S(i,j) 的 i，输出端口号，从 1 开始；≥ `1` |
| `rules[].input_port` | `integer` | 是 | — | S(i,j) 的 j，输入端口号，从 1 开始；≥ `1` |
| `rules[].start_ghz` | `number` | 是 | — | 频段起点，单位 GHz；≥ `0` |
| `rules[].stop_ghz` | `number` | 是 | — | 频段终点，单位 GHz；≥ `0` |
| `rules[].operator` | `string` | 是 | — | 上限用 <=，下限用 >=，含等号；可选 `"<="`、`">="` |
| `rules[].limit_db` | `number` | 是 | — | S 参数幅度门限，单位 dB，最低 −300 dB；≥ `-300` |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "check_snp_spec",
    "arguments": {
      "path": "C:/Users/<user>/edi_tmp/filter.s2p",
      "rules": [
        {
          "output_port": 1,
          "input_port": 1,
          "start_ghz": 8,
          "stop_ghz": 12,
          "operator": "<=",
          "limit_db": -15
        }
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

对一份 Touchstone 1.0 全矩阵 S 参数文件按频段和幅度门限验收。复用 `compare_snp` 的 Touchstone 读取，采用文件的参考阻抗。端口号从 1 开始，`output_port=2, input_port=1` 表示 `S21`。幅度和门限下限为 −300 dB。

```python
check_snp_spec(path="D:/results/filter.s2p", rules=[
    {"output_port": 1, "input_port": 1, "start_ghz": 8, "stop_ghz": 12,
     "operator": "<=", "limit_db": -15},
    {"output_port": 2, "input_port": 1, "start_ghz": 8, "stop_ghz": 12,
     "operator": ">=", "limit_db": -3},
])
```

`rules` 可传 1–100 条。`<=` 验收入射反射幅度等上限，`>=` 验收传输幅度等下限，等于门限算通过。起止频率相同时验收单频点。使用频段内的采样点及两个带边，带边缺采样时按相邻点的幅度 dB 线性插值。采样间隙内的窄峰仍需加密扫频确认。超出文件频率范围的规格返回 `insufficient_data`。

`success=true` 表示规格已评估。`status` 为 `pass`、`fail` 或 `insufficient_data`。任一规则 `fail`，整体为 `fail`，其余情况下有缺覆盖则为 `insufficient_data`。`results[]` 按输入顺序返回逐项状态、`sample_count`、`worst_freq_ghz`、`worst_value_db` 和 `margin_db`。余量正值为通过余量，负值为超限量。`insufficient_data` 项带原因，不返回余量。`reference_ohms` 和 `data_range_ghz` 可用于核对判定口径。

---

### `calculate_cascade`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `stages` | `object[]` | 是 | — | 各级器件列表（非空）。每项 {"gain_db": 增益 dB（可为负）, "nf_db": 噪声系数 dB（≥0）, "op1db_dbm": 输出 1dB 压缩点 dBm（可选）, "iip3_dbm": 输入 IP3 dBm（可选）}。 |
| `stages[].gain_db` | `number / null` | 否 | `null` | 增益 dB（可为负） |
| `stages[].nf_db` | `number / null` | 否 | `null` | 噪声系数 dB（≥0） |
| `stages[].op1db_dbm` | `number / null` | 否 | `null` | 输出 1dB 压缩点 dBm（可选） |
| `stages[].iip3_dbm` | `number / null` | 否 | `null` | 输入 IP3 dBm（可选） |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "calculate_cascade",
    "arguments": {
      "stages": [
        {
          "gain_db": 15,
          "nf_db": 2
        },
        {
          "gain_db": -3,
          "nf_db": 3
        }
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.rf_analysis.cascade import calculate_cascade

calculate_cascade(stages: list) -> dict
```

多级射频链路的级联增益 / 噪声系数（Friis）/ 输出 P1dB / 输出 IP3。噪声用 `F_total = 1 + Σ(F_i−1)/G_(i−1)`；线性度用输入参考级联 `1/P_total = Σ(G_(i−1)/P_i)`，**只有每一级都给了对应字段才计算**，否则省略该项（不猜默认值）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `stages` | list | 是 | — | 各级器件列表（非空）。每项 `{"gain_db": 增益 dB（可负）, "nf_db": 噪声系数 dB（≥0）, "op1db_dbm": 输出 P1dB dBm（可选）, "iip3_dbm": 输入 IP3 dBm（可选）}` |

返回：`{"success": true, "total_gain_db": ..., "total_nf_db": ..., "per_stage": [{"stage", "cumulative_gain_db", "cumulative_nf_db"}], ["total_op1db_dbm", "total_iip3_dbm", "total_oip3_dbm"]（仅当各级都给了对应字段）}`。

实测锚点：15dB/2dB + 10dB/3dB ⇒ 总增益 25dB、总 NF ≈ 2.086dB（Friis 解析解 2.0864）。

---

## 图表（3 个）

### `list_result_curves`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `raw_path` | `string` | 是 | — | RAW 结果文件路径（必须已存在）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "list_result_curves",
    "arguments": {
      "raw_path": "C:/path/history/result.raw"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.turbocharts.convert_raw import list_result_curves

list_result_curves(raw_path: str) -> dict
```

调用引擎原生 `--curve-info` 列出 RAW 中可用的「依赖 → 曲线名 + 可用单位」。引擎是唯一事实源，不再手写解析 RAW 头部。

返回的 `curves` 结构为 `{依赖名: [{曲线名: [可用单位...]}, ...]}`，单位列表由引擎直接给出（每个曲线名映射到它可画的单位前缀）。画图时拼成 `<单位>_<曲线名>`（如 `db_s[1,1]`），单位从列表里选，依赖名原样传 `--dependcy`。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `raw_path` | str | 是 | 已存在的 RAW 文件路径 |

返回：
```python
{"success": True, "result_path": "C:/path/history/result.raw", "chart_type": "SP",
 "curves": {"freq": [{"S[1,1]": ["db", "dBm", "phase", "real", "imag", "mag", "VSWR", ...]}, ...]}}
```

`chart_type` 取自 RAW 首个 plot 的 `Plotname`（识别不出时为空串，可作 `turbocharts_convert(chart_type=...)` 的缺省值）。

### `unit_notes`：引擎声明 ≠ 实际绘图能力

返回里还带一个 `unit_notes` 数组，写明**实测校准**结论（`curves` 本身仍是引擎原样，不做过滤）：

| chart | 实测（2026-11-16） |
|---|---|
| `HB` | 引擎 `--curve-info` 会列出 `db/dBm/phase/real/imag/mag`，但绘图时**只有 `dBm_` 与 `real_` 出真图**；`db`/`phase`/`imag`/`mag` 以及 `VSWR`/`APS`/`MAS`/`MV`/`PSS` 全部被静默回退成 dBm 图（CSV 表头仍为 `dBm(x)`、数据与 dBm 逐行相同） |
| `SP` | `db`/`dBm`/`phase`/`real`/`imag`/`mag`/`VSWR` 各出不同图；`APS`/`MAS`/`MV`/`PSS` 需要 RAW 含对应数控器件数据，否则图能出但 CSV 只有表头 |

⚠️ 这是**引擎实现与它自己的 `--curve-info` / 说明文档不一致**（文档第 84 行声明「通用单位：db,dBm,phase,real,imag,mag」）。MCP 侧不改写引擎的答案，只把实测差异作为提示带上；**真正的判据是 `turbocharts_convert` 的产物表头自检**（见下文 `warnings`）。

引擎不可用 / 超时 / 输出非 JSON 时返回 `error_code: "CURVE_INFO_FAILED"`。

---

### `turbocharts_convert`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `raw_path` | `string` | 是 | — | 输入的 ADS RAW 文件路径（必填）。 |
| `output_path` | `string` | 否 | `""` | 输出的图像文件路径，支持 PNG/JPG/BMP/SVG；留空则落到默认产物目录 （<result_dir>/turbocharts_convert_<时间戳>.png）。父目录会自动创建。 |
| `chart_type` | `string` | 否 | `""` | 转换类型，如 "SP"、"HB"、"XDB"；留空则调 list_result_curves 解析 RAW 自动推断（引擎 --curve-info + Plotname），识别不出再退 "SP"。 |
| `csv_path` | `string` | 否 | `""` | 可选，同时导出的 CSV 文件路径（多曲线拆分时在其文件名后加曲线后缀）。 |
| `linename` | `string` | 否 | `""` | 可选，绘制线段名，格式 单位_线段名（如说明里的 "db_s[1,1]"、"real_delayS[1,1]"）， 多条用 & 分隔。 |
| `dependency` | `string` | 否 | `""` | 可选，依赖轴名称，通常为 "freq"（说明中的 --dependcy）。 |
| `ac_config` | `string` | 否 | `""` | 可选，精度计算，格式 act_type#bit#data#nv_type#nv_value（说明中的 --ac）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "turbocharts_convert",
    "arguments": {
      "raw_path": "C:/path/history/result.raw",
      "output_path": "C:/Users/<user>/edi_tmp/curve.png",
      "chart_type": "SP",
      "linename": "DB_S[2,1]"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.turbocharts.convert_raw import turbocharts_convert

turbocharts_convert(
    raw_path: str,
    output_path: str = "",
    chart_type: str = "",
    csv_path: str = "",
    linename: str = "",
    dependency: str = "",
    ac_config: str = "",
) -> dict
```

ADS RAW 结果文件转换为曲线图 + CSV。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `raw_path` | str | 是 | RAW 文件路径 |
| `output_path` | str | 否 | 输出图片路径（PNG/JPG/BMP/SVG）；留空落到默认产物目录 `<result_dir>/turbocharts_convert_<时间戳>.png`，父目录自动创建 |
| `chart_type` | str | 否 | `"SP"` / `"HB"` / `"XDB"`；留空则调 list_result_curves 自动推断（引擎 --curve-info + Plotname），识别不出退 `"SP"`。**须与 RAW 的 Plotname 一致** |
| `csv_path` | str | 否 | 同步导出 CSV 路径（多曲线拆分时自动加曲线后缀） |
| `linename` | str | 否 | 曲线名 `<前缀>_<变量名>`，多条用 `&` 分隔 |
| `dependency` | str | 否 | 依赖轴，通常 `"freq"`（HB 下引擎忽略） |
| `ac_config` | str | 否 | 精度配置 |

曲线名 `linename` 格式与单位取自引擎自带说明（`servers/turbocharts/RAW 转图像工具使用说明.txt`）：`"_"` 前是单位，`"_"` 后是绘制线段名称。

| 单位 / 线段名（说明原文） | 示例 | 备注 |
|---|---|---|
| `db` | `DB_S[2,1]` / `db_s[1,1]` | 输出增益 `DB_S[2,1]`、反向增益 `DB_S[1,2]`（大小写不敏感） |
| `real`（实数） | `real_S[2,1]` | 线性幅度 |
| `phase` | `phase_S[2,1]` | 相位 |
| `vswr` | `VSWR_S[1,1]` | 驻波，原文注明只支持单条曲线 |
| `aps`（附加移向） | `APS_S[2,1]` | 数控衰减器附加相移 |
| `af`（幅度波动） | `AF_S[2,1]` | 数控器件幅度波动 |
| 数控移相器 | `MAS_S[2,1]` / `MV_S[2,1]` / `PSS_S[2,1]` | 衰减态 / 幅度波动 / 移相态 |
| 时延（线段名 `delays[2,1]`） | `real_delayS[2,1]` / `real_delays[1,1]` | 群时延 |
| `dbm`（原文未列，实测有效） | `dBm_S[2,1]` | 绝对功率，与 `db` 是两张不同的图 |
| `imag`（原文未列，实测有效） | `imag_S[2,1]` | 虚部 |

⚠️ 说明未覆盖、由实测补齐的规则：`chart_type=HB` 时引擎只认 `db` 类与 `real_`，`phase_`/`imag_`/`vswr_` 会被静默忽略并回退成 dBm 图；`"_"` 后的线段名必须与 RAW 的 Variables 段完全一致（大小写敏感）；多条曲线用 `&` 分隔（原文示例即 `&`）；逗号/分号/空格、裸变量名、拼错的线段名会被工具直接拦下（返回 `INVALID_LINENAME` / `CURVE_NOT_FOUND`），不再静默出空图。

CSV 行为：SP 多条曲线一次导出多列；**HB 多条曲线引擎只导出最后一条，工具自动按曲线拆分**；多条 VSWR 同样自动拆分。

返回：
```python
{
    "success": True,
    "return_code": 0,
    "img_generated": True,
    "csv_generated": True,
    "curves": ["dBm_Out1"],
    "curve_labels": {"C:/result/out.csv": ["freq", "dBm(Out1)"]},
    "warnings": ["CSV 已生成（1 个文件），请核对行数和列数与预期一致后再使用数据。"],
    "output_paths": {"img": "C:/result/gain.png", "csv": "C:/result/gain.csv"}
}
```

`success` 等于 `img_generated`（引擎 rc 恒为 0，曲线不存在/无数据也 rc=0），判成败看 `success` / `img_generated`，不要看 `return_code`。

---

### `compare_simulation_results`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `raw_paths` | `string[]` | 是 | — | RAW 文件路径列表（2-8 个）。 |
| `curve` | `string` | 是 | — | 曲线名，如 "DB_S[2,1]"。 |
| `output_path` | `string` | 否 | `""` | 对比图输出路径；留空则落到默认产物目录（<result_dir>/compare_simulation_results_<时间戳>.png）。 |
| `chart_type` | `string` | 否 | `""` | 图表类型 SP / HB / XDB；默认空 = 自动从 RAW 的 Plotname 推断 （必须与数据一致：HB 数据传 "SP" 会白跑）。 |
| `labels` | `string[] / null` | 否 | `null` | 每个结果文件的标签，默认使用文件名。 |
| `dependency` | `string` | 否 | `"freq"` | 依赖轴名称，默认 "freq"。 |
| `csv_path` | `string` | 否 | `""` | 可选，对比数据 CSV 输出路径。 |
| `alignment` | `string` | 否 | `"intersection"` | 对齐方式，"intersection"(交集) 或 "interpolation"(插值)。 |
| `reference_index` | `integer` | 否 | `0` | interpolation 模式下的参考文件索引。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "compare_simulation_results",
    "arguments": {
      "raw_paths": [
        "C:/a/result.raw",
        "C:/b/result.raw"
      ],
      "curve": "DB_S[2,1]",
      "output_path": "C:/Users/<user>/edi_tmp/compare.png"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.turbocharts.compare_results import compare_simulation_results

compare_simulation_results(
    raw_paths: list[str],
    curve: str,
    output_path: str = "",
    chart_type: str = "",
    labels: list[str] | None = None,
    dependency: str = "freq",
    csv_path: str = "",
    alignment: str = "intersection",
    reference_index: int = 0,
) -> dict
```

多个 RAW 结果同一条曲线对比叠图（Matplotlib）。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `raw_paths` | list | 是 | RAW 文件路径（2-8 个） |
| `curve` | str | 是 | 曲线名 |
| `output_path` | str | 否 | 输出图片路径；留空落到默认产物目录 `<result_dir>/compare_simulation_results_<时间戳>.png` |
| `chart_type` | str | 否 | `"SP"` / `"HB"` / `"XDB"`；留空从第一个 RAW 的 Plotname 自动识别，识别不出退 `"SP"` |
| `labels` | list | 否 | 每条曲线标签 |
| `dependency` | str | 否 | 依赖轴（默认 "freq"） |
| `csv_path` | str | 否 | 对比数据 CSV 输出路径 |
| `alignment` | str | 否 | 对齐方式："intersection" 或 "interpolation" |
| `reference_index` | int | 否 | interpolation 模式下的参考文件索引（默认 0） |

返回：
```python
{
    "success": True,
    "image_path": "C:/compare.png",
    "curve": "DB_S[2,1]",
    "metrics": [
        {"label": "label1", "max_absolute_difference": 0.5, "rms_difference": 0.12}
    ]
}
```

---

## 图片（2 个）

### `show_image`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `image_path` | `string` | 是 | — | 图片文件绝对路径。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "show_image",
    "arguments": {
      "image_path": "D:/MCP-Sandbox/artifacts/schematic.png"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.multimodal_vision import show_image

show_image(image_path: str) -> list
```

读取本地图片，返回标准 MCP ImageContent。不复制文件，不依赖 OpenClaw。

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `image_path` | str | 是 | 图片文件绝对路径 |

返回 `[TextContent, ImageContent]`，其中 ImageContent 包含 Base64 编码的图片数据。
≤10MB 时内嵌图片；>10MB 时只返回本地路径供本机查看。

---

### `analyze_image`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `image_path` | `string` | 是 | — | 本地图片绝对路径（PNG/JPEG/WebP）。 |
| `prompt` | `string` | 否 | `"请详细描述这张图片中的全部内容：文字、数据、图表、曲线、数值、错误信息等。不要遗漏任何细节。"` | 分析需求。 |
| `detail` | `string` | 否 | `"auto"` | auto / low / high。 |
| `max_tokens` | `integer` | 否 | `2048` | 分析结果最大长度（128-4096）。 |

**请求体示例**

> 需配置视觉模型。调用会向该模型服务发送图片，只使用可共享的测试图片。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "analyze_image",
    "arguments": {
      "image_path": "D:/MCP-Sandbox/artifacts/gain.png",
      "prompt": "请说明坐标轴、峰值和曲线变化。"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.multimodal_vision import analyze_image

analyze_image(image_path: str,
              prompt: str = "请详细描述这张图片中的全部内容：文字、数据、图表、曲线、数值、错误信息等。不要遗漏任何细节。",
              detail: str = "auto", max_tokens: int = 2048) -> dict
```

调用视觉模型分析本地图片内容，返回结构化文字结果。**本工具会把图片上传到第三方视觉模型**。

与 `show_image` 的区别：`show_image` 返回图片给客户端渲染；`analyze_image` 调用视觉模型识别、理解图片内容。

> **注意**：仅用户明确要求分析图片时才调用，AI 不应主动触发。配置 `VISION_API_KEY` + `VISION_BASE_URL` + `VISION_MODEL` 三项后自动开启。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `image_path` | str | 是 | — | 本地图片绝对路径（PNG/JPEG/WebP） |
| `prompt` | str | 否 | 见签名中的完整提示词 | 分析需求 |
| `detail` | str | 否 | "auto" | auto / low / high |
| `max_tokens` | int | 否 | 2048 | 分析结果最大长度（128-4096） |

返回：
```python
{"success": True, "model": "gpt-4o", "analysis": "图片显示...",
 "image": {"name": "result.png", "mime_type": "image/png", "size_bytes": 15231},
 "usage": {"prompt_tokens": 1200, "completion_tokens": 320, "total_tokens": 1520},
 "content_is_untrusted": True}
```

常见错误码：`VISION_NOT_CONFIGURED`、`IMAGE_NOT_FOUND`、`UNSUPPORTED_IMAGE_FORMAT`、`IMAGE_TOO_LARGE`、`VISION_TIMEOUT`、`VISION_AUTH_FAILED`、`VISION_RATE_LIMITED`、`VISION_BUSY`。

---

---

## 仿真器件管理（7 个）— 协议 v3

### `get_simulation_component_schema`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `component_type` | `string` | 是 | — | "SParameter" / "HarmonicBalance" / "XDB"/ "ParameterSweep"/ "Var"。 |
| `parameter_name` | `string` | 否 | `""` | 指定参数名时只返回该参数，为空返回全部。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_simulation_component_schema",
    "arguments": {
      "component_type": "SParameter"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import get_simulation_component_schema

get_simulation_component_schema(component_type: str, parameter_name: str = "") -> dict
```

查询仿真控件支持的参数名、值类型、单位、创建/更新权限和动态参数模式。返回 `parameter_patterns`。创建或修改器件前优先调用。

### `update_components_from_schematic`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `instance_name` | `string` | 是 | — | 器件实例名（如 "HB1"、"SP2"）。 |
| `parameters` | `object<string, object>` | 是 | — | 要更新的参数（非空对象）。 |
| `component_type` | `string` | 否 | `""` | 器件类型（可选），用于参数校验。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "update_components_from_schematic",
    "arguments": {
      "project_path": "C:/path/11.epp",
      "instance_name": "SP1",
      "parameters": {
        "Start": {
          "value": "29",
          "unit": "GHz"
        }
      }
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
按实例名更新器件参数，SParameter/HarmonicBalance/XDB 器件调用 get_simulation_component_schema 指导修改，其他器件参数修改需在 get_schematic_component_info 列表中。

    SParameter/HarmonicBalance/XDB：执行 MCP 参数校验和 wire 转换。
    其他器件类型：基本格式检查后透传给 EDI 校验。
    建议先调用 list_schematic_components 确认实例名和类型。

    示例：
      {"project_path": "...", "instance_name": "HB1",
       "component_type": "HarmonicBalance",
       "parameters": {"Freq": {"value": "2", "unit": "GHz"}, "Order": {"value": "7"}}}

    Args:
        project_path: .epp 工程文件绝对路径。
        instance_name: 器件实例名（如 "HB1"、"SP2"）。
        parameters: 要更新的参数（非空对象）。
        component_type: 器件类型（可选），用于参数校验。
        timeout_seconds: 最长等待秒数。

    Returns:
        {"success": True, "project_path": "...", "components": [...], "total": N}

        业务数据在**顶层**，`details` 不再承载（不做旧键兼容）。
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import update_components_from_schematic

update_components_from_schematic(project_path: str, instance_name: str, parameters: dict, component_type: str = "", timeout_seconds: int = 120) -> dict
```

按实例名更新仿真器件参数。优先从已保存工程自动识别器件类型；实例未保存时可显式提供 `component_type`。显式类型与实际类型不一致会返回 `COMPONENT_TYPE_MISMATCH`。只更新传入的参数，其余保持原值。

### `delete_component_from_schematic`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `instance_name` | `string` | 是 | — | 要删除的器件实例名（如 "R1"、"SP2"）。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "delete_component_from_schematic",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "instance_name": "R1"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import delete_component_from_schematic

delete_component_from_schematic(project_path: str, instance_name: str, timeout_seconds: int = 120) -> dict
```

按实例名删除任意原理图器件及其连接线。MCP 只校验实例名非空，最终查找、删除和回滚由 EDI 服务完成。建议调用前先查询目标实例。

### `set_component_active_state`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `instance_name` | `string` | 是 | — | 器件实例名。 |
| `state` | `string` | 是 | — | 目标状态，只接受 "NORMAL" / "DISABLED" / "SHORTED"（大小写不敏感）。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "set_component_active_state",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "instance_name": "R1",
      "state": "DISABLED"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import set_component_active_state

set_component_active_state(project_path: str, instance_name: str, state: str, timeout_seconds: int = 120) -> dict
```

确定性设置器件状态为 NORMAL(激活状态)、DISABLED(禁用状态) 或 SHORTED(短路状态)。state 接受 NORMAL / DISABLED / SHORTED（大小写不敏感）。不是状态切换，重复调用具有幂等性。

### `replace_port_component`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `target_instance_name` | `string` | 是 | — | 要替换的端口实例名（如 "TermG1"）。 |
| `replacement_component_type` | `string` | 是 | — | 目标器件类型（TermG / P_nToneG）。 |
| `parameters` | `object<string, object>` | 否 | — | 可选参数字典。 |
| `timeout_seconds` | `integer` | 否 | `300` | 最长等待秒数（默认 300）。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "replace_port_component",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "target_instance_name": "TermG1",
      "replacement_component_type": "P_nToneG"
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
将原理图中的端口器件替换为另一种类型（TermG↔P_nToneG，会改变端口定义与连线）。

    如果有多个端口需要替换，应逐一替换，禁止一次同时替换多个端口。
    端口器件仅有 TermG 和 P_nToneG 两种类型。目前仅支持 TermG ↔ P_nToneG 之间的替换。
    服务端保留位置、状态和外部连线，生成新实例名。

    Args:
        project_path: .epp 工程文件绝对路径。
        target_instance_name: 要替换的端口实例名（如 "TermG1"）。
        replacement_component_type: 目标器件类型（TermG / P_nToneG）。
        parameters: 可选参数字典。
        timeout_seconds: 最长等待秒数（默认 300）。
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import replace_port_component

replace_port_component(project_path: str, target_instance_name: str, replacement_component_type: str, parameters: dict | None = None, timeout_seconds: int = 300) -> dict
```

替换端口器件类型（TermG ↔ P_nToneG）。如果有多个端口需要替换，应逐一替换，禁止一次同时替换多个端口。端口器件仅有 TermG 和 P_nToneG 两种类型。服务端保留位置、状态和外部连线。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | `.epp` 绝对路径 |
| `target_instance_name` | str | 是 | — | 要替换的端口实例名 |
| `replacement_component_type` | str | 是 | — | TermG / P_nToneG |
| `parameters` | dict | 否 | None | 可选参数字典 |
| `timeout_seconds` | int | 否 | 300 | 最长等待秒数 |

### `attach_out_component`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `target_instance_name` | `string` | 是 | — | 要挂载 Out 的目标器件实例名（如 "U1"）。 |
| `pin_index` | `integer / null` | 否 | `null` | 0 开始的目标引脚编号。单引脚器件可省略。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数（默认 120）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "attach_out_component",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "target_instance_name": "R1",
      "pin_index": 0
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import attach_out_component

attach_out_component(project_path: str, target_instance_name: str, pin_index: int | None = None, timeout_seconds: int = 120) -> dict
```

为目标器件引脚挂载 Out 器件并自动连线，这个器件的作用相当于 ADS 中的 Wire/Pin label。单引脚器件可省略 `pin_index`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | .epp 绝对路径 |
| `target_instance_name` | str | 是 | — | 目标器件实例名 |
| `pin_index` | int | 否 | None | 0 开始的目标引脚编号 |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

---

### `load_schematic_from_file`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project_path` | `string` | 是 | — | .epp 工程文件绝对路径。 |
| `schematic_path` | `string` | 是 | — | .ep 原理图文件路径（本地文件、必须已存在、内容为完整 S-Expression 且不能为空； 建议传绝对路径，Windows 下路径用 / 或 \ 分隔）。 注意：应传 schematics/main/schematic.ep（原理图本体）， 不是 schematics/schematics.ep（那是索引文件，会被 EDI 报 invalid schematic document）。 |
| `timeout_seconds` | `integer` | 否 | `300` | 最长等待秒数，默认 300。 |

**请求体示例**

> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "load_schematic_from_file",
    "arguments": {
      "project_path": "D:/MCP-Sandbox/edi/demo/demo.epp",
      "schematic_path": "D:/MCP-Sandbox/edi/source/schematics/main/schematic.ep"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.eda.simulation_components import load_schematic_from_file

load_schematic_from_file(project_path: str, schematic_path: str, timeout_seconds: int = 300) -> dict
```

从 .ep 文件整体替换原理图（不追加不合并）。成功后立即保存，失败恢复原原理图状态。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project_path` | str | 是 | — | .epp 绝对路径 |
| `schematic_path` | str | 是 | — | .ep 原理图文件绝对路径（完整 S-Expression） |
| `timeout_seconds` | int | 否 | 300 | 最长等待秒数 |

> ⚠️ 整体替换当前原理图，原内容丢失；自定义器件须已在工作区模型库。

---

## Resources & Prompts

除了 Tool（源码默认注册 123 个，实际数量以 `/ready` 为准），服务还注册了只读 Resource 和可复用 Prompt 工作流模板。

### Resources（13 个）

| URI | MIME | 说明 |
|---|---|---|
| `edi://service/overview` | `application/json` | 服务版本、协议版本、gRPC 目标、安全规则 |
| `edi://reference/simulation-components` | `application/json` | 仿真器件参数目录（与 `get_simulation_component_schema` 同源） |
| `edi://reference/operation-guide` | `text/markdown` | Markdown 操作规则：创建/删除/网表导入的安全约束 |
| `edi://service/status` | `application/json` | 实时运行时状态（gRPC 通道、队列占用） |
| `edi://reference/error-codes` | `text/markdown` | gRPC 状态码词典及建议动作 |
| `edi://projects` | `application/json` | 工作区工程目录清单（名称/路径/大小） |
| `edi://reference/turbocharts-guide` | `text/plain` | 引擎《RAW 转图像工具使用说明》原文 |
| `edi://reference/tr-simulation-guide` | `text/markdown` | TR 仿真 23 指标与 13 链路字段（由代码目录动态生成） |
| `edi://reference/mixer-simulator-guide` | `text/markdown` | 混频链路仿真参数表（14 指标/逐指标必填字段） |
| `edi://reference/tr-simulator-guide` | `text/markdown` | TR 收发链路仿真说明（13 链路字段/23 指标） |
| `edi://reference/netlist-pathfinder-guide` | `text/markdown` | 网表寻路说明（器件连通规则/Bits/status） |
| `edi://reference/report-exporter-guide` | `text/markdown` | 报告导出说明（report JSON 字段） |
| `edi://reference/xy-chart-guide` | `text/markdown` | XY 绘图说明（JSON 配置） |

> Resource 是只读上下文，由客户端主动拉取。标准 MCP 客户端可通过 `resources/list` 和 `resources/read` 访问。

### Prompts（8 个）

| Prompt | 参数 | 用途 |
|---|---|---|
| `inspect_edi_project` | `project_path`, `detail_level` | 只读检查工程（概览→变量→器件→仿真配置） |
| `run_and_review_simulation` | `project_path`, `execution_mode`, `analyze_log` | 统一异步仿真流程 + 日志分析 |
| `configure_simulation_component` | `project_path`, `action`, `component_type`, `instance_name`, `requirements` | Schema→参数→确认→创建/更新 |
| `create_simulation_report` | `project_path`, `output_path`, `overwrite` | 查询工程 → 生成曲线 → 渲染 PDF/DOCX |
| `troubleshoot_edi_error` | `status`, `error_code` | 按状态码查错误词典、检查服务状态、给排查建议 |
| `analyze_signal_chain` | `project_path`, `start` | 追踪信号链路并逐级说明 |
| `select_component` | `sub_type_id`, `requirement` | 从公共/个人模型库选型（含替换闭环） |
| `run_aedt_laspcem_compare` | `aedt_path`, `design_name`, `setup_name`, `sweep_name`, `renormalize_to` | AEDT/LASPCEM 同模型各求解一遍并导出 sNp 对比 |

> Prompt 是用户主动选择的工作流模板。标准 MCP 客户端可通过 `prompts/list` 和 `prompts/get` 访问。

> 注意：内置 EDI Chat (`/ui`) 当前主要消费 Tool，不自动拉取 Resources 或 Prompts。能否在客户端中显示取决于具体 MCP 客户端的实现。

---

## 文档（2 个）

### `open_document`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `file_path` | `string` | 是 | — | 本地文档绝对路径（支持 10 种格式）。 |
| `mode` | `string` | 否 | `"link"` | "link"（生成 HTTP 链接，默认）或 "local"（系统默认程序打开）。 |
| `disposition` | `string / null` | 否 | `null` | 可选，inline（预览）或 attachment（下载）；不传按扩展名默认（.pdf→inline，其余→attachment）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "open_document",
    "arguments": {
      "file_path": "D:/MCP-Sandbox/artifacts/report.pdf",
      "mode": "link"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.multimodal_vision import open_document

open_document(file_path: str, mode: str = "link", disposition: str | None = None) -> dict
```

打开本地文档：link 模式生成 HTTP 链接（无状态、不过期），local 模式用系统默认程序打开（os.startfile）。支持 10 种格式。仅用户明确要求时调用。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `file_path` | str | 是 | — | 本地绝对路径（.pdf/.doc/.docx/.xls/.xlsx/.ppt/.pptx/.txt/.csv/.rtf） |
| `mode` | str | 否 | "link" | "link"（生成 HTTP 链接）或 "local"（系统默认程序打开） |
| `disposition` | str | 否 | None | link 模式下可选：inline（预览）或 attachment（下载）；不传按扩展名默认（.pdf→inline，其余→attachment） |

返回（link 模式）：`{"success": True, "url": "http://...", "file_name": "...", "display_mode": "inline/attachment", "markdown_link": "[...](...)"}`（token 永久有效不过期；disposition 编码进 URL 查询串，与 `display_mode` 一致）

返回（local 模式）：`{"success": True, "status": "OPEN_REQUESTED", "file_path": "...", "file_type": ".pdf"}`

### `fetch_artifact`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `file_path` | `string` | 是 | — | 产物文件绝对路径（任意扩展名）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "fetch_artifact",
    "arguments": {
      "file_path": "D:/MCP-Sandbox/artifacts/hfss.s2p"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.multimodal_vision import fetch_artifact

fetch_artifact(file_path: str) -> dict
```

把本机（引擎机）上的任意产物文件（.snp/.raw/图/报告/二进制）注册成可下载 URL。与 open_document 不同：不校验扩展名，远程场景下主机用返回的 url 直接下载，sha256 供下载后校验字节一致。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `file_path` | str | 是 | — | 产物文件绝对路径（任意扩展名） |

返回：`{"success": True, "url": "http://...", "file_name": "...", "size_bytes": N, "sha256": "..."}`（token 永久有效不过期）

---

## 独立仿真工具（9 个）

> 工具调用 EDI 安装目录下的本地 exe。`settings.simulation_tool_dir` 留空时，从 exe 或源码目录向上查找 EDI 根目录并定位 `simulation_tool`，回退根目录为 `C:\Program Files (x86)\EDI`。TR 和混频工具的前置步骤还可能访问 EDI。子进程的退出码与 JSON 响应用于判断结果。

### `export_simulation_report`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `report` | `object` | 否 | — | `export_simulation_report(report=...)` 的报告数据（透传 Report_Exporter 原生 JSON）。 |
| `report.model_name` | `string / null` | 否 | `null` | 封面型号 |
| `report.description` | `string / null` | 否 | `null` | 简介 |
| `report.conclusion` | `string / null` | 否 | `null` | 结论 |
| `report.components` | `object[] / null` | 否 | `null` | 器件清单 |
| `report.components[].type` | `string / null` | 否 | `null` | 器件类型/功能，如 LNA / 混频器 |
| `report.components[].model` | `string / null` | 否 | `null` | 型号 |
| `report.components[].manufacturer` | `string / null` | 否 | `null` | 厂商 |
| `report.components[].specs` | `any` | 否 | `null` | 关键规格（自由结构：dict 或字符串） |
| `report.links` | `object[] / null` | 否 | `null` | 各链路的指标表 |
| `report.links[].name` | `string / null` | 否 | `null` | 链路名 |
| `report.links[].electrical_parameters` | `object[] / null` | 否 | `null` | 该链路的电性能指标数组（与 run_tr_simulation 的 results 同构） |
| `report.links[].electrical_parameters[].indicator` | `string / null` | 否 | `null` | 指标名（如 增益 / 噪声系数 / 输出 P1dB） |
| `report.links[].electrical_parameters[].minimum` | `number / string / null` | 否 | `null` | 下限（数值，或 "—" 之类的占位文字） |
| `report.links[].electrical_parameters[].typical` | `number / string / null` | 否 | `null` | 典型值 |
| `report.links[].electrical_parameters[].maximum` | `number / string / null` | 否 | `null` | 上限 |
| `report.links[].electrical_parameters[].unit` | `string / null` | 否 | `null` | 单位，如 "dB" / "dBm" |
| `report.links[].electrical_parameters[].requirement` | `string / null` | 否 | `null` | 指标要求（自由文本） |
| `report.links[].electrical_parameters[].result` | `number / string / null` | 否 | `null` | 仿真/实测结果 |
| `report.charts` | `object[] / null` | 否 | `null` | 插入报告的图 |
| `report.charts[].link` | `string / null` | 否 | `null` | 归属的链路名 |
| `report.charts[].indicator` | `string / null` | 否 | `null` | 图对应的指标名 |
| `report.charts[].image_path` | `string / null` | 否 | `null` | 图片**绝对**路径（相对路径会解析错） |
| `report.schematic_path` | `string / null` | 否 | `null` | 拓扑图**绝对**路径（可被 schematic 参数覆盖） |
| `output_dir` | `string` | 否 | `""` | 输出目录；留空则落到默认产物目录下的子目录（<result_dir>/export_simulation_report_<时间戳>/）。自动创建，产出 document.pdf / document.docx / report.json。 |
| `schematic` | `string` | 否 | `""` | 可选，原理图图片路径（覆盖 report 里的 schematic_path）。 |
| `timeout_seconds` | `integer` | 否 | `300` | 最长等待秒数，默认 300。 |
| `overwrite` | `boolean` | 否 | `false` | True 时输出目录里已存在的三个目标文件先删再导出（默认 False 会拒绝）。 |
| `report_path` | `string` | 否 | `""` | 报告 JSON 文件路径（与 report 二选一，适合大 JSON 落盘后传路径）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "export_simulation_report",
    "arguments": {
      "report": {
        "title": "混频链路仿真报告",
        "links": [
          {
            "name": "下变频链路",
            "electrical_parameters": [
              {
                "indicator": "变频增益",
                "minimum": "25.19",
                "typical": "26.45",
                "maximum": "27.10",
                "unit": "dB"
              }
            ]
          }
        ]
      },
      "output_dir": "C:/Users/<user>/edi_tmp/report_out"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.simulation_tool import export_simulation_report

export_simulation_report(report: dict | None = None, output_dir: str = "", schematic: str = "",
                         timeout_seconds: int = 300, overwrite: bool = False, report_path: str = "") -> dict
```

用 `Report_Exporter.exe` 把报告 JSON 渲染成 `document.pdf` / `document.docx` / `report.json`。`report` 和 `report_path` 二选一，报告数据采用 exe 的原生 JSON 格式。校验错误保留 `code`、`stage` 和 `message`。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `report` | dict | 二选一 | None | 非空报告数据对象，常用字段见下 |
| `report_path` | str | 二选一 | "" | 报告 JSON 文件路径，适合已保存到磁盘的大报告 |
| `output_dir` | str | 否 | "" | 输出目录，留空自动创建 `<result_dir>/export_simulation_report_<时间戳>/` |
| `schematic` | str | 否 | "" | 可选原理图图片路径，覆盖 `schematic_path` |
| `timeout_seconds` | int | 否 | 300 | 最长等待秒数 |
| `overwrite` | bool | 否 | False | 默认拒绝覆盖。显式传 True 时，先删除输出目录中已有的三个目标文件，再导出 |

`report` 常用字段：`model_name`（封面型号）/ `description` / `conclusion` /
`components`（`[{type,model,manufacturer,specs}]`）/
`links`（`[{name, electrical_parameters:[{indicator,minimum,typical,maximum,unit,requirement,result}]}]`）/
`charts`（`[{link,indicator,image_path}]`）/ `schematic_path`。

返回：
```python
{"success": True, "report_dir": "...", "pdf_path": ".../document.pdf",
 "docx_path": ".../document.docx", "report_data_path": ".../report.json",
 "chart_count": 0, "errors": [], "artifacts": [...], "links": {"pdf": {...}, "docx": {...}}}
```

`links[].electrical_parameters` 结构与 `run_tr_simulation` 的 `results` 一致，可无缝衔接。

### `run_tr_simulation`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `epp_path` | `string` | 是 | — | .epp 工程文件绝对路径（必填，同目录需存在 schematics/main/schematic.ep）。 |
| `links` | `object[]` | 是 | — | 链路数组（至少一条）。每条链路只能写这 13 个字段：name（必填）、min_freq、max_freq、input_port、output_port、phase_step、atten_step、phase_devices、atten_devices、freq_rx、pwr_rx、freq_pout、pwr_pout；表外字段直接拒绝（exe 同样不接受）。字段类型/单位/默认值见 inputSchema 或 describe_tool。 |
| `links[].name` | `string` | 是 | — | 必填。唯一非空字符串，合法 Windows 目录名 |
| `links[].min_freq` | `number` | 否 | `0` | GHz，有限数值，须 < max_freq；默认 0 |
| `links[].max_freq` | `number` | 否 | `100` | GHz，有限数值，须 > min_freq；默认 100 |
| `links[].input_port` | `integer` | 否 | `1` | 正整数端口号，须与 output_port 不同且在工程中连通；默认 1 |
| `links[].output_port` | `integer` | 否 | `2` | 正整数端口号，须与 input_port 不同；默认 2 |
| `links[].phase_step` | `number` | 否 | `5.0` | 度，有限正数；移相扫描指标使用；默认 5.0 |
| `links[].atten_step` | `number` | 否 | `0.5` | dB，有限正数；衰减扫描指标使用；默认 0.5 |
| `links[].phase_devices` | `string[]` | 否 | — | 移相器实例名数组；移相类指标必须提供；默认 [] |
| `links[].atten_devices` | `string[]` | 否 | — | 衰减器实例名数组；衰减类指标必须提供；默认 [] |
| `links[].freq_rx` | `number / null` | 否 | `null` | GHz，须在频段内；杂散抑制/OP1dB/IP1dB/Psat 使用 |
| `links[].pwr_rx` | `number` | 否 | `-20` | dBm，大信号输入功率；默认 -20 |
| `links[].freq_pout` | `number / null` | 否 | `null` | GHz，须在频段内；输出功率使用 |
| `links[].pwr_pout` | `number` | 否 | `-20` | dBm，输出功率的输入功率；默认 -20 |
| `indicators` | `string` | 否 | `"工作频率,输出增益,噪声系数"` | 逗号分隔的精确指标名，默认 "工作频率,输出增益,噪声系数"。23 个合法名：工作频率, 反向增益, 输出增益, 增益平坦度, 噪声系数, 输入回波损耗, 输出回波损耗, 输入驻波, 输出驻波, 移相步进, 衰减步进, 移相误差RMS, 衰减误差RMS, 衰减附加相移, 移相幅度波动, 移相态, 衰减态, 延时步进, 杂散抑制, 输出功率, OP1dB, IP1dB, Psat。单位与实现方式见 edi://reference/tr-simulation-guide。简称/别名不自动转换（"输入P1dB"要传"IP1dB"）；移相类指标必须在对应链路给 phase_devices，衰减类必须给 atten_devices。 |
| `threads` | `integer` | 否 | `5` | 指标并发线程数（正整数），默认 5。 |
| `edi_path` | `string` | 否 | `""` | EDI 安装目录，默认用固定目录（simulation_tool 的上一级）。 |
| `ads_path` | `string` | 否 | `""` | ADS 安装目录；为空时按「EDI_ADS_PATH 环境变量 → EDI config.ini [ads] hpeesof_dir → 自动探测（C:/Program Files/Keysight/ADS*，多版本取最高）」取值。 |
| `timeout_seconds` | `integer` | 否 | `1800` | 最长等待秒数，默认 1800（多链路 × 多指标跑 ADS 可能超过 10 分钟；上限 3600）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "run_tr_simulation",
    "arguments": {
      "epp_path": "C:/Users/<user>/EDA-PMDS-Workspace/projects/11/11.epp",
      "links": [
        {
          "name": "接收链路",
          "min_freq": 29,
          "max_freq": 31,
          "input_port": 1,
          "output_port": 2,
          "phase_step": 5.625,
          "atten_step": 0.5,
          "phase_devices": [
            "<移相器实例名>"
          ],
          "atten_devices": [
            "<衰减器实例名>"
          ],
          "freq_rx": 30,
          "pwr_rx": -20,
          "freq_pout": 30,
          "pwr_pout": -20
        }
      ],
      "indicators": "输出增益,噪声系数,IP1dB,移相误差RMS,衰减误差RMS"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.simulation_tool import run_tr_simulation

run_tr_simulation(epp_path: str, links: list, indicators: str = "工作频率,输出增益,噪声系数",
                  threads: int = 5, edi_path: str = "", ads_path: str = "",
                  timeout_seconds: int = 1800) -> dict
```

跑 TR 链路仿真并提取各链路电参数（前置：EDI 已启动、ADS 许可可用；结果可直接交给 `export_simulation_report` 出报告）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `epp_path` | str | 是 | — | .epp 工程绝对路径（同目录需有 schematics/main/schematic.ep） |
| `links` | list | 是 | — | 链路数组（至少一条），每项 `{name, min_freq, max_freq, input_port, output_port, ...}`；跨字段约束 `min_freq<max_freq`、`input_port≠output_port`、`phase_step/atten_step>0` 由 MCP 层前置校验 |
| `indicators` | str | 否 | 工作频率,输出增益,噪声系数 | 逗号分隔指标 |
| `threads` | int | 否 | 5 | 指标并发线程数（正整数） |
| `edi_path` | str | 否 | "" | EDI 安装目录，默认往上找 EDI 根 |
| `ads_path` | str | 否 | "" | ADS 安装目录，为空时按 `EDI_ADS_PATH` 环境变量 → EDI `config/config.ini` 的 `[ads] hpeesof_dir` → 自动探测 `C:/Program Files/Keysight/ADS*`（多版本取最高）取值 |
| `timeout_seconds` | int | 否 | 1800 | 最长等待秒数（多链路 × 多指标跑 ADS 可能超过 10 分钟；上限 3600） |

返回：
```python
{"success": True, "simulation_path": "...", "results": [...], "errors": [],
 "artifacts": [...]}
```

`results` 每项 `{link, electrical_parameters:[{indicator,minimum,typical,maximum,unit}]}`。
**部分指标失败时 `success` 仍为 True 但 `errors` 非空**，必须检查。

---

### `run_mixer_simulation`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project` | `object` | 是 | — | `run_mixer_simulation` 的 project 参数。 |
| `project.name` | `string / null` | 否 | `null` | 工程名 |
| `project.epp` | `string / null` | 否 | `null` | .epp 工程绝对路径（同目录需有 netlist.log；component.json 可选） |
| `project.links` | `object[] / null` | 否 | `null` | 链路数组（≥1） |
| `project.links[].in_port` | `integer / null` | 否 | `null` | 输入端口号（≥1，不能等于 out_port） |
| `project.links[].out_port` | `integer / null` | 否 | `null` | 输出端口号（必须连到具名网络，如 Out1） |
| `project.links[].input_freq_ghz` | `number[] / null` | 否 | `null` | 输入频率范围 [start, stop, step] GHz（start>0、start<=stop、step>0）。独立扫 LO 时 start==stop |
| `project.links[].input_power_dbm` | `number / null` | 否 | `null` | 默认输入功率 dBm |
| `project.links[].lo` | `object[] / null` | 否 | `null` | 本振数组（非空，按信号路径混频器顺序一一配对） |
| `project.links[].lo[].instance` | `string / null` | 否 | `null` | 混频器网表实例名（如 MIX1） |
| `project.links[].lo[].switch_controls` | `object[] / null` | 否 | `null` | 该级 LO 通路的开关控制项 |
| `project.links[].lo[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].lo[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].lo[].freq_ghz` | `number[] / null` | 否 | `null` | 本振频率范围 [min, max] GHz；sweep_mode=fixed 时 min==max |
| `project.links[].lo[].power_dbm` | `number / null` | 否 | `null` | 本振功率 dBm |
| `project.links[].lo[].direction` | `string / null` | 否 | `null` | 变频方向：`up`（上变频）或 `down`（下变频） |
| `project.links[].lo[].mode` | `string / null` | 否 | `null` | 下变频 `low`(IF=RF-LO)/`high`(IF=LO-RF)；上变频 `sum`(RF=IF+LO)/`difference`(RF=LO-IF) |
| `project.links[].lo[].sweep_mode` | `string / null` | 否 | `null` | fixed 固定本振，tracking 跟踪扫频，sweep 独立扫 LO。每条链路最多一个 sweep LO；`string` 分支 可选 `"fixed"`、`"tracking"`、`"sweep"` |
| `project.links[].lo[].step_freq_ghz` | `number / null` | 否 | `null` | 独立扫 LO 的步长（GHz），仅 sweep 模式填写且必填；`number` 分支 > `0` |
| `project.links[].lo[].output_bw_ghz` | `number / null` | 否 | `null` | 末级输出带宽 GHz，用于单通道线性动态范围 |
| `project.links[].orders` | `object<string, integer> / null` | 否 | `null` | HB 阶数（链路级，全部 HB 指标共用）：单级 {"FREQ":5,"LO":5}；多级按该链路 lo[] 的级数逐个给 {"FREQ":5,"LO1":5,"LO2":5}（多通道工程网表混频器更多，但每条路径仍按自己的 lo[] 算） |
| `project.links[].switch_controls` | `object[] / null` | 否 | `null` | 信号链路多掷开关控制项（省略则用网表默认值） |
| `project.links[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].attenuator_controls` | `object[] / null` | 否 | `null` | 信号链路衰减器控制项 |
| `project.links[].attenuator_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].attenuator_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].phase_shifter_controls` | `object[] / null` | 否 | `null` | 信号链路数控移相器控制项 |
| `project.links[].phase_shifter_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].phase_shifter_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators` | `object[] / null` | 否 | `null` | 指标列表（≥1），name 取 14 个标准名之一 |
| `project.links[].indicators[].name` | `string / null` | 否 | `null` | 14 个标准指标名之一（变频增益 / 噪声 / 镜像抑制 / 输入P1dB 等；P1dB 不带空格） |
| `project.links[].indicators[].input_freq_ghz` | `number / null` | 否 | `null` | **标量 GHz**（输入/输出 P1dB、Psat 必填，须在链路输入频率范围内） |
| `project.links[].indicators[].input_power_sweep_dbm` | `object<string, number> / null` | 否 | `null` | 功率扫描 {"start","stop","step"} dBm（输入/输出 P1dB、Psat 必填） |
| `project.links[].indicators[].output_freq_ghz` | `number[] / null` | 否 | `null` | 最终输出频带 [min,max] GHz（带内/带外杂散必填） |
| `project.links[].indicators[].victim` | `object / null` | 否 | `null` | 受害链路（通道间隔离度必填，且只能写在指标里） |
| `project.links[].indicators[].victim.in_port` | `integer / null` | 否 | `null` | 受害输入端口号 |
| `project.links[].indicators[].victim.out_port` | `integer / null` | 否 | `null` | 受害输出端口号 |
| `project.links[].indicators[].victim.switch_controls` | `object[] / null` | 否 | `null` | 受害链路信号开关控制项 |
| `project.links[].indicators[].victim.switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].victim.attenuator_controls` | `object[] / null` | 否 | `null` | 受害链路衰减器控制项 |
| `project.links[].indicators[].victim.attenuator_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.attenuator_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].victim.lo` | `object[] / null` | 否 | `null` | 受害链路各级本振，与源链路逐级对应，共用同一级外部 LO 端口 |
| `project.links[].indicators[].victim.lo[].instance` | `string / null` | 否 | `null` | 混频器网表实例名（如 MIX1） |
| `project.links[].indicators[].victim.lo[].switch_controls` | `object[] / null` | 否 | `null` | 该级 LO 通路的开关控制项 |
| `project.links[].indicators[].victim.lo[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.lo[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].snr_min_db` | `number / null` | 否 | `null` | 最小信噪比 dB（单通道线性动态范围必填） |
| `out_dir` | `string` | 否 | `""` | 结果目录。留空时创建默认产物子目录；指定目录已存在时，在同一级创建独立的 <目录名>_run_<时间戳>。以返回的 out_dir 为准。 |
| `workers` | `integer` | 否 | `10` | 并发进程数（正整数），默认 10；EDI 不稳定时降到 5。 |
| `timeout_seconds` | `integer` | 否 | `1800` | 最长等待秒数，默认 1800（上限 3600）。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "run_mixer_simulation",
    "arguments": {
      "project": {
        "name": "68",
        "epp": "C:/Users/<user>/EDI-Workspace/projects/68/68.epp",
        "links": [
          {
            "in_port": 1,
            "out_port": 2,
            "input_freq_ghz": [
              1.1,
              1.1,
              1.0
            ],
            "input_power_dbm": -30,
            "orders": {
              "FREQ": 5,
              "LO": 5
            },
            "lo": [
              {
                "instance": "<混频器实例名>",
                "freq_ghz": [
                  4.8,
                  5.6
                ],
                "power_dbm": 2.2,
                "direction": "up",
                "mode": "difference",
                "sweep_mode": "sweep",
                "step_freq_ghz": 0.2
              }
            ],
            "switch_controls": [
              {
                "instance": "<开关实例名>",
                "control": 1
              }
            ],
            "attenuator_controls": [
              {
                "instance": "<衰减器实例名>",
                "control": 0
              }
            ],
            "phase_shifter_controls": [
              {
                "instance": "<移相器实例名>",
                "control": 0
              }
            ],
            "indicators": [
              {
                "name": "变频增益"
              },
              {
                "name": "增益平坦度"
              },
              {
                "name": "带外杂散",
                "output_freq_ghz": [
                  3.7,
                  4.5
                ]
              }
            ]
          }
        ]
      },
      "out_dir": "C:/Users/<user>/edi_tmp/mixer_out",
      "workers": 10
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
批量仿真 EDI 混频链路，支持上变频、下变频、多级、多通道和独立扫 LO。纯射频用 run_tr_simulation。

    【1. 调用条件】
    程序读取 .epp 同目录下已有的 netlist.log，为每个工况生成独立网表，提交给 Windows 上运行的 EDI
    （默认 127.0.0.1:50055）仿真，并从 RAW 数据计算指标。程序不从原理图导出网表，也不回写原工程。

    在调用之前需要检查原工程的原网表里面的HB，XDB，Var，Sweep之类的控制器是否设置好了，是否正确，程序只会找到对应的字段然后改值，不会增加或者删除器件，如果初始网表不正确，会导致程序无法仿真。


    【2. project 中的业务 JSON 结构】
    MCP 调用时将下述 JSON 对象直接传给 project，不传 JSON 文件路径。
    out_dir、workers 和 timeout_seconds 放在 arguments 顶层，与 project 同级。
    从 14 个指标中按需选取并补齐依赖（去掉括号说明，只用所列字段。各层 *_controls 数组可省略或写 []，其余字段除特别注明外必填。数值须有限且不带单位，频率和带宽用 GHz，功率用 dBm）。

    {
    "name": "接收通道"（非空工程名）,
    "epp": "D:/demo/rx.epp"（工程文件绝对路径，同目录须有 netlist.log）,
    "links": [（非空。配置相同可合并指标。通道、挡位、扫频方式或同名指标参数不同时追加链路，端口对可重复）
    {
      "in_port": 1（输入和输出填网表 Port 的 Num，须为不同正整数）,
      "out_port": 13,
      "input_freq_ghz": [1.4, 1.7, 0.02]（[起点, 终点, 步长]，0 < 起点 ≤ 终点，步长 > 0。点频写 [F, F, 正步长]。独立扫 LO 时输入须为点频，多输入点按点拆链路）,
      "input_power_dbm": -60（默认输入功率。扫功率时仍必填，实际用指标的扫描计划）,
      "orders": {"FREQ": 5, "LO1": 5, "LO2": 5}（HB 阶数均为正整数。单级用 FREQ 和 LO，多级按 lo 顺序用 FREQ、LO1、LO2 等。只填在链路层）,
      "switch_controls": [{"instance": "SW1", "control": 1}]（信号侧开关，多掷从 1 起选。各控制项填网表实例名和非负整数挡位，数组内实例不重复。仅改已有 Control= 的器件）,
      "attenuator_controls": [{"instance": "ATT1", "control": 0}]（衰减器和移相器只改挡位，不参与寻路，不与信号侧开关重名）,
      "phase_shifter_controls": [{"instance": "PS1", "control": 0}]（移相器）,
      "lo": [（非空。按信号路径上的混频器顺序填写，每级须连接外部 LO 端口）
        {
          "instance": "MIX1"（本级混频器实例名）,
          "freq_ghz": [1.0, 1.0]（只填 [下限, 上限]，0 < 下限 ≤ 上限。fixed 固定为 [L, L]，tracking 覆盖跟踪范围，sweep 填扫频区间）,
          "power_dbm": 7（本级 LO 功率）,
          "direction": "down"（down 下变频，up 上变频）,
          "mode": "low"（本级输入 f，本振 L。down 配 low 算 f-L、high 算 L-f，up 配 sum 算 f+L、difference 算 L-f。各级输出须始终为正）,
          "sweep_mode": "fixed"（每条链路最多一级独立扫 LO。sweep 必填正步长，如 "step_freq_ghz": 0.1。fixed 和 tracking 禁填步长）,
          "switch_controls": [{"instance": "LO_SW1", "control": 1}]（仅本级 LO 开关，不与信号侧重复，多级共用时挡位一致）
        },
        {
          "instance": "MIX2", "freq_ghz": [0.47, 0.77],
          "power_dbm": 7, "direction": "down", "mode": "high",
          "sweep_mode": "tracking"（LO 跟随本级输入，保持输出固定。本例输出 0.07 GHz）,
          "output_bw_ghz": 0.02（可选，非负数。计算单通道线性动态范围时末级必填且须大于 0）
        }
      ],
      "indicators": [（非空。名称照写且不重复，依赖放在同一数组。有 sweep 时禁用镜像抑制、输入P1dB、输出P1dB、Psat，按指定频对另建 fixed 链路）
        {"name": "变频增益"},
        {"name": "增益平坦度"}（须加变频增益，至少两点。sweep 沿 LO 频率计算，否则沿输入频率计算）,
        {"name": "镜像抑制"}（至少一级 down）,
        {"name": "本振泄漏"},
        {
          "name": "输入P1dB", "input_freq_ghz": 1.55（链路范围内的单个输入频率）,
          "input_power_sweep_dbm": {"start": -80, "stop": -30, "step": 1}（start ≤ stop，step > 0。扫描范围应跨过 1 dB 压缩点）
        },
        {
          "name": "输出P1dB"（参数规则同输入P1dB，可单独请求）, "input_freq_ghz": 1.55,
          "input_power_sweep_dbm": {"start": -80, "stop": -30, "step": 1}
        },
        {
          "name": "Psat"（参数格式同输入P1dB，须扫到饱和平台）, "input_freq_ghz": 1.55,
          "input_power_sweep_dbm": {"start": -40, "stop": 5, "step": 1}
        },
        {"name": "噪声"}（只扫 noisefreq。需逐 LO 测噪声时按 LO 点拆成 fixed 链路）,
        {"name": "带内杂散", "output_freq_ghz": [0.06, 0.08]}（最终输出通带须覆盖全部主信号输出点，0 < 下限 ≤ 上限）,
        {"name": "带内杂散抑制"}（须加带内杂散）,
        {"name": "带外杂散", "output_freq_ghz": [0.06, 0.08]}（仍填上述通带，程序统计通带外产物）,
        {"name": "带外杂散抑制"}（须加带外杂散）,
        {
          "name": "通道间隔离度",
          "victim": {（受害链路仅用下列字段，无须另列入 links。端口及控制规则同上，共用器件挡位一致）
            "in_port": 2, "out_port": 14,
            "switch_controls": [{"instance": "SW2", "control": 2}],
            "attenuator_controls": [{"instance": "ATT2", "control": 0}],
            "phase_shifter_controls": [{"instance": "PS2", "control": 0}],
            "lo": [（与源链路同级数，逐级共用外部 LO 端口。只填受害侧混频器实例名和可选的 LO 开关）
              {"instance": "MIX3", "switch_controls": [{"instance": "LO_SW2", "control": 1}]},
              {"instance": "MIX4"}
            ]
          }
        },
        {"name": "单通道线性动态范围", "snr_min_db": 20}（最低信噪比，dB。须加输入P1dB和噪声，末级 output_bw_ghz > 0。不支持 sweep，逐 LO 测量时三项一起拆到 fixed 链路）
      ]
    }
    ]
    }

    【3. 返回结果】
    按 link_index（从 0 开始）和指标匹配。condition_count 只计工况，不能用来判断扫频点数。
    - 变频增益读 gain_points[].gain_db，扫 LO 用 sweep_freq_ghz 作横轴，其余用 input_freq_ghz。
    - 其他指标读 indicators 中 status=ok 的 value 和 unit，本振泄漏读 value_dbc。
    - success=true 且 status=failed 时仍保留有效结果。异常指标看 non_ok_indicators[].detail 和 warnings，
    失败工况看 failures，参数错误看 all_errors 中的 location 和 missing_field。


    Args:
        project: 参数表的结构见 tools/list 中 `MixerProject` 的 JSON Schema。
            links[] 含端口、输入频率与功率、本振、orders、控制项和指标。
        out_dir: 结果目录。留空时创建默认产物子目录；指定目录已存在时，在同一级创建独立的 <目录名>_run_<时间戳>。以返回的 out_dir 为准。
        workers: 并发进程数（正整数），默认 10；EDI 不稳定时降到 5。
        timeout_seconds: 最长等待秒数，默认 1800（上限 3600）。

    Returns:
        {"success": True, "out_dir": "...", "status": "ok|failed", "condition_count": N,
         "indicators": [...], "non_ok_indicators": [...], "gain_points": [...],
         "failures": [...], "artifacts": [...], "warnings"?: [...]}
        indicators 是 exe `indicators[]` 的原样透传：
          - 变频增益**不单独出条目**，明细在 `results[].postprocess.points[]` —— 包装层已把它提成
            `gain_points[]`（每点包含 link_index、输入/输出频率和 gain_db，最多 2000 点）。
            独立扫 LO 时保留 exe 提供的 sweep_freq_ghz 和 sweep_var；
          - 本振泄漏用 `value_dbc`（+ per_lo / per_point），没有 `value`；
          - 增益平坦度用 `min_gain_db` / `max_gain_db` / `mean_gain_db`；
          - status 为 incomplete/failed 时原因常在**嵌套**里（`per_lo[].points[].reason` 等），
            包装层把它压进 `non_ok_indicators[].detail`；exe 没给原因的按指标类型补一句可操作提示
            （如「扫描范围内没出现 1 dB 压缩点：把 input_power_sweep_dbm.stop 调高」）。
        `status` 是 exe 的整批评级：任一指标 incomplete/failed 就是 "failed"，此时 `success` 仍为 True，
        非 ok 指标在 `warnings` 里点名 —— 别把 status=failed 当成「没结果」。`failures` 只列真正失败的工况。
        若 incomplete 是因为**理想模型没有该效应**（无 LO 泄漏 / 无压缩点 / 无饱和 / 无杂散 / 无镜频响应 /
        未给 NF），`warnings` 里会多一条「器件模型能力限制」的归因，别按仿真失败去查工程。
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.simulation_tool import run_mixer_simulation

run_mixer_simulation(project: dict, out_dir: str = "", workers: int = 10,
                     timeout_seconds: int = 1800) -> dict
```

执行混频链路仿真（上下变频/多通道/多级寻路，14 个指标）。前置：EDI 已启动（gRPC 127.0.0.1:50055）、网表 `netlist.log` 在 epp 同目录（`component.json` 新版 exe 已不读，可选）。**不生成 PDF/DOCX 报告、不出图**，直接读返回的 indicators / artifacts。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `project` | object | 是 | — | 混频工程参数表 `{name, epp, links}`。链路包含端口、输入频率和功率、链路级 `orders`、`lo[]`、`indicators[]`，可选 `switch_controls`、`attenuator_controls`、`phase_shifter_controls` |
| `out_dir` | str | 否 | 默认产物目录 | 留空时创建 `<result_dir>/run_mixer_simulation_<时间戳>/`。指定目录已存在时，在同一级创建独立的 `<目录名>_run_<时间戳>[_序号]/`，保留原目录中的产物。以返回的 `out_dir` 为准。 |
| `workers` | int | 否 | 10 | 并发进程数；EDI 不稳定时降 5 |
| `timeout_seconds` | int | 否 | 1800 | 最长等待秒数（上限 3600） |

⚠️ 2026-12-01 版 exe 只接受 `--project/--out/--workers`：旧参数 `turbocharts_exe` 已从签名删除（exe 侧 `--turbocharts-exe` 已移除，传了 argparse 直接失败）。

控制项的格式为 `{instance, control}`，`control` 是非负十进制整数。链路、LO 和 `victim` 的开关用 `switch_controls`，链路和 `victim` 的衰减器用 `attenuator_controls`，链路的数控移相器用 `phase_shifter_controls`。旧控制字段会在预检时拒绝。

参数校验失败时不创建本轮结果目录。exe 执行失败或超时时，可通过 `details.out_dir` 找到本轮已生成的诊断文件。结果目录无法创建时返回 `OUTPUT_DIR_CREATE_FAILED`。

混频 `TOOL_TIMEOUT` 表示求解结果未知，返回 `outcome_known=false`、`retryable=false` 和日志查询动作。检查本轮产物并确认 ADS 求解进程已结束，再决定是否重跑。

网表实例仍使用旧字段 `Bits` 时，`SWITCH_NOT_FOUND` 的 `details.netlist_field` 为 `Bits`，`details.expected_field` 为 `Control`。请用支持 `Control` 的 EDI 重新导出 `netlist.log`。返回变频增益时，`message` 会包含本次返回的增益点数。

`lo[]` 支持 `fixed`、`tracking` 和 `sweep`。每条链路最多一个 `sweep` LO，该级必填有限正数 `step_freq_ghz`，链路输入频率须为 `[F,F,step]`。镜像抑制、输入P1dB、输出P1dB 和 Psat 需拆成固定 LO 工况。噪声扫 `noisefreq`。`orders` 按链路给 HB 阶数，单级 `{"FREQ":5,"LO":5}`，两级 `{"FREQ":5,"LO1":5,"LO2":5}`。完整示例及 14 项指标字段见 [Mixer Simulator 使用说明](../servers/simulation_tool/Mixer_Simulator使用说明.md)。

返回：`{"success": True, "out_dir": "...", "status": "ok|failed", "condition_count": N, "indicators": [...], "non_ok_indicators": [...], "gain_points": [...], "failures": [...], "artifacts": [...]}`。`status=failed` 只表示有指标 incomplete/failed（带内杂散无产物等属有效状态），此时 `success` 仍为 True，非 ok 指标在 `warnings`/`non_ok_indicators`（含 `detail`：从嵌套里捞原因，捞不到给可操作提示）里；只有命令级失败或零工况才回 `SIMULATION_EXECUTION_FAILED`。`变频增益` 不在 `indicators[]` 里，包装层已把逐点数据提成顶层 `gain_points[]`（最多 2000 点，包含输入频率、输出频率和增益，独立扫 LO 时保留 `sweep_freq_ghz` 和可用的 `sweep_var`）；`本振泄漏` 用 `value_dbc`。`artifacts` 截断时优先保留 JSON（`response.json` / `condition_matrix.json` / `run.json`），再是图 / raw / log。incomplete 若源于**理想模型没有该效应**（无 LO 泄漏 / 无压缩点 / 无饱和 / 无杂散 / 无镜频 / 未给 NF），`warnings` 会出现一条「器件模型能力限制」归因，属模型能力而非仿真失败。

---

### `preflight_mixer_simulation`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project` | `object` | 是 | — | `run_mixer_simulation` 的 project 参数。 |
| `project.name` | `string / null` | 否 | `null` | 工程名 |
| `project.epp` | `string / null` | 否 | `null` | .epp 工程绝对路径（同目录需有 netlist.log；component.json 可选） |
| `project.links` | `object[] / null` | 否 | `null` | 链路数组（≥1） |
| `project.links[].in_port` | `integer / null` | 否 | `null` | 输入端口号（≥1，不能等于 out_port） |
| `project.links[].out_port` | `integer / null` | 否 | `null` | 输出端口号（必须连到具名网络，如 Out1） |
| `project.links[].input_freq_ghz` | `number[] / null` | 否 | `null` | 输入频率范围 [start, stop, step] GHz（start>0、start<=stop、step>0）。独立扫 LO 时 start==stop |
| `project.links[].input_power_dbm` | `number / null` | 否 | `null` | 默认输入功率 dBm |
| `project.links[].lo` | `object[] / null` | 否 | `null` | 本振数组（非空，按信号路径混频器顺序一一配对） |
| `project.links[].lo[].instance` | `string / null` | 否 | `null` | 混频器网表实例名（如 MIX1） |
| `project.links[].lo[].switch_controls` | `object[] / null` | 否 | `null` | 该级 LO 通路的开关控制项 |
| `project.links[].lo[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].lo[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].lo[].freq_ghz` | `number[] / null` | 否 | `null` | 本振频率范围 [min, max] GHz；sweep_mode=fixed 时 min==max |
| `project.links[].lo[].power_dbm` | `number / null` | 否 | `null` | 本振功率 dBm |
| `project.links[].lo[].direction` | `string / null` | 否 | `null` | 变频方向：`up`（上变频）或 `down`（下变频） |
| `project.links[].lo[].mode` | `string / null` | 否 | `null` | 下变频 `low`(IF=RF-LO)/`high`(IF=LO-RF)；上变频 `sum`(RF=IF+LO)/`difference`(RF=LO-IF) |
| `project.links[].lo[].sweep_mode` | `string / null` | 否 | `null` | fixed 固定本振，tracking 跟踪扫频，sweep 独立扫 LO。每条链路最多一个 sweep LO；`string` 分支 可选 `"fixed"`、`"tracking"`、`"sweep"` |
| `project.links[].lo[].step_freq_ghz` | `number / null` | 否 | `null` | 独立扫 LO 的步长（GHz），仅 sweep 模式填写且必填；`number` 分支 > `0` |
| `project.links[].lo[].output_bw_ghz` | `number / null` | 否 | `null` | 末级输出带宽 GHz，用于单通道线性动态范围 |
| `project.links[].orders` | `object<string, integer> / null` | 否 | `null` | HB 阶数（链路级，全部 HB 指标共用）：单级 {"FREQ":5,"LO":5}；多级按该链路 lo[] 的级数逐个给 {"FREQ":5,"LO1":5,"LO2":5}（多通道工程网表混频器更多，但每条路径仍按自己的 lo[] 算） |
| `project.links[].switch_controls` | `object[] / null` | 否 | `null` | 信号链路多掷开关控制项（省略则用网表默认值） |
| `project.links[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].attenuator_controls` | `object[] / null` | 否 | `null` | 信号链路衰减器控制项 |
| `project.links[].attenuator_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].attenuator_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].phase_shifter_controls` | `object[] / null` | 否 | `null` | 信号链路数控移相器控制项 |
| `project.links[].phase_shifter_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].phase_shifter_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators` | `object[] / null` | 否 | `null` | 指标列表（≥1），name 取 14 个标准名之一 |
| `project.links[].indicators[].name` | `string / null` | 否 | `null` | 14 个标准指标名之一（变频增益 / 噪声 / 镜像抑制 / 输入P1dB 等；P1dB 不带空格） |
| `project.links[].indicators[].input_freq_ghz` | `number / null` | 否 | `null` | **标量 GHz**（输入/输出 P1dB、Psat 必填，须在链路输入频率范围内） |
| `project.links[].indicators[].input_power_sweep_dbm` | `object<string, number> / null` | 否 | `null` | 功率扫描 {"start","stop","step"} dBm（输入/输出 P1dB、Psat 必填） |
| `project.links[].indicators[].output_freq_ghz` | `number[] / null` | 否 | `null` | 最终输出频带 [min,max] GHz（带内/带外杂散必填） |
| `project.links[].indicators[].victim` | `object / null` | 否 | `null` | 受害链路（通道间隔离度必填，且只能写在指标里） |
| `project.links[].indicators[].victim.in_port` | `integer / null` | 否 | `null` | 受害输入端口号 |
| `project.links[].indicators[].victim.out_port` | `integer / null` | 否 | `null` | 受害输出端口号 |
| `project.links[].indicators[].victim.switch_controls` | `object[] / null` | 否 | `null` | 受害链路信号开关控制项 |
| `project.links[].indicators[].victim.switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].victim.attenuator_controls` | `object[] / null` | 否 | `null` | 受害链路衰减器控制项 |
| `project.links[].indicators[].victim.attenuator_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.attenuator_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].victim.lo` | `object[] / null` | 否 | `null` | 受害链路各级本振，与源链路逐级对应，共用同一级外部 LO 端口 |
| `project.links[].indicators[].victim.lo[].instance` | `string / null` | 否 | `null` | 混频器网表实例名（如 MIX1） |
| `project.links[].indicators[].victim.lo[].switch_controls` | `object[] / null` | 否 | `null` | 该级 LO 通路的开关控制项 |
| `project.links[].indicators[].victim.lo[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.lo[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].snr_min_db` | `number / null` | 否 | `null` | 最小信噪比 dB（单通道线性动态范围必填） |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "preflight_mixer_simulation",
    "arguments": {
      "project": {
        "name": "68",
        "epp": "C:/Users/<user>/EDI-Workspace/projects/68/68.epp",
        "links": [
          {
            "in_port": 1,
            "out_port": 2,
            "input_freq_ghz": [
              1.1,
              1.1,
              1.0
            ],
            "input_power_dbm": -30,
            "orders": {
              "FREQ": 5,
              "LO": 5
            },
            "lo": [
              {
                "instance": "<混频器实例名>",
                "freq_ghz": [
                  4.8,
                  5.6
                ],
                "power_dbm": 2.2,
                "direction": "up",
                "mode": "difference",
                "sweep_mode": "sweep",
                "step_freq_ghz": 0.2
              }
            ],
            "switch_controls": [
              {
                "instance": "<开关实例名>",
                "control": 1
              }
            ],
            "attenuator_controls": [
              {
                "instance": "<衰减器实例名>",
                "control": 0
              }
            ],
            "phase_shifter_controls": [
              {
                "instance": "<移相器实例名>",
                "control": 0
              }
            ],
            "indicators": [
              {
                "name": "变频增益"
              },
              {
                "name": "增益平坦度"
              },
              {
                "name": "带外杂散",
                "output_freq_ghz": [
                  3.7,
                  4.5
                ]
              }
            ]
          }
        ]
      }
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
只读预检混频参数、网表端口和控制项，以及 EDI、仿真程序和 ADS 安装环境。

    本地检查与 EDI 连通检查分开执行。返回 `ready`、`blockers`、`warnings`、
    `checks` 和可用的网表事实。无需运行 ADS 或创建结果目录。

    Args:
        project: 与 run_mixer_simulation 相同的工程参数表（name、epp、links）。
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

`preflight_mixer_simulation(project)` 接受与 `run_mixer_simulation` 相同的参数表。只读取工程、网表和安装配置，并探测 EDI 端口。工程和网表检查可在 EDI 离线时执行。调用不启动 EDI、ADS 或仿真程序，也不创建结果目录。

返回 `success`（查询是否完成）、`ready`（已检查的本地及运行条件是否满足）、`checks`、`blockers`、`warnings` 和 `project`。`project` 在可用时包含网表端口、混频器和控制实例，以及归一化后的链路设置。阻断项沿用正式执行的错误码，例如 `PORT_NOT_FOUND`、`SWITCH_NOT_FOUND`、`EDA_GRPC_OFFLINE`、`EXE_NOT_FOUND`。ADS 安装目录探测仅提供线索，许可证、实际寻路和工况频率规划由执行阶段确认。

### `start_mixer_simulation_async`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `project` | `object` | 是 | — | `run_mixer_simulation` 的 project 参数。 |
| `project.name` | `string / null` | 否 | `null` | 工程名 |
| `project.epp` | `string / null` | 否 | `null` | .epp 工程绝对路径（同目录需有 netlist.log；component.json 可选） |
| `project.links` | `object[] / null` | 否 | `null` | 链路数组（≥1） |
| `project.links[].in_port` | `integer / null` | 否 | `null` | 输入端口号（≥1，不能等于 out_port） |
| `project.links[].out_port` | `integer / null` | 否 | `null` | 输出端口号（必须连到具名网络，如 Out1） |
| `project.links[].input_freq_ghz` | `number[] / null` | 否 | `null` | 输入频率范围 [start, stop, step] GHz（start>0、start<=stop、step>0）。独立扫 LO 时 start==stop |
| `project.links[].input_power_dbm` | `number / null` | 否 | `null` | 默认输入功率 dBm |
| `project.links[].lo` | `object[] / null` | 否 | `null` | 本振数组（非空，按信号路径混频器顺序一一配对） |
| `project.links[].lo[].instance` | `string / null` | 否 | `null` | 混频器网表实例名（如 MIX1） |
| `project.links[].lo[].switch_controls` | `object[] / null` | 否 | `null` | 该级 LO 通路的开关控制项 |
| `project.links[].lo[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].lo[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].lo[].freq_ghz` | `number[] / null` | 否 | `null` | 本振频率范围 [min, max] GHz；sweep_mode=fixed 时 min==max |
| `project.links[].lo[].power_dbm` | `number / null` | 否 | `null` | 本振功率 dBm |
| `project.links[].lo[].direction` | `string / null` | 否 | `null` | 变频方向：`up`（上变频）或 `down`（下变频） |
| `project.links[].lo[].mode` | `string / null` | 否 | `null` | 下变频 `low`(IF=RF-LO)/`high`(IF=LO-RF)；上变频 `sum`(RF=IF+LO)/`difference`(RF=LO-IF) |
| `project.links[].lo[].sweep_mode` | `string / null` | 否 | `null` | fixed 固定本振，tracking 跟踪扫频，sweep 独立扫 LO。每条链路最多一个 sweep LO；`string` 分支 可选 `"fixed"`、`"tracking"`、`"sweep"` |
| `project.links[].lo[].step_freq_ghz` | `number / null` | 否 | `null` | 独立扫 LO 的步长（GHz），仅 sweep 模式填写且必填；`number` 分支 > `0` |
| `project.links[].lo[].output_bw_ghz` | `number / null` | 否 | `null` | 末级输出带宽 GHz，用于单通道线性动态范围 |
| `project.links[].orders` | `object<string, integer> / null` | 否 | `null` | HB 阶数（链路级，全部 HB 指标共用）：单级 {"FREQ":5,"LO":5}；多级按该链路 lo[] 的级数逐个给 {"FREQ":5,"LO1":5,"LO2":5}（多通道工程网表混频器更多，但每条路径仍按自己的 lo[] 算） |
| `project.links[].switch_controls` | `object[] / null` | 否 | `null` | 信号链路多掷开关控制项（省略则用网表默认值） |
| `project.links[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].attenuator_controls` | `object[] / null` | 否 | `null` | 信号链路衰减器控制项 |
| `project.links[].attenuator_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].attenuator_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].phase_shifter_controls` | `object[] / null` | 否 | `null` | 信号链路数控移相器控制项 |
| `project.links[].phase_shifter_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].phase_shifter_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators` | `object[] / null` | 否 | `null` | 指标列表（≥1），name 取 14 个标准名之一 |
| `project.links[].indicators[].name` | `string / null` | 否 | `null` | 14 个标准指标名之一（变频增益 / 噪声 / 镜像抑制 / 输入P1dB 等；P1dB 不带空格） |
| `project.links[].indicators[].input_freq_ghz` | `number / null` | 否 | `null` | **标量 GHz**（输入/输出 P1dB、Psat 必填，须在链路输入频率范围内） |
| `project.links[].indicators[].input_power_sweep_dbm` | `object<string, number> / null` | 否 | `null` | 功率扫描 {"start","stop","step"} dBm（输入/输出 P1dB、Psat 必填） |
| `project.links[].indicators[].output_freq_ghz` | `number[] / null` | 否 | `null` | 最终输出频带 [min,max] GHz（带内/带外杂散必填） |
| `project.links[].indicators[].victim` | `object / null` | 否 | `null` | 受害链路（通道间隔离度必填，且只能写在指标里） |
| `project.links[].indicators[].victim.in_port` | `integer / null` | 否 | `null` | 受害输入端口号 |
| `project.links[].indicators[].victim.out_port` | `integer / null` | 否 | `null` | 受害输出端口号 |
| `project.links[].indicators[].victim.switch_controls` | `object[] / null` | 否 | `null` | 受害链路信号开关控制项 |
| `project.links[].indicators[].victim.switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].victim.attenuator_controls` | `object[] / null` | 否 | `null` | 受害链路衰减器控制项 |
| `project.links[].indicators[].victim.attenuator_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.attenuator_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].victim.lo` | `object[] / null` | 否 | `null` | 受害链路各级本振，与源链路逐级对应，共用同一级外部 LO 端口 |
| `project.links[].indicators[].victim.lo[].instance` | `string / null` | 否 | `null` | 混频器网表实例名（如 MIX1） |
| `project.links[].indicators[].victim.lo[].switch_controls` | `object[] / null` | 否 | `null` | 该级 LO 通路的开关控制项 |
| `project.links[].indicators[].victim.lo[].switch_controls[].instance` | `string / null` | 否 | `null` | 器件实例名（如 SW1 / ATT1 / PS1） |
| `project.links[].indicators[].victim.lo[].switch_controls[].control` | `integer / null` | 否 | `null` | 非负十进制整数挡位；`integer` 分支 ≥ `0` |
| `project.links[].indicators[].snr_min_db` | `number / null` | 否 | `null` | 最小信噪比 dB（单通道线性动态范围必填） |
| `out_dir` | `string` | 否 | `""` | 结果目录，默认自动分配。指定已有目录时创建独立的同级目录。 |
| `workers` | `integer` | 否 | `10` | 单次仿真内的并发进程数，默认 10。 |
| `timeout_seconds` | `integer` | 否 | `1800` | 求解程序执行超时秒数，1 到 3600，等候排队时间单独计。 |
| `idempotency_key` | `string` | 否 | `""` | 可选的客户端提交标识，最长 128 字符。断线重试时保留相同标识和参数。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "start_mixer_simulation_async",
    "arguments": {
      "project": {
        "name": "68",
        "epp": "C:/Users/<user>/EDI-Workspace/projects/68/68.epp",
        "links": [
          {
            "in_port": 1,
            "out_port": 2,
            "input_freq_ghz": [
              1.1,
              1.1,
              1.0
            ],
            "input_power_dbm": -30,
            "orders": {
              "FREQ": 5,
              "LO": 5
            },
            "lo": [
              {
                "instance": "<混频器实例名>",
                "freq_ghz": [
                  4.8,
                  5.6
                ],
                "power_dbm": 2.2,
                "direction": "up",
                "mode": "difference",
                "sweep_mode": "sweep",
                "step_freq_ghz": 0.2
              }
            ],
            "switch_controls": [
              {
                "instance": "<开关实例名>",
                "control": 1
              }
            ],
            "attenuator_controls": [
              {
                "instance": "<衰减器实例名>",
                "control": 0
              }
            ],
            "phase_shifter_controls": [
              {
                "instance": "<移相器实例名>",
                "control": 0
              }
            ],
            "indicators": [
              {
                "name": "变频增益"
              },
              {
                "name": "增益平坦度"
              },
              {
                "name": "带外杂散",
                "output_freq_ghz": [
                  3.7,
                  4.5
                ]
              }
            ]
          }
        ]
      },
      "out_dir": "C:/Users/<user>/edi_tmp/mixer_out",
      "workers": 10,
      "idempotency_key": "mixer-68-first-run"
    }
  }
}
```

**补充说明**（含公开 schema 未展开的业务字段）

````text
异步提交混频仿真，返回 task_id。用 get_mixer_simulation_status 查询进度和结果。

    本地参数检查通过后进入串行队列，开始执行时重新检查工程和 EDI 连通性。
    相同的提交标识和参数会复用任务。排队中的任务可用 cancel_mixer_simulation 取消。

    Args:
        project: 与 run_mixer_simulation 相同的工程参数表（name、epp、links）。
        out_dir: 结果目录，默认自动分配。指定已有目录时创建独立的同级目录。
        workers: 单次仿真内的并发进程数，默认 10。
        timeout_seconds: 求解程序执行超时秒数，1 到 3600，等候排队时间单独计。
        idempotency_key: 可选的客户端提交标识，最长 128 字符。断线重试时保留相同标识和参数。
````

</details>
<!-- END GENERATED HTTP PARAMETERS -->

`start_mixer_simulation_async(project, out_dir="", workers=10, timeout_seconds=1800, idempotency_key="")`。前三项与同步入口一致。`timeout_seconds` 是求解程序的执行超时，排队时间单独计算。返回 `task_id`、`status` 和 `reused`，用 `get_mixer_simulation_status` 轮询。异步队列每次执行一个任务，最多接纳 16 个未完成任务。后台开始执行时重新验证工程和 EDI 连通性。

客户端断线后可用同一个 `idempotency_key`（最多 128 字符）和同一组参数重试，服务返回原任务 ID。标识相同而参数不同会返回 `IDEMPOTENCY_KEY_CONFLICT`。需要重新跑一轮时用新的标识。任务及去重记录存在当前服务进程中，终态保留两小时。

### `get_mixer_simulation_status`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | start_mixer_simulation_async 返回的任务 ID。 |
| `detail` | `string` | 否 | `"summary"` | summary 返回状态、简要结果及产物数量；full 返回内存中仍可用的完整结果。；可选 `"summary"`、`"full"` |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "get_mixer_simulation_status",
    "arguments": {
      "task_id": "<混频仿真 task_id>",
      "detail": "summary"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

`get_mixer_simulation_status(task_id, detail="summary")` 返回 `status`、`completed`、`outcome_known`、`task_success` 和时间信息。`QUEUED` 表示等待，`RUNNING` 表示后台已接手。默认 `result` 只返回摘要，例如工况数、输出目录、增益点数和产物数量。`result_available=true` 时，用 `detail="full"` 可按需获取原有的完整 `result`，包括指标、增益点和产物路径。

外层 `SUCCEEDED` 表示仿真有可用结果，内层 `result.status=failed` 时可查完整结果的 `non_ok_indicators`。求解超时时可返回终态 `UNKNOWN` 与 `outcome_known=false`。实时记录过期或服务重启时会自动查历史，命中会返回 `source="history"`、原始任务阶段及可用产物路径。此时 `result_available=false`，可根据 `next_actions` 下载已保存的 `response.json` 或查看历史详情。实时队列和历史均查不到时返回 `TASK_NOT_FOUND`。

### `cancel_mixer_simulation`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `task_id` | `string` | 是 | — | start_mixer_simulation_async 返回的任务 ID。 |

**请求体示例**

> `task_id` 取自对应的异步提交接口，示例中的值需替换。

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "cancel_mixer_simulation",
    "arguments": {
      "task_id": "<混频仿真 task_id>"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

`cancel_mixer_simulation(task_id)` 仅能取消排队中的任务，成功返回 `CANCELLED`。已经开始或结束的任务返回 `TASK_NOT_CANCELLABLE`。

---

### `draw_chart`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `series` | `object[]` | 是 | — | 数据组数组（至少一组），每项 {name, points: [[x,y],...]}； name 缺失/为空时右侧图例框仍在但不显示文字，已提供的 name 必须唯一， points 为非空有限数值数组。 |
| `series[].name` | `string / null` | 否 | `null` | 图例名；空/缺失时图例框仍在但不显示文字，非空时全图必须唯一 |
| `series[].points` | `number[][] / null` | 否 | `null` | 数据点数组 [[x, y], ...]（非空、有限数值） |
| `image_path` | `string` | 否 | `""` | 输出目录绝对路径；留空则落到默认产物目录下的子目录 （<result_dir>/draw_chart_<时间戳>/）。不存在时自动创建。 |
| `chart_type` | `string` | 否 | `"line"` | line（折线图，默认）或 stem（红色箭头图：固定红色、不连相邻点、不显示图例）。 |
| `chart_title` | `string` | 否 | `""` | 图表标题（空串=不显示）。 |
| `x_axis_title` | `string` | 否 | `""` | X 轴标题（空串=不显示）。 |
| `y_axis_title` | `string` | 否 | `""` | Y 轴标题（空串=不显示）。 |
| `marks` | `object[]` | 否 | — | 标记数组（可选），每项 {series, point: [x,y], label}；series/point 必须精确匹配已有曲线， point 只用于定位、不显示坐标，要显示坐标请写进 label。 |
| `marks[].series` | `string / null` | 否 | `null` | 所属曲线的 name（必须精确匹配已有 series） |
| `marks[].point` | `number[] / null` | 否 | `null` | 标注定位坐标 [x, y]（必须精确匹配该曲线上的点）；只用于定位，不显示坐标，要显示请写进 label |
| `marks[].label` | `string / null` | 否 | `null` | 标注文字（可含坐标，如 "峰值 (2, 4)"） |
| `file_stem` | `string` | 否 | `"chart"` | 输出文件名（不含扩展名），默认 "chart" → 输出 <image_path>/chart.png； 不能含 <>:"\|?* 或控制字符、不能以空格或点结尾、不能用 CON/PRN/AUX/NUL/COM1-9/LPT1-9 （配置文件名直接决定输出图片名，过不了 Windows 文件名规则就是必然落盘失败）。 |
| `image_format` | `string` | 否 | `"png"` | png/jpg/jpeg，默认 png。 |
| `show_window` | `boolean` | 否 | `false` | 是否在图片落盘后弹窗显示（默认 False=后台，自动化场景不要开）。 |
| `timeout_seconds` | `integer` | 否 | `120` | 最长等待秒数，默认 120。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "draw_chart",
    "arguments": {
      "series": [
        {
          "name": "增益-25C",
          "points": [
            [
              1.0,
              10.2
            ],
            [
              2.0,
              12.8
            ],
            [
              3.0,
              15.4
            ],
            [
              4.0,
              13.1
            ]
          ]
        },
        {
          "name": "增益-85C",
          "points": [
            [
              1.0,
              9.5
            ],
            [
              2.0,
              12.1
            ],
            [
              3.0,
              14.7
            ],
            [
              4.0,
              12.5
            ]
          ]
        }
      ],
      "image_path": "C:/Users/<user>/edi_tmp/plots",
      "chart_title": "三温度放大器增益曲线",
      "x_axis_title": "频率 (GHz)",
      "y_axis_title": "增益 (dB)",
      "marks": [
        {
          "series": "增益-25C",
          "point": [
            3.0,
            15.4
          ],
          "label": "峰值"
        }
      ],
      "file_stem": "gain_vs_freq",
      "image_format": "png"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.simulation_tool import draw_chart

draw_chart(series: list, image_path: str = "", chart_type: str = "line", chart_title: str = "",
           x_axis_title: str = "", y_axis_title: str = "", marks: list = None,
           file_stem: str = "chart", image_format: str = "png", show_window: bool = False,
           timeout_seconds: int = 120) -> dict
```

把一组或多组 XY 数据绘制为曲线图并保存为 PNG/JPG（固定 1600×1000）。输入透传 `drawtool.exe` 的 JSON 配置（写临时配置文件 → 位置参数传给 exe → 解析 stdout）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `series` | list | 是 | — | 数据组数组，每项 `{name, points: [[x,y],...]}`；name 缺失/空时图例框仍在但不显示文字，已提供的 name 必须唯一 |
| `image_path` | str | 否 | 默认产物目录 | 输出目录绝对路径；留空落到 `<result_dir>/draw_chart_<时间戳>/`（不存在时自动创建） |
| `chart_type` | str | 否 | "line" | line（折线图）或 stem（红色箭头图：固定红色、不连相邻点、不显示图例） |
| `chart_title` / `x_axis_title` / `y_axis_title` | str | 否 | "" | 标题（空串=不显示） |
| `marks` | list | 否 | None | 标记数组，每项 `{series, point: [x,y], label}`；point 只用于定位、不显示坐标，要显示请写进 label |
| `file_stem` | str | 否 | "chart" | 输出文件名（不含扩展名） |
| `image_format` | str | 否 | png | png/jpg/jpeg |
| `show_window` | bool | 否 | False | 是否弹窗显示（自动化保持 False） |
| `timeout_seconds` | int | 否 | 120 | 最长等待秒数 |

返回：`{"success": True, "image_path": "...", "message": "...", "artifacts": [...], "links": {"image": {...}}, "overwritten": False}`；`overwritten=True` 表示同名图片（`<file_stem>.<image_format>`）已存在并被覆盖，此时另附 `warnings`（同一目录重画不换 file_stem 会丢上一张）。失败码：`INVALID_PARAMETERS` / `EXE_NEEDS_ELEVATION` / `EXE_NOT_FOUND` / `EXE_START_FAILED` / `TOOL_TIMEOUT` / `OUTPUT_MISSING`（exe 报成功但图片不在磁盘）/ `DRAW_FAILED`（exe 原文在 message，series 内部字段与 marks 匹配也走这个码）。

⚠️ `drawtool.exe` 带 `requireAdministrator` 清单：服务进程未提权时 Windows **不弹 UAC，直接拒绝启动**（WinError 740）→ 返回 `EXE_NEEDS_ELEVATION`；需以管理员身份运行 MCP 服务。`show_window=True` 时 exe 会等用户关窗才退出，超过 `timeout_seconds` 报 `TOOL_TIMEOUT` 但图通常已落盘，重跑前先查目标路径。

---

### `find_netlist_paths`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `netlist_path` | `string` | 是 | — | 网表文件路径（netlist.log，无扩展名限制）。 |
| `ep_path` | `string` | 是 | — | 与该网表对应的 schematic.ep 路径（不能用其他工程的 EP）。 注意：应传 schematics/main/schematic.ep（原理图本体）， 不是 schematics/schematics.ep（那是索引，exe 会报 EP_PARSE_ERROR）。 |
| `pairs` | `object[]` | 是 | — | 有向端口对数组，每项 {input, output}（正整数、二者不同），如 [{input:1, output:2}, {input:2, output:1}] 分别查正向和反向。 |
| `pairs[].input` | `integer / null` | 否 | `null` | 输入端口号（正整数） |
| `pairs[].output` | `integer / null` | 否 | `null` | 输出端口号（正整数，不能与 input 相同） |
| `max_paths` | `integer` | 否 | `10000` | 每个端口对最多保存路径数，0 不限，默认 10000。 |
| `max_states` | `integer` | 否 | `1000000` | 每个端口对搜索边数预算，0 不限，默认 1000000。 |
| `timeout` | `integer` | 否 | `30` | 每个端口对搜索时间预算（秒），0 不限，默认 30；不含文件解析和 JSON 序列化。 |
| `encoding` | `string` | 否 | `"auto"` | 源文件编码，默认 auto（先 UTF-8/BOM，失败再 GB18030）。 |
| `output_path` | `string` | 否 | `""` | 结果 JSON 落盘路径；留空则落到默认产物目录 （`MCP_RESULT_DIR`，未配置时 `%TEMP%/mcp_result`）下的 `find_netlist_paths_<时间戳>.json`。父目录不存在会自动创建。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "find_netlist_paths",
    "arguments": {
      "netlist_path": "C:/Users/<user>/EDI-Workspace/projects/<工程>/netlist.log",
      "ep_path": "C:/Users/<user>/EDI-Workspace/projects/<工程>/schematics/main/schematic.ep",
      "pairs": [
        {
          "input": 1,
          "output": 2
        },
        {
          "input": 2,
          "output": 1
        }
      ]
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.simulation_tool import find_netlist_paths

find_netlist_paths(netlist_path: str, ep_path: str, pairs: list, max_paths: int = 10000,
                   max_states: int = 1000000, timeout: int = 30, encoding: str = "auto",
                   output_path: str = "") -> dict
```

寻路：给定网表 + 原理图 + 有向端口对，枚举每个端口对的全部信号路径，并给出每条路径上每个开关的目标 Bits（`required_bits`）。纯本地计算，不需要 EDI 运行 / ADS / gRPC，输入只读。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `netlist_path` | str | 是 | — | 网表文件路径（netlist.log） |
| `ep_path` | str | 是 | — | 对应的 schematic.ep 路径 |
| `pairs` | list | 是 | — | 有向端口对 `[{input, output}]`，正整数且 input≠output |
| `max_paths` | int | 否 | 10000 | 每端口对最多路径数，0 不限 |
| `max_states` | int | 否 | 1000000 | 每端口对搜索边数预算，0 不限 |
| `timeout` | int | 否 | 30 | 每端口对搜索时间预算（秒），0 不限 |
| `encoding` | str | 否 | auto | 源文件编码（auto=先 UTF-8/BOM 再 GB18030） |
| `output_path` | str | 否 | — | 结果 JSON 落盘路径；**留空则写默认产物目录**（`MCP_RESULT_DIR`，未配时 `%TEMP%/mcp_result`）下的 `find_netlist_paths_<时间戳>.json`，父目录自动创建 |

返回：
```python
{"success": True, "message": "寻路完成：2 个端口对，共 2 条路径",
 "output_path": "C:/Users/<user>/AppData/Local/Temp/mcp_result/find_netlist_paths_20261117_152222_420.json",
 "summary": {"ports": [1, 2],
             "pairs": [{"input_port": 1, "output_port": 2, "status": "ok", "complete": True, "path_count": 1}],
             "total_paths": 2},
 "result": {...exe 完整 JSON（netlist_path/ep_path/ports/results/errors）...}}
```

`success` 只看退出码 0（搜索完整且无状态错误）；某端口对 `incomplete`（complete=false）或某路径 `configuration_error` 时，需看 `summary` 各对状态与 `result.errors`。每条路径含 `switch_settings`（每个开关的 `required_bits` 目标状态）。

> **限制：拓扑 ≠ 物理。** 这是拓扑寻路，不是完整射频物理模型：放大器只允许 index 0→1；开关、功分器、电桥只允许公共端 ↔ 某一支路；**其余多端口器件（含混频器）按双向直通处理，不区分 RF/LO/IF，不判断频率转换、隔离度、增益、频段或路径是否独占**。所以「某条路径存在」不等于该路径在物理上可用。`switch_settings` 只含 EP `genl_type=27` 的开关；`Bits` 存在不代表器件是开关 —— 移相器/衰减器的 Bits 不由寻路决定，保持原值。另：`ep_path` 必须与该网表同工程（实测用错工程返回 `METADATA_MISSING`，不会静默给错路径）；`--timeout` 不含文件解析与 JSON 序列化耗时。器件规则全表见仓库 `servers/simulation_tool/Netlist_Pathfinder使用说明.md`。

错误码：`INVALID_PARAMETERS`（pairs/预算不合法、`--encoding` 无效、`output_path` 传了目录）、`FILE_NOT_FOUND`（网表或 EP 不存在）、`PATHFINDER_FAILED`（exe 未输出合法 JSON）、`TOOL_TIMEOUT`（子进程超时，retryable）、`EXE_NOT_FOUND`（安装目录缺 `Netlist_Pathfinder.exe`）、`EXE_NEEDS_ELEVATION`（WinError 740，服务需提权启动）、`WRITE_FAILED`（结果 JSON 写盘失败，响应里带 `output_path`）。

**落盘**：每次调用都会把 exe 的完整 JSON 写一份到 `output_path`（默认产物目录），`success=false` 也写 —— rc=1 时 `results` 里常带部分路径与逐层 `errors`，排障要看原文。返回里的 `result` 与文件内容完全一致。

---

## 工具自描述

### `describe_tool`

<!-- BEGIN GENERATED HTTP PARAMETERS -->
<details>
<summary>HTTP 参数表与请求示例</summary>

| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |
|---|---|---|---|---|
| `name` | `string` | 否 | `""` | 工具名（与 tools/list 一致）、prompt 名（与 prompts/list 一致）或能力关键词 （如 "微带线宽"）。留空返回全部工具清单。 |

**请求体示例**

```json
{
  "jsonrpc": "2.0",
  "id": 10,
  "method": "tools/call",
  "params": {
    "name": "describe_tool",
    "arguments": {
      "name": "run_mixer_simulation"
    }
  }
}
```

</details>
<!-- END GENERATED HTTP PARAMETERS -->

```python
from servers.tooling.describe_tool import describe_tool

describe_tool(name: str = "") -> dict
```

可以用工具名或 prompt 名查看参数和示例，用能力关键词检索工具。`name` 留空返回全部工具名和摘要。能力检索优先使用明确的能力路由，通用检索要求名称或摘要有完整短语或全部检索词匹配。低相关查询返回 `TOOL_NOT_FOUND` 和空 `candidates`。匹配的能力在当前实例未启用时，`matched_by` 返回 `unavailable`。

已知不提供的能力（如复制工程）返回 `matched_by="negative"`，并在 `alternatives` 中列出当前实例可用的后续工具。工具名拼写相近时可返回 `similar` 和对应的参数查询动作。多个相关候选分数接近时，通过 `next_actions` 查看各候选的参数说明。

返回：`{"success": True, "name": ..., "summary": 首行, "doc": 完整 docstring, "parameters": [...], "example": {...}, "example_source": "handwritten|skeleton", "notes": [...]}`。

---

## 辅助

### Chat 上下文

`servers/chat/service.py` 维护会话级状态，支持多轮对话：

```python
from servers.chat.service import ChatService

svc = ChatService.instance()
response = await svc.chat(session_id="abc123", message="打开第一个工程")
# response: ChatResponse(success=True, reply="已打开 demo1.epp", activities=[...], context={...}, media=[...])
```

会话自动记住当前工程路径和最近仿真 task_id，消除重复输入。

---

## gRPC 工具统一返回格式

> **列表类工具的取法（2026-11-30，ENV-1）**：凡是「列出 N 个东西」的工具，**列表一律读顶层 `<复数键>`、总数一律读顶层 `total`**。
> **不做旧键兼容**：`details.*`、`task_list`、`count` 已删除 —— 读到 `None` 说明调用方按旧文档写了（不是工具没数据）。
>
> | 工具 | 列表键 | 总数 |
> |---|---|---|
> | `list_epp_projects` | `projects` | `total` |
> | `list_schematic_components` | `components`（+ `offset`/`limit`/`returned`/`truncated`） | `total` |
> | `list_ideal_components` | `components` | `total` |
> | `list_eda_tasks` | `tasks` | `total` |
> | `cst_task_list` | `tasks` | `total` |
> | `hfss_task_list` | `tasks` | `total` |
> | `laspcem_task_list` | `tasks` | `total` |
>
> 新工具必须照这个口径走（顶层复数 + `total`），别再新增第二套。
>
> **失败响应不动**：`success=false` 时 `details` 原样保留 —— 里面是诊断（`failures` / `log_tail` / 原始事件），不再搬任何字段到顶层（否则会被误读成"0 条成功"）。

下例展示通过 EDI gRPC 提交任务并收到结果时的任务信封。各工具的业务字段及列表键以对应条目为准。

```json
{
    "success": true,
    "completed": true,
    "outcome_known": true,
    "task_success": true,
    "hint": "ok",
    "client_uuid": "a1b2c3d4",
    "task_id": "e5f6g7h8",
    "task_type": "OPEN_PROJECT",
    "status": "SUCCEEDED",
    "message": "task completed",
    "project_path": "C:/test.epp",
    "result_path": "",
    "ads_output": "",
    "log_complete": true,
    "details": {}
}
```

各 `status`（成功 / 失败情况）语义：

> `hint` 是机器可读动作指令，agent 优先读它而非从 `success`/`task_success`/`outcome_known` 做布尔推断。EDA gRPC 家族取值：`ok` / `task_failed` / `outcome_unknown` / `service_unavailable` / `busy` / `rejected` / `protocol_error` / `too_large`；通用错误响应 `retry_safe` / `do_not_retry`；异步提交 `poll`。

错误响应可能附带 `next_actions`，每项形如 `{"tool":"get_service_status","arguments":{}}`。沿用现有的 `suggested` 字段时，同一动作也会出现在 `next_actions` 中。`retryable` 说明原调用是否适合重试。处理结果未知的任务时，先使用诊断动作核对状态和日志。`QUEUE_TIMEOUT` 发生在请求发往 EDI 之前，排队条件恢复后可再提交。

| status | 含义 | success | outcome_known | task_success |
|---|---|---|---|---|
| `SUCCEEDED` | 任务成功 | true | true | true |
| `FAILED` | EDI 明确返回失败 | false | true | false |
| `REJECTED` | EDI 未受理（参数/权限问题） | false | true | false |
| `TIMEOUT` | 超时，EDI 结果未知 | false | false | null |
| `STREAM_DISCONNECTED` | 长连接中断，结果未知 | false | false | null |
| `GRPC_UNAVAILABLE` | 无法连接 EDI | false | false | null |
| `PROTOCOL_MISMATCH` | 协议字段不一致 | false | false | null |
| `PAYLOAD_TOO_LARGE` | 返回消息过大（>256MB） | false | false | null |

字段语义：
- `completed` — MCP 侧本次调用结束；TIMEOUT/STREAM_DISCONNECTED 也是 `completed=True`
- `outcome_known` — 收到 EDI 最终事件（SUCCEEDED/FAILED）时为 True；超时/断连时为 False
- `task_success` — 只有 `outcome_known=True` 时才有确定值；`None` 表示 EDI 实际状态未知
- `failure_source: "mcp"` — MCP 进程自身异常（如无法连接 EDI），不属于 EDI 业务失败

纯本地工具（如 `list_epp_projects`）使用各自的简化结构。
