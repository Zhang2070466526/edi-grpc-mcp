"""`run_mixer_simulation` 的 project 参数结构化模型 —— 只为把结构写进 JSON Schema。

**为什么需要**：`project: dict` 在 `tools/list` 里只能生成
`{"type": "object", "additionalProperties": true}` —— 调用方（agent 或人）拿不到
`lo` / `orders` / `indicators` 的字段名、必填与嵌套，只能靠报错反推。
实测：另一个会话为一张 5 字段的参数表试了 3 轮、38.5 万 tokens，
还被客户端"3 次失败熔断 44s"卡住。

**字段为什么全是 Optional**：真正的必填校验仍由 `mixer_simulation._check_project`
负责 —— 它给的是带 `location` / `missing_field` 的中文报错，比 pydantic 的 422 好用。
这里只负责"把结构写进 schema"，不抢校验的活。

参数表包含整数 `control`、移相器、独立扫 LO 和受害链路。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ControlSetting(BaseModel):
    """开关、衰减器或移相器的十进制挡位。"""

    model_config = ConfigDict(extra="allow")

    instance: str | None = Field(default=None, description="器件实例名（如 SW1 / ATT1 / PS1）")
    control: int | None = Field(default=None, strict=True, ge=0, description="非负十进制整数挡位")


class LoPath(BaseModel):
    """混频器实例和本级 LO 通路开关，受害链路使用这两个字段。"""

    model_config = ConfigDict(extra="allow")

    instance: str | None = Field(default=None, description="混频器网表实例名（如 MIX1）")
    switch_controls: list[ControlSetting] | None = Field(default=None, description="该级 LO 通路的开关控制项")


class LoStage(LoPath):
    """一级本振，按信号路径中的混频器顺序填写。"""

    freq_ghz: list[float] | None = Field(
        default=None, description="本振频率范围 [min, max] GHz；sweep_mode=fixed 时 min==max")
    power_dbm: float | None = Field(default=None, description="本振功率 dBm")
    direction: str | None = Field(
        default=None, description="变频方向：`up`（上变频）或 `down`（下变频）")
    mode: str | None = Field(
        default=None,
        description="下变频 `low`(IF=RF-LO)/`high`(IF=LO-RF)；上变频 `sum`(RF=IF+LO)/`difference`(RF=LO-IF)")
    sweep_mode: Literal["fixed", "tracking", "sweep"] | None = Field(
        default=None, description="fixed 固定本振，tracking 跟踪扫频，sweep 独立扫 LO。每条链路最多一个 sweep LO")
    step_freq_ghz: float | None = Field(
        default=None, strict=True, gt=0, allow_inf_nan=False,
        description="独立扫 LO 的步长（GHz），仅 sweep 模式填写且必填")
    output_bw_ghz: float | None = Field(
        default=None, description="末级输出带宽 GHz，用于单通道线性动态范围")


class VictimLink(BaseModel):
    """受害链路（通道间隔离度指标的 `victim`）。"""

    model_config = ConfigDict(extra="allow")

    in_port: int | None = Field(default=None, description="受害输入端口号")
    out_port: int | None = Field(default=None, description="受害输出端口号")
    switch_controls: list[ControlSetting] | None = Field(default=None, description="受害链路信号开关控制项")
    attenuator_controls: list[ControlSetting] | None = Field(default=None, description="受害链路衰减器控制项")
    lo: list[LoPath] | None = Field(
        default=None, description="受害链路各级本振，与源链路逐级对应，共用同一级外部 LO 端口")


class IndicatorSpec(BaseModel):
    """一个指标：`name` 为 14 个标准名之一，其余字段随指标类型而变。"""

    model_config = ConfigDict(extra="allow")

    name: str | None = Field(
        default=None, description="14 个标准指标名之一（变频增益 / 噪声 / 镜像抑制 / 输入P1dB 等；P1dB 不带空格）")
    input_freq_ghz: float | None = Field(
        default=None, description="**标量 GHz**（输入/输出 P1dB、Psat 必填，须在链路输入频率范围内）")
    input_power_sweep_dbm: dict[str, float] | None = Field(
        default=None, description='功率扫描 {"start","stop","step"} dBm（输入/输出 P1dB、Psat 必填）')
    output_freq_ghz: list[float] | None = Field(
        default=None, description="最终输出频带 [min,max] GHz（带内/带外杂散必填）")
    victim: VictimLink | None = Field(
        default=None, description="受害链路（通道间隔离度必填，且只能写在指标里）")
    snr_min_db: float | None = Field(
        default=None, description="最小信噪比 dB（单通道线性动态范围必填）")


class MixerLink(BaseModel):
    """一条链路：端口 + 输入工况 + 本振 + HB 阶数 + 开关/衰减 + 指标列表。**链路不带 name**。"""

    model_config = ConfigDict(extra="allow")

    in_port: int | None = Field(default=None, description="输入端口号（≥1，不能等于 out_port）")
    out_port: int | None = Field(default=None, description="输出端口号（必须连到具名网络，如 Out1）")
    input_freq_ghz: list[float] | None = Field(
        default=None, description="输入频率范围 [start, stop, step] GHz（start>0、start<=stop、step>0）。独立扫 LO 时 start==stop")
    input_power_dbm: float | None = Field(default=None, description="默认输入功率 dBm")
    lo: list[LoStage] | None = Field(
        default=None, description="本振数组（非空，按信号路径混频器顺序一一配对）")
    orders: dict[str, int] | None = Field(
        default=None, description='HB 阶数（链路级，全部 HB 指标共用）：单级 {"FREQ":5,"LO":5}；'
                                  '多级按该链路 lo[] 的级数逐个给 {"FREQ":5,"LO1":5,"LO2":5}'
                                  '（多通道工程网表混频器更多，但每条路径仍按自己的 lo[] 算）')
    switch_controls: list[ControlSetting] | None = Field(
        default=None, description="信号链路多掷开关控制项（省略则用网表默认值）")
    attenuator_controls: list[ControlSetting] | None = Field(default=None, description="信号链路衰减器控制项")
    phase_shifter_controls: list[ControlSetting] | None = Field(default=None, description="信号链路数控移相器控制项")
    indicators: list[IndicatorSpec] | None = Field(
        default=None, description="指标列表（≥1），name 取 14 个标准名之一")


class MixerProject(BaseModel):
    """`run_mixer_simulation` 的 project 参数。"""

    model_config = ConfigDict(extra="allow")

    name: str | None = Field(default=None, description="工程名")
    epp: str | None = Field(
        default=None, description=".epp 工程绝对路径（同目录需有 netlist.log；component.json 可选）")
    links: list[MixerLink] | None = Field(default=None, description="链路数组（≥1）")
