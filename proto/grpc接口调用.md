# ExternalCall gRPC 接口调用说明

本文说明外部程序如何调用 EDA-PMDS 的 `ExternalCall` gRPC 服务。协议使用统一的 `payload_json` 字符串传递业务参数，任务提交和任务结果获取是异步的。

## 1. 服务接口

```proto
service ExternalCall {
  rpc PerformAction(Request) returns (Response) {}
  rpc FetchEvent(FetchEventRequest) returns (stream Event) {}
}
```

- `PerformAction`：提交一个外部调用任务。
- `FetchEvent`：按 `client_uuid` 拉取任务状态和最终结果事件。

`PerformAction` 返回成功只表示服务端已受理任务，不表示任务执行完成。最终结果需要通过 `FetchEvent` 获取。

## 2. 通用请求结构

```proto
message Request {
  string client_uuid = 1;
  string task_id = 2;
  EventType type = 3;
  string payload_json = 4;
}
```

通用字段：

- `client_uuid`：客户端唯一标识，不能为空。提交任务和拉取事件时必须保持一致。
- `task_id`：任务唯一标识，不能为空。建议每次请求使用新的 UUID。
- `type`：任务类型。
- `payload_json`：JSON 字符串，按任务类型填写不同字段。

## 3. 任务类型

```proto
enum EventType {
  EVENT_TYPE_UNSPECIFIED = 0;
  OPEN_PROJECT = 1;
  SIMULATE_PROJECT = 2;
  VIEW_PROJECT_NETLIST = 3;
  LOG_EVENT = 4;
  ERROR_EVENT = 5;
  MODEL_REPLACE = 6;
  CAPTURE_SCHEMATIC = 7;
  CLOSE_PROJECT = 8;
  CALL_SIMULATION_CONTROLLER = 9;
  SIMULATE_NETLIST = 10;
  CREATE_SIMULATION_COMPONENT = 11;
  DELETE_SIMULATION_COMPONENT = 12;
  GENERATE_SCHEMATIC_FROM_NETLIST = 13;
  SET_COMPONENT_ACTIVE_STATE = 14;
  UPDATE_SIMULATION_COMPONENT = 15;
  REPLACE_PORT_COMPONENT = 16;
  ATTACH_OUT_COMPONENT = 17;
  LIST_SCHEMATIC_COMPONENTS = 18;
  GET_SCHEMATIC_COMPONENT_INFO = 19;
  LOAD_SCHEMATIC_FROM_FILE = 20;
  GET_COMPONENTS_STATIC_PARAMS = 21;
  SIMULATE_ANTI_BURNOUT = 22;
  CREATE_PROJECT = 23;
  GET_MODEL_CATEGORY_PARAMS = 24;
  SEARCH_PUBLIC_MODELS = 25;
  SEARCH_PERSONAL_MODELS = 26;
  LIST_IDEAL_COMPONENTS = 27;
  CREATE_WORKSPACE = 28;
  SWITCH_WORKSPACE = 29;
  LOAD_PERFORMANCE_COMPONENT_FROM_MMS = 30;
  ADD_PERFORMANCE_COMPONENT = 31;
  ADD_IDEAL_COMPONENT = 32;
  CLEAR_SCHEMATIC = 33;
  ADD_WIRE = 34;
  GET_CURRENT_WORKSPACE = 35;
  USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT = 36;
  USE_SCHEMATIC_FROM_LIBRARY_IMPORT = 37;
  SEARCH_SCHEMATIC_FROM_PUBLIC_LIBRARY = 38;
  SEARCH_SCHEMATIC_FROM_PERSONAL_LIBRARY = 39;
  EXPORT_SCHEMATIC_COMPONENTS_TO_CSV = 40;
  BATCH_QUERY_COMPONENT = 41;
  SEARCH_SOFT_IP_CATEGORIES = 42;
  SEARCH_PUBLIC_SOFT_IP_MODELS = 43;
  SEARCH_PERSONAL_SOFT_IP_MODELS = 44;
  DOWNLOAD_SOFT_IP_MODEL = 45;
  UPLOAD_AGENT = 46;
  DESIGN_SCHEMATIC_TOPOLOGY = 47;
  DESIGN_SOFT_IP = 48;
  GET_SKILL_SYNC_CAPABILITIES = 49;
  UPLOAD_SKILL_SYNC_OBJECTS = 50;
  DOWNLOAD_SKILL_SYNC_OBJECT = 51;
  LIST_SKILL_SYNC_REFS = 52;
  UPDATE_SKILL_SYNC_REF = 53;
  AI_ASSISTANT_PERMISSION_CHECK = 54;
  GET_CURRENT_IDENTITY = 55;
  LIST_SKILL_SYNC_SKILLS = 56;
  GET_SKILL_SYNC_SKILL = 57;
  CHECK_SKILL_SYNC_SKILLS = 58;
  LIST_PUBLIC_SKILL_SYNC_SKILLS = 59;
  SEARCH_PUBLIC_SKILL_SYNC_SKILLS = 60;
  GET_PUBLIC_SKILL_SYNC_SKILL = 61;
  SEARCH_KNOWLEDGE = 62;
  GET_KNOWLEDGE_DETAIL = 63;
  UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM = 64;
  RAG_SEARCH_KNOWLEDGE = 65;
  SMART_SEARCH_KNOWLEDGE = 66;
  LIST_KNOWLEDGE_INDEX_CATEGORIES = 67;
  GET_CURRENT_WORKSPACE_SUMMARY = 68;
  MCP_SEARCH_KNOWLEDGE = 69;

  OPTIMIZE_SCHEMATIC_LAYOUT = 71;
  DELETE_WIRE = 72;
}
```

任务类型：

- `OPEN_PROJECT`：打开工程。
- `SIMULATE_PROJECT`：执行工程仿真。
- `VIEW_PROJECT_NETLIST`：查看工程网表。
- `MODEL_REPLACE`：按 CSV 执行模型替换。
- `CAPTURE_SCHEMATIC`：截图保存原理图图片。
- `CLOSE_PROJECT`：关闭工程，可选择是否保存工程。
- `CALL_SIMULATION_CONTROLLER`：直接调用 ADS 仿真器。
- `SIMULATE_NETLIST`：仿真指定的 `netlist.log`，返回 RAW 结果和仿真器输出日志。
- `CREATE_SIMULATION_COMPONENT`：按 `component_type` 通过器件工厂新增器件，使用工厂默认参数。
- `DELETE_SIMULATION_COMPONENT`：按器件实例名删除原理图上的通用器件。
- `GENERATE_SCHEMATIC_FROM_NETLIST`：将指定网表导入工程的唯一原理图。
- `SET_COMPONENT_ACTIVE_STATE`：按器件实例名确定性设置正常、禁用或短路状态。
- `UPDATE_SIMULATION_COMPONENT`：按器件实例名更新任意普通器件的已有参数；指定器件类型额外支持动态参数或变量新增。
- `UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM`：按实例 UUID 或名称批量设置器件的位置、旋转角度和镜像状态，成功时返回更新后的器件及引脚信息。
- `REPLACE_PORT_COMPONENT`：将原理图上的 `TermG` 与 `P_nToneG` 相互替换，并保留原有外部引脚连线。
- `ATTACH_OUT_COMPONENT`：为指定器件的目标引脚新增并连接一个 `Out` 器件。
- `LIST_SCHEMATIC_COMPONENTS`：查询指定工程唯一原理图上的全部器件信息。
- `GET_SCHEMATIC_COMPONENT_INFO`：根据器件实例名查询指定器件的完整信息。
- `LOAD_SCHEMATIC_FROM_FILE`：使用指定的 `schematic.ep` 整体替换工程唯一原理图。
- `GET_COMPONENTS_STATIC_PARAMS`：转发器件固有参数查询，返回重量、尺寸、封装、所属厂商和成本等信息。
- `SIMULATE_ANTI_BURNOUT`：对工程原理图中具备抗烧毁数据的器件执行输入功率仿真和抗烧毁风险评估。
- `CREATE_PROJECT`：按指定名称、作者和父目录创建新工程，不显示创建向导，也不自动打开工程。
- `GET_MODEL_CATEGORY_PARAMS`：获取模型管理模块的全部子类及对应参数列表。
- `SEARCH_PUBLIC_MODELS`：按子类和过滤条件查询公共模型库。
- `SEARCH_PERSONAL_MODELS`：按子类和过滤条件查询个人模型库。
- `LIST_IDEAL_COMPONENTS`：列出内置器件类型及其简要说明。
- `CREATE_WORKSPACE`：创建工作区，不自动切换。
- `SWITCH_WORKSPACE`：设置下次启动使用的工作区，当前工作区保持不变。
- `LOAD_PERFORMANCE_COMPONENT_FROM_MMS`：从 MMS 下载性能模型并导入当前工作区本地模型库。
- `ADD_PERFORMANCE_COMPONENT`：将工作区模型库中的 Component 放置到指定工程原理图并保存。
- `ADD_IDEAL_COMPONENT`：按指定场景坐标新增内置器件，使用工厂默认参数，不自动排布。
- `CLEAR_SCHEMATIC`：清空指定工程原理图中的全部器件和网段，并保存工程。
- `ADD_WIRE`：连接指定工程内两个器件的指定引脚，按需创建或合并网段并保存。
- `DELETE_WIRE`：只删除指定引脚之间的直连线段，保留器件和其余连线。
- `GET_CURRENT_WORKSPACE`：查询程序当前实际加载的工作区目录。
- `GET_CURRENT_WORKSPACE_SUMMARY`：获取当前工作区的工程 epp 文件列表及本地性能模型概要。
- `USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT`：从在线原理图库下载内容，在当前工作区创建并打开新工程。
- `USE_SCHEMATIC_FROM_LIBRARY_IMPORT`：从在线原理图库下载内容，替换指定工程的当前原理图。
- `SEARCH_SCHEMATIC_FROM_PUBLIC_LIBRARY`：按拓扑描述查询公共原理图库。
- `SEARCH_SCHEMATIC_FROM_PERSONAL_LIBRARY`：按拓扑描述查询当前用户的个人原理图库。
- `EXPORT_SCHEMATIC_COMPONENTS_TO_CSV`：将指定工程原理图中的有效器件信息导出为 CSV。
- `BATCH_QUERY_COMPONENT`：按器件类型列表批量查询模型信息，原样返回模型服务响应。
- `SEARCH_SOFT_IP_CATEGORIES`：查询全部软 IP 分类，自动合并分页结果。
- `SEARCH_PUBLIC_SOFT_IP_MODELS`：查询全部公共软 IP，自动合并分页结果。
- `SEARCH_PERSONAL_SOFT_IP_MODELS`：查询当前用户的全部个人软 IP，自动合并分页结果。
- `DOWNLOAD_SOFT_IP_MODEL`：按软 IP UUID 和频率下载 AEDT 模型文件到指定路径。
- `UPLOAD_AGENT`：将服务端本地的 Agent 记录包上传到 Agent 记录服务。
- `DESIGN_SCHEMATIC_TOPOLOGY`：智能设计统一入口。按自然语言需求在个人库、公共库中语义检索拓扑，自动生成工程名并在当前工作区创建、打开新工程。
- `DESIGN_SOFT_IP`：根据设计描述获取公共软 IP 设计模型，补齐可选设计参数后下载。
- `GET_SKILL_SYNC_CAPABILITIES`：查询个人 skill 同步协议版本和对象大小上限。
- `UPLOAD_SKILL_SYNC_OBJECTS`：读取服务端本地对象文件，批量上传 blob/tree/commit。
- `DOWNLOAD_SKILL_SYNC_OBJECT`：按 SHA-256 地址下载对象原始字节到服务端本地路径。
- `LIST_SKILL_SYNC_REFS`：查询当前用户的 skill 版本引用，支持前缀过滤。
- `UPDATE_SKILL_SYNC_REF`：使用 CAS 语义创建或更新 skill 版本引用。
- `AI_ASSISTANT_PERMISSION_CHECK`：将用户输入内容转发给 AI 权限校验服务，判断智能体是否支持该内容。
- `GET_CURRENT_IDENTITY`：获取当前登录用户的身份标识（`account_id`）。
- `LIST_SKILL_SYNC_SKILLS`：查询当前用户的 skill 列表，原样转发 REST JSON 响应。
- `GET_SKILL_SYNC_SKILL`：按 UUID 查询单个 skill，原样转发 REST JSON 响应。
- `CHECK_SKILL_SYNC_SKILLS`：转发 skill 检查请求并原样返回 REST JSON 响应。
- `LIST_PUBLIC_SKILL_SYNC_SKILLS`：查询公开 skill 列表，支持公开范围和状态筛选。
- `SEARCH_PUBLIC_SKILL_SYNC_SKILLS`：搜索公开 skill，支持分页并原样转发搜索条件。
- `GET_PUBLIC_SKILL_SYNC_SKILL`：按 UUID 查询单个公开 skill 详情。
- `SEARCH_KNOWLEDGE`：按条件搜索当前用户的知识，原样返回 REST JSON 响应。
- `GET_KNOWLEDGE_DETAIL`：按知识 UUID 查询本人知识详情，原样返回 REST JSON 响应。
- `RAG_SEARCH_KNOWLEDGE`：按自然语言进行知识 RAG 相关度检索，原样返回 REST JSON 响应。
- `SMART_SEARCH_KNOWLEDGE`：按自然语言进行知识智能检索并生成带引用的回答，原样返回 REST JSON 响应。
- `LIST_KNOWLEDGE_INDEX_CATEGORIES`：查询知识索引分类树，原样转发 HTTP 响应正文。
- `MCP_SEARCH_KNOWLEDGE`：转发 MCP 知识条件搜索，原样返回 HTTP 响应正文。
- `OPTIMIZE_SCHEMATIC_LAYOUT`：分阶段执行原理图优化布局；`get` 按链路返回可选端点器件，`run` 根据每条链路指定的端点完成器件排布、网络重布线和工程保存。
## 4. payload_json 示例

### OPEN_PROJECT

```json
{
  "project_path": "C:/path/to/project.epp"
}
```

### SIMULATE_PROJECT

```json
{
  "project_path": "C:/path/to/project.epp",
  "log_source": "logger_id"
}
```

`log_source` 用于标识调用方日志来源。

### SIMULATE_NETLIST

```json
{
  "netlist_path": "C:/path/to/netlist.log"
}
```

`netlist_path` 必须指向一个已经存在的文件。服务端会将网表复制到独立任务目录后再执行仿真，不会修改传入的原始网表。

### VIEW_PROJECT_NETLIST

```json
{
  "project_path": "C:/path/to/project.epp"
}
```

### MODEL_REPLACE

```json
{
  "project_path": "C:/path/to/project.epp",
  "csv_path": "C:/path/to/replace.csv"
}
```

模型替换成功后，服务端先发送最终结果事件，再关闭当前工程且不保存旧内存中的原理图，随后自动重新打开同一个 `.epp`，使文件中的替换结果加载到原理图界面。替换失败时不会关闭或重新打开工程。

### CAPTURE_SCHEMATIC

```json
{
  "project_path": "C:/path/to/project.epp",
  "img_path": "C:/path/to/schematic.png"
}
```

### CLOSE_PROJECT

```json
{
  "project_path": "C:/path/to/project.epp",
  "need_save": false
}
```

`need_save` 表示关闭工程前是否保存。

### CALL_SIMULATION_CONTROLLER

```json
{
  "netlist_path": "C:/path/to/netlist.log",
  "ads_path": "C:/Keysight/ADS"
}
```



### CREATE_SIMULATION_COMPONENT

```json
{
  "project_path": "C:/path/to/project.epp",
  "component_type": "SParameter"
}
```

- `component_type` 为器件工厂注册的类型名，区分大小写，不能为空。
- 该任务只负责创建器件，不接收 `parameters`；器件使用工厂提供的全部默认参数。
- 参数更新或动态参数新增统一使用 `UPDATE_SIMULATION_COMPONENT`。
- 每次调用都创建新器件，同类型器件可以存在多个。服务端根据工厂默认器件名自动分配未占用的实例名，并在最终事件的 `instance_name` 中返回。
- 工厂无法创建指定类型时，最终事件返回失败原因，原理图不会新增器件。

#### 与 ADD_IDEAL_COMPONENT 的区别

两个任务独立存在，`ADD_IDEAL_COMPONENT` 不替代、不修改 `CREATE_SIMULATION_COMPONENT`。

| 对比项 | CREATE_SIMULATION_COMPONENT（11） | ADD_IDEAL_COMPONENT（32） |
| --- | --- | --- |
| 必填业务参数 | `project_path`、`component_type` | `project_path`、`component_type`、`position.x`、`position.y` |
| 放置位置 | 服务端决定，优先纵向排列，列满后换列 | 严格使用请求的场景坐标，不吸附网格 |
| 避让 | 将器件及可见参数文字纳入包围盒，检测与已有器件的重叠 | 不自动避让，重叠时仍在指定位置创建 |
| 布局起点 | 有带引脚器件时从电路右侧开始，否则使用默认起点 | 完全由 `position` 决定 |
| 成功 payload | `project_path`、`component_type`、`action`、`instance_name` | `instance_name` |
| 适用场景 | 不关心精确位置，希望服务端自动排布 | 客户端已规划布局，需要指定位置 |

两者均通过 `SI_Factory` 创建器件，支持工厂注册类型（不限于仿真控制器），使用默认参数、分配不重复的实例名、初始化文字布局并保存工程；均不接收 `parameters`，参数修改使用 `UPDATE_SIMULATION_COMPONENT`。都允许同类型器件存在多个，工程已打开时复用窗口。

#### CREATE_SIMULATION_COMPONENT 支持的器件

该接口没有单独维护器件白名单，`component_type` 直接交给原理图 `SI_Factory` 创建。因此，当前版本支持下列已注册类型（名称区分大小写）：

```text
R, L, C, Ground, Pin,
ITRISEMI_ISV, ITRISEMI_OSV1, ITRISEMI_LNA, ITRISEMI_CPW,
XDB, ITRISEMI_Process_Include,
Match1, Match2, Match3, Match4, Match5, Match6, Match7, Match8, Match9,
PublicFET, ModelCorrection, Tran, VtPWL, LimiterSML, TimeDelay, Equalizer,
V_nTone, Out, TermG, CST, Ansys, Ice, P_nTone, SNP,
SParameter,
LPF_Butterworth, BPF_Butterworth, HPF_Butterworth, BSF_Butterworth,
LPF_Chebyshev, BPF_Chebyshev, HPF_Chebyshev, BSF_Chebyshev,
Amplifier2, PwrSplit2, PwrSplit3, TLIN, CouplerSingle, CouplerDual,
HarmonicBalance, MixerWithLO, Mixer2, LSSP, Var, Attenuator,
PhaseShifterSML, AntLoad, SPDTStatic, Optim, Goal,
PA_MS_OSV, V_Source, Term, Hybrid90, Hybrid180, Sweep,
Ckt_MGA_72543_LNA, EBOND, FreqMult, EBOND_ShapeJedec, VIA, VIA2,
InsertText, EnvTempVar, Misc_VTW_slot_30X60, TML_mlin, Misc_PAD,
Cap_M1AB, P_nToneG, SL_RDL1_C, ML_RDL1_C, SL_RDL1, ML_RDL1,
BGA_up, BGA_nup, TSV1_BGA_up, TSV1_BGA_nup, TSV1_D30,
TSV_pad, TSV_SL, CPW_SL, CPW_pad, CPW_TSV, CPWG_RDL1,
CPWG_RDL1_C, I1T_Device1, I1T_Device2, PROCESS_INCLUDE, TLIND,
Balun1, Balun2, Balun3Port, DAttenuator, MLoad, Circulator,
AC, BudNF, BudNFdeg, V_1Tone, Options, MeasEqn, Mixer
```

其中当前接口重点覆盖、并在 `UPDATE_SIMULATION_COMPONENT` 中具有明确特殊更新规则的仿真器件为：`SParameter`、`HarmonicBalance`、`XDB`、`Sweep(对应网表中的ParamSweep)`、`Var`、`P_nTone`、`P_nToneG`。

> 注册列表来自当前程序版本，工厂注册项发生变化时，以实际程序及 `CREATE_SIMULATION_COMPONENT` 的最终事件为准。

### UPDATE_SIMULATION_COMPONENT

```json
{
  "project_path": "C:/path/to/project.epp",
  "instance_name": "SP2",
  "parameters": {
    "Stop": {
      "value": "20",
      "unit": "GHz"
    },
    "Pts": {
      "value": "201"
    }
  }
}
```

- `instance_name` 为原理图上的器件实例名，精确匹配。
- 支持更新原理图上任意普通器件；不属于下述特殊类型的器件只能更新其 `paramsInfo_` 中已经存在的参数，不能新增参数。
- `parameters` 必须为非空对象；只更新请求中提供的参数，其他参数保持原值。
- 普通参数沿用参数窗口的编辑限制：`NoEditable=true` 或窗口禁止编辑值的参数不可通过接口改值；`SwitchFilter` 的普通参数不可修改。
- 参数定义包含 `Options` 时，`value` 必须与一个选项完全匹配，且不能传 `unit`；其他参数的 `unit` 如提供，必须在该参数定义的 `Unit` 列表中。例如，更新 `Hybrid90` 或 `Hybrid180` 可传 `"parameters":{"CheckPassivity":{"value":"NO"}}`，可选值为 `YES` / `NO`。
- `HarmonicBalance` 和 `XDB` 支持根据 `Freq[1]`、`Order[1]` 模板新增更大下标的 `Freq[x]`、`Order[x]` 参数；频率与阶数必须同下标成对存在，且下标从 1 开始连续。
- `P_nToneG` 和 `P_nTone` 支持根据 `Freq[1]`、`P[1]` 模板独立新增 `Freq[x]` 或 `P[x]`；两类参数不要求成对或连续。
- 更新 `SweepVar` 时，原理图中必须存在 `Var` 器件，且至少一个 `Var` 器件包含与其 `value` 完全相同的变量名。
- 更新 `SimInstanceName[1]`～`SimInstanceName[6]` 时，其 `value` 必须与原理图中已有器件实例名完全相同，且目标器件类型只能为 `HarmonicBalance` 或 `XDB` 或 `SParameter`。
- 任一参数或引用校验失败时，不修改器件；保存失败时恢复修改前参数。
- 更新 `Var` 时，`parameters` 的每个一级 key 表示变量名：已有同名变量时更新，不存在时新增。
- `Var` 变量必须提供 `value`，可选提供 `min`、`max`、`status`、`tunable`，不支持 `unit`。
- 新增变量未提供可选字段时，默认 `Min=""`、`Max=""`、`Status="Disable"`、`Tunable="false"`。
- `status` 只接受 `min/max`、`+/- Delta %`、`Disable`；`tunable` 只接受布尔值或字符串 `"true"`、`"false"`。

#### UPDATE_SIMULATION_COMPONENT 支持的器件及参数名

该接口可以更新原理图上除 `InsertText` 外的任意已有器件，但参数名区分大小写，且禁止修改 `BasicParameters`：

- 普通器件：只能更新该器件当前 `paramsInfo_` 中已经存在的一级参数名，不能新增参数。
- 特殊器件：除更新已有参数外，还可按下表规则新增动态参数或变量。
- 调用前可使用 `GET_SCHEMATIC_COMPONENT_INFO` 查询单个器件，或使用 `LIST_SCHEMATIC_COMPONENTS` 查询全部器件；返回的 `parameters` 一级 key（排除 `BasicParameters`）就是该器件当前可更新的已有参数名。

| 器件类型 | 默认可更新参数名 | 允许新增的参数名 |
| --- | --- | --- |
| `TermG` | `Z0`、`Num`、`Noise` | 不支持新增参数 |
| `Out` | `ItemName`（器件实例名） | 不支持新增参数；仅允许通过该字段重命名 `Out` |
| `SParameter` | `Start`、`Stop`、`Step`、`Pts`、`NoiseInputPort`、`NoiseOutputPort`、`BandwidthForNoise`、`CalcNoise`、`CalcS`、`CalcGroupDelay`、`EnforcePassivity`、`GroupDelayAperture`、`FreqConversion`、`FreqConversionPort` | 不支持新增参数 |
| `HarmonicBalance` | `Freq[1]`、`Order[1]` | `Freq[x]`、`Order[x]`，`x` 为从 `1` 开始的正整数；同下标必须成对存在，并且下标连续 |
| `XDB` | `Freq[1]`、`Order[1]`、`GC_XdB`、`GC_InputPort`、`GC_OutputPort`、`GC_InputFreq`、`GC_OutputFreq`、`GC_InputPowerTol`、`GC_OutputPowerTol`、`GC_MaxInputPower`、`StatusLevel` | `Freq[x]`、`Order[x]`，规则与 `HarmonicBalance` 相同 |
| `Sweep` | `SweepVar`、`SimInstanceName[1]`～`SimInstanceName[6]`、`Start`、`Stop`、`Step`、`Pts` | 不支持新增参数；`SweepVar` 和 `SimInstanceName[x]` 需通过引用校验 |
| `Var` | 没有固定变量名；每个非 `BasicParameters` 的一级 key 都是一个变量名 | 任意非空变量名；已有同名变量时更新，否则新增 |
| `P_nTone` | `Z0`、`P[1]`、`Freq[1]`、`Num`、`Noise`、`Temp` | `P[x]`、`Freq[x]`，`x` 为从 `1` 开始的正整数；两类参数可独立新增且不要求连续 |
| `P_nToneG` | `Z0`、`P[1]`、`Freq[1]`、`Num`、`Noise`、`Temp` | `P[x]`、`Freq[x]`，规则与 `P_nTone` 相同 |

普通参数的请求字段为：

```json
"参数名": {
  "value": "参数值",
  "unit": "可选单位"
}
```

- `value` 必填，支持字符串、数字或布尔值。
- `unit` 可选；只有器件当前参数定义了 `Unit` 且请求单位存在于该列表中时才能传入。
- `Order[x]` 不支持 `unit`。
- `Out` 是唯一允许通过本接口修改 `ItemName` 的器件类型，请求格式为 `"ItemName":{"value":"OutResult"}`。新名称必须以字母或下划线开头，只能包含字母、数字和下划线，且不能与原理图上的其他器件实例名重复；不支持 `unit`。重命名成功后，后续接口应使用新名称定位该器件。
- `TermG.Z0` 和 `R.R` 可用单位为 `mOhm`、`Ohm`、`kOhm`、`MOhm`、`GOhm`、`TOhm`；`TermG.Num` 和 `TermG.Noise` 不支持单位。
- `L.L` 可用单位为 `fH`、`pH`、`nH`、`uH`、`mH`、`H`。
- `C.C` 可用单位为 `fF`、`pF`、`nF`、`uF`、`mF`、`F`。
- `SParameter` 的 `Start`、`Stop`、`Step`、`BandwidthForNoise`，`HarmonicBalance`/`XDB` 的 `Freq[x]`，以及 `XDB` 的 `GC_InputFreq`、`GC_OutputFreq` 等带单位参数，具体可用单位应以查询接口返回的 `Unit` 为准。
- `Var` 不使用上述普通参数结构，其变量字段仍为 `value`、可选 `min`、`max`、`status`、`tunable`。

### UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM

事件编号为 `64`，业务操作名为 `update_schematic_components_transform`；仍通过 `PerformAction` 提交，结果通过 `FetchEvent` 获取。

```json
{
  "project_path": "C:/path/to/project.epp",
  "components": [
    {
      "uuid": "11111111-1111-4111-8111-111111111111",
      "instance_name": "R1",
      "position": {"x": 100, "y": 200},
      "rotation_deg": 90,
      "mirrored_horizontal": true,
      "mirrored_vertical": false
    },
    {
      "instance_name": "R2",
      "position": {"x": 300, "y": 200}
    }
  ]
}
```

- `project_path` 必须指向已存在的 `.epp` 文件；服务端复用或打开对应工程，操作工程唯一原理图。
- `components` 必须为非空数组，可以传入全部器件，也可以只更新其中一部分；未列出的器件不主动修改。
- 每项至少提供 `uuid` 或 `instance_name`。这里的 `uuid` 是原理图器件实例 UUID，不是模型库的 `component_uuid`；同时提供两者时必须指向同一器件。
- 每项至少提供一个变换字段：`position`、`rotation_deg`、`mirrored_horizontal`、`mirrored_vertical`。省略的变换字段保持原值。
- `position` 为目标绝对位置，必须同时提供数字 `x` 和 `y`，每个数值必须有限且位于 `[-1e9, 1e9]`。坐标使用与查询接口相同的原理图场景坐标，不是截图像素或毫米；会按工程网格吸附，最终事件返回实际位置。
- `rotation_deg` 为目标旋转角度，单位为度，必须为有限数字；负角度或超过一圈的角度会归一化到 `[0, 360)`，例如 `450` 等效于 `90`。
- 两个镜像字段必须为 JSON 布尔值，表示目标镜像状态，不接受字符串 `"true"`/`"false"`。重复发送同一状态不会再次翻转。
- 旋转和镜像设置的是每个器件自身的变换状态，不是围绕鼠标位置或整组中心执行一次交互式操作；引脚位置由现有器件变换逻辑更新，不接收独立引脚坐标修改。
- 同一批次不能重复指定同一个器件，即使用 UUID 和名称分别指定也会被拒绝；器件不存在、标识不匹配、目标为 `InsertText` 或任一字段不合法时，整批不修改。
- 原理图处于未结束的撤销命令组（如预放置）时返回失败。存在实际修改时整批形成一个撤销操作，连线按现有批处理机制刷新后保存工程；执行或保存失败时回滚本批修改。
- 所有目标状态已经一致时仍返回成功，但不新增撤销记录，也不触发工程保存。
- 最终事件的 `payload_json` 包含 `project_path`、`component_count`、`components`；成功时 `components` 按请求顺序返回本批器件的更新后完整信息，元素结构与 `GET_SCHEMATIC_COMPONENT_INFO.component` 一致，包含实际器件及引脚坐标。失败原因见最终事件的 `message`。

### OPTIMIZE_SCHEMATIC_LAYOUT

该接口用于对指定工程的原理图执行完整优化布局，包括器件重新排布和网络重新布线。接口通过 `action` 分为两个阶段：

- `get`：获取当前原理图中每条链路可选的端点器件。
- `run`：为每条链路指定一个端点器件，并执行完整优化布局。

建议先调用 `get` 获取最新链路信息，再根据返回结果调用 `run`。`get` 和 `run` 是两次独立的 `PerformAction` 调用。为避免任务冲突并便于匹配 `FetchEvent` 返回结果，建议为两次调用使用不同的 `task_id`；同一时刻尚未完成的任务不能使用重复的 `task_id`。

#### action=get：获取链路端点

请求的 `payload_json`：

```json
{
  "project_path": "C:/path/to/project.epp",
  "action": "get"
}
```

- `project_path`：必填，必须指向已存在的 `.epp` 工程文件。
- `action`：必填，获取端点时固定为小写字符串 `"get"`。
- 服务端复用已经打开的工程；工程尚未打开时，会打开对应工程并取得其原理图编辑器。
- `get` 只分析当前原理图的链路和端点，不修改器件位置、不修改连线，也不保存工程。
- 链路划分与正式布局使用相同的连通分区算法，因此返回的 `chain_index` 可以直接用于后续 `run` 请求。
- 当前端点候选为链路内的 `TermG` 和 `P_nToneG` 器件。

成功时，最终事件的 `payload_json` 示例：
```json
{
  "project_path": "C:/path/to/project.epp",
  "action": "get",
  "chain_count": 2,
  "chains": [
    {
      "chain_index": 1,
      "endpoint_instance_names": ["Term1", "Term2"]
    },
    {
      "chain_index": 2,
      "endpoint_instance_names": ["P1", "Term3"]
    }
  ]
}
```

- `project_path`：请求中的工程路径。
- `action`：固定为 `"get"`。
- `chain_count`：当前原理图的链路数量。
- `chains`：按链路分组的端点候选列表。
- `chains[].chain_index`：链路编号，从 `1` 开始。
- `chains[].endpoint_instance_names`：当前链路内可以选作布局起点的端点器件实例名数组。

没有端点候选的链路仍会返回，例如：

```json
{
  "chain_index": 3,
  "endpoint_instance_names": []
}
```

当前 `run` 协议要求每条链路都必须指定一个有效端点。如果 `get` 返回的任一链路端点数组为空，则该链路无法构造有效的 `run` 请求，应先检查或调整原理图拓扑。

#### action=run：执行优化布局

调用方应从 `get` 返回的每条链路中选择一个端点，并将链路编号和所选端点实例名传给 `run`。

请求的 `payload_json`：
```json
{
  "project_path": "C:/path/to/project.epp",
  "action": "run",
  "chains": [
    {
      "chain_index": 1,
      "endpoint_instance_name": "Term1"
    },
    {
      "chain_index": 2,
      "endpoint_instance_name": "P1"
    }
  ]
}
```

- `project_path`：必填，必须指向已存在的 `.epp` 工程文件。
- `action`：必填，执行布局时固定为小写字符串 `"run"`。
- `chains`：必填，必须为非空数组，并且必须覆盖当前原理图的全部链路。
- `chains[].chain_index`：必填，大于等于 `1` 的整数；同一次请求中不能重复。
- `chains[].endpoint_instance_name`：必填，非空字符串，必须是对应链路的端点候选器件实例名。
- 每条链路只能指定一个端点器件，该器件将作为对应链路的布局起点。
- `run` 中的链路数组顺序不影响布局，服务端按照 `chain_index` 识别链路。
- 端点名称匹配不区分大小写；最终事件返回原理图中的规范实例名。
- 如果 `get` 后原理图拓扑发生变化，原有链路编号或端点名称可能失效，应重新执行 `get`。

布局成功时，最终事件的 `payload_json` 示例：
```json
{
  "project_path": "C:/path/to/project.epp",
  "action": "run",
  "chain_count": 2,
  "chains": [
    {
      "chain_index": 1,
      "endpoint_instance_name": "Term1"
    },
    {
      "chain_index": 2,
      "endpoint_instance_name": "P1"
    }
  ]
}
```

- `project_path`：请求中的工程路径。
- `action`：固定为 `"run"`。
- `chain_count`：本次布局使用的链路数量。
- `chains`：本次布局实际采用的链路起点。
- `chains[].chain_index`：链路编号。
- `chains[].endpoint_instance_name`：该链路实际采用的端点器件规范实例名。

#### PerformAction 完整请求示例

获取链路端点：
```json
{
  "client_uuid": "layout-client-001",
  "task_id": "layout-get-001",
  "type": "OPTIMIZE_SCHEMATIC_LAYOUT",
  "payload_json": "{\"project_path\":\"C:/path/to/project.epp\",\"action\":\"get\"}"
}
```

执行优化布局：
```json
{
  "client_uuid": "layout-client-001",
  "task_id": "layout-run-001",
  "type": "OPTIMIZE_SCHEMATIC_LAYOUT",
  "payload_json": "{\"project_path\":\"C:/path/to/project.epp\",\"action\":\"run\",\"chains\":[{\"chain_index\":1,\"endpoint_instance_name\":\"Term1\"},{\"chain_index\":2,\"endpoint_instance_name\":\"P1\"}]}"
}
```
最终结果应从 `FetchEvent` 中按 `task_id` 匹配。成功事件的主要字段为：
```json
{
  "client_uuid": "layout-client-001",
  "task_id": "layout-run-001",
  "event_type": "OPTIMIZE_SCHEMATIC_LAYOUT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "原理图布局完成，工程已保存",
  "payload_json": "{\"action\":\"run\",\"chain_count\":2,\"chains\":[{\"chain_index\":1,\"endpoint_instance_name\":\"Term1\"},{\"chain_index\":2,\"endpoint_instance_name\":\"P1\"}],\"project_path\":\"C:/path/to/project.epp\"}"
}
```
失败事件的 `status` 为 `RESULT_STATUS_FAILED`，具体失败原因位于 `message`。


### DELETE_SIMULATION_COMPONENT

```json
{
  "project_path": "C:/path/to/project.epp",
  "instance_name": "R1"
}
```

该任务按 `instance_name` 精确删除任意普通器件，并按原理图正常删除流程处理器件连接线。保存失败时撤销删除。

### SET_COMPONENT_ACTIVE_STATE

```json
{
  "project_path": "C:/path/to/project.epp",
  "instance_name": "R1",
  "state": "SHORTED"
}
```

`state` 只接受以下大写值：

- `NORMAL`：正常。
- `DISABLED`：禁用。
- `SHORTED`：短路。

该任务直接设置目标状态，不执行状态切换；保存失败时恢复原状态。

### ATTACH_OUT_COMPONENT

```json
{
  "project_path": "C:/path/to/project.epp",
  "target_instance_name": "U1",
  "pin_index": 0
}
```

- `target_instance_name` 为需要挂载 `Out` 的目标器件实例名，按名称精确匹配。
- `pin_index` 为可选的非负整数，使用从 `0` 开始的内部引脚编号。传入时按该编号检索目标引脚，器件不存在此引脚时失败。
- 未传 `pin_index` 时沿用单引脚规则：目标器件必须恰好只有一个引脚，否则任务失败并提示调用方通过 `pin_index` 确认添加至哪个端口。
- 服务端创建使用默认参数的 `Out` 器件，实例名按 `Out1`、`Out2`……自动分配未占用名称。
- 服务端根据“器件位置指向目标引脚”的方向判断引脚朝向，优先在该方向距离目标引脚 100 个原理图坐标单位处放置 `Out`，并同步旋转 `Out`，使其引脚朝向目标器件。
- 每个候选位置会将 `Out` 图元包围框向外扩展 10 个坐标单位，再与原理图已有器件的包围框检测重叠。首选方向冲突时，按顺时针顺序尝试其余三个方向；四个方向都冲突时任务失败，不创建器件。
- 目标引脚已有网络时，新增网线加入原网段；没有网络时创建新网段。
- 器件与网线在同一个撤销命令组内创建；连接或保存失败时整体回滚。

### LIST_SCHEMATIC_COMPONENTS

```json
{
  "project_path": "C:/path/to/project.epp"
}
```

- 服务端复用已打开的工程；工程未打开时自动打开，并读取工程唯一原理图。
- 返回原理图上的真实器件，不包含 `InsertText` 文字图元。
- `components` 中的每一项与 `GET_SCHEMATIC_COMPONENT_INFO` 的 `component` 结构一致，包含器件身份、状态、完整参数、位置、旋转、镜像及引脚信息。
- `active_state` 的数值 `0`、`1`、`2` 分别对应 `state` 的 `NORMAL`、`DISABLED`、`SHORTED`；其他数值对应 `UNKNOWN`。
- `parameters` 保持器件内部 `paramsInfo_` 的完整分组结构，不裁剪字段。

### GET_SCHEMATIC_COMPONENT_INFO

```json
{
  "project_path": "C:/path/to/project.epp",
  "instance_name": "R1"
}
```

- `instance_name` 支持单个非空字符串或非空字符串数组，去除首尾空白后按原理图器件实例名精确匹配。
- 传字符串时保持原有返回格式，成功时返回 `component` 对象。传数组时，成功时返回 `component_count` 和 `components` 数组，结果与请求顺序一致，即使只传一项也返回数组。如果某个实例不存在，本次任务失败，`message` 指明第一个未找到的实例，不返回部分结果。

批量查询请求的 `payload_json` 解码后例如：

```json
{
  "project_path": "C:/path/to/project.epp",
  "instance_name": ["R1", "C1"]
}
```

- 单查的 `component` 和列表的 `components[]` 均包含 `instance_name`、`component_type`、`general_type`、`sub_type`、`active_state`、`state`、完整的 `parameters`，以及以下字段。
- 两个查询接口的 `general_type`、`sub_type` 分别按编号读取程序目录下 `config/config.ini` 的 `[TestModule]` → `general_types`、`sub_types`，返回配置中的中文名称而非编号。例如编号 `29` / `62` 返回 `放大器(低噪声放大器)` / `低噪声放大器`。无编号或未配置的编号对应字段返回空字符串。

| 字段 | 含义 |
| --- | --- |
| `uuid` | 原理图器件实例 UUID，可用于批量变换接口定位器件。 |
| `component_uuid` | 模型库 Component UUID；内置器件可能为空，不可当作实例 UUID 使用。 |
| `coordinate_system` | 固定为 `schematic_scene`，表示原理图场景坐标。 |
| `position` | 器件放置位置 `{x, y}`，不是屏幕像素或毫米，也不是图形包围框中心。 |
| `rotation_deg` | 器件旋转角度，单位为度，范围为 `[0, 360)`。 |
| `mirrored_horizontal` | 水平镜像状态，JSON 布尔值。 |
| `mirrored_vertical` | 垂直镜像状态，JSON 布尔值。 |
| `pins` | 引脚数组，按引脚索引升序排列，无引脚时为空数组。 |

每个 `pins` 元素包含：

- `uuid`：当前器件实例的引脚 UUID。
- `index`：软件实际使用的引脚索引，不重新编号；可对应连线接口的引脚索引。
- `position`：引脚实际场景坐标 `{x, y}`，已包含器件平移、旋转、镜像和网格吸附，可直接用于定位；不要再次施加器件变换。
- `local_position`：变换前的引脚局部坐标 `{x, y}`，不能直接当作原理图场景坐标。

成功事件中 `payload_json` 解码后的结构示例（UUID 和参数仅作示意）：

```json
{
  "project_path": "C:/test/project.epp",
  "instance_name": "R1",
  "component": {
    "instance_name": "R1",
    "component_type": "R",
    "general_type": "",
    "sub_type": "",
    "active_state": 0,
    "state": "NORMAL",
    "parameters": {"R": {"Value": "50", "Unit": "Ohm"}},
    "uuid": "11111111-1111-4111-8111-111111111111",
    "component_uuid": "",
    "coordinate_system": "schematic_scene",
    "position": {"x": 100, "y": 200},
    "rotation_deg": 0,
    "mirrored_horizontal": false,
    "mirrored_vertical": false,
    "pins": [
      {
        "uuid": "22222222-2222-4222-8222-222222222222",
        "index": 0,
        "position": {"x": 80, "y": 200},
        "local_position": {"x": -20, "y": 0}
      },
      {
        "uuid": "33333333-3333-4333-8333-333333333333",
        "index": 1,
        "position": {"x": 120, "y": 200},
        "local_position": {"x": 20, "y": 0}
      }
    ]
  }
}
```
- 指定器件不存在或名称对应 `InsertText` 文字图元时，最终事件返回失败及具体原因。

### LOAD_SCHEMATIC_FROM_FILE

```json
{
  "project_path": "C:/path/to/project.epp",
  "schematic_path": "C:/path/to/schematic.ep"
}
```

- `schematic_path` 必须指向已存在的 `.ep` 文件，文件内容必须是完整的 `edi-schematic` S-Expression 原理图数据。
- 服务端复用已打开工程；工程未打开时自动打开，并操作工程唯一原理图。
- 该任务调用 `Schematic::loadFromFile()`，会整体替换当前原理图，不执行追加或合并。
- 成功后立即保存目标工程，并返回加载后的器件数量和网段数量。
- 加载、解析或保存失败时恢复调用前的原理图状态。
- 该任务不复制模板目录中的 `model_data`、`symbol`、`match` 等依赖文件，也不触发模型库扫描；自定义器件必须已存在于当前工作区模型库，否则会沿用 `loadFromFile()` 的现有行为跳过无法创建的器件。

### GET_COMPONENTS_STATIC_PARAMS

批量查询：

```json
{
  "original_uuids": [
    "d0004c57-db4b-4587-b3c5-e82a07258cc7"
  ]
}
```

单条查询：

```json
{
  "original_uuid": "d0004c57-db4b-4587-b3c5-e82a07258cc7"
}
```

- `original_uuids` 与 `original_uuid` 必须且只能提供一个。
- `original_uuids` 必须是至少包含一个非空字符串的数组；`original_uuid` 必须是非空字符串。
- 该任务不需要 `project_path`，也不要求打开工程。
- gRPC 服务将请求体原样转发到 `POST /api/v1/components/static-params/`。
- 最终事件的 `payload_json` 是上游接口完整响应信封，保留 `code`、`message`、`data`，不增加或删除业务字段。
- `data` 与请求 UUID 顺序一一对应，未命中的 UUID 保留为 `null`。

### SIMULATE_ANTI_BURNOUT

```json
{
  "project_path": "C:/path/to/project.epp"
}
```

- `project_path` 必须指向已存在的 `.epp` 工程文件；工程已经打开时复用现有窗口，未打开时静默打开。
- gRPC 调用只执行计算并返回结果，不主动显示或激活仿真结果窗口。
- 服务端先查询器件的 `max_input_power`，最终 `results` 只包含 `isAntiBurnout == true` 的器件；不具备抗烧毁数据的器件不会参与评估，也不会出现在结果中。
- 找不到有效 `P_nToneG`/`P_nTone` 激励源或激励源 `Freq[1]` 无效的器件不插入功率探针、不参与仿真，但仍返回该器件信息，并在 `result` 中写入具体原因。
- 部分器件评估成功、部分器件失败时，最终事件仍为成功；每个器件的成功结论或失败原因统一放在自身的 `result` 字段中。
- 工程打开、工程保存、抗烧毁参数查询、网表生成或仿真进程等整体流程失败时，最终事件为失败，具体原因位于事件 `message`，`payload_json` 为 `{}`。

### CREATE_PROJECT

```json
{
  "name": "demo_project",
  "author": "JGL",
  "path": "D:/projects"
}
```

- `name` 必填，必须是合法的 Windows 文件名，且不能超过 255 个字符。
- `name` 不允许首尾空白、尾部英文句点、控制字符以及 `< > : " / \\ | ? *`。
- `name` 不允许使用 `CON`、`PRN`、`AUX`、`NUL`、`COM1`～`COM9`、`LPT1`～`LPT9` 等 Windows 保留名称，带扩展名形式同样禁止。
- `author` 可选，为空或未提供时使用 `bm`。
- `path` 可选，表示工程父目录，不是 `.epp` 文件路径；为空或未提供时使用当前工作空间的 `projects` 目录。
- 工程文件路径为 `<path>/<name>/<name>.epp`。目标工程目录或 `.epp` 文件已经存在时创建失败，不覆盖已有内容。
- 服务端直接调用 `NewProjectWizard::createProject(name, errorMsg, author, path)`，不显示向导，也不自动打开新工程。

### GET_MODEL_CATEGORY_PARAMS

```json
{}
```

- 该任务不接收业务参数，`payload_json` 必须是空 JSON 对象。
- 服务端调用 `GrpcApiManager::CategoryParams`，成功时将返回数组放入 `data` 字段。

### SEARCH_PUBLIC_MODELS

```json
{
  "sub_type": "61",
  "filters": []
}
```

- `sub_type` 必须是非空字符串。
- `filters` 为可选字段；未提供时下游请求体不包含该字段。提供时必须是数组，数组内部内容原样转发，不由 gRPC 层解释。
- 服务端调用 `GrpcApiManager::SearchPublic`，返回内容经过现有 `TrimSearchResponse` 规则裁剪。

### SEARCH_PERSONAL_MODELS

```json
{
  "sub_type": "61",
  "filters": []
}
```

- `sub_type` 必须是非空字符串；`filters` 与公共库接口相同，属于可选字段，提供时必须是数组。
- 服务端调用 `GrpcApiManager::SearchPersonal`，返回内容经过现有 `TrimSearchResponse` 规则裁剪。

### BATCH_QUERY_COMPONENT

```json
{
  "originalid_list":["MAAD_008866","HMC462_DIE","MAFL_011127"]
}
```

- `originalid_list` 表示器件类型列表，必须是非空数组，且每个器件类型必须是非空字符串；元素顺序和重复项均保留。
- 该任务不需要 `project_path`，gRPC 层不解释器件类型，仅将列表转发给 `GrpcApiManager::BatchQueryComponent`。
- 下游请求为 `POST /api/v1/models/manage/batch_query_component/`，请求体字段仍为 `originalid_list`。
- 下游返回的完整 JSON 对象原样写入最终事件的 `payload_json`，不执行搜索接口的裁剪规则。

### SEARCH_SOFT_IP_CATEGORIES

```json
{}
```

- 该任务不接收业务参数，`payload_json` 必须是空 JSON 对象。
- 服务端以每页 15 条请求 `GET /api/v1/soft-ip-manager/soft-ip-categories/`，并根据 `data.total_pages` 查询全部分页。
- 成功时合并各页的 `data.results`；gRPC 会删除每个分类及其 `params` 子项中的 `created_time`、`updated_time`，其他字段保持不变。
- 最终 payload 只返回过滤后的 `results`，以及根据该数组长度计算的 `count`。
- 任意一页发生网络、HTTP、JSON 解析或业务错误时，任务整体失败，不返回已查询到的部分软 IP 分类；具体原因位于事件 `message`。

### SEARCH_PUBLIC_SOFT_IP_MODELS

```json
{
  "filters": [
    {
      "key": "params1",
      "min": 1,
      "max": 2
    }
  ]
}
```

- `filters` 为必填数组，数组内容由软 IP 服务解释，gRPC 层不修改；空数组也允许传入。
- 服务端将 `filters` 原样放入每一页的 POST 请求体，每页 15 条请求 `POST /api/v1/soft-ip-manager/soft-ip-models/search-public/`，并根据 `data.total_pages` 查询全部分页。
- 成功时合并各页的 `data.results`，并删除每个软 IP 对象中的 `created_time`、`result_download_url`、`updated_time`，其他字段保持不变。
- gRPC 最终 payload 只返回过滤后的 `results`，以及根据该数组长度计算的 `count`。
- 任意一页发生网络、HTTP、JSON 解析或业务错误时，任务整体失败，payload 返回 `{}`，不返回已查询到的部分软 IP；具体原因位于事件 `message`。

### SEARCH_PERSONAL_SOFT_IP_MODELS

```json
{
  "filters": [
    {
      "key": "params1",
      "min": 1,
      "max": 2
    }
  ]
}
```

- 请求体规则与 `SEARCH_PUBLIC_SOFT_IP_MODELS` 相同：`filters` 为必填数组，并原样加入每一页的 POST 请求体。
- 分页合并、成功返回和失败处理规则与公共接口相同。
- 成功响应同样删除每个软 IP 对象中的 `created_time`、`result_download_url`、`updated_time`，其他字段保持不变。
- 下游接口为 `POST /api/v1/soft-ip-manager/soft-ip-models/search-personal/`，查询范围为当前登录用户的个人软 IP。

### DOWNLOAD_SOFT_IP_MODEL

```json
{
  "id": "4240f1c5-0622-4de1-9786-16003aa1e23a",
  "save_path": "D:/soft-ip/C_10mil4350.aedt",
  "freq": 25,
  "bandwidth": 10
}
```

- `id` 必须是合法的软 IP UUID，并作为路径参数请求 `POST /api/v1/soft-ip-manager/soft-ip-models/<id>/download/`。
- `freq` 必须是大于 `0` 的有限数值，并写入下游 POST 请求体。
- `bandwidth` 为可选的有限数值。未提供时，下游请求体只包含 `{"freq":25}`；提供时，下游请求体自动增加 `bandwidth` 和固定值 `"allow_extrapolation":false`。
- `save_path` 必须是服务端可访问的完整目标文件路径，不是目录。服务端自动创建父目录，并使用安全写入方式替换同名文件。
- 下载超时为 120 秒。HTTP 或业务失败、响应为空、目录创建失败、文件写入失败时，最终事件状态为 `RESULT_STATUS_FAILED`，payload 为 `{}`，具体原因位于 `message`。
- 成功 payload 只返回最终绝对文件路径 `save_path`。

### UPLOAD_AGENT

```json
{
  "record_path": "D:/agent-records/record.zip",
  "record_id": "record-001"
}
```

- `record_path` 为必填字段，必须是服务端可访问的非空记录包文件路径；文件不存在、为空或无法读取时任务失败。
- `record_id` 为可选字符串；未提供或为空时，下游 multipart 请求不包含该字段。
- 服务端调用 `GrpcApiManager::uploadAgent()`，以 multipart/form-data 上传 `record`、`archive_sha256`、`archive_size` 以及可选的 `record_id`。
- `archive_sha256` 使用文件内容的 SHA-256，`archive_size` 使用文件字节数，文件采用流式上传，超时时间为 5 分钟。
- 成功和失败的 payload 均为 `{}`；成功时 `message` 优先使用下游服务返回的信息，失败时 `message` 返回文件校验、网络、HTTP、响应解析或业务错误原因。
- 上传在后台工作线程执行，不阻塞主界面。

### DESIGN_SOFT_IP

```json
{
  "description": "帮我设计一个9阶带通滤波器",
  "save_path": "D:/soft-ip/PCB_2jie_HN.aedt",
  "freq": 25,
  "bandwidth": 4
}
```

- `description`、`save_path` 为必填的非空字符串；`description` 是模型设计需求，`save_path` 是服务端可访问的完整目标文件路径。
- `freq`、`bandwidth` 为可选有限数值；具体可用上下限以插值范围接口的返回为准。
- 服务端调用 `POST /api/v1/models/smart-search/`，将 `description` 映射到下游 `question`，并固定携带 `"model_type":"soft_ip_model"`。存在候选时使用 `results` 的第一项模型。
- 服务端始终调用 `/api/v1/soft-ip-manager/soft-ip-models/<id>/interp-range/` 查询可设计范围。客户端已提供 `freq` 或 `bandwidth` 时，按包含边界的 `[min,max]` 范围校验；某个参数越界时，仅将该参数替换为对应范围的中间值，然后继续下载。未提供的 `freq` 使用 `freq_min + (freq_max - freq_min) / 2` 补齐，未提供的 `bandwidth` 使用 `bandwidth_min + (bandwidth_max - bandwidth_min) / 2` 补齐。带宽范围字段不存在时不填充 `bandwidth`；频率范围字段不存在且请求也未提供 `freq` 时，任务失败并返回“无法确定软 IP 下载频率”。
- 下载时复用 `DOWNLOAD_SOFT_IP_MODEL`：存在 `bandwidth` 时自动携带 `allow_extrapolation=false`，否则只携带 `freq`。
- 成功 payload 返回 `status=DESIGN_READY`、`success=true`、最终绝对路径 `save_path`、实际使用的 `freq`，以及存在时的 `bandwidth`；由插值范围补齐参数时还会返对应单位字段。不返回模型名称和模型 ID，对外 `message` 为“软 IP 设计准备完成”。
- 参数越界不再返回 `DESIGN_UNSUPPORTED`；下载成功时，payload 中的 `freq` 和 `bandwidth` 为实际使用的值，越界参数会显示为对应范围中间值。
- 智能设计的 `results` 为空时，返回 `status=DESIGN_UNSUPPORTED`、`success=false`，`message` 为“当前暂不具备该设计需求的软 IP 设计能力”。插值范围接口返回错误时，当前实现也统一返回该状态和提示；其他错误返回 `status=DESIGN_PREPARE_FAILED`、`success=false`，`message` 为“软 IP 设计准备失败”。

### GET_SKILL_SYNC_CAPABILITIES

```json
{}
```

- 该 REST 请求无请求体，gRPC 层不使用 `payload_json` 中的业务字段。
- 转发 `GET /api/v1/sync/capabilities`，返回 `hsp_version` 和 `max_object_bytes`。
- 该 REST 接口可公开访问；当前客户端存在访问令牌时仍会携带 Bearer Token。

### UPLOAD_SKILL_SYNC_OBJECTS

```json
{
  "objects": [
    {
      "hash": "sha256:<64位小写十六进制>",
      "type": "blob",
      "file_path": "D:/skill-sync/objects/skill-md.bin"
    },
    {
      "hash": "sha256:<64位小写十六进制>",
      "type": "tree",
      "file_path": "D:/skill-sync/objects/tree.json"
    }
  ]
}
```

- gRPC 层从 `objects` 数组取出 `hash`、`type`、`file_path`，不校验对象地址、类型、数量或对象结构；这些规则由下游 skill-sync REST 服务决定。
- `file_path` 是 gRPC 服务端本地文件路径。本地函数读取其原始字节，以 `hash` 作为 multipart part 名、`type` 作为 filename，转发 `POST /api/v1/sync/objects`。
- 成功 payload 原样返回 `stored` 和 `already_present`。任一本地文件不存在或无法读取时，不发起上传。

### DOWNLOAD_SKILL_SYNC_OBJECT

```json
{
  "hash": "sha256:<64位小写十六进制>",
  "save_path": "D:/skill-sync/download/tree.json"
}
```

- 转发 `GET /api/v1/sync/objects/<hash>`，保存二进制原文，不进行 Base64 或 JSON 重新序列化。
- `save_path` 是完整本地文件路径；父目录必须已存在。
- 成功 payload 返回 `hash`、`object_type`、`save_path`、`size`；`object_type` 直接来自 REST 响应头 `X-HSP-Object-Type`，gRPC 层不限定其取值。

### LIST_SKILL_SYNC_REFS

```json
{
  "prefix": "refs/user/<owner>/HEAD"
}
```

- `prefix` 可选；未提供时查询当前用户全部引用。
- 转发 `GET /api/v1/sync/refs?prefix=<prefix>`，成功 payload 原样返回 `refs` 数组。

### UPDATE_SKILL_SYNC_REF

```json
{
  "name": "refs/user/<owner>/HEAD",
  "from": null,
  "to": "sha256:<64位小写十六进制>"
}
```

- gRPC 层仅用 `name` 组装 URL，将 `from`、`to` 按 JSON 原值写入 REST 请求体，不校验引用名、对象地址或 CAS 业务规则。
- 转发 `POST /api/v1/sync/refs/<name>`。成功 payload 原样返回 REST JSON，通常包含 `name` 和 `hash`。
- REST 返回 CAS 冲突时任务失败，payload 原样保留 `actual`。

上述 gRPC 任务只负责本地文件与 HTTP 请求之间的协议转换，不定义 skill-sync 业务规范。请求禁止自动跟随 HTTP 重定向，单次 REST 请求超时为 30 秒，并使用当前登录用户的 Bearer Token（能力查询可不带令牌）。REST 非 2xx 响应会使 gRPC 最终事件返回 `RESULT_STATUS_FAILED`；REST JSON 响应尽量保留在 payload 中。

### LIST_SKILL_SYNC_SKILLS

```json
{}
```

- 转发 `GET /api/v1/sync/skills`，不向 REST 请求体添加字段。
- REST 返回的完整 JSON 对象原样写入最终事件的 `payload_json`。

### GET_SKILL_SYNC_SKILL

```json
{
  "uuid": "<skill-uuid>"
}
```

- gRPC 层仅取出 `uuid` 用于组装 `GET /api/v1/sync/skills/<uuid>`，不校验 UUID 格式。
- REST 返回的完整 JSON 对象原样写入最终事件的 `payload_json`。

### CHECK_SKILL_SYNC_SKILLS

```json
{}
```

- gRPC 层将整个 `payload_json` 原样作为 JSON 请求体，转发到 `POST /api/v1/sync/skills/check`。
- gRPC 层不定义、校验或改写检查请求的业务字段。
- REST 返回的完整 JSON 对象原样写入最终事件的 `payload_json`。

上述三个任务的 gRPC 最终事件固定为 `RESULT_STATUS_SUCCESS`，不根据 HTTP 状态码或 REST 响应中的业务码判定失败。REST 没有返回可解析 JSON 时，payload 中返回调用或解析错误信息，任务状态仍为成功。

### SEARCH_KNOWLEDGE

```json
{
  "keyword": "芯片选型",
  "tag": "封装",
  "status": ["draft", "published"],
  "group_id": "5f4e3d2c-1b0a-4987-8654-3210fedcba98",
  "ordering": "-updated_at",
  "page": 1,
  "page_size": 10
}
```

- 转发到 `POST /api/v1/knowledge/public/knowledges/search`。
- `page`、`page_size` 存在时作为 URL 查询参数转发；未提供时由下游使用默认值。
- 除 `page`、`page_size` 外的其余 `payload_json` 字段原样作为 HTTP JSON 请求体，gRPC 层不校验业务字段。

### GET_KNOWLEDGE_DETAIL

```json
{
  "knowledge_uuid": "8a1b2c3d-4e5f-4678-9abc-def012345678"
}
```

- gRPC 层取出 `knowledge_uuid` 并转发到 `GET /api/v1/knowledge/public/knowledges/<knowledge_uuid>`。
- `knowledge_uuid` 在拼接 URL 前进行百分号编码，gRPC 层不校验 UUID 格式。

### RAG_SEARCH_KNOWLEDGE / SMART_SEARCH_KNOWLEDGE

```json
{
  "query": "总结一下功分器设计要点",
  "scope": "all",
  "group_id": null,
  "top_k": 5,
  "threshold": 0.6,
  "include_content": false
}
```

- `RAG_SEARCH_KNOWLEDGE` 转发到 `POST /api/v1/knowledge/knowledges/rag-search`。
- `SMART_SEARCH_KNOWLEDGE` 转发到 `POST /api/v1/knowledge/knowledges/smart-search`。
- gRPC 层不校验、补充、删除或改写请求体字段，整个 `payload_json` 原样作为 HTTP JSON 请求体。
- 两个接口的请求字段相同：`query` 必填；`scope`、`group_id`、`top_k`、`threshold`、`include_content` 可选，具体规则由下游 REST 服务处理。

上述四个知识库任务均使用当前登录用户的 Bearer Token。HTTP 返回的完整 JSON 对象原样写入最终事件的 `payload_json`；gRPC 最终事件固定为 `RESULT_STATUS_SUCCESS`，不根据 HTTP 状态码或响应中的 `code` 判定失败。HTTP 未返回可解析 JSON 时，payload 返回调用或解析错误信息，任务状态仍为成功。

### MCP_SEARCH_KNOWLEDGE

转发到 `POST /api/v1/knowledge/knowledges/mcp-search`，使用当前登录用户的 Bearer Token。Postman 请求示例：

```json
{
  "client_uuid": "postman-test-client",
  "task_id": "mcp-search-knowledge-001",
  "type": "MCP_SEARCH_KNOWLEDGE",
  "payload_json": "{\"keyword\":[\"滤波器\"],\"category\":\"device\",\"page\":1,\"page_size\":15}"
}
```

`page`、`page_size` 如有提供，转成 HTTP URL 查询参数；其余字段原样作为 HTTP JSON 请求体，不在 gRPC 层校验业务字段，不自动合并分页。可传 `{}` 使用下游默认查询。

已受理任务的最终事件固定为 `RESULT_STATUS_SUCCESS`，不根据 HTTP 状态码或响应中的 `code` 判定失败。`payload_json` 原样返回 HTTP 响应正文；没有收到正文时为空，调用错误见事件 `message`。

### LIST_KNOWLEDGE_INDEX_CATEGORIES

转发至 `GET /api/v1/knowledge/index-categories`，使用当前登录用户的 Bearer Token，不发送 HTTP 请求体。

```json
{
  "category": "device"
}
```

`category` 可选，传入时作为 URL 查询参数转发；传 `{}` 时查询全部分类。HTTP 接口支持 `device`、`component`、`antenna`，gRPC 不校验取值。

已受理任务的最终事件固定为 `RESULT_STATUS_SUCCESS`。`payload_json` 直接返回 HTTP 响应正文，包括下游的错误响应；没有收到响应正文时该字段为空，调用错误见事件的 `message`。

### AI_ASSISTANT_PERMISSION_CHECK

```json
{
  "content": "下载所有模型"
}
```

- gRPC 层将整个 `payload_json` 原样作为 JSON 请求体，转发到 `POST /api/v1/ai_assistant/permission-check/`。
- `content` 是需要校验的用户输入。gRPC 层不定义其内容规范，不根据 `allowed`、`category` 或 `confidence` 再次判定，仅负责转发。
- HTTP 接口返回的完整 JSON 对象原样写入最终事件的 `payload_json`，包括 `code`、`message` 和 `data`。`data` 通常包含 `category`、`label`、`confidence`、`probabilities`、`allowed` 和 `safe_threshold`。
- gRPC 最终事件固定返回 `RESULT_STATUS_SUCCESS`，不根据 HTTP 状态码、响应中的 `code` 或 `allowed` 字段将任务判定为失败。

成功响应示例：

```json
{
  "code": 200,
  "message": "AI 权限校验完成",
  "data": {
    "category": "A",
    "label": "有风险",
    "confidence": 0.9951690630182722,
    "probabilities": {
      "A": 0.9951690630182722,
      "B": 0.004830936981727684
    },
    "allowed": false,
    "safe_threshold": 0.7
  }
}
```

### LIST_IDEAL_COMPONENTS

```json
{}
```

- 该任务不接收业务参数，`payload_json` 必须是空 JSON 对象。
- 数据直接读取 `ComponentToolBar` 使用的 `symbolDescriptionMap`，不需要打开工程。
- 每项包含 `component_type` 和 `description`。

### EXPORT_SCHEMATIC_COMPONENTS_TO_CSV

```json
{
  "project_path": "D:/EDI-Workspace/projects/test/test.epp",
  "save_path": "D:/exports/test-components.csv"
}
```

- `project_path` 必须是服务端已有的 `.epp` 文件；服务端据此定位 `<工程目录>/schematics/main/schematic.ep`，不要求客户端传内部 `.ep` 路径。工程已打开则复用窗口，否则打开工程。
- `save_path` 为服务端 CSV 输出文件路径，不能为空；未以 `.csv` 结尾时自动追加后缀。父目录必须已存在，接口不创建目录。
- 同名文件存在时沿用 `slot_ModelOutputGrpc` 行为，直接截断并覆盖，不弹出确认窗口。
- 导出函数读取磁盘上的 `schematic.ep`；已打开工程中尚未保存的编辑内容不会出现在 CSV 中。
- CSV 列为 `original_model_type`、`original_model_name`、`original_model_id`、`alternative_model_type`、`alternative_model_name`、`alternative_model_id`。后三列留空，供后续模型替换填写。
- 原始字段依次来自器件 `type`、实例 `name` 和 `component_uuid`。仿真控制器、端口、变量等 `EXCLUDED_TYPES` 中的类型不导出。
- 成功 payload 返回最终绝对路径 `csv_path`；失败 payload 为 `{}`，原因位于 `message`。

### SEARCH_SCHEMATIC_FROM_PUBLIC_LIBRARY / SEARCH_SCHEMATIC_FROM_PERSONAL_LIBRARY

```json
{
  "search_name": "功放"
}
```

- 两个任务请求及返回结构相同，只是查询范围不同。`search_name` 必须存在且为字符串，允许空字符串；服务端固定转换成 `topology_description` 过滤条件，不接收客户端自定义 `filters`。
- 公共库调用 `GrpcApiManager::SearchPublicSchematic`，个人库调用 `GrpcApiManager::SearchPersonalSchematic`；沿用当前登录用户的 Bearer Token。
- 不需要 `project_path`、当前工作区或已打开工程。查询超时为 10 秒。
- 成功 payload 包含 `count` 和 `results`；结果为空仍为成功。每条结果经 `TrimSchematicResults` 裁剪，只保留 `id`、`schematic_id`、`name`、`properties`。
- 网络超时、HTTP 状态异常或 JSON 解析失败时返回失败，payload 为 `{}`，具体原因位于 `message`。
- 当前下载接口按 URL 中的文件记录 UUID 下载，后续调用 `USE_SCHEMATIC_FROM_LIBRARY_*` 时使用搜索结果的 `id` 作为 `file_uuid`。

### USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT / USE_SCHEMATIC_FROM_LIBRARY_IMPORT

两个任务属于“使用在线原理图库原理图”的两种落地方式：

| 对比项 | 创建新工程方式（36） | 导入已有工程方式（37） |
| --- | --- | --- |
| 任务类型 | `USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT` | `USE_SCHEMATIC_FROM_LIBRARY_IMPORT` |
| 请求参数 | `file_uuid` | `file_uuid`、`project_path` |
| 目标 | 当前工作区中新建工程并打开 | 替换指定工程的当前原理图并保存 |
| 工程路径 | 由下载包名称和当前工作区决定 | 由客户端指定已有 `.epp` 文件 |
| 已有目录 | 同名工程目录存在则失败，不覆盖 | 已打开工程复用窗口，否则打开 |

`file_uuid` 必须是在线原理图文件的合法 UUID。两个任务都异步下载 ZIP、校验包内恰好一个 `.epp` 及 `schematics/main/schematic.ep`，安装随包模型、符号和仿真依赖；缺少 Component 时会从 MMS 下载并等待模型库扫描。同一工作区同时只允许一个在线原理图任务。下载超时 120 秒，模型库扫描超时 60 秒。

最终成功 payload 统一包含 `project_path`、`schematic_uuid`、`component_count`、`net_segment_count`。失败 payload 为 `{}`，具体原因位于 `message`。`PerformAction` 返回 `task accepted` 仅表示受理，最终结果必须从 `FetchEvent` 获取。

### DESIGN_SCHEMATIC_TOPOLOGY

```json
{
  "requirement": "1GHz 功放链路，含输入匹配和偏置"
}
```

- 智能设计统一入口：把「检索原理图库」与「使用库中原理图创建工程」合并为一次调用，服务端内部编排，客户端只提交自然语言需求，不感知检索与创建的分步过程。
- `requirement` 必填、必须为非空字符串；服务端直接以原文作为 `topology_description` 送入语义检索，不做关键词拆解，也不接收客户端自定义 `filters`。
- 不需要 `file_uuid`、`project_path` 或工作区内已有工程；但要求当前工作区可用，工作区不可用时直接失败。
- 服务端先在个人原理图库检索，再在公共原理图库检索，个人库优先；两库均按语义相似度降序，优先取个人库最高分候选，个人库无候选时取公共库最高分候选。
- 检索不复用 `SearchPublicSchematic` / `SearchPersonalSchematic`，改动独立：单次请求、显式指定 `top_k=100`、`threshold=0.3`、不分页，并且保留 `score` 字段（原搜索接口经 `TrimSchematicResults` 裁剪会丢弃 `score`）。
- 入参 `project_name` 可选，用于指定工程名；存在但不是字符串时受理阶段直接拒绝（`project_name must be a string`），缺省或清洗后为空则由服务端自动生成。
- 工程名优先取 `project_name`，未提供时取选中候选的 `name`，再回退候选 `id`、`Design_yyyyMMdd_HHmmss`。清洗规则：剔除 `\ / : * ? " < > |` 与控制字符，把空白折叠为 `_`、合并连续 `_`、截断 32 字符。同名工程目录自动追加 `_2`、`_3` 序号，不覆盖已有工程。
- 工程落地后会把下载包内 `schematics/main/schematic.ep` 的 `edi-schematic` uuid 重新分配（沿用「项目另存为」的既有约定），因此回传的 `schematic_id` 是新建工程中原理图的新 uuid，不等于资源库记录中的 uuid；重复创建同一拓扑不会在同一工作区产生 uuid 相同的原理图。
- 事件的 `payload_json` 中额外带布尔字段 `success`（正常结束为 `true`，非正常结束为 `false`）与业务状态 `status`，两者均与事件级 `RESULT_STATUS_*` 相互独立：
  - `DESIGN_COMPLETED`：已找到满足要求的拓扑，并完成工程创建与导入，事件级状态为 `RESULT_STATUS_SUCCESS`，`success` 为 `true`。
  - `NO_SUPPORTED_TOPOLOGY`：搜索正常完成，但当前资源库没有满足需求的拓扑，事件级状态为 `RESULT_STATUS_FAILED`。
  - `PROJECT_CREATE_FAILED`：已经匹配到拓扑，但工程创建失败，事件级状态为 `RESULT_STATUS_FAILED`。
  - `SCHEMATIC_IMPORT_FAILED`：工程已创建，但拓扑下载或导入失败，事件级状态为 `RESULT_STATUS_FAILED`。
  - `DESIGN_FAILED`：其他内部异常或不可恢复错误（工作区不可用、窗口被关闭、两库检索均失败），事件级状态为 `RESULT_STATUS_FAILED`。
  - 仅 `DESIGN_COMPLETED` 为正常结束，`success` 为 `true`；其余四种均为非正常结束，`success` 为 `false`，与事件级 `RESULT_STATUS_*` 判定一致。
- 成功 payload 包含 `success`、`project_name`、`project_path`、`schematic_id`、`component_count`、`net_segment_count`；失败 payload 均含 `success` 与 `project_name`，工程已落地时另含 `project_path`，具体原因位于 `message`。
- 复用在线原理图创建链路：异步下载 ZIP、校验包内工程与 `schematics/main/schematic.ep`、安装随包模型与符号；同一工作区同时只允许一个在线原理图任务，已有任务在跑时创建阶段直接失败。
- 下载超时 120 秒，模型库扫描超时 60 秒，语义检索单次请求超时 10 秒。`PerformAction` 返回 `task accepted` 仅表示受理，最终结果必须从 `FetchEvent` 获取。

### GET_CURRENT_WORKSPACE

```json
{}
```

- `payload_json` 必须是空 JSON 对象，不需要工程路径或其他业务参数。
- 返回程序当前实际加载的工作区目录，不修改任何状态。
- 如果此前调用了 `SWITCH_WORKSPACE` 但尚未重启，本接口仍返回当前工作区，而不是下次启动将使用的路径。
- 成功事件的 `payload_json` 包含 `workspace_path`。

### GET_CURRENT_WORKSPACE_SUMMARY

```json
{}
```

- `payload_json` 必须是空 JSON 对象，不需要工程路径或其他业务参数。
- 返回当前工作区的 epp 文件列表和本地模型库概要，不修改任何状态。
- 成功事件的 `payload_json` 包含：
  - `workspace_path`：当前工作区目录。
  - `epp_files`：工作区内全部工程的 `.epp` 文件路径数组。
  - `models`：以子类型名称为键的对象，值为该类型下的模型数组，每项包含 `uuid` 和 `name`。仅返回能在 `config.ini` 的 `sub_types` 中找到对应名称的模型。

### GET_CURRENT_IDENTITY

```json
{}
```

- `payload_json` 必须是空 JSON 对象，不需要工程路径或其他业务参数。
- 返回当前登录用户的身份标识，不发起网络请求、不修改任何状态。
- 成功事件的 `payload_json` 包含 `account_id`。

### ADD_WIRE

```json
{
  "project_path": "D:/projects/test/test.epp",
  "first_instance_name": "R1",
  "first_pin_index": 0,
  "second_instance_name": "C1",
  "second_pin_index": 0
}
```

- 五个业务字段均必填。`project_path` 为服务端已有的 `.epp` 文件；已打开则复用窗口，否则按现有流程打开。
- 两个 `instance_name` 字段是原理图上的器件实例名，非器件类型或 UUID，必须为非空字符串。
- 两个 `pin_index` 字段必须为 0～2147483647 范围内的整数，并对应器件实际存在的引脚索引；不是界面显示的端口名称。不接受字符串、小数、负数、布尔值或省略字段。
- UI 线程调用 `connectPinsFromExternalCall`，检查器件和引脚是否存在，拒绝同一引脚自连接。活动命令组未结束时返回 `schematic editor is busy`。
- 两引脚均未连接时创建网段；仅一端已连接时接入该网段；两端属于不同网段时合并并添加连线。直接连接两引脚，不提供折线路径规划、器件或线段避让，也不自动连接交叉线。
- 两端已属于同一网段时返回成功，提示“两个引脚已连接，无需重复添加”；不保证两端存在直接线段，此分支不新增连线、不额外保存。
- 新增连线及网段合并作为一个可撤销操作，提交后保存工程；保存失败时撤销本次操作。成功提示“连线添加成功，工程已保存”。
- 最终事件 `payload_json` 始终为 `"{}"`；失败原因通过 `message` 返回，例如器件或引脚不存在、保存失败。

### DELETE_WIRE

Postman 的 `PerformAction` 请求示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-delete-wire-001",
  "type": "DELETE_WIRE",
  "payload_json": "{\"project_path\":\"D:/projects/test/test.epp\",\"first_instance_name\":\"R1\",\"first_pin_index\":0,\"second_instance_name\":\"C1\",\"second_pin_index\":1}"
}
```

五个业务字段及其校验同 `ADD_WIRE`，两端可互换。只删除两个引脚间唯一的直连线段；同属一个网段但没有直连，或存在多条直连无法唯一定位时，任务失败且不改动工程。删除后按需拆分网段并保存；保存失败则撤销。最终事件的 `payload_json` 为 `"{}"`，结果或失败原因见 `message`。

### CLEAR_SCHEMATIC

```json
{
  "project_path": "D:/projects/test/test.epp"
}
```

- 仅需提供服务端已有的 `.epp` 工程路径，沿用一个工程一个原理图的约定；已打开则复用窗口，否则按现有流程打开。
- 调用即表示确认清空，不额外弹出确认窗口。删除全部器件（含控制器、Var、Out）、符号列表中的独立文本，以及全部网段、连线和连接点。
- 不删除工程或原理图文件、模型库及历史仿真结果，不改变原理图名称、UUID 和网格设置。
- UI 线程执行一个可撤销命令组，先移除网段再移除器件；保存失败时撤销本次清空，恢复内存中的内容。后续手动撤销恢复的内容需再次保存才能写入文件。
- 正在执行画线、预放置等命令组时返回 `schematic editor is busy`；原理图已为空时仍保存并返回成功，不撤销之前的操作。
- 最终事件 `payload_json` 为 `"{}"`。成功提示“原理图已清空，工程已保存”，失败原因位于 `message`。

### ADD_IDEAL_COMPONENT

```json
{
  "project_path": "D:/projects/test/test.epp",
  "component_type": "R",
  "position": { "x": 100, "y": 200 }
}
```

- `project_path` 必须是服务端已有的 `.epp` 文件；`component_type` 必须为非空字符串、区分大小写，支持范围同 `CREATE_SIMULATION_COMPONENT` 的工厂注册类型列表。
- `position` 必填，`x`、`y` 均必须为有限数值，不能省略、使用字符串或用顶层 `x`、`y` 替代。它们是原理图场景坐标，不是屏幕坐标。
- 严格按指定坐标放置，不做网格吸附、自动排布或重叠避让；不影响旧任务的自动布局行为。
- 携带 `parameters` 会被拒绝且不会创建器件，后续参数设置使用 `UPDATE_SIMULATION_COMPONENT`。
- 创建后初始化文字位置，避免参数文字停留在图案上；TermG、P_nTone、P_nToneG、Pin 的编号沿用现有编号分配规则。
- 成功保存后返回 `instance_name`；不支持的类型、编辑器忙碌、保存失败等通过失败事件的 `message` 返回，失败 payload 为 `{}`。

### ADD_PERFORMANCE_COMPONENT

```json
{
  "project_path": "D:/projects/test/test.epp",
  "component_uuid": "12345678-1234-4234-8234-123456789abc",
  "position": { "x": 100, "y": 200 }
}
```

- 三个字段均必填。`project_path` 必须是服务端已有的 `.epp` 文件；已打开则复用工程窗口，否则按现有流程打开。
- `component_uuid` 为工作区模型库中的 Component UUID，按 `Uuid::isValid()` 校验，不能假定它等于 MMS 的 `original_uuid`。
- `position` 必须为对象，`x`、`y` 均为有限数值，不能使用字符串或省略。坐标是原理图场景坐标，不是屏幕坐标，原函数会将其吸附到网格。
- UI 线程直接调用 `SchematicEditor::placeComponentFromExternalCall`：查找 Component 最新版本，使用第一个符号变体中的第一个符号，通过撤销命令放置并保存工程。
- 放置前从该 Component 的 `dep` 校验并恢复运行目录中的模型文件，覆盖同名旧缓存，保证器件构造时能够读取参数。普通拟合需要 JSON、DS，交调表混频器还需 IMT；反演模型需要 JSON、NET；参数化、理想、驻波比模型及多功能芯片本体只需 JSON。参数化 SNP 依赖会校验，多功能芯片会递归准备子模型。文件缺失、无效或写入失败时返回失败，不放置器件。
- 不自动下载模型、不额外设置参数、不自动避让重叠、不返回器件实例名。模型不存在、编辑器忙碌、缺少符号或保存失败时返回具体原因。
- `LOAD_PERFORMANCE_COMPONENT_FROM_MMS` 导入后需等待模型库扫描完成，再调用本接口，否则可能暂时查不到 Component。
- 最终事件 `payload_json` 为 `"{}"`；成功提示“性能器件添加成功，工程已保存”，失败原因位于 `message`。

### LOAD_PERFORMANCE_COMPONENT_FROM_MMS

```json
{
  "original_uuid": "12345678-1234-4234-8234-123456789abc"
}
```

- `original_uuid` 为必填字符串，表示 MMS 原始模型 UUID，格式按 `Uuid::isValid()` 校验。不接收 UUID 数组。
- 使用程序当前已加载的工作区，无需 `.epp`、`project_path` 或工作区路径，不要求打开工程。调用 `SWITCH_WORKSPACE` 后、重启前仍导入当前工作区。
- 直接调用 `GrpcApiManager::loadPerformanceComponentFromMms`，沿用当前 MMS 地址及登录凭证；下载超时为 60 秒。
- 下载、解压并校验 `library.ep` 后，合并至当前工作区本地模型库；库中已有文件跳过、不覆盖。随后复制 `.json`、`.ds`、`.imt`、`.net` 仿真文件至仿真模型目录（同名目标文件覆盖），调用 `AppHelper::callHpeesofsimX()` 并发起模型库重新扫描。
- 不向原理图放置器件。成功只表示导入函数返回成功、已发起扫描，不代表异步扫描完成。
- 沿用原函数临时文件清理行为；导入失败不保证回滚已复制的文件。
- 最终事件 `payload_json` 为 `"{}"`；成功提示“性能模型导入成功，已发起模型库刷新”，失败原因通过 `message` 返回。

### CREATE_WORKSPACE / SWITCH_WORKSPACE

```json
{
  "path": "D:/EDI-Workspace-New"
}
```

- `path` 必须为非空字符串，指向服务端机器上的工作区目录，不是 `.epp` 文件；建议使用绝对路径。
- 无需 `project_path`，不要求打开工程。创建调用 `GrpcApiManager::createWorkspace`；切换调用 `ControlPanel::switchWorkspaceFromExternalCall`。
- 创建时沿用原函数校验：路径无效、已有合法工作区或目标目录非空则失败；创建成功不会自动切换工作区。
- 切换目标必须是已存在且兼容的工作区；切换前默认保存所有可保存的工程（只读工程直接放弃），任一工程保存失败则整次切换失败并返回具体原因；成功后关闭所有工程，在当前进程内重建工作区与主窗口，不重启进程、不弹出窗口。
- 最终事件 `payload_json` 为 `"{}"`。创建成功提示“工作区创建成功”；切换成功提示“工作区切换中，请稍候”（响应先于重建完成返回）。
- 参数校验不通过时 `PerformAction` 返回失败；已受理任务执行失败时通过 `RESULT_STATUS_FAILED` 事件的 `message` 返回函数提供的具体原因。

### REPLACE_PORT_COMPONENT

```json
{
  "project_path": "C:/path/to/project.epp",
  "target_instance_name": "TermG1",
  "replacement_component_type": "P_nToneG",
  "parameters": {
    "Z0": {
      "value": "50",
      "unit": "Ohm"
    },
    "Num": {
      "value": "1"
    },
    "Freq[1]": {
      "value": "1",
      "unit": "GHz"
    },
    "P[1]": {
      "value": "polar(dbmtow(0),0)"
    },
    "Freq[2]": {
      "value": "2",
      "unit": "GHz"
    },
    "P[2]": {
      "value": "polar(dbmtow(-10),0)"
    }
  }
}
```

- `target_instance_name` 为原理图上待替换的器件实例名，目标类型必须是 `TermG` 或 `P_nToneG`。
- `replacement_component_type` 只接受 `TermG` 或 `P_nToneG`，并且必须与原器件类型不同。
- `parameters` 必须提供 JSON 对象，可以为空对象；未被客户端替换的参数使用新器件默认值。
- 创建 `TermG` 时，仅更新默认参数表中已经存在的参数；不存在的参数直接忽略。
- 创建 `P_nToneG` 时，普通参数遵循相同规则；`Freq[x]` 和 `P[x]` 即使不在默认参数表中，也会分别复制 `Freq[1]`、`P[1]` 的参数结构后新增，其中 `x` 为数字。
- 参数单位存在时必须属于该参数支持的单位列表；`P[x]` 不支持 `unit`。
- 新器件继承旧器件的位置、旋转、翻转和活动状态。旧器件外部引脚上的连线会重新连接到新器件外部引脚，同时保留线宽和手工布线路径。
- 服务端自动生成未占用的新实例名，并通过最终事件的 `new_instance_name` 返回。

### GENERATE_SCHEMATIC_FROM_NETLIST

```json
{
  "project_path": "C:/path/to/project.epp",
  "netlist_path": "C:/path/to/netlist.log",
  "clear_before_import": false
}
```

- `netlist_path` 必须是已存在的文件。
- `clear_before_import` 为可选布尔值，默认值为 `false`；为 `true` 时导入前清空 `main` 原理图，为 `false` 时追加。
- 服务端固定向工程中的 `main` 原理图导入器件和连接链路，成功后自动保存工程。最终事件返回 `schematic_path`、`symbols_added`、`nets_added`、`lines_added` 和 `net_points_added`。

上述工程类任务均使用工程中的唯一原理图。工程已打开时复用现有工程窗口，否则先打开工程再执行操作。
## 5. PerformAction 返回值

```proto
message Response {
  int32 code = 1;
  string message = 2;
  string client_uuid = 3;
  string task_id = 4;
  EventType event_type = 5;
}
```

- `code == 0`：任务已受理。
- `code != 0`：任务未受理，错误原因见 `message`。
- `client_uuid`：请求中的客户端标识。
- `task_id`：请求中的任务 ID。
- `event_type`：请求任务类型。

注意：`Response` 不是最终业务结果。业务是否完成、成功或失败，要看后续 `FetchEvent` 返回的事件。

## 6. FetchEvent

请求：

```proto
message FetchEventRequest {
  string client_uuid = 1;
}
```

返回事件：

```proto
message Event {
  string client_uuid = 1;
  string task_id = 2;
  EventType event_type = 3;
  ResultStatus status = 4;
  string message = 5;
  string payload_json = 6;
}
```

状态枚举：

```proto
enum ResultStatus {
  RESULT_STATUS_UNKNOWN = 0;
  RESULT_STATUS_RUNNING = 1;
  RESULT_STATUS_SUCCESS = 2;
  RESULT_STATUS_FAILED = 3;
}
```

常见事件顺序：

1. `PerformAction` 返回 `code == 0`。
2. `FetchEvent` 收到 `RESULT_STATUS_RUNNING`。
3. `FetchEvent` 收到 `RESULT_STATUS_SUCCESS` 或 `RESULT_STATUS_FAILED`。

## 7. 事件 payload_json

事件中的 `payload_json` 也是 JSON 字符串。字段如下：

- `OPEN_PROJECT`：`project_path`
- `SIMULATE_PROJECT`：`project_path`、`result_path`、`ads_output`
- `VIEW_PROJECT_NETLIST`：`project_path`、`netlist_path`
- `MODEL_REPLACE`：`project_path`
- `CAPTURE_SCHEMATIC`：`project_path`、`img_path`
- `CLOSE_PROJECT`：`project_path`、`need_save`
- `LOG_EVENT`：`level`、`source`、`text`
- `CALL_SIMULATION_CONTROLLER`：`netlist_path`、`ads_path`
- `SIMULATE_NETLIST`：`netlist_path`、`result_path`、`ads_output`
- `CREATE_SIMULATION_COMPONENT`：`project_path`、`component_type`、`action`、`instance_name`
- `UPDATE_SIMULATION_COMPONENT`：`project_path`、`instance_name`
- `UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM`：最终事件包含 `project_path`、`component_count`、`components`；成功时返回本批器件的更新后完整信息（含几何信息与引脚坐标），失败时通过 `message` 说明原因。
- `DELETE_SIMULATION_COMPONENT`：`project_path`、`instance_name`
- `SET_COMPONENT_ACTIVE_STATE`：`project_path`、`instance_name`、`state`
- `REPLACE_PORT_COMPONENT`：`project_path`、`target_instance_name`、`old_component_type`、`new_component_type`、`new_instance_name`
- `ATTACH_OUT_COMPONENT`：`project_path`、`target_instance_name`、可选的 `pin_index`、`out_instance_name`
- `LIST_SCHEMATIC_COMPONENTS`：`project_path`、`component_count`、`components`
- `GET_SCHEMATIC_COMPONENT_INFO`：`project_path`、`instance_name`；成功时，字符串请求额外返回 `component`，数组请求额外返回 `component_count` 和 `components`
- `LOAD_SCHEMATIC_FROM_FILE`：`project_path`、`schematic_path`、`component_count`、`net_segment_count`
- `GET_COMPONENTS_STATIC_PARAMS`：上游接口原始响应对象，包含 `code`、`message`、`data`
- `SIMULATE_ANTI_BURNOUT`：成功时仅包含 `results`；失败时为空对象 `{}`
- `CREATE_PROJECT`：成功时包含 `project_path`；失败时为空对象 `{}`
- `GET_MODEL_CATEGORY_PARAMS`：成功时包含 `data` 数组；失败时 `data` 为空数组
- `SEARCH_PUBLIC_MODELS`：模型服务返回的裁剪响应对象，包含 `code`、`message`、`data`
- `SEARCH_PERSONAL_MODELS`：模型服务返回的裁剪响应对象，包含 `code`、`message`、`data`
- `LIST_IDEAL_COMPONENTS`：`component_count`、`components`；每项包含 `component_type`、`description`
- `CREATE_WORKSPACE` / `SWITCH_WORKSPACE`：最终事件为 `{}`，成功提示或失败原因位于 `message`
- `LOAD_PERFORMANCE_COMPONENT_FROM_MMS`：最终事件为 `{}`，导入成功提示或具体失败原因位于 `message`
- `ADD_PERFORMANCE_COMPONENT`：最终事件为 `{}`，添加成功提示或具体失败原因位于 `message`
- `ADD_IDEAL_COMPONENT`：成功返回 `instance_name`，失败返回 `{}`，具体原因位于 `message`
- `CLEAR_SCHEMATIC`：最终事件为 `{}`，清空成功提示或具体失败原因位于 `message`
- `ADD_WIRE`：最终事件为 `{}`，新增成功、已连接提示或具体失败原因位于 `message`
- `DELETE_WIRE`：最终事件为 `{}`，删除结果或失败原因位于 `message`
- `GET_CURRENT_WORKSPACE`：`workspace_path`，当前实际加载的工作区目录
- `GET_CURRENT_IDENTITY`：`account_id`，当前登录用户的身份标识
- `USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT` / `USE_SCHEMATIC_FROM_LIBRARY_IMPORT`：成功返回 `project_path`、`schematic_uuid`、`component_count`、`net_segment_count`；失败返回 `{}`
- `SEARCH_SCHEMATIC_FROM_PUBLIC_LIBRARY` / `SEARCH_SCHEMATIC_FROM_PERSONAL_LIBRARY`：成功返回 `count` 和 `results`；每项包含 `id`、`schematic_id`、`name`、`properties`
- `DESIGN_SCHEMATIC_TOPOLOGY`：始终返回布尔字段 `success`（正常结束为 `true`，其余为 `false`）与业务状态 `status`，`status` 取值为 `DESIGN_COMPLETED`、`NO_SUPPORTED_TOPOLOGY`、`PROJECT_CREATE_FAILED`、`SCHEMATIC_IMPORT_FAILED`、`DESIGN_FAILED`；成功时另有 `project_path`、`schematic_id`、`component_count`、`net_segment_count`，成功与失败均带 `project_name`，原因位于 `message`
- `EXPORT_SCHEMATIC_COMPONENTS_TO_CSV`：成功返回最终文件路径 `csv_path`；失败返回 `{}`
- `BATCH_QUERY_COMPONENT`：模型服务返回的完整响应对象，通常包含 `code`、`message`、`data`
- `SEARCH_SOFT_IP_CATEGORIES`：成功仅返回 `count`、`results`，其中分类和参数项不包含 `created_time`、`updated_time`，`count` 等于合并后的 `results` 数组长度；失败返回 `{}`
- `SEARCH_PUBLIC_SOFT_IP_MODELS`：成功仅返回 `count`、`results`，每项不包含 `created_time`、`result_download_url`、`updated_time`，`count` 等于合并后的 `results` 数组长度；失败返回 `{}`
- `SEARCH_PERSONAL_SOFT_IP_MODELS`：成功仅返回 `count`、`results`，每项不包含 `created_time`、`result_download_url`、`updated_time`，`count` 等于合并后的 `results` 数组长度；失败返回 `{}`
- `DOWNLOAD_SOFT_IP_MODEL`：成功返回最终绝对文件路径 `save_path`；失败返回 `{}`
- `UPLOAD_AGENT`：成功和失败均返回 `{}`，上传结果或具体失败原因位于 `message`
- `DESIGN_SOFT_IP`：成功返回 `DESIGN_READY`及最终保存路径和实际设计参数；无匹配模型返回 `DESIGN_UNSUPPORTED`；其他失败返回 `DESIGN_PREPARE_FAILED`
- `GET_SKILL_SYNC_CAPABILITIES`：`hsp_version`、`max_object_bytes`
- `UPLOAD_SKILL_SYNC_OBJECTS`：`stored`、`already_present`
- `DOWNLOAD_SKILL_SYNC_OBJECT`：`hash`、`object_type`、`save_path`、`size`
- `LIST_SKILL_SYNC_REFS`：`refs`
- `UPDATE_SKILL_SYNC_REF`：成功时返回 `name`、`hash`；CAS 冲突时失败 payload 保留 `actual`
- `LIST_SKILL_SYNC_SKILLS` / `GET_SKILL_SYNC_SKILL` / `CHECK_SKILL_SYNC_SKILLS`：任务状态固定为成功，原样返回 REST JSON 响应
- `SEARCH_KNOWLEDGE` / `GET_KNOWLEDGE_DETAIL` / `RAG_SEARCH_KNOWLEDGE` / `SMART_SEARCH_KNOWLEDGE`：任务状态固定为成功，原样返回知识库 REST 响应
- `LIST_KNOWLEDGE_INDEX_CATEGORIES`：`category` 可选；任务状态固定为成功，原样返回 HTTP 响应正文
- `MCP_SEARCH_KNOWLEDGE`：任务状态固定为成功，原样返回 HTTP 响应正文
- `AI_ASSISTANT_PERMISSION_CHECK`：任务状态固定为成功，原样返回权限校验服务的 `code`、`message`、`data`
- `GENERATE_SCHEMATIC_FROM_NETLIST`：`project_path`、`netlist_path`、`schematic_path`、`clear_before_import`、`symbols_added`、`nets_added`、`lines_added`、`net_points_added`
- `OPTIMIZE_SCHEMATIC_LAYOUT`：`get` 最终事件返回 `project_path`、`action`、`chain_count` 和按链路分组的 `chains`，其中每组包含 `chain_index` 与 `endpoint_instance_names`；`run` 最终事件返回相同的公共字段，其中每组包含实际采用的 `endpoint_instance_name`。失败原因通过最终事件的 `message` 返回。

## 8. SIMULATE_NETLIST 完整调用示例

建议先调用 `FetchEvent` 建立流式订阅，再调用 `PerformAction` 提交任务。两次调用的 `client_uuid` 必须一致。

### 8.1 PerformAction 请求

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-netlist-001",
  "type": "SIMULATE_NETLIST",
  "payload_json": "{\"netlist_path\":\"C:/test/netlist.log\"}"
}
```

如果 Postman 未识别最新枚举，可以重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `10`。

`PerformAction` 受理成功时返回：

```json
{
  "code": 0,
  "message": "task accepted",
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-netlist-001",
  "event_type": "SIMULATE_NETLIST"
}
```

### 8.2 FetchEvent 运行事件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-netlist-001",
  "event_type": "SIMULATE_NETLIST",
  "status": "RESULT_STATUS_RUNNING",
  "message": "task accepted",
  "payload_json": "{\"netlist_path\":\"C:/test/netlist.log\"}"
}
```

### 8.3 FetchEvent 成功事件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-netlist-001",
  "event_type": "SIMULATE_NETLIST",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "netlist simulation finished",
  "payload_json": "{\"netlist_path\":\"C:/test/netlist.log\",\"result_path\":\"C:/test/history/result.raw\",\"ads_output\":\"ADS simulator output...\"}"
}
```

`payload_json` 解析后的业务对象为：

```json
{
  "netlist_path": "C:/test/netlist.log",
  "result_path": "C:/test/history/result.raw",
  "ads_output": "ADS simulator output..."
}
```

字段说明：

- `netlist_path`：客户端传入的原始网表绝对路径。
- `result_path`：复制完成后的 RAW 文件绝对路径，固定放在原网表同级的 `history/result.raw`。
- `ads_output`：本次 ADS 仿真进程的标准输出和标准错误输出。日志只在最终成功或失败事件中统一返回。

### 8.4 服务端文件处理流程

假设程序目录为 `C:/Program Files/EDI`，请求中的 `task_id` 为 `postman-netlist-001`：

1. 创建临时目录 `C:/Program Files/EDI/simulation/postman-netlist-001/`。
2. 将传入的网表复制为该目录下的 `netlist.log`。
3. 在临时目录执行 ADS 仿真并生成 `result.raw`。
4. 将结果复制到原网表目录的 `history/result.raw`，存在旧文件时覆盖。
5. 将复制后的 `history/result.raw` 绝对路径写入最终事件的 `result_path`。
6. 删除临时目录 `simulation/postman-netlist-001/`。

如果仿真、RAW 复制或临时目录清理失败，最终状态为 `RESULT_STATUS_FAILED`。失败事件仍包含已经收集到的 `ads_output`；未成功归档 RAW 时，`result_path` 为空字符串。

## 9. 仿真器件管理完整调用示例

建议先调用 `FetchEvent` 建立流式订阅，再调用 `PerformAction`。以下请求使用相同的 `client_uuid`。

### 9.1 使用默认参数新增器件

以下请求新增一个使用工厂默认参数的 `SParameter` 器件。创建其他器件时只需替换 `component_type`。

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-create-sp-001",
  "type": "CREATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"component_type\":\"SParameter\"}"
}
```

创建 `Sweep` 的请求示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-create-sweep-001",
  "type": "CREATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"component_type\":\"Sweep\"}"
}
```

创建请求不能包含 `parameters`。如需设置参数，应在创建成功并取得 `instance_name` 后调用 `UPDATE_SIMULATION_COMPONENT`。

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `11`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-create-sp-001",
  "event_type": "CREATE_SIMULATION_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "simulation component created",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"component_type\":\"SParameter\",\"action\":\"created\",\"instance_name\":\"SP1\"}"
}
```

`action` 固定为 `created`；实际分配名称见 `instance_name`。

### 9.2 删除指定名称的器件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-delete-sp-001",
  "type": "DELETE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"SP1\"}"
}
```

如果 Postman 未识别最新枚举，可以将 `type` 临时填为数值 `12`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-delete-sp-001",
  "event_type": "DELETE_SIMULATION_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "component deleted",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"SP1\"}"
}
```

该任务不限于三种仿真器件，可以按名称删除普通原理图器件及其连接线。

### 9.3 按器件名更新参数

更新 SParameter 的部分参数：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-sp-001",
  "type": "UPDATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"SP2\",\"parameters\":{\"Stop\":{\"value\":\"20\",\"unit\":\"GHz\"},\"Pts\":{\"value\":\"201\"}}}"
}
```

其他普通器件同样可以更新已有参数。例如更新电阻 `R1` 的阻值：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-r-001",
  "type": "UPDATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"R1\",\"parameters\":{\"R\":{\"value\":\"75\",\"unit\":\"Ohm\"}}}"
}
```

对于此类普通器件，如果请求的参数名不在器件现有 `paramsInfo_` 中，任务失败并返回 `unsupported parameter`，已有参数不会被修改。

更新 Sweep 的变量与仿真实例引用。以下示例要求原理图中已有包含变量 `Vbias` 的 `Var` 器件，以及实例名为 `HB1` 的 `HarmonicBalance` 器件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-sweep-001",
  "type": "UPDATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"Sweep1\",\"parameters\":{\"SweepVar\":{\"value\":\"Vbias\"},\"SimInstanceName[1]\":{\"value\":\"HB1\"},\"Start\":{\"value\":\"1\"},\"Stop\":{\"value\":\"10\"},\"Step\":{\"value\":\"1\"},\"Pts\":{\"value\":\"10\"}}}"
}
```

#### HarmonicBalance/XDB 新增频率

`HarmonicBalanceSetting` 和 `XDBSetting` 在界面中将每一行频率保存为同下标的一对参数：

- `Freq[x]`：内部包含 `Value`、`Unit`、`CurrentUnit`、`DefaultUnit`，接口使用 `value` 和可选的 `unit` 设置。
- `Order[x]`：内部包含 `Value`，接口使用 `value` 设置，不接受 `unit`。
- 新增频率时，`Freq[x]` 和 `Order[x]` 必须成对提供；`x` 必须紧接现有最大下标，不能跳号。也可以在一次请求中连续新增多组。
- 网表按 `Freq[1]` 开始连续读取，先输出全部 `Freq[x]`，再输出全部 `Order[x]`。例如 `Freq[2]` 最终写为 `Freq[2]=2.4 GHz`。

以下示例为 `HB1` 新增第二组和第三组频率；XDB 使用相同结构，只需将 `instance_name` 改为对应的 XDB 实例名：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-hb-freq-001",
  "type": "UPDATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"HB1\",\"parameters\":{\"Freq[2]\":{\"value\":\"2.4\",\"unit\":\"GHz\"},\"Order[2]\":{\"value\":\"5\"},\"Freq[3]\":{\"value\":\"4.8\",\"unit\":\"GHz\"},\"Order[3]\":{\"value\":\"3\"}}}"
}
```

#### P_nToneG/P_nTone 新增 Freq[x] 或 P[x]

该行为与 `EditInstanceParameter` 的 Add 操作保持一致：

- 新增 `Freq[x]` 时复制 `Freq[1]` 的内部结构，包含 `Value`、`Unit`、`CurrentUnit`、`DefaultUnit`、`Addable`、`Cutable`；新项的 `Cutable` 固定为 `true`。
- 新增 `P[x]` 时复制 `P[1]` 的内部结构，包含 `Value`、`Addable`、`Cutable`；新项的 `Cutable` 固定为 `true`。
- `Freq[x]` 和 `P[x]` 可单独新增，不要求同下标成对，也允许下标不连续。
- `Freq[x]` 接收 `value` 和可选的 `unit`；`P[x]` 只接收 `value`，不支持 `unit`。
- 网表生成时遍历全部参数，分别直接输出为 `Freq[x]=值 单位` 和 `P[x]=值`。

以下示例同时新增 `Freq[2]` 和 `P[3]`；如果只需新增其中一种，删除另一项即可：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-pntoneg-tone-001",
  "type": "UPDATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"PORT1\",\"parameters\":{\"Freq[2]\":{\"value\":\"2.4\",\"unit\":\"GHz\"},\"P[3]\":{\"value\":\"polar(dbmtow(-10),45)\"}}}"
}
```

`instance_name` 可以是 `P_nToneG` 或 `P_nTone` 器件的实际实例名。

`SimInstanceName[x]` 只支持 Sweep 默认参数表中的 `x=1..6`；目标名称精确匹配，目标类型只能为 `HarmonicBalance` 或 `XDB` 或 `SParameter`。

#### Var 器件变量更新与新增

`Var` 器件的变量名直接存放在 `paramsInfo_` 的一级 key 中。接口字段与内部字段对应关系如下：

| 请求字段 | `paramsInfo_` 字段 | 是否必填 | 说明 |
|---|---|---|---|
| `value` | `Initial` | 是 | 原理图页面显示和仿真读取的变量初始值 |
| `min` | `Min` | 否 | 变量最小值 |
| `max` | `Max` | 否 | 变量最大值 |
| `status` | `Status` | 否 | 只接受 `min/max`、`+/- Delta %`、`Disable` |
| `tunable` | `Tunable` | 否 | 只接受布尔值或字符串 `"true"`、`"false"` |

下面的请求针对实例名为 `Var1` 的器件：如果 `Vbias` 已存在则更新它；如果 `InFreq` 不存在则新增它。

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-var-001",
  "type": "UPDATE_SIMULATION_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"Var1\",\"parameters\":{\"Vbias\":{\"value\":\"1.5\",\"min\":\"0\",\"max\":\"3\",\"status\":\"min/max\",\"tunable\":true},\"InFreq\":{\"value\":\"2.4e9\",\"status\":\"Disable\"}}}"
}
```

规则说明：

- 变量名区分大小写并按一级 key 精确匹配；名称为空或使用保留 key `BasicParameters` 时失败。
- 已有变量只覆盖请求中提供的字段；由于 `value` 必填，每次都会更新 `Initial`，其他未提供字段保持原值。
- 新增变量会创建完整内部结构；未提供的 `Min`、`Max` 为空，`Status` 为 `Disable`，`Tunable` 为 `false`。
- 调用 `setItemParamsInfo()` 后，`SGI_VarEqn` 会读取每个变量的 `Initial` 并刷新到原理图页面。
- 任一变量校验失败时，整次更新不生效；工程保存失败时恢复更新前的全部变量。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-sp-001",
  "event_type": "UPDATE_SIMULATION_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "simulation component updated",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"SP2\"}"
}
```

### 9.4 设置器件正常、禁用或短路状态

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-state-r1-001",
  "type": "SET_COMPONENT_ACTIVE_STATE",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"R1\",\"state\":\"SHORTED\"}"
}
```

最终成功事件中的 `payload_json` 返回 `project_path`、`instance_name` 和已经设置的 `state`。

### 9.5 替换 TermG 或 P_nToneG 并继承连线

将原理图中的 `TermG1` 替换为 `P_nToneG`：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-replace-port-001",
  "type": "REPLACE_PORT_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"target_instance_name\":\"TermG1\",\"replacement_component_type\":\"P_nToneG\",\"parameters\":{\"Z0\":{\"value\":\"50\",\"unit\":\"Ohm\"},\"Num\":{\"value\":\"1\"},\"Freq[1]\":{\"value\":\"1\",\"unit\":\"GHz\"},\"P[1]\":{\"value\":\"polar(dbmtow(0),0)\"},\"Freq[2]\":{\"value\":\"2\",\"unit\":\"GHz\"},\"P[2]\":{\"value\":\"polar(dbmtow(-10),0)\"}}}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `16`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-replace-port-001",
  "event_type": "REPLACE_PORT_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "port component replaced",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"target_instance_name\":\"TermG1\",\"old_component_type\":\"TermG\",\"new_component_type\":\"P_nToneG\",\"new_instance_name\":\"PORT2\"}"
}
```

替换操作在同一个原理图撤销命令组中完成。器件创建、参数应用、连线恢复、连接数量检查或工程保存失败时，服务端会撤销本次替换。

### 9.6 为指定器件端口挂载 Out

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-attach-out-001",
  "type": "ATTACH_OUT_COMPONENT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"target_instance_name\":\"U1\",\"pin_index\":0}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `17`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-attach-out-001",
  "event_type": "ATTACH_OUT_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "Out component attached",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"target_instance_name\":\"U1\",\"pin_index\":0,\"out_instance_name\":\"Out1\"}"
}
```

`pin_index` 仅在请求提供时回传；`out_instance_name` 是服务端实际创建的 `Out` 实例名。单引脚器件可以省略 `pin_index`。若省略后目标不是单引脚器件、指定引脚不存在、无法创建或连接 `Out`，最终事件返回 `RESULT_STATUS_FAILED`，工程保持调用前状态。

### 9.7 查询原理图全部器件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-list-components-001",
  "type": "LIST_SCHEMATIC_COMPONENTS",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\"}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `18`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-list-components-001",
  "event_type": "LIST_SCHEMATIC_COMPONENTS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "schematic components listed",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"component_count\":1,\"components\":[{\"instance_name\":\"R1\",\"component_type\":\"R\",\"general_type\":\"\",\"sub_type\":\"\",\"active_state\":0,\"state\":\"NORMAL\",\"parameters\":{\"R\":{\"Value\":\"50\",\"Unit\":\"Ohm\"}},\"uuid\":\"11111111-1111-4111-8111-111111111111\",\"component_uuid\":\"\",\"coordinate_system\":\"schematic_scene\",\"position\":{\"x\":100,\"y\":200},\"rotation_deg\":0,\"mirrored_horizontal\":false,\"mirrored_vertical\":false,\"pins\":[{\"uuid\":\"22222222-2222-4222-8222-222222222222\",\"index\":0,\"position\":{\"x\":80,\"y\":200},\"local_position\":{\"x\":-20,\"y\":0}},{\"uuid\":\"33333333-3333-4333-8333-333333333333\",\"index\":1,\"position\":{\"x\":120,\"y\":200},\"local_position\":{\"x\":20,\"y\":0}}]}]}"
}
```

### 9.8 根据器件名查询信息

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-get-component-001",
  "type": "GET_SCHEMATIC_COMPONENT_INFO",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"R1\"}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `19`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-get-component-001",
  "event_type": "GET_SCHEMATIC_COMPONENT_INFO",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "schematic component found",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"instance_name\":\"R1\",\"component\":{\"instance_name\":\"R1\",\"component_type\":\"R\",\"general_type\":\"\",\"sub_type\":\"\",\"active_state\":0,\"state\":\"NORMAL\",\"parameters\":{\"R\":{\"Value\":\"50\",\"Unit\":\"Ohm\"}},\"uuid\":\"11111111-1111-4111-8111-111111111111\",\"component_uuid\":\"\",\"coordinate_system\":\"schematic_scene\",\"position\":{\"x\":100,\"y\":200},\"rotation_deg\":0,\"mirrored_horizontal\":false,\"mirrored_vertical\":false,\"pins\":[{\"uuid\":\"22222222-2222-4222-8222-222222222222\",\"index\":0,\"position\":{\"x\":80,\"y\":200},\"local_position\":{\"x\":-20,\"y\":0}},{\"uuid\":\"33333333-3333-4333-8333-333333333333\",\"index\":1,\"position\":{\"x\":120,\"y\":200},\"local_position\":{\"x\":20,\"y\":0}}]}}"
}
```

### 9.8.1 批量更新器件位置、旋转和镜像

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-update-transforms-001",
  "type": "UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"components\":[{\"instance_name\":\"R1\",\"position\":{\"x\":100,\"y\":200},\"rotation_deg\":90,\"mirrored_horizontal\":true,\"mirrored_vertical\":false},{\"instance_name\":\"R2\",\"position\":{\"x\":300,\"y\":200}}]}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以将 `type` 填为数值 `64`。请求中的位置为场景坐标，省略的变换字段保持不变；若要按 UUID 定位，将对应项的 `instance_name` 替换为查询接口返回的实例 `uuid`。

`PerformAction` 返回受理成功后，继续监听同一 `client_uuid` 的 `FetchEvent`，按 `task_id` 匹配最终事件。最终 `event_type` 为 `UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM`；成功时解码 `payload_json`，读取 `component_count` 和 `components` 中的实际变换及引脚坐标。该数组仅包含本次请求的器件，不是整个原理图的器件列表。

### 9.9 从文件加载原理图

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-load-schematic-001",
  "type": "LOAD_SCHEMATIC_FROM_FILE",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"schematic_path\":\"C:/test/schematic.ep\"}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `20`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-load-schematic-001",
  "event_type": "LOAD_SCHEMATIC_FROM_FILE",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "schematic loaded from file",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"schematic_path\":\"C:/test/schematic.ep\",\"component_count\":12,\"net_segment_count\":4}"
}
```

### 9.10 获取器件固有参数

批量查询请求：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-static-params-001",
  "type": "GET_COMPONENTS_STATIC_PARAMS",
  "payload_json": "{\"original_uuids\":[\"d0004c57-db4b-4587-b3c5-e82a07258cc7\",\"unknown-uuid\"]}"
}
```

单条查询时可将 `payload_json` 改为：

```json
"{\"original_uuid\":\"d0004c57-db4b-4587-b3c5-e82a07258cc7\"}"
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `21`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-static-params-001",
  "event_type": "GET_COMPONENTS_STATIC_PARAMS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "器件固有参数获取成功",
  "payload_json": "{\"code\":200,\"message\":\"器件固有参数获取成功\",\"data\":[{\"模型id\":\"d0004c57-db4b-4587-b3c5-e82a07258cc7\",\"重量\":\"\",\"尺寸\":\"3.60mm×1.60mm×0.07mm\",\"封装\":\"\",\"所属厂商\":\"电科13所第十七专业部\",\"成本\":\"\"},null]}"
}
```

上游返回 `code == 200` 时事件状态为 `RESULT_STATUS_SUCCESS`；其他业务 `code` 对应 `RESULT_STATUS_FAILED`，但完整上游响应仍原样保存在 `payload_json`。网络超时、连接失败或响应不是 JSON 对象时，事件状态为失败，具体转发错误见事件 `message`。

### 9.11 抗烧毁评估

请求：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-anti-burnout-001",
  "type": "SIMULATE_ANTI_BURNOUT",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\"}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `22`。

部分器件成功、部分器件失败时的最终事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-anti-burnout-001",
  "event_type": "SIMULATE_ANTI_BURNOUT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "抗烧毁评估完成",
  "payload_json": "{\"results\":[{\"component_type\":\"Attenuator\",\"instance_name\":\"Attenuator1\",\"simulated_input_power\":\"12.4 dBm\",\"max_input_power\":\"1 W\",\"result\":\"无抗烧毁风险\"},{\"component_type\":\"BPFButterworth\",\"instance_name\":\"BPF1\",\"simulated_input_power\":\"\",\"max_input_power\":\"2 W\",\"result\":\"未找到有效的激励源\"}]}"
}
```

`results` 中每个对象包含：

- `component_type`：器件类型。
- `instance_name`：器件实例名。
- `simulated_input_power`：成功读取时为带单位的仿真输入功率；读取失败时为空字符串。
- `max_input_power`：带单位的最大允许输入功率。
- `result`：评估成功时为 `无抗烧毁风险` 或 `有抗烧毁风险`；该器件无法评估时为具体失败原因。

### 9.12 创建工程

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-create-project-001",
  "type": "CREATE_PROJECT",
  "payload_json": "{\"name\":\"demo_project\",\"author\":\"JGL\",\"path\":\"D:/projects\"}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `23`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-create-project-001",
  "event_type": "CREATE_PROJECT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "project created",
  "payload_json": "{\"project_path\":\"D:/projects/demo_project/demo_project.epp\"}"
}
```

目标工程已存在或名称不符合 Windows 命名规则时返回具体失败原因，不会覆盖已有工程。

### 9.13 获取模型分类参数

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-category-params-001",
  "type": "GET_MODEL_CATEGORY_PARAMS",
  "payload_json": "{}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `24`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-category-params-001",
  "event_type": "GET_MODEL_CATEGORY_PARAMS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "model category params retrieved",
  "payload_json": "{\"data\":[...]}"
}
```

### 9.14 查询公共模型库

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-public-001",
  "type": "SEARCH_PUBLIC_MODELS",
  "payload_json": "{\"sub_type\":\"61\",\"filters\":[]}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `25`。

最终成功事件中的 `payload_json` 示例：

```json
{
  "code": 200,
  "message": "success",
  "data": {
    "count": 1,
    "total_pages": 1,
    "current_page": 1,
    "results": []
  }
}
```

### 9.15 查询个人模型库

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-personal-001",
  "type": "SEARCH_PERSONAL_MODELS",
  "payload_json": "{\"sub_type\":\"61\",\"filters\":[]}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `26`。返回结构与 `SEARCH_PUBLIC_MODELS` 相同。

三个任务都不需要 `project_path`，也不要求打开工程。网络超时、连接失败、HTTP 状态异常或响应解析失败时，最终事件状态为 `RESULT_STATUS_FAILED`，具体原因位于事件 `message`。搜索接口上游返回的 `code != 200` 时同样标记为失败，并保留完整裁剪响应对象。

### 9.16 查询内置器件类型

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-list-ideal-components-001",
  "type": "LIST_IDEAL_COMPONENTS",
  "payload_json": "{}"
}
```

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `27`。

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-list-ideal-components-001",
  "event_type": "LIST_IDEAL_COMPONENTS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "ideal components listed",
  "payload_json": "{\"component_count\":2,\"components\":[{\"component_type\":\"C\",\"description\":\"理想器件：电容\"},{\"component_type\":\"R\",\"description\":\"理想器件：电阻\"}]}"
}
```

实际返回 `symbolDescriptionMap` 中的全部条目，`QMap` 按 `component_type` 排序；示例仅展示两个器件。

### 9.17 创建工作区

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "create-workspace-001",
  "type": "CREATE_WORKSPACE",
  "payload_json": "{\"path\":\"D:/EDI-Workspace-New\"}"
}
```

最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "create-workspace-001",
  "event_type": "CREATE_WORKSPACE",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "工作区创建成功",
  "payload_json": "{}"
}
```

### 9.18 设置下次启动使用的工作区

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "switch-workspace-001",
  "type": "SWITCH_WORKSPACE",
  "payload_json": "{\"path\":\"D:/EDI-Workspace-New\"}"
}
```

最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "switch-workspace-001",
  "event_type": "SWITCH_WORKSPACE",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "工作区路径已设置，下次启动程序时生效，当前工作区保持不变",
  "payload_json": "{}"
}
```

请先建立 `FetchEvent` 订阅，`PerformAction` 返回 `task accepted` 只表示已受理，最终结果以订阅事件为准。失败事件状态为 `RESULT_STATUS_FAILED`，`message` 为具体原因，`payload_json` 为 `"{}"`。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `28` / `29`。

### 9.19 从 MMS 导入性能模型

先通过 `FetchEvent` 订阅同一 `client_uuid`，再提交 `PerformAction`：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "load-performance-component-001",
  "type": "LOAD_PERFORMANCE_COMPONENT_FROM_MMS",
  "payload_json": "{\"original_uuid\":\"12345678-1234-4234-8234-123456789abc\"}"
}
```

请将示例 UUID 替换为 MMS 中实际存在的原始模型 UUID。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `30`。

最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "load-performance-component-001",
  "event_type": "LOAD_PERFORMANCE_COMPONENT_FROM_MMS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "性能模型导入成功，已发起模型库刷新",
  "payload_json": "{}"
}
```

公共字段、JSON 或 UUID 校验失败时，`PerformAction` 直接返回失败。任务受理后，下载超时、HTTP 错误、解压失败、缺少 `library.ep` 或文件复制失败等通过 `RESULT_STATUS_FAILED` 事件返回，`message` 为具体原因，`payload_json` 为 `"{}"`。

### 9.20 添加性能器件至原理图

先通过 `FetchEvent` 订阅同一 `client_uuid`，再提交 `PerformAction`：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "add-performance-component-001",
  "type": "ADD_PERFORMANCE_COMPONENT",
  "payload_json": "{\"project_path\":\"D:/projects/test/test.epp\",\"component_uuid\":\"12345678-1234-4234-8234-123456789abc\",\"position\":{\"x\":100,\"y\":200}}"
}
```

将工程路径和 Component UUID 替换为实际数据。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `31`。

最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "add-performance-component-001",
  "event_type": "ADD_PERFORMANCE_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "性能器件添加成功，工程已保存",
  "payload_json": "{}"
}
```

请求校验失败时 `PerformAction` 直接返回失败。任务受理后的执行错误通过 `RESULT_STATUS_FAILED` 事件返回，`message` 为具体原因，`payload_json` 为 `"{}"`。

### 9.21 按指定坐标新增内置器件

先使用相同 `client_uuid` 建立 `FetchEvent` 订阅，再提交 `PerformAction`：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "add-ideal-component-001",
  "type": "ADD_IDEAL_COMPONENT",
  "payload_json": "{\"project_path\":\"D:/projects/test/test.epp\",\"component_type\":\"R\",\"position\":{\"x\":100,\"y\":200}}"
}
```

最终成功事件示例（器件名以实际分配结果为准）：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "add-ideal-component-001",
  "event_type": "ADD_IDEAL_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "理想器件添加成功，工程已保存",
  "payload_json": "{\"instance_name\":\"R1\"}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可将 `type` 填为数值 `32`。请求校验失败时 `PerformAction` 直接返回失败；任务受理后的错误通过 `RESULT_STATUS_FAILED` 事件返回。

### 9.22 清空原理图

**此操作会清空指定工程的原理图并保存。** 请确认工程路径。先以相同 `client_uuid` 建立 `FetchEvent` 订阅，再提交 `PerformAction`：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "clear-schematic-001",
  "type": "CLEAR_SCHEMATIC",
  "payload_json": "{\"project_path\":\"D:/projects/test/test.epp\"}"
}
```

最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "clear-schematic-001",
  "event_type": "CLEAR_SCHEMATIC",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "原理图已清空，工程已保存",
  "payload_json": "{}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `33`。请求校验失败由 `PerformAction` 直接返回；已受理任务的执行错误通过 `RESULT_STATUS_FAILED` 事件的 `message` 返回。

### 9.23 连接两个器件的引脚

先建立相同 `client_uuid` 的 `FetchEvent` 订阅，再提交 `PerformAction`：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "add-wire-001",
  "type": "ADD_WIRE",
  "payload_json": "{\"project_path\":\"D:/projects/test/test.epp\",\"first_instance_name\":\"R1\",\"first_pin_index\":0,\"second_instance_name\":\"C1\",\"second_pin_index\":0}"
}
```

最终新增成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "add-wire-001",
  "event_type": "ADD_WIRE",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "连线添加成功，工程已保存",
  "payload_json": "{}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `34`。请求字段校验失败时 `PerformAction` 直接返回失败；任务执行失败通过 `RESULT_STATUS_FAILED` 事件返回具体原因。同网段重复请求返回成功，`message` 为“两个引脚已连接，无需重复添加”。

### 9.24 查询当前工作区目录

先建立相同 `client_uuid` 的 `FetchEvent` 订阅，再提交：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "get-current-workspace-001",
  "type": "GET_CURRENT_WORKSPACE",
  "payload_json": "{}"
}
```

最终成功事件示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "get-current-workspace-001",
  "event_type": "GET_CURRENT_WORKSPACE",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "当前工作区目录获取成功",
  "payload_json": "{\"workspace_path\":\"D:/EDI-Workspace\"}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `35`。

### 9.25 从在线原理图库创建工程

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "use-schematic-create-001",
  "type": "USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT",
  "payload_json": "{\"file_uuid\":\"12345678-1234-4234-8234-123456789abc\"}"
}
```

### 9.26 将在线原理图导入指定工程

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "use-schematic-import-001",
  "type": "USE_SCHEMATIC_FROM_LIBRARY_IMPORT",
  "payload_json": "{\"file_uuid\":\"12345678-1234-4234-8234-123456789abc\",\"project_path\":\"D:/EDI-Workspace/projects/test/test.epp\"}"
}
```

成功事件的 `event_type` 与提交任务一致，示例 payload：

```json
{
  "project_path": "D:/EDI-Workspace/projects/example/example.epp",
  "schematic_uuid": "12345678-1234-4234-8234-123456789abc",
  "component_count": 12,
  "net_segment_count": 8
}
```

创建工程成功提示“在线链路工程已打开”，导入成功提示“在线链路已导入并保存”。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `36` / `37`。

### 9.27 查询公共原理图库

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "search-public-schematic-001",
  "type": "SEARCH_SCHEMATIC_FROM_PUBLIC_LIBRARY",
  "payload_json": "{\"search_name\":\"功放\"}"
}
```

### 9.28 查询个人原理图库

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "search-personal-schematic-001",
  "type": "SEARCH_SCHEMATIC_FROM_PERSONAL_LIBRARY",
  "payload_json": "{\"search_name\":\"功放\"}"
}
```

成功事件的 `event_type` 与请求类型一致，payload 示例：

```json
{
  "count": 1,
  "results": [
    {
      "id": "c07838c6-87d5-426a-a606-16e37cc7c837",
      "schematic_id": "原理图逻辑标识",
      "name": "功放链路",
      "properties": {"topology_description": "功放"}
    }
  ]
}
```

公共库成功提示“公共原理图库查询成功”，个人库成功提示“个人原理图库查询成功”。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `38` / `39`。

### 9.29 导出原理图器件信息 CSV

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "export-schematic-components-001",
  "type": "EXPORT_SCHEMATIC_COMPONENTS_TO_CSV",
  "payload_json": "{\"project_path\":\"D:/EDI-Workspace/projects/test/test.epp\",\"save_path\":\"D:/exports/test-components.csv\"}"
}
```

最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "export-schematic-components-001",
  "event_type": "EXPORT_SCHEMATIC_COMPONENTS_TO_CSV",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "原理图器件信息导出成功",
  "payload_json": "{\"csv_path\":\"D:/exports/test-components.csv\"}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `40`。请求校验失败由 `PerformAction` 直接返回；文件读取或写入失败通过 `RESULT_STATUS_FAILED` 事件返回。

### 9.30 批量查询器件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-batch-query-component-001",
  "type": "BATCH_QUERY_COMPONENT",
  "payload_json": "{\"originalid_list\":[\"MAAD_008866\",\"HMC462_DIE\",\"MAFL_011127\"]}"
}
```

最终事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-batch-query-component-001",
  "event_type": "BATCH_QUERY_COMPONENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "component batch query completed",
  "payload_json": "{\"code\":200,\"message\":\"success\",\"data\":[...]}"
}
```

`payload_json` 中的实际字段和值以模型服务返回为准。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `41`。

### 9.31 查询软 IP 分类

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-soft-ip-categories-001",
  "type": "SEARCH_SOFT_IP_CATEGORIES",
  "payload_json": "{}"
}
```

最终成功事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-soft-ip-categories-001",
  "event_type": "SEARCH_SOFT_IP_CATEGORIES",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "soft IP categories retrieved",
  "payload_json": "{\"count\":3,\"results\":[...]}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `42`。分页中的任一请求失败时，最终事件状态为 `RESULT_STATUS_FAILED`，`payload_json` 为 `{}`。

### 9.32 查询公共软 IP

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-public-soft-ip-models-001",
  "type": "SEARCH_PUBLIC_SOFT_IP_MODELS",
  "payload_json": "{\"filters\":[{\"key\":\"params1\",\"min\":1,\"max\":2}]}"
}
```

最终成功事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-public-soft-ip-models-001",
  "event_type": "SEARCH_PUBLIC_SOFT_IP_MODELS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "public soft IP models retrieved",
  "payload_json": "{\"count\":3,\"results\":[...]}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `43`。分页中的任一请求失败时，最终事件状态为 `RESULT_STATUS_FAILED`，`payload_json` 为 `{}`。

### 9.33 查询个人软 IP

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-personal-soft-ip-models-001",
  "type": "SEARCH_PERSONAL_SOFT_IP_MODELS",
  "payload_json": "{\"filters\":[{\"key\":\"params1\",\"min\":1,\"max\":2}]}"
}
```

最终成功事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-personal-soft-ip-models-001",
  "event_type": "SEARCH_PERSONAL_SOFT_IP_MODELS",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "personal soft IP models retrieved",
  "payload_json": "{\"count\":3,\"results\":[...]}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `44`。分页中的任一请求失败时，最终事件状态为 `RESULT_STATUS_FAILED`，`payload_json` 为 `{}`。

### 9.34 下载软 IP AEDT 模型

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-download-soft-ip-model-001",
  "type": "DOWNLOAD_SOFT_IP_MODEL",
  "payload_json": "{\"id\":\"4240f1c5-0622-4de1-9786-16003aa1e23a\",\"save_path\":\"D:/soft-ip/C_10mil4350.aedt\",\"freq\":25,\"bandwidth\":10}"
}
```

最终成功事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-download-soft-ip-model-001",
  "event_type": "DOWNLOAD_SOFT_IP_MODEL",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "soft IP model downloaded",
  "payload_json": "{\"save_path\":\"D:/soft-ip/C_10mil4350.aedt\"}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `45`。`PerformAction` 返回成功仅表示任务已受理，最终下载结果通过 `FetchEvent` 获取。

### 9.35 上传 Agent 记录包

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-upload-agent-001",
  "type": "UPLOAD_AGENT",
  "payload_json": "{\"record_path\":\"D:/agent-records/record.zip\",\"record_id\":\"record-001\"}"
}
```

`record_id` 不需要时可从 `payload_json` 中省略。最终成功事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-upload-agent-001",
  "event_type": "UPLOAD_AGENT",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "上传成功",
  "payload_json": "{}"
}
```

失败时 `status` 为 `RESULT_STATUS_FAILED`，`message` 为具体失败原因，`payload_json` 为 `{}`。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `46`。

### 9.36 智能设计统一接口（语义检索并创建工程）

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "design-schematic-topology-001",
  "type": "DESIGN_SCHEMATIC_TOPOLOGY",
  "payload_json": "{\"requirement\":\"1GHz 功放链路，含输入匹配和偏置\"}"
}
```

`requirement` 为必填的自然语言描述；`project_name` 可选，用于指定工程名，省略时由服务端自动生成。指定工程名的请求示例：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "design-schematic-topology-002",
  "type": "DESIGN_SCHEMATIC_TOPOLOGY",
  "payload_json": "{\"requirement\":\"1GHz 功放链路，含输入匹配和偏置\",\"project_name\":\"PA_1GHz\"}"
}
```

不需要 `file_uuid`；服务端自动完成个人库/公共库检索、工程名生成与工程创建。指定的 `project_name` 会按工程名清洗规则处理，同名时追加 `_2`、`_3`；`project_name` 存在但不是字符串时受理阶段直接拒绝。最终成功事件：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "design-schematic-topology-001",
  "event_type": "DESIGN_SCHEMATIC_TOPOLOGY",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "在线链路工程已打开",
  "payload_json": "{\"status\":\"DESIGN_COMPLETED\",\"success\":true,\"project_name\":\"功放链路\",\"project_path\":\"D:/EDI-Workspace/projects/功放链路/功放链路.epp\",\"schematic_id\":\"12345678-1234-4234-8234-123456789abc\",\"component_count\":12,\"net_segment_count\":8}"
}
```

#### 业务状态定义

`payload_json` 内的布尔字段 `success` 与业务 `status`、事件级 `RESULT_STATUS_*` 相互独立：`success` 为 `true` 表示正常结束，`false` 表示非正常结束，取值如下：

| 状态 | `success` | 含义 | 上层处理建议 | 事件级状态 |
|---|---|---|---|---|
| `DESIGN_COMPLETED` | `true` | 已找到满足要求的拓扑，并完成工程创建与导入 | 回复用户「链路拓扑设计完成」 | `RESULT_STATUS_SUCCESS` |
| `NO_SUPPORTED_TOPOLOGY` | `false` | 搜索正常完成，但当前资源库没有满足需求的拓扑 | 回复用户「当前暂不具备该功能链路的设计能力」 | `RESULT_STATUS_FAILED` |
| `PROJECT_CREATE_FAILED` | `false` | 已经匹配到拓扑，但工程创建失败 | 提示工程创建失败，不得误报为无设计能力 | `RESULT_STATUS_FAILED` |
| `SCHEMATIC_IMPORT_FAILED` | `false` | 工程已创建，但拓扑下载或导入失败 | 提示导入失败，并保留错误信息用于排查 | `RESULT_STATUS_FAILED` |
| `DESIGN_FAILED` | `false` | 其他内部异常或不可恢复错误 | 返回通用设计失败，并记录内部错误码 | `RESULT_STATUS_FAILED` |

`success` 与事件级 `RESULT_STATUS_*` 判定一致：仅 `DESIGN_COMPLETED` 为 `RESULT_STATUS_SUCCESS` 且 `success` 为 `true`，其余四种均为 `RESULT_STATUS_FAILED` 且 `success` 为 `false`。

`PROJECT_CREATE_FAILED` 与 `SCHEMATIC_IMPORT_FAILED` 的阶段区分依据「拓扑获取/导入」与「工程落地」两类环节：下载拓扑包、安装随包模型与符号、补齐缺失模型，以及工程打开后加载原理图的校验失败，均归为 `SCHEMATIC_IMPORT_FAILED`；创建工程目录、打开工程、以及因已有在线任务而无法进入创建流程，归为 `PROJECT_CREATE_FAILED`。

需要说明的是，本实现先下载拓扑包再落地工程，因此下载失败时工程目录尚未创建，此时仍按导入环节归类为 `SCHEMATIC_IMPORT_FAILED`，不会误报为创建失败。工程已落地时 payload 会带 `project_path`，便于上层排查。

各失败状态对应的事件级 `status` 均为 `RESULT_STATUS_FAILED`，例如：

```json
{"status":"NO_SUPPORTED_TOPOLOGY","success":false}
```

```json
{"status":"PROJECT_CREATE_FAILED","success":false,"project_name":"功放链路"}
```

```json
{"status":"SCHEMATIC_IMPORT_FAILED","success":false,"project_name":"功放链路","project_path":"D:/EDI-Workspace/projects/功放链路/功放链路.epp"}
```

```json
{"status":"DESIGN_FAILED","success":false}
```

`project_name` 始终为服务端生成或清洗后的最终工程目录名，失败时也会携带。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `47`。原有 4 个接口（`SEARCH_SCHEMATIC_FROM_PUBLIC_LIBRARY`、`SEARCH_SCHEMATIC_FROM_PERSONAL_LIBRARY`、`USE_SCHEMATIC_FROM_LIBRARY_CREATE_PROJECT`、`USE_SCHEMATIC_FROM_LIBRARY_IMPORT`）保持原样可用。

### 9.37 设计并下载公共软 IP 模型

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-download-public-soft-ip-001",
  "type": "DESIGN_SOFT_IP",
  "payload_json": "{\"description\":\"帮我设计一个9阶带通滤波器\",\"save_path\":\"D:/soft-ip/PCB_2jie_HN.aedt\"}"
}
```

上例未提供 `freq` 和 `bandwidth`，服务端将查询插值范围，分别使用频率和带宽范围的中间值。已提供参数时也会先查询范围并校验；插值范围查询失败时，按 `DESIGN_UNSUPPORTED` 返回。最终成功事件示意：

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-download-public-soft-ip-001",
  "event_type": "DESIGN_SOFT_IP",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "软 IP 设计准备完成",
  "payload_json": "{\"status\":\"DESIGN_READY\",\"success\":true,\"save_path\":\"D:/soft-ip/PCB_2jie_HN.aedt\",\"freq\":29.952228525,\"bandwidth\":3.7529592,\"freq_unit\":\"GHz\",\"bandwidth_unit\":\"%\"}"
}
```

无匹配模型时，失败事件的 `payload_json` 为 `{"status":"DESIGN_UNSUPPORTED","success":false,"message":"当前暂不具备该设计需求的软 IP 设计能力"}`。请求参数越界时改用范围中间值继续下载，成功事件的 `payload_json` 返回实际设计参数。其他错误的 `payload_json` 为 `{"status":"DESIGN_PREPARE_FAILED","success":false,"message":"软 IP 设计准备失败"}`。

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `48`。`PerformAction` 成功仅表示任务已受理，最终结果通过 `FetchEvent` 获取。

### 9.38 个人 skill 同步

以下示例仅展示 `PerformAction` 的 `type` 和 `payload_json`，外层仍需提供与其他任务相同的 `client_uuid` 和唯一 `task_id`。

```json
{
  "type": "GET_SKILL_SYNC_CAPABILITIES",
  "payload_json": "{}"
}
```

```json
{
  "type": "UPLOAD_SKILL_SYNC_OBJECTS",
  "payload_json": "{\"objects\":[{\"hash\":\"sha256:<64位小写十六进制>\",\"type\":\"blob\",\"file_path\":\"D:/skill-sync/objects/SKILL.md.bin\"}]}"
}
```

```json
{
  "type": "DOWNLOAD_SKILL_SYNC_OBJECT",
  "payload_json": "{\"hash\":\"sha256:<64位小写十六进制>\",\"save_path\":\"D:/skill-sync/download/SKILL.md\"}"
}
```

```json
{
  "type": "LIST_SKILL_SYNC_REFS",
  "payload_json": "{\"prefix\":\"refs/user/<owner>/HEAD\"}"
}
```

```json
{
  "type": "UPDATE_SKILL_SYNC_REF",
  "payload_json": "{\"name\":\"refs/user/<owner>/HEAD\",\"from\":null,\"to\":\"sha256:<64位小写十六进制>\"}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `49`～`53`。`PerformAction` 仅返回受理结果，最终 REST 转发结果从 `FetchEvent` 读取。

### 9.39 AI 权限校验

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-ai-permission-check-001",
  "type": "AI_ASSISTANT_PERMISSION_CHECK",
  "payload_json": "{\"content\":\"下载所有模型\"}"
}
```

Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `54`。`PerformAction` 成功仅表示任务已受理，最终权限校验响应从 `FetchEvent` 读取。

### 9.40 skill 查询与检查转发

```json
{
  "type": "LIST_SKILL_SYNC_SKILLS",
  "payload_json": "{}"
}
```

```json
{
  "type": "GET_SKILL_SYNC_SKILL",
  "payload_json": "{\"uuid\":\"<skill-uuid>\"}"
}
```

```json
{
  "type": "CHECK_SKILL_SYNC_SKILLS",
  "payload_json": "{}"
}
```

外层请求仍需提供 `client_uuid` 和唯一 `task_id`。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `56`、`57`、`58`。`PerformAction` 只返回受理结果，最终 REST 响应从 `FetchEvent` 读取。

### 9.41 公开 skill 查询与搜索转发

#### 查询公开 skill 列表

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-list-public-skills-001",
  "type": "LIST_PUBLIC_SKILL_SYNC_SKILLS",
  "payload_json": "{\"scope\":\"public\",\"status\":[\"published\"]}"
}
```

- 转发为 `GET /api/v1/sync/public/skills`。
- `scope` 可选，作为同名查询参数转发。
- `status` 可选，可传单个字符串或字符串数组；数组会转换为多个同名 `status` 查询参数。

#### 搜索公开 skill

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-public-skills-001",
  "type": "SEARCH_PUBLIC_SKILL_SYNC_SKILLS",
  "payload_json": "{\"query\":\"eda\",\"page\":1,\"page_size\":10}"
}
```

- 转发为 `POST /api/v1/sync/public/skills/search?page=1&page_size=10`。
- `page` 和 `page_size` 从 `payload_json` 中取出后作为 URL 查询参数，默认值分别为 `1` 和 `10`。
- 除 `page`、`page_size` 外的其余字段原样作为 HTTP JSON 请求体转发。

#### 查询公开 skill 详情

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-get-public-skill-001",
  "type": "GET_PUBLIC_SKILL_SYNC_SKILL",
  "payload_json": "{\"uuid\":\"<skill-uuid>\"}"
}
```

- 转发为 `GET /api/v1/sync/public/skills/<uuid>`。
- `uuid` 从 `payload_json` 读取，并在拼接 URL 前进行百分号编码。

三个任务的 `PerformAction` 成功只表示任务已受理，最终下游 REST JSON 响应会完整写入 `FetchEvent.payload_json`。转发层不根据 HTTP 状态码或响应中的业务码重新判定成败，最终事件状态固定为 `RESULT_STATUS_SUCCESS`。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `59`、`60`、`61`。

### 9.42 知识搜索与详情查询转发

#### 搜索知识

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-search-knowledge-001",
  "type": "SEARCH_KNOWLEDGE",
  "payload_json": "{\"keyword\":\"芯片选型\",\"status\":[\"draft\",\"published\"],\"ordering\":\"-updated_at\",\"page\":1,\"page_size\":10}"
}
```

- 转发为 `POST /api/v1/knowledge/public/knowledges/search?page=1&page_size=10`。
- `page`、`page_size` 转为 URL 查询参数，其余字段原样作为 JSON 请求体。

#### 查询知识详情

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-get-knowledge-detail-001",
  "type": "GET_KNOWLEDGE_DETAIL",
  "payload_json": "{\"knowledge_uuid\":\"8a1b2c3d-4e5f-4678-9abc-def012345678\"}"
}
```

- 转发为 `GET /api/v1/knowledge/public/knowledges/<knowledge_uuid>`。
- `knowledge_uuid` 只用于拼接 URL，不发送 HTTP 请求体。

四个任务的 `PerformAction` 成功只表示任务已受理，最终 REST JSON 响应从 `FetchEvent` 读取。最终事件状态固定为 `RESULT_STATUS_SUCCESS`。Postman 需重新导入最新 `ecserver.proto`，也可使用数值 `62`、`63`、`65`、`66`。

#### RAG 相关度检索

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-rag-search-knowledge-001",
  "type": "RAG_SEARCH_KNOWLEDGE",
  "payload_json": "{\"query\":\"总结一下功分器设计要点\",\"scope\":\"all\",\"top_k\":5,\"threshold\":0.6,\"include_content\":false}"
}
```

- 原样转发为 `POST /api/v1/knowledge/knowledges/rag-search`。

#### 智能检索

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-smart-search-knowledge-001",
  "type": "SMART_SEARCH_KNOWLEDGE",
  "payload_json": "{\"query\":\"功分器设计时隔离电阻怎么选？\",\"scope\":\"all\",\"top_k\":5,\"threshold\":0.6,\"include_content\":false}"
}
```

- 原样转发为 `POST /api/v1/knowledge/knowledges/smart-search`。

## 10. 网表生成链路完整调用示例

建议先调用 `FetchEvent` 建立流式订阅，再调用 `PerformAction` 提交任务。两次调用的 `client_uuid` 必须一致。

### 10.1 PerformAction 请求

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-generate-schematic-001",
  "type": "GENERATE_SCHEMATIC_FROM_NETLIST",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"netlist_path\":\"C:/test/netlist.log\",\"clear_before_import\":true}"
}
```

`clear_before_import` 可省略，默认值为 `false`：为 `true` 时导入前清空 `main` 原理图；为 `false` 时追加到现有原理图。

如果 Postman 未识别最新枚举，请重新导入 `ecserver.proto`，也可以临时将 `type` 填为数值 `13`。

### 10.2 FetchEvent 运行事件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-generate-schematic-001",
  "event_type": "GENERATE_SCHEMATIC_FROM_NETLIST",
  "status": "RESULT_STATUS_RUNNING",
  "message": "task accepted",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"netlist_path\":\"C:/test/netlist.log\",\"clear_before_import\":true}"
}
```

### 10.3 FetchEvent 成功事件

```json
{
  "client_uuid": "postman-test-client-001",
  "task_id": "postman-generate-schematic-001",
  "event_type": "GENERATE_SCHEMATIC_FROM_NETLIST",
  "status": "RESULT_STATUS_SUCCESS",
  "message": "schematic import finished",
  "payload_json": "{\"project_path\":\"C:/test/project.epp\",\"netlist_path\":\"C:/test/netlist.log\",\"schematic_path\":\"C:/test/schematics/main/schematic.ep\",\"clear_before_import\":true,\"symbols_added\":10,\"nets_added\":8,\"lines_added\":12,\"net_points_added\":4}"
}
```

字段说明：

- `schematic_path`：生成并保存后的 `main/schematic.ep` 文件绝对路径。
- `symbols_added`：本次新增的器件数量。
- `nets_added`：本次新增的网段数量。
- `lines_added`：本次新增的连接线数量。
- `net_points_added`：本次新增的网络连接点数量。

服务端固定操作工程中的 `main` 原理图，调用程序目录下的 `schematic_drawing_tool_edi/schematic_drawing_tool.exe` 解析网表，成功后自动保存工程。如果工程、`main` 原理图、网表文件、绘图工具或配置文件不可用，最终事件状态为 `RESULT_STATUS_FAILED`，原因通过 `message` 返回。
## 10.1 拟合模型与参数化模型建模

事件类型为 `MODELING`，编号 `70`，操作名为 `modeling`。仍通过 `PerformAction` 提交、`FetchEvent` 获取结果。MCP 客户端需要更新协议并注册对应工具；本接口不依赖建模窗口，不弹出消息框。

当前仅开放 `model_type="fitting"`（拟合模型，含理想放大器/理想混频器子类）和 `model_type="parametric"`（参数化模型）。不开放反演、天线、链路模型及在线上传发布。多功能芯片、天线单元和链路总类不属于本拟合入口。

`payload_json.action` 支持：

| action | 说明 |
| --- | --- |
| `capabilities` | 查询可用操作、模型类型和分类清单；可选 `symbol_uuid`，返回图标引脚的 `index`、`uuid`、`name` |
| `get` | 按指定模型总类、子类查询可提交到 `run.parameters` 的属性模板，不创建模型、不启动拟合 |
| `input_spec` | 读取独立建模输入规范，按总类和子类返回数据文件项、变量限制及 `modeling_config` 模板，不包含模型指标属性 |
| `run` | 一次提交模型信息、参数和数据，完成生成并保存到本地库 |
| `status` | 使用 `job_id` 查询任务状态、最近日志和引擎提供的进度/误差 |
| `cancel` | 使用 `job_id` 请求停止拟合进程；原建模任务最终返回失败事件，业务状态为 `cancelled` |

所有操作均需使用同一 `client_uuid`。`run` 的 `job_id` 等于该请求的 `task_id`，建议使用 UUID；查询和取消请求必须使用新的 `task_id`，并在载荷内填写原 `job_id`。只允许查询和取消当前客户端的任务。任务记录仅在软件当前运行期间保留，最多保留 128 条，优先淘汰已结束记录。

`capabilities` 仅返回 `actions`、`model_types`、`general_types`、`sub_types`、`excluded_fitting_categories`，以及指定 `symbol_uuid` 时的 `symbol_pins`。不再返回整份 `parameter_schema`，也不读取模型参数配置文件。旧客户端如需属性和默认图标，应改为按分类调用 `get`；建模数据要求及 JSON 模板使用 `input_spec` 查询。

### 查询建模输入规范（input_spec）

```json
{"action":"input_spec","general_type":29,"sub_type":62}
```

总类、子类均必须是有效的整数 ID；`model_type` 可省略，999 总类推断为参数化，其余为拟合；传入时必须与分类一致。查询不依赖当前建模窗口，不需要模型名称、库路径、图标或任务 ID。

服务端每次读取 `AppHelper::configDir()/modeling_input_spec.json`（规范版本 2），按 `categories[总类ID]` 和其中的 `subtypes[子类ID]` 精确查找。每个总类显式声明 `data_keys`、完整 `templates` 和注意事项；没有 `override` 的已登记子类继承该总类，有 `override` 时按字段整体替换，不递归合并数组或模板。不存在通用默认分类回退；查询会核对规范中的数据项与界面使用的 `model_param_config.json` 总类 `param_type`、建模模式一致，新增分类必须显式维护规范。理想和参数化模型不返回拟合数据。模型指标及默认图标通过 `get` 查询，此接口不返回 `min_freq` 等指标。`108/88` 与现有界面一致，使用总类“有源滤波器”配置，不自动启用独立的“有源滤波器(带噪声)”配置。

最终事件返回 `spec_version`、分类名称/ID、`profile_id`、`definition_source`、`requires_modeling_config`、`available_data`、`modeling_config_templates`、`instructions`、`run_fields`、`engine_fields`、`variables`、`constraints`、`notes`、`outputs`、`evidence`。`definition_source` 指出使用的总类定义或子类覆盖路径。`available_data[].key` 是原生数据键，例如 `S-Param`、`NF`；`configured`、`required_by_api` 均为 true，表示每个批次必须提供该配置数据。`file_format` 为 `snp` 或 `csv`；`template_modes` 和 `templates_by_mode` 指出使用该项的具体模板及数据块结构。模板中的占位文件路径必须替换，配置必需的数据块不得删除。分类/子类未登记、模板与声明或配置数据项不一致、`Type` 与界面流程不一致、分类不支持或规范文件缺失/损坏时返回失败，不写库或创建建模任务。

部署时需要将仓库的 `config/modeling_input_spec.json` 放入软件配置目录；现有 `setup_env_release.bat` 会复制整个 config 目录，无需增加独立复制规则。S 参数必须是 Touchstone `.sNp`（如 `.s2p`），其余拟合数据必须是 `.csv`，扩展名不区分大小写。接口检查文件存在且非空，但不猜测 CSV 列名、列顺序或物理单位，不能将扩展名校验视作完整内容校验。

### 查询模型属性（get）

先查询目标分类，再根据返回模板填写 `Value`、选择 `Unit`，最后调用 `run`：

```json
{
  "action": "get",
  "model_type": "fitting",
  "general_type": 6,
  "sub_type": 55
}
```

- 拟合模型必须传整数 `general_type`、`sub_type`，编号可从 `capabilities` 获取。查询与建模使用相同的总类、子类配对，不支持的分类返回失败。
- 成功事件返回 `model_type`、`general_type`、`sub_type`、`general_name`、`sub_name`、`is_ideal_model`、`default_symbol_uuid`、`custom_parameters_allowed`、`parameters`。
- `default_symbol_uuid` 从 `model_param_config.json` 读取：当前子类的默认图标优先于总类默认图标，与界面一致。可将其作为 `run.symbol_uuid`；拟合省略该字段时服务端也按同样规则选择。参数化或配置无默认图标时返回空字符串，需要外部指定已有图标。
- `parameters` 的键是创建模型时使用的属性 ID，例如 `min_freq`、`max_freq`。每项包含 `Name`（显示名称）、`Value`（待填写值或内置默认值）、`Unit`（默认单位）、`OptionalUnits`（单位选项）；理想器件还包含 `Description`（参数说明）。模板中的 `Name`、`OptionalUnits`、`Description` 仅作说明，`run` 读取 `Value`、`Unit`。
- 普通拟合按配置展开父类公共属性和当前子类属性，与配置界面一致；`Value` 初始为空，调用 `run` 前应填写或删除不需要的项，不能原样提交普通参数的空值。单位优先使用 GHz，否则使用配置中的第一个单位。
- 理想放大器、理想混频器返回内置仿真参数及默认值，`custom_parameters_allowed=false`；该模板不包含父类指标属性，因为当前对外 `run.parameters` 仅接收这些理想器件的内置仿真参数。
- 参数化模型使用 `{"action":"get","model_type":"parametric"}` 查询，返回固定分类 `999/1`、空 `parameters` 和 `custom_parameters_allowed=true`，由调用方自定义参数名、值和单位。普通拟合也保留已有的自定义参数支持。
- 查询不依赖当前打开的建模 tab，不需要 `library_path`、模型名称、版本、图标 UUID 或 `job_id`；不写入文件、不创建建模任务。最终结果仍从 `FetchEvent` 获取。

返回的 `parameters` 中，工作频率属性示例（其余属性以实际分类为准）：

```json
{
  "min_freq": {"Name":"最小工作频率","Value":"","Unit":"GHz","OptionalUnits":["MHz","GHz","THz","Hz","KHz"]},
  "max_freq": {"Name":"最大工作频率","Value":"","Unit":"GHz","OptionalUnits":["MHz","GHz","THz","Hz","KHz"]}
}
```

### 参数化模型示例

以下内容为 `payload_json` 解码后的 JSON 对象：

```json
{
  "action": "run",
  "model_type": "parametric",
  "library_path": "D:/workspace/data/libraries/local/Test.lib",
  "name": "ParametricLine",
  "version": "1.0.0",
  "symbol_uuid": "填写当前工作区中已有图标的UUID",
  "parameters": {
    "LayoutType": {"Value": "Straight", "Unit": ""},
    "W": {"Value": "1", "Unit": "mm"},
    "L": {"Value": "5", "Unit": "mm"}
  }
}
```

`library_path` 必须指向已有本地库目录，接口不会创建或覆盖库。同名且同版本的模型禁止再次创建。`parameters` 中每个参数必须包含 `Value`，可附带 `Unit`；参数名只能含字母、数字和下划线，不能以数字开头。支持字符串表达式、有限数值及布尔值。普通参数化模型不允许空值，内置理想模型的可选参数允许留空。

可选 `snp_networks` 指定 SNP 子网络，节点依次对应文件端口；节点值为图标引脚 UUID、`0`（地）或 `internal:节点名`。可通过 `capabilities` 查询图标引脚。所有外部引脚必须被覆盖，映射无效则不入库。

```json
{
  "snp_networks": [
    {"id": "Net1", "file": "D:/input/line.s2p", "nodes": ["第1引脚UUID", "第2引脚UUID"]}
  ]
}
```

### 拟合模型示例

```json
{
  "action": "run",
  "model_type": "fitting",
  "library_path": "D:/workspace/data/libraries/local/Test.lib",
  "name": "FitAmplifierNew",
  "version": "1.0.0",
  "general_type": 29,
  "sub_type": 62,
  "symbol_uuid": "填写当前工作区中已有两引脚图标的UUID",
  "parameters": {
    "min_freq": {"Value": "1", "Unit": "GHz"},
    "max_freq": {"Value": "10", "Unit": "GHz"}
  },
  "modeling_config": {
    "Type": "nonlinear",
    "Algorithm": {"name": "IAPEO", "pop-size": 5, "max-iter": 10, "num-process": 1},
    "Datas": [
      {
        "ID": "product0",
        "productName": "批次1",
        "S-Param": ["D:/input/amp25.s2p"],
        "P1dB": ["D:/input/p1_25.csv"],
        "NF": ["D:/input/nf25.csv"],
        "Temp": [25],
        "Bits": [],
        "Power": []
      }
    ]
  },
  "timeout_seconds": 3600
}
```

`general_type`、`sub_type` 是配置中的整数编号。未传 `symbol_uuid` 时优先使用子类配置的默认图标，再使用总类默认图标；可先用 `get.default_symbol_uuid` 确认。`modeling_config` 使用现有 `create_model.exe --arguments_json` 的原生结构，不是 UI 的 `_model_self.json` 格式；批次、温度、功率、位态及变量组合由调用方在 `Datas` 中显式展开，接口不猜测文件名，也不负责解析 ZIP。

普通拟合每个 `Datas` 批次必须提供总类 `param_type` 配置的全部非空数据文件列表。例如低噪声放大器必须提供 `S-Param`、`P1dB`、`NF`，功率放大器必须提供 `S-Param`、`Psat`，混频器必须提供 `S-Param`、`MixerData`。文件必须是服务端可读、存在且非空的绝对路径；`S-Param` 为 `.sNp`，其余均为 `.csv`。普通数据块文件数必须与同批次 S 参数一致，变量数组为空或与所属文件数一致；总类 44 使用独立的 `S-Param.Files`、`IMT.Files` 及各自变量，不要求这两个文件列表数量相同。模式与界面一致：29/30/31/46/107 支持 linear/nonlinear；28/43/44 使用各自固定流程；其余支持的普通拟合分类只允许 linear。理想和参数化模型无需拟合文件。

总类 `28`、`43`、`44` 分别使用现有 `mixer`、`LargeSignalAmplifier`、`MixerIMT` 流程，其余使用 `linear` 或 `nonlinear`。接口强制填写当前软件配置的 ADS 和编译工具路径，不接受网表反演入口。`timeout_seconds` 为 1 至 86400，默认 3600。

理想放大器及理想混频器的请求也使用 `model_type="fitting"` 和对应分类编号，但不传 `modeling_config`，直接填写内置模型参数；无需启动拟合进程。

### 状态、结果与限制

```json
{"action": "status", "job_id": "原run请求的task_id"}
```

成功结果包括 `job_id`、`state="success"`、`component_uuid`、`component_path`、`model_json`、`progress=100` 及 `log`。失败原因通过事件的 `message` 返回；取消或超时不会发布半成品模型。`run` 的最终事件只在生成产物校验并保存完成后返回，不能仅凭初始 `task accepted` 判断成功。

拟合过程支持 `#progress` 和 `#fitness` 输出。日志最多保留最近 64 KiB，成功时保存为模型包的 `dep/modeling.log`。拟合前的原始数据保存到 `dep/data/bef`，引擎在 `simulation/data/<模型名>` 输出的拟合后数据复制到 `dep/data/aft`，两者保持文件名对应，供建模前后曲线对比使用。模型 JSON 和 SNP 依赖一并保存到模型包内，成功后触发库扫描。参数化和理想模型不要求 `.ds`；普通拟合要求有效 JSON、非空 `.ds` 和拟合后对比数据，交调表混频器还要求 `.imt`。对比产物缺失时返回失败，不发布缺少对比数据的模型包。

现有拟合引擎的输出目录是共享的，因此 MCP 拟合任务串行执行；已有同名仿真产物时拒绝覆盖，请改用新名称。调用期间也应避免从 UI 同时对同名模型建模。参数化任务无此引擎进程依赖。

## 11. 注意事项

- `client_uuid`、`task_id`、`type` 必须填写。
- `payload_json` 必须是合法 JSON 对象字符串。
- 涉及工程的任务中，`project_path` 必须指向已存在的 `.epp` 文件。
- `CREATE_SIMULATION_COMPONENT` 只接收 `project_path` 和非空 `component_type`，按工厂默认参数创建器件；携带 `parameters` 会被拒绝。
- `UPDATE_SIMULATION_COMPONENT` 必须提供器件 `instance_name` 和非空 `parameters`；任意普通器件均可更新已有参数，只有 `HarmonicBalance`、`XDB`、`P_nToneG`、`P_nTone` 和 `Var` 支持按各自规则新增参数或变量；Sweep 引用参数必须通过对应校验。
- `UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM`（编号 `64`）必须提供非空 `components` 数组；按实例 `uuid` 或 `instance_name` 定位，位置、角度和镜像字段均为绝对目标状态。任一项校验失败时整批不修改；存在实际改动时形成一个撤销操作并保存，保存失败时回滚。客户端需使用包含新枚举的协议文件。
- `DELETE_SIMULATION_COMPONENT` 和 `SET_COMPONENT_ACTIVE_STATE` 使用 `instance_name` 精确定位器件。
- 器件创建、参数更新、删除或状态设置成功后会立即保存工程；保存失败时回滚本次操作。
- `REPLACE_PORT_COMPONENT` 只能在 `TermG` 和 `P_nToneG` 之间替换；目标器件和新器件都必须只有一个外部引脚，替换会保留原连线关系。
- `ATTACH_OUT_COMPONENT` 必须提供 `target_instance_name`；多引脚器件还必须提供从 `0` 开始的 `pin_index`，未提供时目标必须是单引脚器件；成功后返回实际创建的 `out_instance_name`。
- `GENERATE_SCHEMATIC_FROM_NETLIST` 必须提供已存在的工程文件和网表文件，固定操作 `main` 原理图。
- `clear_before_import=true` 会在导入前清空 `main` 原理图，调用方应确认原内容允许删除。
- `MODEL_REPLACE` 必须提供已存在的 `.csv` 文件路径。
- `CAPTURE_SCHEMATIC` 必须提供图片输出路径。
- `CLOSE_PROJECT` 使用 `project_path` 和 `need_save` 关闭工程。
- 同一客户端会话内，提交任务和拉取事件应使用同一个 `client_uuid`。
- `SIMULATE_NETLIST` 的 `netlist_path` 必须是已存在的文件。
- `SIMULATE_NETLIST` 的 `task_id` 只能包含英文字母、数字、下划线、点和连字符，且不能是 `.` 或 `..`。
- `simulation/<task_id>` 已存在时任务会失败；每次调用应使用新的 `task_id`。
- 独立的 `LOG_EVENT` 暂未支持；仿真器日志通过最终事件的 `ads_output` 返回。
