# 混频链路仿真工具（mixer_simulation.exe）

输入一个已选型的 EDI 工程（`.epp`）和参数表 JSON，程序读取网表、规划混频链路、生成工况，调用 EDI 仿真并汇总指标。stdout 输出一行运行摘要，完整结果写入 `response.json`。支持上下变频、多通道、多级寻路和独立扫 LO。

本文参考工具发布包的更新说明、参数文档和双变频仿真样本。独立 exe 的参数表和 MCP 工具的 `project` 使用同一套字段。

## 前置条件

- Windows。运行账户需要能读取工程与网表、写入输出目录。历史检查中，2026-12-01 版 exe 使用 `asInvoker`，2026-10-30 版要求管理员权限。
- EDI 已启动并监听 `127.0.0.1:50055`（程序固定连这个地址）。
- 网表 `netlist.log` 固定从 `.epp` 同目录读取（无 CLI 覆盖）：

```text
<epp目录>\xxx.epp
<epp目录>\netlist.log
<epp目录>\component.json   # 可选
```

- `component.json` **不再是前置条件**：2026-12-01 版 exe 已不读它（整包搜不到该字符串；实测只放 `epp`+`netlist.log` 也能跑到寻路阶段）。仓库里留着它，只是因为包装层会拿它把「开关类实例」排在 `SWITCH_NOT_FOUND` 的提示前面 —— 缺了不拦。
- 本版 exe 不出图、不生成 PDF/DOCX，**也没有 turbocharts 相关参数**：旧版的 `--turbocharts-exe` 已删除，传过去会 argparse 报错、`rc=2`、连结果目录都不建。
- **原理图里必须已有 HarmonicBalance 控制器**（实例名随意，如 `HB1`）：2026-12-02 实测，exe 只改写网表里 HB 的频率/阶数并追加 ParamSweep，**不会新建分析控件**。工程里没有 HB 时首个工况就报
  `analysis 'HB1' is not found for ParamSweep component 'PS1'` / `No simulation component placed in schematic`。
  最小工程 = 端口 ×3 + 混频器 + 一个 HB 控件 + `Out` 标签（输出节点必须具名）。

## 命令行

```text
mixer_simulation.exe --project <参数表json路径> --out <结果目录> [--workers n]
```

| 选项 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `--project` | 是 | - | 参数表 JSON 路径 |
| `--out` | 是 | - | 结果目录；建议每次用新目录 |
| `--workers` | 否 | 10 | 同时运行的仿真工况数，必须为正整数 |

在 exe 所在目录保存 `project.json` 后，可按以下方式运行。为每次运行指定独立输出目录。

```powershell
.\mixer_simulation.exe --project .\project.json --out .\output --workers 6
```

`--turbocharts-exe` 自 2026-12-01 版起已移除。该版传入旧选项时会报 `unrecognized arguments` 并退出。

退出码与输出：

| 退出码 | 场景 | stdout | `<out>\error.json` |
| --- | --- | --- | --- |
| `0` | 整批 `status=ok` | 单行摘要 `{"status":"ok","condition_count":N,"runs":"..."}`。完整结果在 `<out>/response.json` | — |
| `2` | 参数/工程预检失败、或有工况/指标失败 | 命令级失败时是**单行** `{"status":"failed","errors":[{location,reason}]}`；仿真级失败时也是摘要 | 命令级失败才写（UTF-8） |
| `1` | 参数表无法读取（2026-12-01 版记录） | 检查 stdout 和 stderr 中的异常信息 | 未生成 |

`error.json` 和 `response.json` 使用 UTF-8。2026-12-01 版曾输出 GBK（cp936），自动化调用应保留 stdout 原始字节，优先按 UTF-8 解码，遇到旧版输出时回退 cp936。参数解析失败或无法读取参数表时，优先检查退出码和 stderr，stdout 可能为空或包含非 JSON 文本。

Python 调用示例使用参数列表和 `shell=False`。

```python
import json, subprocess

cmd = [r"<mixer_simulation.exe路径>", "--project", r"<参数表json路径>", "--out", r"<结果目录>", "--workers", "10"]
r = subprocess.run(cmd, capture_output=True, shell=False)          # 注意：不要 text=True
try:
    out = r.stdout.decode("utf-8")
except UnicodeDecodeError:
    out = r.stdout.decode("cp936", errors="replace")
try:
    payload = json.loads(out)
except json.JSONDecodeError:
    payload = None  # 检查 r.returncode、r.stderr 和输出目录里的 JSON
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
| `in_port` | 是 | 信号输入端口号，下变频通常为 RF，上变频通常为 IF |
| `out_port` | 是 | 信号输出端口号，须与 `in_port` 不同并连接具名网络，如 `Out1` |
| `input_freq_ghz` | 是 | 输入频率范围 `[start, stop, step]`（GHz）：`start > 0`、`start <= stop`、`step > 0`（允许 `start == stop` 单点） |
| `input_power_dbm` | 是 | 默认输入功率（dBm） |
| `lo` | 是 | 按信号路径混频器顺序排列的本振数组 |
| `orders` | 是 | 链路级 HB 阶数（全部 HB 指标共用），见下 |
| `switch_controls` | 否 | 信号链路开关控制项 |
| `attenuator_controls` | 否 | 信号链路数控衰减器挡位 |
| `phase_shifter_controls` | 否 | 信号链路数控移相器挡位 |
| `indicators` | 是 | 指标数组，**至少一项**；同一链路里指标名不能重复（exe 会据名分派，重复/空数组都直接报错） |

### 数控器件与旧参数迁移

各控制列表的元素为 `{"instance": "器件实例名", "control": 1}`。`control` 是 JSON 非负整数。新版 EDI 网表将 `Bits="01"` 改为 `Control=1`，与 JSON 一样使用十进制挡位。

| 用途 | 新版字段 | 旧版字段 |
| --- | --- | --- |
| 信号链路开关 | `links[].switch_controls` | `links[].switch_bits` |
| 数控衰减器 | `links[].attenuator_controls` | `links[].attenuator_bits` |
| 数控移相器 | `links[].phase_shifter_controls` | 新增 |
| LO 链路开关 | `links[].lo[].switch_controls` | `links[].lo[].switch_bits` |
| 受害链路开关 | `victim.switch_controls` | `victim.switch_bits` |
| 受害链路衰减器 | `victim.attenuator_controls` | `victim.attenuator_bits` |
| 受害 LO 链路开关 | `victim.lo[].switch_controls` | `victim.lo[].switch_bits` |
| 控制项的值 | `control: 1` | `bits: "01"` |

```json
{
  "switch_controls": [{"instance": "SW1", "control": 1}],
  "attenuator_controls": [{"instance": "ATT1", "control": 0}],
  "phase_shifter_controls": [{"instance": "PS1", "control": 0}]
}
```

迁移时按二进制转十进制，例如 `"10"` 对应 `2`，`"11"` 对应 `3`。多掷开关按挡位选网表节点，例如 `1`、`2`、`3` 分别选择 `nodes[1]`、`nodes[2]`、`nodes[3]`。两端口串联开关在寻路阶段按直通处理。省略多掷开关的控制项时，须核对网表中的默认控制值。

衰减器和移相器只覆盖网表控制值，寻路由信号链路开关决定。同一个实例只在相应控制列表里填一次，衰减器和移相器实例不得与 `switch_controls` 中的开关实例重叠。

**旧版开关态实测（2026-11-10，`Bits` 契约）**。省略 `switch_bits` 时沿用了原网表开关状态。`NC16103C_3040`（`component.json` type=`SP1T`、网表 `Bits="0"`）四组对照采用峰值口径，Pin −30 dBm。

| `WID330370_C022`(限幅器) | `NC16103C_30402`(SP1T) | 增益 |
| --- | --- | --- |
| 0 | 0 | −3.3 ~ +0.1 dB |
| 0 | 1 | **32.1 ~ 33.9 dB** |
| 1 | 0 | −3.3 ~ +0.1 dB |
| 1 | 1 | **32.1 ~ 33.9 dB** |

该链路的两种增益状态由 `SP1T` 决定，限幅器挡位对上述增益无影响。迁移同类工况时，请按新版参数表显式填入所需的 `switch_controls`。

### lo

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `instance` | 是 | 混频器网表实例名（如 `MIX1`） |
| `freq_ghz` | 是 | 本振频率范围 `[min,max]`；`sweep_mode=fixed` 时 `min==max` |
| `power_dbm` | 是 | 本振功率（dBm） |
| `direction` | 是 | `up`（上变频）或 `down`（下变频） |
| `mode` | 是 | 下变频 `low`(IF=RF−LO)/`high`(IF=LO−RF)；上变频 `sum`(RF=IF+LO)/`difference`(RF=LO−IF) |
| `sweep_mode` | 是 | `fixed` 固定本振，`tracking` 跟踪扫频，`sweep` 独立扫 LO |
| `step_freq_ghz` | 条件必填 | 仅在 `sweep` 时填写，单位 GHz，必须为有限正数 |
| `output_bw_ghz` | 否 | 末级输出带宽，用于单通道线性动态范围 |
| `switch_controls` | 否 | 该级 LO 链路的开关控制项 |

`lo[]` 的数量和顺序应与信号路径上的混频级一致。`fixed` 要求起止频率相同，`tracking` 的区间要覆盖按链路规划得出的 LO 频率。

### 独立扫 LO

一条链路最多一个 `sweep` LO。该级按 `freq_ghz: [min, max]` 和 `step_freq_ghz` 扫频，其他 LO 使用 `fixed` 或 `tracking`。此时链路输入频率写成 `[F, F, step]`，例如 `[1.1, 1.1, 1.0]`，输入端保持点频。需要多个输入频点时拆成多条链路。

工况矩阵中的 `sweep.var` 使用实际 LO 变量。单级为 `LO`，多级按对应级选择 `LO1`、`LO2` 等。变频增益的逐点横轴使用结果中的 `sweep_freq_ghz`，增益平坦度同时给出 `sweep_var` 及极值对应的 LO 频率。

| 指标 | 独立扫 LO 行为 |
| --- | --- |
| 变频增益、增益平坦度、本振泄漏 | 支持，按 LO 点计算 |
| 带内/带外杂散及其抑制 | 支持，按 LO 点统计，抑制依赖同链路对应的杂散结果 |
| 通道间隔离度 | 支持，源、受害链路使用源链路的当前 LO 点 |
| 镜像抑制、输入P1dB、输出P1dB、Psat | 静态校验拒绝。将每个 LO 点写成独立链路，LO 改用 `fixed`，输入用对应点频 |
| 噪声 | 扫 `noisefreq`。若需要随 LO 变化的结果，拆成多个固定 LO 链路 |
| 单通道线性动态范围 | 依赖输入P1dB和噪声，使用固定 LO 工况 |

### orders（链路级）

单级混频写 `{"FREQ":5,"LO":5}`；多级混频必须逐个本振写 `{"FREQ":5,"LO1":5,"LO2":5}`（本振名由 exe 从网表 LO 源推出）。**「几级」按该链路自己的 `lo[]` 长度算，不看网表混频器总数** —— 多通道工程里网表可能有 2 个以上混频器而每条路径只有 1 级，那种情况仍写 `{"FREQ":5,"LO":5}`（2026-12-02 双通道实测：写成 `LO1/LO2` 反而被 exe 回 `缺少 HB 基频 ['LO'] 的阶数`）。只写 `FREQ/LO` 在真·双混频链路（`lo[]` 两段）上会被 exe 退回 `缺少 HB 基频 ['LO2','LO1'] 的阶数`；包装层提前拦成 `ORDERS_MISSING_LO` 并给出正确写法。指标对象不再单独写 `orders`；`FREQ2` 随「交调抑制」指标一起废弃。

### indicators（14 个）

每个指标固定有 `name`，其它字段按指标类型填。

参数表使用下表中的标准指标名，尤其是无空格的 `输入P1dB`、`输出P1dB` 和大小写为 `Psat` 的名称。MCP 包装层会归一化名称，独立 exe 的参数表示例直接使用标准名。

⚠️ 指标级字段**逐指标校验**：字段只写在指标对象里（新版已无 `defaults` 可继承）；`orders` 已上移到链路级。`orders` / `frequency_sweep_ghz` / `tone_frequencies_ghz` / `peer_link` 写进指标对象会被 exe 判「未定义字段」，包装层提前拦。

| 指标 | 字段 |
| --- | --- |
| 变频增益 | 无 |
| 增益平坦度 | 无（读取同链路变频增益结果） |
| 镜像抑制 | 无（每个下变频级生成主信号和镜像信号工况） |
| 本振泄漏 | 无（逐级输出 LO 分量相对 IF 主载波的 dBc） |
| 输入P1dB | `input_freq_ghz`（标量 GHz）、`input_power_sweep_dbm`（`{start,stop,step}` dBm） |
| 输出P1dB | 同输入P1dB（自己的一份字段必须写全；响应里带独立的 `input_p1db` / `output_frequency_ghz` / `points`） |
| Psat | 同输入P1dB；功率范围须覆盖饱和平台区 |
| 噪声 | 无字段（噪声仿真把混频器替换为理想混频器 ConvGain=−7 dB / NF=7 dB，参数不能配） |
| 带内杂散 | `output_freq_ghz`（最终输出频带 `[min,max]`）。频带内剔除主信号后取最强的有效杂散 |
| 带内杂散抑制 | 无（读取同链路带内杂散结果；频带内无有效杂散时为 `incomplete`，属有效状态） |
| 带外杂散 | `output_freq_ghz`（最终输出频带 `[min,max]`）。剔除主信号和带内产物后，取带外最强的有效杂散 |
| 带外杂散抑制 | 无（读取同链路带外杂散结果） |
| 通道间隔离度 | `victim`（受害链路对象，见下） |
| 单通道线性动态范围 | `snr_min_db`（依赖同链路 `输入P1dB` + 噪声 + 末级 `lo[-1].output_bw_ghz>0`） |

扫参字段统一为 `{start, stop, step}`；频率类是 GHz，功率类 `input_power_sweep_dbm` 是 dBm。

指标级 `input_freq_ghz` 是**标量单值**（GHz，如 `34.5`），且必须落在链路 `input_freq_ghz` 的 `[start, stop]` 内；`input_power_sweep_dbm` 是 `{start, stop, step}`（dBm，`step>0`）。传错形状会报 `必须是有效扫参对象` / `必须位于链路输入频率范围内`。

⚠️ **`输出P1dB` / `Psat` 与 `输入P1dB` 各自都要写全** `input_freq_ghz` + `input_power_sweep_dbm`（2026-11-10 实测：只补 `input_power_sweep_dbm` 仍报 `缺少必填字段`）。

### victim（通道间隔离度）

受害链路对象，无需出现在项目 `links[]`：

```json
{
  "in_port": 2,
  "out_port": 7,
  "switch_controls": [{"instance": "SW2", "control": 2}],
  "attenuator_controls": [{"instance": "ATT2", "control": 0}],
  "lo": [{"instance": "MIX1", "switch_controls": []}]
}
```

源链路和受害链路的混频级数必须相同，且每一级对应混频器的外部 LO 端口都要一致。受害输入端口用 −200 dBm 端接，并应有独立的具名输出。独立扫 LO 时，双方共用源链路的当前 LO 扫频点。

### 跟踪本振示例

将工程路径、端口号和实例名替换为目标工程的实际值。以下示例用于新版 exe 的参数表。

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
      "switch_controls": [{"instance": "NC16103C_30401", "control": 1}],
      "indicators": [
        {"name": "变频增益"},
        {"name": "输入P1dB", "input_freq_ghz": 35, "input_power_sweep_dbm": {"start": -40, "stop": -10, "step": 2}},
        {"name": "镜像抑制"},
        {"name": "噪声"}
      ]
    }
  ]
}
```

### 双级固定 LO 示例

以下双变频示例来自发布包。链路使用 `LO1` 和 `LO2`，开关控制项填写整数 `control`。将 `epp` 替换为本机工程的绝对路径。

```json
{
  "name": "Dual Conversion Link XDB",
  "epp": "C:/project/Dual Conversion Link XDB.epp",
  "links": [
    {
      "in_port": 1,
      "out_port": 2,
      "input_freq_ghz": [1.5, 2.5, 1],
      "input_power_dbm": -60,
      "switch_controls": [
        {"instance": "NC1628C_1121", "control": 1},
        {"instance": "NC1628C_1122", "control": 1}
      ],
      "attenuator_controls": [],
      "phase_shifter_controls": [],
      "lo": [
        {
          "instance": "Mixer21",
          "freq_ghz": [20, 20],
          "power_dbm": 10,
          "direction": "up",
          "mode": "sum",
          "sweep_mode": "fixed"
        },
        {
          "instance": "xx1231",
          "freq_ghz": [24.5, 24.5],
          "power_dbm": 13,
          "direction": "down",
          "mode": "high",
          "sweep_mode": "fixed",
          "output_bw_ghz": 1.0
        }
      ],
      "orders": {"FREQ": 5, "LO1": 3, "LO2": 3},
      "indicators": [
        {"name": "变频增益"},
        {"name": "增益平坦度"},
        {"name": "镜像抑制"},
        {"name": "本振泄漏"},
        {"name": "输入P1dB", "input_freq_ghz": 2.0, "input_power_sweep_dbm": {"start": -60, "stop": 10, "step": 10}},
        {"name": "噪声"},
        {"name": "带内杂散", "output_freq_ghz": [0.5, 3.0]},
        {"name": "带外杂散", "output_freq_ghz": [0.5, 3.0]}
      ]
    }
  ]
}
```

### 独立扫 LO 示例

差频上变频示例。输入固定为 `1.1 GHz`，LO 从 `4.8 GHz` 到 `5.6 GHz`，步进 `0.2 GHz`。按 `up/difference`，预期输出 RF 频段为 `3.7–4.5 GHz`。示例的 `MIX1` 和工程路径需按实际工程填写。

```json
{
  "name": "考题11_混频上变频链路_扫频本振",
  "epp": "C:/project/考题11_混频上变频链路.epp",
  "links": [
    {
      "in_port": 1,
      "out_port": 2,
      "input_freq_ghz": [1.1, 1.1, 1.0],
      "input_power_dbm": -30.0,
      "orders": {"FREQ": 5, "LO": 5},
      "lo": [
        {
          "instance": "MIX1",
          "freq_ghz": [4.8, 5.6],
          "step_freq_ghz": 0.2,
          "power_dbm": 2.2,
          "direction": "up",
          "mode": "difference",
          "sweep_mode": "sweep"
        }
      ],
      "indicators": [
        {"name": "变频增益"},
        {"name": "增益平坦度"},
        {"name": "本振泄漏"},
        {"name": "带内杂散", "output_freq_ghz": [3.7, 4.5]},
        {"name": "带内杂散抑制"},
        {"name": "带外杂散", "output_freq_ghz": [3.7, 4.5]},
        {"name": "带外杂散抑制"}
      ]
    }
  ]
}
```

### 工况口径

- 镜像抑制按下变频级生成配对的主信号和镜像工况。单级下变频镜频读 `(−1,+1)`。
- 带内和带外杂散按实际仿真频点统计。同频产物先合成电压，再换算成功率。主信号从统计中剔除，频带边界允许 `1 Hz` 的浮点误差。随包双级固定 LO 的样本里，两项均扫 `FREQ`。独立扫 LO 时，按当前 LO 点统计。
- 噪声工况把链路内混频器替换为理想模型（ConvGain=−7 dB、NF=7 dB），扫描 `noisefreq`。
- 单通道线性动态范围的积分带宽取末级 `lo[-1].output_bw_ghz`。

## 返回 JSON

运行摘要包含 `status`、`condition_count` 和 `runs`。完整结果在 `<out>/response.json`，命令级失败的字段错误见 `<out>/error.json`。

`response.json` 主要字段：

```json
{
  "status": "ok",
  "output_dir": "C:/.../out",
  "condition_count": 12,
  "results": [
    {"status": "ok", "condition_id": "0:变频增益:0", "link_index": 0, "indicator": "变频增益",
     "output_node": "Out1", "workdir": "runs/0_变频增益_0", "postprocess": {},
     "netlist_path": "runs/.../netlist.log", "ads_log_path": "runs/.../ads_output.log",
     "raw_path": "runs/.../history/result.raw"}
  ],
  "indicators": [
    {"link_index": 0, "indicator": "噪声", "status": "ok", "unit": "dB", "value": 1.57,
     "per_point": [], "worst": {}},
    {"link_index": 0, "indicator": "本振泄漏", "status": "ok", "unit": "dBc", "value_dbc": -62.3,
     "per_lo": [], "per_point": []}
  ]
}
```

- `status`：整批状态，只可能是 `ok` 或 `failed`（`results[]` 有失败、或至少一个 `indicators[]` 为 `incomplete/failed` 即 failed —— **后者不代表没结果**）。
- `results[]`：每个仿真工况一条；失败时带 `failure:{stage: assembly|simulation|postprocess, code, reason}`。`status=ok` 只表示该工况完成仿真并进入后处理，数值是否可用还要看 `postprocess.status` 或对应的 `indicators[]`。
- `indicators[]` 为指标汇总，状态分 `ok`、`failed` 和 `incomplete`，字段随指标类型变化。下表依据发布包样本和既有响应记录。

| 指标 | 数值字段 | 附加字段 |
| --- | --- | --- |
| 变频增益 | `results[].postprocess.points[].gain_db` | 点中含输入/输出频率和功率。独立扫 LO 时读 `sweep_freq_ghz`。随包样本从工况明细读取增益 |
| 增益平坦度 | `value`（dB，全频段最大增益减最小增益） | `min_gain_db` / `max_gain_db` / `mean_gain_db` / 极值频点 / `points`。独立扫 LO 时用 `sweep_var` 识别轴 |
| 镜像抑制 | `value`（dB，各下变频级中最差的镜像抑制） | `stage_results[]` / `warnings` |
| 本振泄漏 | `value_dbc`（dBc，各 LO 中最差的相对泄漏） | `per_lo[]` / `per_point[]` |
| 输入P1dB | `value`（dBm） | `reference_gain_db`、`lower_point`、`upper_point` 和功率扫描 `points[]` |
| 输出P1dB | `value` | `input_p1db` / `input_power_dbm` / `output_frequency_ghz` / `lower_point` / `upper_point` |
| Psat | `value` | `points` / `plateau_start_pin_dbm` / `slope_threshold_db_per_db` / `worst_point` |
| 噪声 | `value`（dB，最差噪声系数） | `per_point[]` / `worst` |
| 带内/带外杂散 | `value`（dBm，指定范围内的最强杂散功率） | `strongest_spur` / `per_point[]` |
| 带内/带外杂散抑制 | `value`（dBc，主信号与对应最强杂散的最小功率差） | `worst_suppression` / `per_point[]` |
| 通道间隔离度 | `value`（dB，有效频点中最差的隔离度） | `per_point[]` / `source_output_node` / `victim_output_node`，非 ok 时带 `reason` |
| 单通道线性动态范围 | `value` | `input_p1db_dbm` / `noise_figure_db` / `bandwidth_hz` / `snr_min_db` / `mds_dbm` |

- `incomplete` 表示有效数据或前置条件不足。先看指标的 `reason`、`errors` 或依赖字段，再到对应工况查 `postprocess`。本振泄漏的原因可能在 `per_lo[].points[].reason`。P1dB 和 Psat 可用功率扫描 `points[]` 判断是否覆盖压缩点或平台。派生指标的依赖提示可能出现在 `missing_dependencies`、`incomplete_dependencies`、`failed_dependencies` 或 `missing_parameters`。
- **随包的双变频仿真样本**。`condition_count=8` 且八条 `results[]` 的工况状态均为 `ok`。带内杂散为 `incomplete`、`value=null`，因此整批状态为 `failed`。样本中镜像抑制为 `71.57 dB`、本振泄漏为 `−114.48 dBc`、最差噪声系数为 `6.02 dB`。变频增益可从对应工况的 `postprocess.points[]` 读取。该样本使用固定 LO，实际仿真步长以随包 `condition_matrix.json` 为准。

指标细节按顺序读：`response.json` → `indicators[]`（定位失败的指标）→ `results[]`（找对应工况）→ `runs/<condition>/run.json` → `ads_output.log` → `netlist.log` → `history/result.raw`。

### 失败响应（退出码 2）

- **命令级失败**（参数/工程预检，如缺 netlist.log）：写 `<out>\error.json`（UTF-8），`errors[]` 每项 `{location, reason}`：

```json
{
  "status": "failed",
  "errors": [
    {"location": "epp", "reason": "未找到网表 C:\\...\\netlist.log"}
  ]
}
```

- **仿真级失败**：`response.json` 里 `status=failed`，`results[]` 里对应工况带 `failure:{stage, code, reason}`。
- `errors[]` 提供位置和原因。有工况输出时，完整 ADS 日志见对应的 `ads_output.log`。

## MCP 包装层

### 仿真提交前检查与后台执行

1. 用 `preflight_mixer_simulation(project)` 核对参数表、网表端口、器件实例和运行环境。`ready=false` 时看 `blockers` 和 `warnings`。EDI 离线时仍会检查本地文件。ADS 许可和实际频率规划在运行阶段确认。
2. 用 `start_mixer_simulation_async(project, idempotency_key="本次运行标识")` 提交，保存 `task_id`。客户端超时或断线后可用同一标识和参数重试，服务会返回原任务。刻意复跑时使用新标识。
3. 用 `get_mixer_simulation_status(task_id)` 轮询。任务结束后先看工况数、增益点数和产物数量，查看逐点指标或完整产物时指定 `detail="full"`。外层 `SUCCEEDED` 表示有可用结果，指标是否齐全看完整结果的 `result.non_ok_indicators`。实时记录过期或服务重启时，同一个任务 ID 可直接查询历史和产物路径。
4. 排队中可以用 `cancel_mixer_simulation(task_id)` 取消。`RUNNING` 表示后台已接手，当前工具仅支持排队取消。

同步入口 `run_mixer_simulation` 适合直接等待结果的调用者。

`run_mixer_simulation` 的 `project` 使用本文参数表。`describe_tool("run_mixer_simulation")` 提供完整字段和独立扫 LO 的调用示例。部署时请使用支持整数 `control` 和独立扫 LO 的 `mixer_simulation.exe`。含旧控制字段或 `bits` 的参数表会在预检时按字段路径报错。

- 顶层参数为 `project`、`out_dir`、`workers`、`timeout_seconds`。`timeout_seconds` 默认 1800，上限 3600。指标名会做归一化，仍无法匹配时返回 `UNKNOWN_INDICATOR` 和 `valid_indicators`，有相近项时附 `did_you_mean`。
- 包装层在启动 exe 前检查控制项、网表 `Control` 实例、独立扫 LO 的步长、点频限制和指标兼容性。业务预检返回第一条 `error_code`、`message`，通过 `error_count`、`all_errors[]` 提供其余校验问题。exe 的命令级错误汇总到 `message`，工况级错误映射到 `failures[]`（`{id, indicator, error}`）。
- 返回包括 `success`、`out_dir`、`status`、`condition_count`、`indicators[]`、`non_ok_indicators[]`、`gain_points[]`、`failures[]` 和 `artifacts[]`。`non_ok_indicators[].detail` 摘要化指标原因，变频增益由工况明细提取到 `gain_points[]`（最多 2000 点），`message` 会给出返回的增益点数。有 LO 扫频坐标时，增益点保留 `sweep_freq_ghz` 和可用的 `sweep_var`。产物列表至多 60 项，优先列 JSON。
- 当 exe 返回部分有效结果时，MCP 可能同时给出 `success=true` 和 `status="failed"`，应继续检查 `warnings` 和 `non_ok_indicators`。命令级错误或零工况由 `SIMULATION_EXECUTION_FAILED` 表示。已知理想模型数值限制会出现在 `warnings` 中。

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
- `condition_matrix.json` 的 `conditions[]` 记录实际的端口、频率变量、功率、`sweep.var` 和 HB 阶数。控制值保存为按实例名索引的 `switch_controls`、`attenuator_controls`、`phase_shifter_controls` 和 `lo_switch_controls` 对象。对照工况的 `sweep` 字段可核对程序实际使用的扫频范围和步长。
- `error.json` 保存命令级错误。`runs/index.json` 用 `id`、`indicator`、`status`、`raw` 和 `workdir` 定位工况，`id` 对应 `response.json` 中的 `condition_id`。
- `runs/<condition>/run.json`：该工况完整状态和指标计算；`ads_output.log`：hpeesofsim 原始日志；`netlist.log`：本工况提交给 EDI 的网表；`history/result.raw`：MDS 仿真数据。
- 不生成 PDF/DOCX 报告。

## 新版 EDI 网表适配

- 数控开关、衰减器和移相器的新版网表用 `Control` 和十进制整数。旧字段迁移见 [数控器件与旧参数迁移](#数控器件与旧参数迁移)。
- 混频器器件前缀兼容旧 `TableMixer` 和新 `MixerDevice`。新版频率参数为 `IN_Freq`、`LO_Freq`，旧版为 `FreqIN`、`FreqLO`。
- 在有效通路上的放大器（含 LO 链路）由 `AmplifierDevice` 参与仿真并设置 `HB_Freq`。首级混频前用 `FREQ`，级间或混频后使用上一级输出频率表达式，LO 通路用该级的 `LO` 或 `LO1` 等变量。新版功能说明记录，未选通路上的放大器会替换为 `Loss=30 dB` 的衰减器。

## 注意事项

- 多链路工程的指标汇总按 `link_index` 区分；分链路/分频点数值读 `runs/<condition>/run.json` 的 `postprocess`。
- MCP 调用指定的 `out_dir` 已存在时，本轮在同一级创建 `<目录名>_run_<时间戳>[_序号]`，原目录中的产物保留。成功时查看返回的 `out_dir` 和 `artifacts`。exe 执行失败或超时时，可通过 `details.out_dir` 找到本轮已写入的诊断文件。
- 程序不接受 `--netlist`、`--components`；固定从 `epp` 同目录取 `netlist.log`。
- `component.json` 只是可选的器件库（用来把「开关类实例」排在 `SWITCH_NOT_FOUND` 提示前面），2026-12-01 版 exe 不读它，缺了不拦。
- 核对扫频分辨率时，以 `condition_matrix.json` 的实际步长为准。独立扫 LO 使用对应的 `step_freq_ghz`，查看结果时使用 LO 频率轴。
- `--workers` 过高可能压垮 EDI/ADS；偶发失败先降到 5。
- 多级链路的镜像抑制明细见 `stage_results[]`。随包双级样本的噪声工况也记录了两级混频器设置，可在 `condition_matrix.json` 中核对。
- 原始 project、netlist、component 文件不会被修改。

## 历史实测（2026-11-10 与 2026-12-02 版 exe）

下表记录 **2026-11-10** 版的现象及 **2026-12-02** 版的复验。两条问题在当时覆盖的工况中均未复现。双通道 `Out1`／`Out2` 分别得到 0.00 dB 和 10.00 dB，四通道示例 `out_port=6/7/8/9` 均为 `ok`。输入P1dB 的两个工作点在不同请求组合下得到相同的 `value` 和 `reference_gain_db`，与按扫描点插值一致。复验未覆盖限幅器台阶式压缩。随包的双变频样本见[返回 JSON](#返回-json)。

| # | 现象 | 实测证据 | 规避 |
| --- | --- | --- | --- |
| 1 | **`out_port` 不是 2 时，该链路全部指标取数错节点**（仿真本身是对的，错在从 RAW 取错变量） | 双通道工程 `in_port=3` / `out_port=4`、**显式 `switch_bits` 置导通**（`NC16103C_30402` 为 `SP1T`、`bits="1"`）：`变频增益` 仍报 **−144 dB**，而同一份 `result.raw` 按 IF=3.9 GHz 取 `Out2` 分量为 **正功率量级（−3 ~ +4 dBm，对应 27~34 dB 增益）**，`Out1` 只有 −174~−151 dBm（两者都远高于 −144 dB；绝对电平口径见下方矩阵说明）；exe 自带 figs 的曲线标签仍写 `dBm(Out1)` | 多通道工程若在旧版 exe 上跑，只信首通道（`out_port=2`）的指标；其余通道用 `turbocharts_convert` 导 RAW 的 `dBm_Out2` 自行核算。**首通道不受影响**（ch1 `镜像抑制` 同工况 RAW：主 IF −4.8~−2.7 dBm、镜 IF −52.9~−45.1 dBm，与报出的 41.40 dB 自洽）。✅ **2026-12-02 新版 exe 复验未复现**：同一工程两条链路、`Out1`/`Out2` 两个输出节点、端口 1/4 进，混频器 ConvGain 分别设 0 dB 与 10 dB —— `变频增益` 读到 `link 0` ≈ 0.00 dB、`link 1` = **10.00 dB**（若读错节点两路会得到同一个数值）。单通道 `out_port=3` 同样正常（0.00 dB）。结论：**新版按链路读各自的 Out 节点，旧缺陷已消失**；只有在旧版 exe 上才需要按本条规避 |
| 2 | **`输入P1dB` 的参考增益依赖请求组合** | 同一份 RAW：请求里同时带 `变频增益` 时得 **−19.38 dBm**；只请求 `输入P1dB`（或连同 `输出P1dB`/`Psat`）时得 **−33.81 dBm**。本条链前端有限幅器，模型在 Pin≈−33.5 dBm 处有 5 dB 台阶，被 exe 当成压缩点 | 把 `变频增益` 与 `输入P1dB` 放在同一次请求里，**取 −19.4 dBm 那个值**（旧版口径）。✅ **2026-12-02 新版 exe 复验未复现**：探针工程 `TermG→Amplifier2→Mixer2→Out`（平滑压缩，不是限幅器台阶），两个工作点各跑「只请求 `输入P1dB`」与「同请求带 `变频增益`」：①0 dB 增益 / Psat 0 dBm → 两次 `value` 都是 **−3.6025 dBm**、`reference_gain_db` 都是 **−0.002 dB**；②10 dB 增益 / Psat −5 dBm → 两次都是 **−18.376 dBm** / **9.937 dB**。两组值与按 `points[]` 手算的 1 dB 压缩点插值一致（−3.61 / −18.37），说明参考增益不再随请求组合变化。⚠️ 限幅器**台阶式**压缩未复现覆盖（`LimiterSML` 在 0 dBm 内未起限，改用 `Amplifier2` 的 Psat），那一类工程仍建议按旧规避取同请求值 |

> ⚠️ **别把两种现象混为一谈**：① **省略 `switch_bits`** 时该链路 IF 只有 −30 dBm（≈0 dB 增益，开关没导通，见「链路级」节补充）；② **显式置导通后**才 33 dB、但指标仍报 −144 dB —— 只有 ② 是取数缺陷。

> **ch2 电平已定位（2026-11-10 四组开关矩阵）**：`Out2`@IF 只有两种结果 —— `SP1T` 置 1 时 **+2.1~+3.9 dBm（峰值口径 32.1~33.9 dB，换算工具口径 ≈29.1~30.9 dB）**，置 0 时 **−33.3~−29.9 dBm（≈0 dB）**；限幅器 `Bits` 无影响。**6.6 dB 不是开关态造成的，没有中间态。**曾经的 27.3 dB 未能复现（可能来自另一次参数不同的运行），需要该次 `out_dir`/命令行才能核对。

## 排错

1. 退出码 `2`：有 `error.json` 时检查 `errors[]` 的位置和原因。有 `response.json` 时查看 `indicators[]` 与 `results[]`，区分指标不完整和工况失败。
2. 输出为空或只有 traceback 时，检查 stderr、`--project` 的实际路径和读取权限，以及 CLI 选项是否拼对。
3. stdout 中文乱码时先按 UTF-8 解码，再尝试旧版 cp936。`error.json` 和 `response.json` 用 UTF-8。
4. `未找到网表`：检查 `.epp` 同目录是否有 `netlist.log`（新版不读 `component.json`）。
5. 所有工况都失败：先查 `127.0.0.1:50055` 是否监听；EDI 掉了就重启 EDI。
6. 本版不产图、不产 PDF/DOCX：要曲线就自己用 `turbocharts_convert` 转 `runs/<condition>/history/result.raw`。
7. 个别工况失败时查看 `results[].failure` 和对应 `ads_output.log`。通过 MCP 调用时，还可查看 `failures[].error`。
8. `[WinError 740] 请求的操作需要提升`：核对实际部署的 exe 和清单。历史上 2026-10-30 版要求提升，2026-12-01 版为 `asInvoker`。
9. `[型号] Failed to parse the model file`：多数是**工程刚打开、EDI 还在把模型铺到 `<EDI>\simulation\models\`** 时抢跑（2026-10-30 实测：同一工程首次跑失败、重开工程并重新导出网表后连续两次结果逐位一致）。先重开工程 + 重新导出 `netlist.log`/`component.json` 再跑；仍失败才怀疑模型本身损坏。
10. `必须是有效扫参对象`：`input_power_sweep_dbm` 传了列表，改 `{start, stop, step}`。
11. `必须位于链路输入频率范围内`：指标级 `input_freq_ghz` 传了区间/对象，改成标量单值。
12. `PORT_NOT_FOUND`：`in_port`/`out_port` 不在网表 `Port:` 行的 `Num=` 里；hint 会列出可用端口号。另：`in_port` 与 `out_port` 相同会在 MCP 层直接报 `LINK_JSON_INVALID`。
13. `SWITCH_NOT_FOUND` 请按报错路径核对开关、衰减器或移相器的 `instance`。若 `details.netlist_field=Bits`，该实例仍使用旧字段，请用支持 `Control` 的 EDI 重新导出 `netlist.log`。源链路、受害链路和各级 LO 的控制项都会做此检查。
14. `LO_COUNT_MISMATCH`：`lo[]` 数量超过网表里的混频器总数。注意本检查按**网表混频器总数**比较，路径只经过部分混频器（如双通道共用本振）时仍以 exe 的寻路结果为准。
15. `工况矩阵为空（condition_count=0）`：exe 对「频率规划推不出工况」不给 `errors`，包装层补了这句推断 —— 多半是 `input_freq_ghz` 与 `lo` 的组合超出器件/滤波器范围，或 `out_port` 的频段对不上。
16. 成功响应里出现 `warnings[]`：先读它再下结论。目前有两类自检 —— ① `status=failed` 时逐项点名非 ok 指标（含 `incomplete_dependencies` 摘要），② 变频增益/本振泄漏等全数值底（|dB| ≥ 300，规划与混频器边带/接法不一致）。
17. `UNKNOWN_INDICATOR`：指标名归一化（去空格/忽略大小写）后仍对不上 14 项清单；返回里始终带 `valid_indicators`，有相近名时附带 `did_you_mean`（`difflib` 相似度 < 0.6 就没有）。
18. `LINK_MISSING_FIELD`：包装层按 `_LINK_REQUIRED`（链路级 in_port/out_port/input_freq_ghz/input_power_dbm/lo/orders）与 `_INDICATOR_REQUIRES`（指标级 input_freq_ghz / input_power_sweep_dbm / output_freq_ghz / victim / snr_min_db）校验；`输入P1dB` / `输出P1dB` / `Psat` 都要写 `input_freq_ghz`（标量）+ `input_power_sweep_dbm`，`orders` 在链路级。
19. `links[i].indicators` 为空或不写：exe 要求非空数组，包装层报 `LINK_MISSING_FIELD` / `LINK_JSON_INVALID`（受害链路没有 indicators 字段，不受这条约束）。
20. `orders` 里出现 `FREQ2`：交调抑制指标已删，包装层直接拦（exe 同样会拒）。
21. `analysis 'HB1' is not found for ParamSweep component 'PS1'` / `No simulation component placed in schematic`：检查原理图是否含 HarmonicBalance 控制器，补齐后重新导出网表。
22. 独立扫 LO 校验失败：检查 `step_freq_ghz` 为有限正数、链路只有一个 `sweep` LO、输入频率为点频，并按[独立扫 LO 指标表](#独立扫-lo)筛选指标。
