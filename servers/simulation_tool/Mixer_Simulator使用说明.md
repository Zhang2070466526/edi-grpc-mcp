# 混频链路仿真工具（mixer_simulation.exe）

输入一个已选型的 EDI 工程（`.epp`）和参数表 JSON，程序自动完成：取网表/器件库 → 寻路 → 频率规划 → 工况矩阵 → 改网表 → 跑 EDI gRPC → 解析 RAW → 派生指标。stdout 输出一行 `response.json`，方便上层程序调用。

支持上下变频、多通道、多级寻路；频率规划按混频器模式、滤波器和 `output_bw_ghz` 推导频率分支。

## 前置条件

- Windows。exe **带 requireAdministrator 清单**：2026-10-30 复核二进制内命中 `requireAdministrator`，非提权进程调用直接返回 `[WinError 740] 请求的操作需要提升`（Windows 不会弹 UAC 让用户确认）。调用方必须在**已提权会话**中运行；只有 `--help` 这类不启动子进程的场景才不受影响。
- EDI 已启动并监听 `127.0.0.1:50055`（程序固定连这个地址）。
- 网表 `netlist.log` 与器件库 `component.json` 固定从 `.epp` 同目录读取，工程须是标准导出布局：

```text
<epp目录>\xxx.epp
<epp目录>\netlist.log
<epp目录>\component.json
```

- turbocharts 默认 `C:\Program Files (x86)\EDI\turbocharts_app.exe`，装在别处用 `--turbocharts-exe` 覆盖。

`component.json` 是 EDI 工程目录里的器件库，不是参数表字段；缺它会直接失败。

## 命令行

```text
mixer_simulation.exe --project <参数表json路径> --out <结果目录> [--workers n] [--turbocharts-exe <路径>]
```

| 选项 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--project` | 是 | - | 参数表 JSON 路径 |
| `--out` | 是 | - | 结果目录；建议每次用新目录 |
| `--workers` | 否 | 10 | 并发进程数；EDI 不稳定时降到 5 |
| `--turbocharts-exe` | 否 | 自动探测 | turbocharts 可执行文件路径 |

退出码与输出：

| 退出码 | 场景 | stdout | `<out>\error.json` |
| --- | --- | --- | --- |
| `0` | 成功 | **单行** JSON（内容与 `response.json` 等价，格式不同） | — |
| `2` | 参数/工程预检失败、或仿真失败 | 同一份失败 JSON：`{"status":"failed","errors":[{location,reason}]}` | 写入（UTF-8） |
| `1` | `--project` 指定的参数表文件读不了（不存在/无权限） | PyInstaller 未捕获异常 traceback（**不是 JSON**） | **不写** |

⚠️ **编码**：`stdout` 是 **GBK（cp936）**，`error.json` / `response.json` 是 **UTF-8**。用 UTF-8 解 stdout 会在中文处抛 `UnicodeDecodeError`，按下例做「先 UTF-8 再回退 cp936」。

推荐用 Python subprocess 参数列表、`shell=False` 调用，不拼 shell；成功时 `stdout` 是**单行** JSON、失败时是**缩进多行** JSON，两种都能直接 `json.loads`：

```python
import json, subprocess

cmd = [r"<mixer_simulation.exe路径>", "--project", r"<参数表json路径>", "--out", r"<结果目录>", "--workers", "10"]
r = subprocess.run(cmd, capture_output=True, shell=False)          # 注意：不要 text=True
try:
    out = r.stdout.decode("utf-8")
except UnicodeDecodeError:
    out = r.stdout.decode("cp936", errors="replace")               # stdout 实际是 GBK
payload = json.loads(out)                                          # 失败时也是 JSON（exit 2）
```

## 参数表（--project JSON）

### 工程级

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 工程名 |
| `epp` | 是 | `.epp` 绝对路径 |
| `links` | 是 | 链路数组，至少一条 |

### 链路级

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `in_port` | 是 | RF 输入端口号 |
| `out_port` | 是 | IF 输出端口号（必须连到具名网络，如 `Out1`） |
| `input_freq_ghz` | 是 | 输入频率范围 `[start, stop, step]`（GHz，`start<=stop`、`step>0`） |
| `input_power_dbm` | 是 | 默认输入功率（dBm） |
| `lo` | 是 | 按信号路径混频器顺序排列的本振数组 |
| `orders` | 是 | 链路级 HB 阶数（全部 HB 指标共用），见下 |
| `switch_bits` | 否 | 当前链路使用的全部开关及 Bits；无开关可省略 |
| `attenuator_bits` | 否 | 当前链路使用的全部衰减器挡位 |
| `indicators` | 是 | 指标数组；受害链路可为空数组 |

`switch_bits[]` / `attenuator_bits[]`：`instance`（器件实例名）+ `bits`（只含 `0/1` 的 Bits 字符串）。衰减器 Bits 只覆盖网表控制值、不参与寻路；衰减器实例不能与 `switch_bits` 中的实例重复。

⚠️ **省略 `switch_bits` = 工具自动把路径上的开关置为导通**（不是「沿用网表里的 `Bits=` 值」）。2026-10-30 实测同一工程：不给 `switch_bits` 与显式 `bits="1"` 结果完全一致（变频增益 25.19/27.29 dB），而显式 `bits="0"` 得到 −10.39/−6.44 dB（隔离）。所以要测隔离/关断状态必须显式写 `bits`。

⚠️ **2026-11-10 实测：省略 `switch_bits` ≡ 沿用网表的 `Bits=`，不是自动导通**。`NC16103C_3040`（`component.json` type=`SP1T`、网表 `Bits="0"`）四组对照（峰值口径，Pin −30 dBm）：

| `WID330370_C022`(限幅器) | `NC16103C_30402`(SP1T) | 增益 |
| --- | --- | --- |
| 0 | 0 | −3.3 ~ +0.1 dB |
| 0 | 1 | **32.1 ~ 33.9 dB** |
| 1 | 0 | −3.3 ~ +0.1 dB |
| 1 | 1 | **32.1 ~ 33.9 dB** |

两点结论：① 该链路通断只由 `SP1T` 决定（两态，无中间态）；限幅器的 `Bits` 不影响增益。② **省略 `switch_bits` 得到的 0 dB 就是网表里的 `Bits="0"`**。**链路含开关时请显式写 `switch_bits`**。

### lo

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `instance` | 是 | 混频器网表实例名（如 `MIX1`） |
| `freq_ghz` | 是 | 本振频率范围 `[min,max]`；`sweep_mode=fixed` 时 `min==max` |
| `power_dbm` | 是 | 本振功率（dBm） |
| `direction` | 是 | `up`（上变频）或 `down`（下变频） |
| `mode` | 是 | 下变频 `low`(IF=RF−LO)/`high`(IF=LO−RF)；上变频 `sum`(RF=IF+LO)/`difference`(RF=LO−IF) |
| `sweep_mode` | 是 | `fixed`（固定本振）或 `tracking`（跟踪扫频） |
| `output_bw_ghz` | 否 | 末级输出中频带宽；仅末级可给，用于单通道线性动态范围 |
| `switch_bits` | 否 | LO 链路多掷开关状态 |

### orders（链路级）

单级混频写 `{"FREQ":5,"LO":5}`；多级混频必须逐个本振写 `{"FREQ":5,"LO1":5,"LO2":5}`（本振名由 exe 从网表 LO 源推出）。只写 `FREQ/LO` 在双混频工程上会被 exe 退回 `缺少 HB 基频 ['LO2','LO1'] 的阶数`；包装层提前拦成 `ORDERS_MISSING_LO` 并给出正确写法。指标对象不再单独写 `orders`。

### indicators（14 个）

每个指标固定有 `name`，其它字段按指标类型填。

指标名先做**归一化**（去空白 + 忽略大小写）：`输入P1dB`、`PSAT`、`输入 P1dB ` 都会自动纠正成标准名并写回参数表；归一化后仍对不上 14 项才报 `UNKNOWN_INDICATOR`（始终带 `valid_indicators`；有相近名时再附带 `did_you_mean`）。仍建议直接写标准名。

⚠️ 指标级字段**逐指标校验**：字段只写在指标对象里（新版已无 `defaults` 可继承）；`orders` 已上移到链路级，指标对象不再单独写。

| 指标 | 字段 |
| --- | --- |
| 变频增益 | 无 |
| 增益平坦度 | 无（读取同链路变频增益结果） |
| 镜像抑制 | 无（每个下变频级生成主信号和镜像信号工况） |
| 本振泄漏 | 无（逐级输出 LO 分量相对 IF 主载波的 dBc） |
| 输入 P1dB | `input_freq_ghz`（标量 GHz）、`input_power_sweep_dbm`（`{start,stop,step}` dBm） |
| 输出 P1dB | 同输入 P1dB；RAW 复用输入 P1dB 的 |
| Psat | 同输入 P1dB；RAW 复用输入 P1dB 的；功率范围须覆盖饱和平台区 |
| 噪声 | 无（可选 `output_sideband`，默认 DSB；噪声仿真把混频器替换为理想混频器 ConvGain=−7 dB / NF=7 dB） |
| 带内杂散 | `output_freq_ghz`（最终输出频带 `[min,max]`） |
| 带内杂散抑制 | 无（读取同链路带内杂散结果；频带内无有效杂散时为 `incomplete`，属有效状态） |
| 带外杂散 | `output_freq_ghz`（最终输出频带 `[min,max]`，同时划定带外范围） |
| 带外杂散抑制 | 无（读取同链路带外杂散结果） |
| 通道间隔离度 | `victim`（受害链路对象，见下） |
| 单通道线性动态范围 | `snr_min_db`（依赖同链路 输入 P1dB + 噪声 + 末级 `lo[-1].output_bw_ghz>0`） |

扫参字段统一为 `{start, stop, step}`；频率类是 GHz，功率类 `input_power_sweep_dbm` 是 dBm。

指标级 `input_freq_ghz` 是**标量单值**（GHz，如 `34.5`）；`input_power_sweep_dbm` 是 `{start, stop, step}`（dBm）。传错形状会报 `必须是有效扫参对象` / `必须位于链路输入频率范围内`。

⚠️ **`输出 P1dB` / `Psat` 与 `输入 P1dB` 各自都要写全** `input_freq_ghz` + `input_power_sweep_dbm`（2026-11-10 实测：只补 `input_power_sweep_dbm` 仍报 `缺少必填字段`）。

### victim（通道间隔离度）

受害链路对象，无需出现在项目 `links[]`：

```json
{
  "in_port": 2,
  "out_port": 7,
  "switch_bits": [{"instance": "SW2", "bits": "10"}],
  "attenuator_bits": [{"instance": "ATT2", "bits": "000000"}],
  "lo": [{"instance": "MIX1", "switch_bits": []}]
}
```

规则：源、受害链路混频级数必须相同，且每一级对应混频器的外部 LO 端口必须相同；不能只判断 LO 端口集合存在交集。受害输入端口用 −200 dBm 端接。若所有输入端最终汇合到同一输出节点、没有独立受害输出，不适合配置通道间隔离度。

### 示例

```json
{
  "name": "68",
  "epp": "D:/project/reference/.../68-.../xxx.epp",
  "links": [
    {
      "in_port": 1,
      "out_port": 2,
      "input_freq_ghz": [33, 37, 0.04],
      "input_power_dbm": -30,
      "orders": {"FREQ": 5, "LO": 5},
      "lo": [
        {"instance": "MIX1", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
         "direction": "down", "mode": "low", "sweep_mode": "tracking", "output_bw_ghz": 0.4}
      ],
      "switch_bits": [{"instance": "NC16103C_30401", "bits": "1"}],
      "indicators": [
        {"name": "变频增益"},
        {"name": "输入 P1dB", "input_freq_ghz": 35, "input_power_sweep_dbm": {"start": -40, "stop": -10, "step": 2}},
        {"name": "镜像抑制"},
        {"name": "噪声"}
      ]
    }
  ]
}
```

### 工况口径

- 镜像抑制：主信号和镜频各一个扫频工况；单级下变频镜频读 `(−1,+1)`。
- 带外杂散：只生成一条输入 RF 扫频，扫 `FREQ`，LO 跟踪。
- 带内杂散：LO 固定，按 `m·RF + n·LO = IF` 枚举落点，每个落点一个单点工况。
- 噪声：默认 DSB，一个 `noisefreq` 扫频网表；填 SSB 才按每个 `noisefreq` 点拆成单点工况。
- 单通道线性动态范围：积分带宽取末级 `output_range` 宽度。

## 返回 JSON

新版 exe 的 stdout 只是**一行摘要** `{status, condition_count, runs}`（GBK 编码）；全量结果在 `<out>/response.json`（UTF-8 缩进多行）。命令级失败（参数/工程预检）才写 `<out>/error.json`。

`response.json` 主要字段：

```json
{
  "status": "ok",
  "output_dir": "C:/.../out",
  "condition_count": 12,
  "results": [
    {"status": "ok", "condition_id": "0:变频增益:0", "link_index": 0, "indicator": "变频增益",
     "output_node": "Out1", "postprocess": {},
     "netlist_path": "runs/.../netlist.log", "ads_log_path": "runs/.../ads_output.log",
     "raw_path": "runs/.../history/result.raw"}
  ],
  "indicators": [
    {"link_index": 0, "indicator": "变频增益", "status": "ok", "unit": "dB", "value": 25.19}
  ]
}
```

- `status`：整批状态，只可能是 `ok` 或 `failed`（`results[]` 有失败、或至少一个 `indicators[]` 为 `incomplete/failed` 即 failed）。
- `results[]`：每个仿真工况一条；失败时带 `failure:{stage: assembly|simulation|postprocess, code, reason}`。`status=ok` 只表示该工况完成仿真并进入后处理，数值是否可用还要看 `postprocess.status` 或对应的 `indicators[]`。
- `indicators[]`：指标级汇总（`link_index` + `indicator` + `status` + `unit` + `value`）；`status` 有 `ok`/`failed`/`incomplete`。
- `error.json`：仅命令级失败时存在，`errors[]` 每项 `{location, reason}`。
- **MCP 工具返回**再包一层信封：`success` / `out_dir` / `status` / `condition_count` / `indicators[]`（exe 的 `indicators` 原样透传）/ `failures[]`（包装层从 `results[]` 提取的失败工况，口径 `{id, indicator, error}`）/ `artifacts[]`（图片、RAW、json 的绝对路径清单，多文件时只列前 60 个）。MCP 侧参数名为 `project` / `out_dir` / `workers` / `turbocharts_exe` / `timeout_seconds`（默认 1800，上限 3600）。

指标细节按顺序读：`response.json` → `indicators[]`（定位失败的指标）→ `results[]`（找对应工况）→ `runs/<condition>/run.json` → `ads_output.log` → `netlist.log` → `history/result.raw`。

### 失败响应（退出码 2）

- **命令级失败**（参数/工程预检，如缺 component.json）：写 `<out>\error.json`（UTF-8），`errors[]` 每项 `{location, reason}`：

```json
{
  "status": "failed",
  "errors": [
    {"location": "project.epp", "reason": "未找到器件库，期望 C:\\...\\11\\component.json"}
  ]
}
```

- **仿真级失败**：`response.json` 里 `status=failed`，`results[]` 里对应工况带 `failure:{stage, code, reason}`。
- `errors[]` 只给定位与原因，完整 ADS 日志不落盘。
- MCP 包装层会把 `errors[]` 拼成 `字段: 原因` 放进 `message`、把 `results[]` 里的失败工况提取成 `failures[]`（`{id, indicator, error}`）一并返回 —— 不用再翻 `<out>/error.json` / `response.json` 才知道该改哪个字段。
- 包装层的**参数表预检**（结构 / 必填字段 / 指标名 / victim）一次收集**全部**问题：顶层 `error_code`、`message` 取第一条，另带 `error_count` 与 `all_errors[]`（每项含 `error_code`、`message`、`location` 或 `missing_field`）。改一轮就能全过，不必逐个试。

## 产物清单

每次运行落在 `--out` 指定目录：

```text
<out>/
├─ response.json
├─ condition_matrix.json
├─ error.json                       # 仅命令级失败时存在
└─ runs/
   ├─ index.json
   └─ <condition>/
      ├─ netlist.log
      ├─ ads_output.log
      ├─ run.json
      └─ history/result.raw
```

- `response.json`：整批状态、工况结果 `results[]`、指标汇总 `indicators[]`。
- `condition_matrix.json`：实际生成的工况（指标 / 端口 / 频率 / 功率 / HB 阶数 / 开关 Bits），结果与预期不符时先核对这里的工作点。
- `error.json`：仅命令级失败（参数/工程预检）时存在。
- `runs/index.json`：按工况 ID 定位目录。
- `runs/<condition>/run.json`：该工况完整状态和指标计算；`ads_output.log`：hpeesofsim 原始日志；`netlist.log`：本工况提交给 EDI 的网表；`history/result.raw`：MDS 仿真数据。
- 不生成 PDF/DOCX 报告。

## 注意事项

- 多链路工程的指标汇总按 `link_index` 区分；分链路/分频点数值读 `runs/<condition>/run.json` 的 `postprocess`。
- 复跑同一个 `out_dir` 时，包装层会先清掉上一轮的 `response.json` / `error.json` / `condition_matrix.json` / `runs`（目录里其它文件不动），避免旧结果混进本次 `artifacts`。
- 程序不接受 `--netlist`、`--components`；固定从 `epp` 同目录取网表和器件库。
- `component.json` 缺失会直接失败，它是器件库不是参数表字段。
- 扫频步长越大图越稀；要看连续轨迹就把 `input_freq_ghz` 的 step 调小。
- `--workers` 过高可能压垮 EDI/ADS；偶发失败先降到 5。
- 多级链路：寻路和频率规划支持；噪声和镜频的逐级反算目前按单级实现。
- 原始 project、netlist、component 文件不会被修改。

## 已知问题（exe 侧待修）

以下为 2026-11-10 实测到的 exe 行为缺陷，包装层暂时无法修正，按「规避」列使用：

| # | 现象 | 实测证据 | 规避 |
| --- | --- | --- | --- |
| 1 | **`out_port` 不是 2 时，该链路全部指标取数错节点**（仿真本身是对的，错在从 RAW 取错变量） | 双通道工程 `in_port=3` / `out_port=4`、**显式 `switch_bits` 置导通**（`NC16103C_30402` 为 `SP1T`、`bits="1"`）：`变频增益` 仍报 **−144 dB**，而同一份 `result.raw` 按 IF=3.9 GHz 取 `Out2` 分量为 **正功率量级（−3 ~ +4 dBm，对应 27~34 dB 增益）**，`Out1` 只有 −174~−151 dBm（两者都远高于 −144 dB；绝对电平口径见下方矩阵说明）；exe 自带 figs 的曲线标签仍写 `dBm(Out1)` | 多通道工程目前只信首通道（`out_port=2`）的指标；其余通道用 `turbocharts_convert` 导 RAW 的 `dBm_Out2` 自行核算。**首通道不受影响**（ch1 `镜像抑制` 同工况 RAW：主 IF −4.8~−2.7 dBm、镜 IF −52.9~−45.1 dBm，与报出的 41.40 dB 自洽） |
| 2 | **`输入 P1dB` 的参考增益依赖请求组合** | 同一份 RAW：请求里同时带 `变频增益` 时得 **−19.38 dBm**；只请求 `输入 P1dB`（或连同 `输出 P1dB`/`Psat`）时得 **−33.81 dBm**。本条链前端有限幅器，模型在 Pin≈−33.5 dBm 处有 5 dB 台阶，被 exe 当成压缩点 | 把 `变频增益` 与 `输入 P1dB` 放在同一次请求里，**取 −19.4 dBm 那个值** |

> ⚠️ **别把两种现象混为一谈**：① **省略 `switch_bits`** 时该链路 IF 只有 −30 dBm（≈0 dB 增益，开关没导通，见「链路级」节补充）；② **显式置导通后**才 33 dB、但指标仍报 −144 dB —— 只有 ② 是取数缺陷。

> **ch2 电平已定位（2026-11-10 四组开关矩阵）**：`Out2`@IF 只有两种结果 —— `SP1T` 置 1 时 **+2.1~+3.9 dBm（峰值口径 32.1~33.9 dB，换算工具口径 ≈29.1~30.9 dB）**，置 0 时 **−33.3~−29.9 dBm（≈0 dB）**；限幅器 `Bits` 无影响。**6.6 dB 不是开关态造成的，没有中间态。**曾经的 27.3 dB 未能复现（可能来自另一次参数不同的运行），需要该次 `out_dir`/命令行才能核对。

## 排错

1. 退出码 `2`：先看 `<out>\error.json`（UTF-8）的 `errors[].location/reason`，再看 stdout（GBK 编码）。
2. 退出码 `1` 且 stdout 是 traceback：`--project` 指的参数表文件读不了（路径错/无权限）。**这种情况不写 `error.json`**，按 traceback 第一行修路径即可。
3. stdout 中文乱码或 `json.loads` 抛 `UnicodeDecodeError`：stdout 是 GBK，按「先 UTF-8 再回退 cp936」解码；`error.json`/`response.json` 才是 UTF-8。
4. `未找到网表/器件库`：检查 `.epp` 同目录是否有 `netlist.log`、`component.json`。
5. 所有工况都失败：先查 `127.0.0.1:50055` 是否监听；EDI 掉了就重启 EDI。
6. 出图为 0：检查 turbocharts 默认路径，或用 `--turbocharts-exe` 指定。
7. 个别工况失败：看 `failures[].error`；完整日志已不保留（错误摘要只在 `failures` 里）。
8. `[WinError 740] 请求的操作需要提升`：exe 带管理员清单，而调用方（终端 / MCP 服务）未提权。以管理员身份重启调用方后重试，不要试图在代码里绕过。
9. `[型号] Failed to parse the model file`：多数是**工程刚打开、EDI 还在把模型铺到 `<EDI>\simulation\models\`** 时抢跑（2026-10-30 实测：同一工程首次跑失败、重开工程并重新导出网表后连续两次结果逐位一致）。先重开工程 + 重新导出 `netlist.log`/`component.json` 再跑；仍失败才怀疑模型本身损坏。
10. `必须是有效扫参对象`：`input_power_sweep_dbm` 传了列表，改 `{start, stop, step}`。
11. `必须位于链路输入频率范围内`：指标级 `input_freq_ghz` 传了区间/对象，改成标量单值。
12. `PORT_NOT_FOUND`：`in_port`/`out_port` 不在网表 `Port:` 行的 `Num=` 里；hint 会列出可用端口号。另：`in_port` 与 `out_port` 相同会在 MCP 层直接报 `LINK_JSON_INVALID`。
13. `SWITCH_NOT_FOUND`：`switch_bits[].instance` 拼错，或该实例在网表里没有 `Bits=`。**旧行为是静默把它当成「没配开关」而全部导通**（结果看起来正常、其实是错的），现在提前拦下。
14. `LO_COUNT_MISMATCH`：`lo[]` 数量超过网表里的混频器总数。注意本检查按**网表混频器总数**比较，路径只经过部分混频器（如双通道共用本振）时仍以 exe 的寻路结果为准。
15. `工况矩阵为空（condition_count=0）`：exe 对「频率规划推不出工况」不给 `errors`，包装层补了这句推断 —— 多半是 `input_freq_ghz` 与 `lo` 的组合超出器件/滤波器范围，或 `out_port` 的频段对不上。
16. 成功响应里出现 `warnings[]`：先读它再下结论。目前有两类自检 —— 噪声 SSB 带边/全带数值底（改用 DSB）、变频增益全数值底（规划与混频器边带/接法不一致）。
17. `UNKNOWN_INDICATOR`：指标名归一化（去空格/忽略大小写）后仍对不上 14 项清单；返回里始终带 `valid_indicators`，有相近名时附带 `did_you_mean`（`difflib` 相似度 < 0.6 就没有）。
18. `LINK_MISSING_FIELD`：包装层按 `_LINK_REQUIRED`（链路级 in_port/out_port/input_freq_ghz/input_power_dbm/lo/orders）与 `_INDICATOR_REQUIRES`（指标级 input_freq_ghz / input_power_sweep_dbm / output_freq_ghz / victim / snr_min_db）校验；`输入 P1dB` / `输出 P1dB` / `Psat` 都要写 `input_freq_ghz`（标量）+ `input_power_sweep_dbm`，`orders` 在链路级。
