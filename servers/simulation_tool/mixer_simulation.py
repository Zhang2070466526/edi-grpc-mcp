r"""mixer_simulation.exe 包装 — 混频链路仿真（上下变频/多通道/多级寻路，14 个指标）。

命令（完整参数表见 Resource edi://reference/mixer-simulator-guide）：
    mixer_simulation.exe --project <参数表json> --out <结果目录> [--workers n]
stdout 是 **GBK(cp936)** 单行摘要 JSON `{status, condition_count, runs}`（不是全量结果）；
全量 `results[]` / `indicators[]` 在 `<out>/response.json`（UTF-8），命令级失败才写 `<out>/error.json`。
退出码：0 成功 / 2 参数或工程预检失败、仿真失败 / 1 参数表文件读不了（traceback）。

参数表（--project JSON）结构：{name, epp, links:[{in_port, out_port, input_freq_ghz, input_power_dbm,
orders, lo, switch_controls?, attenuator_controls?, phase_shifter_controls?, indicators}]}，
网表 netlist.log 固定从 epp 同目录读取，不在命令行传；component.json 不再是前置条件
（2026-12-01 版 exe 已不读它，存在时只用来给「开关类实例」提示排序）。
"""
from __future__ import annotations

import json
import logging
import math
import re
import tempfile
from collections.abc import Iterator
from copy import deepcopy
from pathlib import Path
from typing import Any

from servers import mcp
from servers.simulation_tool.config import (
    ExeNeedsElevation,
    MIXER_SIMULATION_PATH,
    detect_ads_path,
    run_exe,
)
from servers.eda.config import EDA_GRPC_SERVER
from servers.simulation_tool.mixer_models import MixerProject
from servers.common.utils import (
    collect_simulation_artifacts,
    error_response,
    per_tool_mutex,
    prune_empty_default_dirs,
    require_file,
    result_dir,
    result_subdir,
    tcp_port_open,
)

_logger = logging.getLogger("simulation_tool.mixer_simulation")

# 结果目录里「值得单独给出下载链接」的文件后缀 → build_artifact 的 type
# 新版 exe 不生成 PDF/DOCX 报告，也不落 conditions.json/charts.json/CSV/ads_output.log。
_KEY_EXT = {".json": "json", ".png": "image", ".raw": "raw", ".log": "log"}
_MAX_ARTIFACTS = 60

# ── 14 指标单一事实源（与新版 exe 内部常量逐字对齐）────────────────────────────
# 名称必须与 exe 完全一致：exe 的 validation 会 `"".join(name.split())` 归一化后再查字段，
# 所以「输入 P1dB」能过校验；但 runner 分派用的是 **精确等值比较**（`indicator == "输入P1dB"`），
# 带空格的名字进不了 P1dB 分支 → 指标静默算错。所以这里一律无空格。
_MIXER_INDICATORS: tuple[str, ...] = (
    "变频增益", "增益平坦度", "镜像抑制", "本振泄漏",
    "输入P1dB", "输出P1dB", "Psat", "噪声",
    "带内杂散", "带内杂散抑制", "带外杂散", "带外杂散抑制",
    "通道间隔离度", "单通道线性动态范围",
)

#: 指标 → 该指标必须由调用方给出的字段（新版指标字段全部写在指标对象里，链路级没有 defaults 可继承）
_INDICATOR_REQUIRES: dict[str, tuple[str, ...]] = {
    "输入P1dB": ("input_freq_ghz", "input_power_sweep_dbm"),
    "输出P1dB": ("input_freq_ghz", "input_power_sweep_dbm"),
    "Psat": ("input_freq_ghz", "input_power_sweep_dbm"),
    "带内杂散": ("output_freq_ghz",),
    "带外杂散": ("output_freq_ghz",),
    "通道间隔离度": ("victim",),
    "单通道线性动态范围": ("snr_min_db",),
}

_LO_SWEEP_UNSUPPORTED = frozenset({"镜像抑制", "输入P1dB", "输出P1dB", "Psat"})
_VICTIM_CONTROL_FIELDS = ("switch_controls", "attenuator_controls")
_LINK_CONTROL_FIELDS = (*_VICTIM_CONTROL_FIELDS, "phase_shifter_controls")
_REMOVED_CONTROLS = {"switch_controls": "switch_bits", "attenuator_controls": "attenuator_bits"}

#: 旧版参数表留下、新版 exe 会报「未定义字段」的指标级字段 → 提示文案
_REMOVED_INDICATOR_FIELDS: dict[str, str] = {
    "orders": "HB 阶数已上移到链路级 orders，指标对象里不能再写（exe 报「未定义字段」）",
    "frequency_sweep_ghz": "新版没有这个通用扫频字段，用 input_freq_ghz（标量）/ input_power_sweep_dbm（{start,stop,step}）",
    "tone_frequencies_ghz": "新版指标字段里没有它，删掉",
    "peer_link": "已由 victim 取代（通道间隔离度）",
}


def _norm_name(s: Any) -> str:
    """指标名归一化：去空白 + 小写（吃 `输入P1dB` / `PSAT` / `输入 P1dB ` 这类写法差异）。"""
    return "".join(str(s).split()).lower()


#: 归一化指标名 → 14 项标准名
_INDICATOR_LOOKUP: dict[str, str] = {_norm_name(n): n for n in _MIXER_INDICATORS}

#: 链路必填字段（使用说明「链路级字段」表）
_LINK_REQUIRED: tuple[str, ...] = ("in_port", "out_port", "input_freq_ghz", "input_power_dbm", "lo", "orders")

#: 本振必填字段（使用说明「本振」表）
_LO_REQUIRED: tuple[str, ...] = ("instance", "freq_ghz", "power_dbm", "direction", "mode", "sweep_mode")

#: 最小可跑参数表（报错 hint 里直接给，省掉"靠报错反推结构"的几轮）
_MINIMAL_PROJECT: str = (
    '{"name":"<工程名>","epp":"<.epp 绝对路径>","links":[{"in_port":1,"out_port":2,'
    '"input_freq_ghz":[2,2.1,0.02],"input_power_dbm":-30,'
    '"orders":{"FREQ":5,"LO":5},'
    '"lo":[{"instance":"MIX1","freq_ghz":[20,20],"power_dbm":10,"direction":"down",'
    '"mode":"low","sweep_mode":"fixed"}],'
    '"indicators":[{"name":"变频增益"}]}]}'
)


def _is_num(v: Any) -> bool:
    """有限数值（排除 bool、NaN、Inf）。"""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:
        return False


def _range_reason(value: Any, *, allow_equal: bool = True, positive: bool = False) -> str:
    """校验 `[min, max]` 形式：合法返回空串，否则返回原因（**不含字段名**，由调用方拼 location）。

    新版 exe 对频率区间的要求是 `0 < min <= max`（LO 与 output_freq_ghz 都按「正频率区间」校验），
    `positive=True` 时在本地就把 `min <= 0` 拦下来；`allow_equal=False` 用于必须严格递增的场景。
    """
    if not isinstance(value, (list, tuple)) or len(value) != 2 or not all(_is_num(v) for v in value):
        return f"必须是 [min, max] 两个数值（当前 {value!r}）"
    if positive and value[0] <= 0:
        return f"必须是正频率（min > 0），当前 {value[0]}"
    if value[0] > value[1]:
        return f"min 不能大于 max（当前 {value[0]} > {value[1]}）"
    if not allow_equal and value[0] == value[1]:
        return (f"必须 min < max（当前 {value[0]} == {value[1]}）；固定频率也要写成递增小区间，"
                f"如 [{value[0]}, {value[1] + 0.1}]")
    return ""


def _freq_range_reason(value: Any) -> str:
    """校验链路输入频率 `[start, stop, step]` 三值：合法返回空串，否则返回原因（不含字段名）。

    新版 exe 的 `input_freq_ghz` 是 [start,stop,step]，硬规则 `0 < start <= stop`、`step > 0`
    （允许 start==stop：官方示例里有 [0.15,0.15,0.1] 的单点扫频）。
    """
    if not isinstance(value, (list, tuple)) or len(value) != 3 or not all(_is_num(v) for v in value):
        return f"必须是 [start, stop, step] 三个数值（当前 {value!r}）"
    start, stop, step = value[0], value[1], value[2]
    if start <= 0:
        return f"start 必须是正频率（> 0），当前 {start}"
    if start > stop:
        return f"start 不能大于 stop（当前 {start} > {stop}）"
    if step <= 0:
        return f"step 必须 > 0（当前 {step}）"
    return ""


def _missing_field(where: str, field: str) -> dict:
    """参数表缺字段 → LINK_MISSING_FIELD（点名补哪个，并给可抄的最小骨架）。"""
    resp = error_response(
        "LINK_MISSING_FIELD", f"{where} 缺少必填字段 {field!r}",
        hint=f"在 {where} 里补 {field!r}；字段名/单位见 describe_tool(run_mixer_simulation)。"
             f"可抄的最小骨架：{_MINIMAL_PROJECT}",
    )
    resp["missing_field"] = field
    return resp


def _invalid(where: str, reason: str) -> dict:
    """参数表结构不合法 → LINK_JSON_INVALID（带定位）。"""
    resp = error_response(
        "LINK_JSON_INVALID", f"{where} {reason}",
        hint="按 location 核对链路字段、LO 和 control 的结构；字段表见 describe_tool(run_mixer_simulation)",
    )
    resp["location"] = where
    return resp


def _aggregate(errors: list[dict]) -> dict | None:
    """多个预检错误 → 顶层取第一条 + error_count/all_errors（避免为 N 个错跑 N 轮）。"""
    if not errors:
        return None
    head = dict(errors[0])
    if len(errors) > 1:
        head["message"] = f"{head.get('message', '')}（另有 {len(errors) - 1} 处问题，见 all_errors）"
    head["error_count"] = len(errors)
    head["all_errors"] = errors
    return head


def _control_groups(
        chain: dict, label: str, fields: tuple[str, ...],
) -> Iterator[tuple[dict, str, tuple[str, ...]]]:
    yield chain, label, fields
    lo = chain.get("lo")
    if isinstance(lo, list):
        for j, stage in enumerate(lo):
            if isinstance(stage, dict):
                yield stage, f"{label}.lo[{j}]", ("switch_controls",)


def _check_control_list(container: dict, label: str, field: str, errors: list[dict]) -> dict[str, tuple[int, str]]:
    location = f"{label}.{field}"
    if (old := _REMOVED_CONTROLS.get(field)) is not None and old in container:
        errors.append(_invalid(f"{label}.{old}", f"已移除，请使用 {field} 和整数 control"))

    controls = container.get(field)
    if controls is None:
        return {}
    if not isinstance(controls, list):
        errors.append(_invalid(location, "必须是数组（无则可省略）"))
        return {}

    entries: dict[str, tuple[int, str]] = {}
    for j, item in enumerate(controls):
        loc = f"{location}[{j}]"
        if not isinstance(item, dict):
            errors.append(_invalid(loc, "必须是对象 {instance, control}"))
            continue
        if "bits" in item:
            errors.append(_invalid(f"{loc}.bits", "已移除，请填写非负整数 control"))
            continue
        instance = item.get("instance")
        control = item.get("control")
        if not isinstance(instance, str) or not instance.strip():
            errors.append(_invalid(f"{loc}.instance", "实例名必须是非空字符串"))
            continue
        if not isinstance(control, int) or isinstance(control, bool) or control < 0:
            errors.append(_invalid(f"{loc}.control", f"必须是非负整数（当前 {control!r}）"))
            continue
        instance = instance.strip()
        if instance in entries:
            errors.append(_invalid(f"{loc}.instance", f"{instance!r} 在 {field} 中重复"))
            continue
        entries[instance] = (control, loc)
    return entries


def _check_controls(chain: dict, label: str, fields: tuple[str, ...], errors: list[dict]) -> None:
    signal_switches: dict[str, tuple[int, str]] = {}
    lo_switches: dict[str, int] = {}
    for container, where, group_fields in _control_groups(chain, label, fields):
        groups = {field: _check_control_list(container, where, field, errors) for field in group_fields}
        switches = groups["switch_controls"]
        if container is chain:
            signal_switches = switches
            for field in group_fields[1:]:
                for instance in sorted(signal_switches.keys() & groups[field].keys()):
                    errors.append(_invalid(f"{where}.{field}", f"{instance!r} 同时出现在 switch_controls 与 {field}"))
            continue
        for instance, (control, loc) in switches.items():
            if instance in signal_switches:
                errors.append(_invalid(f"{loc}.instance", f"{instance!r} 已出现在链路 switch_controls 里"))
            previous = lo_switches.setdefault(instance, control)
            if previous != control:
                errors.append(_invalid(f"{loc}.control", f"同一本振开关 {instance!r} 在不同 LO 级的 control 必须一致"))


def _check_project(project: dict) -> dict | None:
    """校验链路、LO 控制项及指标，并汇总能在启动 exe 前定位的问题。

    路径寻路、频率规划和仿真由 exe 完成。

    **一次收集全部问题**：顶层 error_code / message 取第一条（与旧版单错行为兼容），
    另带 all_errors[] 列出全部，避免调用方为 N 个错跑 N 轮。

    副作用：指标名归一化后**就地写回** `ind["name"]`（`输入 P1dB`、`psat` 这类写法会被纠正成
    `输入P1dB`、`Psat`），保证传给 exe 的是 14 项标准名。
    """
    import difflib

    errors: list[dict] = []

    # links 非空/类型由 run_mixer_simulation 入口先拦（NO_LINKS / LINK_JSON_INVALID），此处只做遍历
    links = project.get("links") or []
    for i, link in enumerate(links):
        label = f"links[{i}]"

        # ---- 链路级必填字段（使用说明「链路级字段」表）----
        missing = [f for f in _LINK_REQUIRED if f not in link]
        for field in missing:
            errors.append(_missing_field(label, field))
        if missing:
            continue  # 缺顶层字段跳过深入校验，避免 KeyError

        for field in ("in_port", "out_port"):
            v = link[field]
            if not isinstance(v, int) or isinstance(v, bool) or v < 1:
                errors.append(_invalid(f"{label}.{field}",
                                       f"必须是 >=1 的整数端口号（当前 {v!r}）"))
        if isinstance(link["in_port"], int) and isinstance(link["out_port"], int) \
                and link["in_port"] == link["out_port"]:
            errors.append(_invalid(f"{label}.out_port",
                                   f"不能与 in_port 相同（当前都是 {link['in_port']}）"))
        input_range_error = _freq_range_reason(link["input_freq_ghz"])
        if input_range_error:
            errors.append(_invalid(f"{label}.input_freq_ghz", input_range_error))
        if not _is_num(link["input_power_dbm"]):
            errors.append(_invalid(f"{label}.input_power_dbm",
                                   f"必须是数值 dBm（当前 {link['input_power_dbm']!r}）"))

        # orders：链路级 HB 阶数，键值为正整数；FREQ2 随「交调抑制」指标一起废弃
        orders = link["orders"]
        if not isinstance(orders, dict) or not orders:
            errors.append(_invalid(f"{label}.orders", "必须是非空对象，如 {\"FREQ\":5,\"LO\":5}"))
        else:
            for k, v in orders.items():
                if str(k).upper() == "FREQ2":
                    errors.append(_invalid(
                        f"{label}.orders.{k}",
                        "FREQ2 已废弃（新版 exe 移除了「交调抑制」指标，会直接报"
                        "「交调抑制已移除，不支持 FREQ2」），删掉这个键"))
                    continue
                if not isinstance(v, int) or isinstance(v, bool) or v < 1:
                    errors.append(_invalid(f"{label}.orders.{k}",
                                           f"阶数必须是正整数（当前 {v!r}）"))

        # lo：非空数组，每级校验必填字段 + direction/mode/sweep_mode 枚举 + freq_ghz 形状
        lo = link["lo"]
        sweep_count = 0
        if not isinstance(lo, list) or not lo:
            errors.append(_invalid(f"{label}.lo",
                                   "必须是非空数组（按信号路径混频器顺序一一配对）"))
        else:
            for j, item in enumerate(lo):
                loc = f"{label}.lo[{j}]"
                if not isinstance(item, dict):
                    errors.append(_invalid(loc, "必须是对象（字段见 describe_tool 的 LoStage）"))
                    continue
                for field in _LO_REQUIRED:
                    if field not in item:
                        errors.append(_missing_field(loc, field))
                if not str(item.get("instance", "")).strip():
                    errors.append(_invalid(f"{loc}.instance", "混频器实例名不能为空"))
                if "freq_ghz" in item:
                    # exe：LO 必须是正频率区间（min>0、min<=max），fixed 还要求 min==max
                    reason = _range_reason(item["freq_ghz"], positive=True)
                    if not reason and item.get("sweep_mode") == "fixed":
                        lo_freq = item["freq_ghz"]
                        if isinstance(lo_freq, (list, tuple)) and len(lo_freq) == 2 \
                                and all(_is_num(v) for v in lo_freq) and lo_freq[0] != lo_freq[1]:
                            reason = (f"sweep_mode=fixed 必须是点频（min == max），"
                                      f"当前 [{lo_freq[0]}, {lo_freq[1]}]；跟踪扫频请改 sweep_mode=tracking")
                    if reason:
                        errors.append(_invalid(f"{loc}.freq_ghz", reason))
                if "power_dbm" in item and not _is_num(item["power_dbm"]):
                    errors.append(_invalid(f"{loc}.power_dbm",
                                           f"必须是数值 dBm（当前 {item['power_dbm']!r}）"))
                if "direction" in item and item["direction"] not in ("up", "down"):
                    errors.append(_invalid(f"{loc}.direction",
                                           f"只能是 up/down（当前 {item['direction']!r}）"))
                if "mode" in item and item["mode"] not in ("low", "high", "sum", "difference"):
                    errors.append(_invalid(f"{loc}.mode",
                                           f"只能是 low/high/sum/difference（当前 {item['mode']!r}）"))
                sweep_mode = item.get("sweep_mode")
                if "sweep_mode" in item and sweep_mode not in ("fixed", "tracking", "sweep"):
                    errors.append(_invalid(f"{loc}.sweep_mode",
                                           f"只能是 fixed、tracking 或 sweep（当前 {sweep_mode!r}）"))
                if sweep_mode == "sweep":
                    sweep_count += 1
                    step = item.get("step_freq_ghz")
                    if "step_freq_ghz" not in item:
                        errors.append(_missing_field(loc, "step_freq_ghz"))
                    elif not _is_num(step) or step <= 0:
                        errors.append(_invalid(f"{loc}.step_freq_ghz", "独立扫 LO 的步长必须是有限正数 GHz"))
                elif "step_freq_ghz" in item:
                    errors.append(_invalid(f"{loc}.step_freq_ghz", "仅 sweep 模式可填写"))
                bw = item.get("output_bw_ghz")
                if bw is not None and (not _is_num(bw) or bw < 0):
                    errors.append(_invalid(f"{loc}.output_bw_ghz", f"必须是非负数 GHz（当前 {bw!r}）"))

        if sweep_count > 1:
            errors.append(_invalid(f"{label}.lo", "一条链路最多一个 sweep 本振"))
        if sweep_count and not input_range_error and link["input_freq_ghz"][0] != link["input_freq_ghz"][1]:
            errors.append(_invalid(f"{label}.input_freq_ghz", "独立扫 LO 时输入必须是点频（start == stop）"))

        _check_controls(link, label, _LINK_CONTROL_FIELDS, errors)

        # ---- indicators：名称（归一化）+ 必填字段 + victim 形状 ----
        indicators = link.get("indicators")
        if indicators is None:
            errors.append(_missing_field(label, "indicators"))
            continue
        if not isinstance(indicators, list):
            errors.append(_invalid(f"{label}.indicators",
                                   f"必须是数组（当前 {indicators!r}）"))
            continue
        if not indicators:
            errors.append(_invalid(f"{label}.indicators",
                                   "必须是非空数组（exe 会报「必须是非空数组」；至少给一个指标）"))
            continue
        seen_indicators: set[str] = set()
        for j, ind in enumerate(indicators):
            where = f"{label}.indicators[{j}]"
            if not isinstance(ind, dict) or not ind.get("name"):
                errors.append(error_response(
                    "LINK_JSON_INVALID",
                    f"{where} 必须是含 name 的对象",
                    hint="每个指标是 {\"name\": \"<指标名>\", ...该指标字段}；14 个合法名与字段见 describe_tool(run_mixer_simulation)"))
                continue
            raw_name = str(ind["name"])
            name = _INDICATOR_LOOKUP.get(_norm_name(raw_name))
            if name is None:
                close = difflib.get_close_matches(_norm_name(raw_name), list(_INDICATOR_LOOKUP), n=1, cutoff=0.6)
                suggest = f"，是否想传 {_INDICATOR_LOOKUP[close[0]]!r}？" if close else ""
                resp = error_response(
                    "UNKNOWN_INDICATOR",
                    f"{where} 的指标名 {raw_name!r} 不存在{suggest}",
                    hint=f"合法指标共 {len(_MIXER_INDICATORS)} 个：{'、'.join(_MIXER_INDICATORS)}",
                )
                if close:
                    resp["did_you_mean"] = _INDICATOR_LOOKUP[close[0]]
                resp["valid_indicators"] = list(_MIXER_INDICATORS)
                errors.append(resp)
                continue
            if name != raw_name:  # 归一化命中（如 `输入 p1db`）：写回 exe 的原名，别让它再拒一次
                ind["name"] = name
                _logger.info("指标名归一化: %r -> %r (%s)", raw_name, name, where)
            if name in seen_indicators:
                errors.append(_invalid(f"{where}.name",
                                       f"同一链路里 {name!r} 重复（exe 会报「同一链路内指标名不能重复」）"))
            seen_indicators.add(name)
            if sweep_count and name in _LO_SWEEP_UNSUPPORTED:
                errors.append(_invalid(f"{where}.name", f"{name} 不支持独立扫 LO，请按 LO 点拆成 fixed 工况"))

            for field, why in _REMOVED_INDICATOR_FIELDS.items():
                if field in ind:
                    errors.append(_invalid(f"{where}.{field}", why))

            for field in _INDICATOR_REQUIRES.get(name, ()):
                if field in ind:
                    continue
                resp = _missing_field(f"{label} 的指标 {name!r}", field)
                if field == "input_freq_ghz":
                    resp["message"] += "（指标级必须是标量 GHz，链路级 input_freq_ghz 是 [start,stop,step] 不能替代）"
                    resp["hint"] = f"在 {where} 里补 \"input_freq_ghz\": <数值 GHz>，如 35.0"
                elif field == "output_freq_ghz":
                    resp["hint"] = f"在 {where} 里补 \"output_freq_ghz\": [min, max]（最终输出频带 GHz）"
                elif field == "victim":
                    resp["hint"] = f"在 {where} 里补 \"victim\": {{in_port, out_port, lo, ...}}（受害链路对象）"
                else:
                    resp["message"] += "（写在指标对象里）"
                errors.append(resp)

            if "input_freq_ghz" in ind and not _is_num(ind["input_freq_ghz"]):
                errors.append(_invalid(f"{where}.input_freq_ghz",
                                       f"必须是标量 GHz 数值（当前 {ind['input_freq_ghz']!r}）"))
            elif _is_num(ind.get("input_freq_ghz")):
                band = link["input_freq_ghz"]
                if isinstance(band, (list, tuple)) and len(band) == 3 and all(_is_num(v) for v in band):
                    pin = ind["input_freq_ghz"]
                    if not band[0] <= pin <= band[1]:
                        errors.append(_invalid(
                            f"{where}.input_freq_ghz",
                            f"必须位于链路输入频率范围 [{band[0]}, {band[1]}] 内（当前 {pin}）"))

            if "output_freq_ghz" in ind and (reason := _range_reason(ind["output_freq_ghz"], positive=True)):
                errors.append(_invalid(f"{where}.output_freq_ghz", reason))

            if "input_power_sweep_dbm" in ind:
                sweep = ind["input_power_sweep_dbm"]
                if not isinstance(sweep, dict) or not all(k in sweep for k in ("start", "stop", "step")):
                    errors.append(_invalid(f"{where}.input_power_sweep_dbm",
                                           "必须是对象 {start, stop, step}（dBm）"))
                elif not all(_is_num(sweep[k]) for k in ("start", "stop", "step")):
                    errors.append(_invalid(f"{where}.input_power_sweep_dbm",
                                           "start/stop/step 必须是有限数值（dBm）"))
                elif sweep["step"] <= 0:
                    errors.append(_invalid(f"{where}.input_power_sweep_dbm.step",
                                           f"step 必须 > 0（当前 {sweep['step']}）"))

            if name == "通道间隔离度" and "victim" in ind:
                victim = ind["victim"]
                victim_label = f"{where}.victim"
                if not isinstance(victim, dict):
                    errors.append(_invalid(victim_label, "必须是受害链路对象 {in_port, out_port, lo, ...}"))
                    continue
                for field in ("in_port", "out_port"):
                    port = victim.get(field)
                    if not isinstance(port, int) or isinstance(port, bool) or port < 1:
                        errors.append(_invalid(f"{victim_label}.{field}", "必须是大于等于 1 的整数端口号"))
                victim_lo = victim.get("lo")
                if not isinstance(victim_lo, list) or (isinstance(lo, list) and len(victim_lo) != len(lo)):
                    errors.append(_invalid(f"{victim_label}.lo", "须提供本振数组，级数与源链路一致"))
                else:
                    for k, stage in enumerate(victim_lo):
                        instance = stage.get("instance") if isinstance(stage, dict) else None
                        if not isinstance(instance, str) or not instance.strip():
                            errors.append(_invalid(f"{victim_label}.lo[{k}].instance", "混频器实例名必须是非空字符串"))
                _check_controls(victim, victim_label, _VICTIM_CONTROL_FIELDS, errors)

    return _aggregate(errors)


# ── 网表一致性预检（端口 / 开关实例 / LO 数量）───────────────────────────────
#: 网表里出现即算「混频器」的器件类型
_MIXER_TYPES = ("TableMixer", "MixerDevice", "Mixer2", "Mixer", "MixerWithLO")

#: component.json 的 type 命中这些词才算「开关类」器件（只用于 hint 排序，**不用于放行判断**）
_SWITCH_TYPE_HINTS = ("SP1T", "SP2T", "SP3T", "SP4T", "SPDT", "SPST", "开关", "SWITCH")


def _read_component_types(epp_dir: Path) -> dict[str, str]:
    """component.json: model → type（如 NC16103C_3040 → SP1T）。读不到返回空 dict。"""
    try:
        raw = json.loads((epp_dir / "component.json").read_text(encoding="utf-8", errors="ignore"))
    except (OSError, json.JSONDecodeError):
        return {}
    types: dict[str, str] = {}
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and item.get("model"):
                types[str(item["model"])] = str(item.get("type") or "")
    return types


def _read_netlist_facts(netlist_path: Path) -> dict[str, Any]:
    """读取端口号、控制字段的器件实例和混频器数量。"""
    try:
        text = netlist_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    comp_types = _read_component_types(netlist_path.parent)
    ports: set[int] = set()
    controls: set[str] = set()
    legacy_controls: set[str] = set()
    switch_like: set[str] = set()
    mixer_instances: list[str] = []
    mixers = 0
    for line in text.splitlines():
        line = line.lstrip()
        if line.startswith("Port:"):
            m = re.search(r"\bNum=(\d+)", line)
            if m:
                ports.add(int(m.group(1)))
            continue
        m = re.match(r"(\w+):(\S+)\s", line)
        if not m:
            continue
        dev_type, inst = m.group(1), m.group(2)
        if dev_type in _MIXER_TYPES:
            mixers += 1
            mixer_instances.append(inst)
        if re.search(r"(?<!\S)Control\s*=\s*[0-9]+(?=\s|$)", line):
            controls.add(inst)
            mm = re.search(r'Model="([^"]+)"', line)
            model_type = comp_types.get(mm.group(1), "").upper() if mm else ""
            if any(h in model_type for h in _SWITCH_TYPE_HINTS):
                switch_like.add(inst)
        elif re.search(r'(?<!\S)Bits\s*=\s*(?:"[01]+"|[01]+)(?=\s|$)', line):
            legacy_controls.add(inst)
    return {"ports": ports, "controls": controls, "legacy_controls": legacy_controls,
            "switch_like": switch_like, "mixers": mixers, "mixer_instances": mixer_instances}


def _netlist_chain_errors(
        chain: dict, label: str, fields: tuple[str, ...], facts: dict[str, Any],
) -> Iterator[dict]:
    for field in ("in_port", "out_port"):
        port = chain.get(field)
        if facts["ports"] and port not in facts["ports"]:
            yield error_response(
                "PORT_NOT_FOUND",
                f"{label}.{field}={port} 不在网表端口里",
                hint=f"网表可用端口号：{sorted(facts['ports'])}（取自 Port 行的 Num= 值）",
            )
    for container, where, group_fields in _control_groups(chain, label, fields):
        for field in group_fields:
            for j, item in enumerate(container.get(field) or []):
                instance = item["instance"].strip()
                if instance in facts["controls"]:
                    continue
                location = f"{where}.{field}[{j}].instance"
                if instance in facts["legacy_controls"]:
                    yield error_response(
                        "SWITCH_NOT_FOUND",
                        f"{location}={instance!r} 已在网表中，使用旧字段 Bits，缺少 Control",
                        hint="请用支持 Control 的 EDI 重新导出 .epp 同目录的 netlist.log，然后重试。",
                        location=location, instance=instance, netlist_field="Bits", expected_field="Control",
                    )
                    continue
                candidates = facts["switch_like"] if field == "switch_controls" else set()
                shown = sorted(candidates or facts["controls"])[:20]
                yield error_response(
                    "SWITCH_NOT_FOUND",
                    f"{location}={instance!r} 不在网表带 Control 的实例里",
                    hint=f"核对实例名和新版网表的 Control 参数。可用实例（最多 20 个）：{shown}",
                )


def _check_netlist_consistency(
        project: dict, netlist_path: Path, *, facts: dict | None = None,
) -> dict | None:
    """在启动 exe 前核对网表端口、控制项和本振级数。"""
    if facts is None:
        facts = _read_netlist_facts(netlist_path)
    if not facts:
        return None
    errors: list[dict] = []
    for i, link in enumerate(project.get("links") or []):
        label = f"links[{i}]"
        errors.extend(_netlist_chain_errors(link, label, _LINK_CONTROL_FIELDS, facts))
        for j, indicator in enumerate(link.get("indicators") or []):
            if indicator.get("name") == "通道间隔离度":
                errors.extend(_netlist_chain_errors(
                    indicator["victim"], f"{label}.indicators[{j}].victim", _VICTIM_CONTROL_FIELDS, facts,
                ))
        lo = link.get("lo") or []
        if facts["mixers"] and len(lo) > facts["mixers"]:
            errors.append(error_response(
                "LO_COUNT_MISMATCH",
                f"links[{i}].lo 给了 {len(lo)} 个本振，但网表里只有 {facts['mixers']} 个混频器",
                hint="lo[] 按寻路得到的混频器顺序一一配对，多给的会被忽略；请核对数量",
            ))
        # orders 的本振阶数必须按本振逐个命名（多级 = LO1/LO2…）—— exe 会硬性要求，
        # 只写 {"FREQ":5,"LO":5} 在双混频工程上会被它退回。
        # 级数按**链路自己声明的 lo[]** 算：多通道工程网表混频器总数 > 单条路径级数
        # （两通道各 1 个混频器 ⇒ 网表 2 个），按总数算会逼用户给 LO1+LO2，属误拦（2026-12-02 实测）。
        n_lo = len(lo) or facts["mixers"]
        orders = link.get("orders")
        if n_lo > 1 and isinstance(orders, dict):
            have = {str(k).upper() for k in orders}
            want = [f"LO{k}" for k in range(1, n_lo + 1)]
            missing = [k for k in want if k not in have]
            if missing:
                skeleton = {k: 5 for k in ["FREQ"] + want}
                errors.append(error_response(
                    "ORDERS_MISSING_LO",
                    f"links[{i}].orders 缺少本振阶数 {missing}"
                    f"（该链路 lo[] 有 {n_lo} 级，exe 要求逐本振给阶数）",
                    hint=f"按 {'/'.join(skeleton)} 逐个给阶数，例如 {skeleton}；"
                         "本振名取自网表 LO 源（多级就是 LO1/LO2），单级混频写 {\"FREQ\":5,\"LO\":5} 即可",
                ))
    return _aggregate(errors)


def _inspect_mixer_project(project: MixerProject | dict) -> tuple[dict, dict, dict | None]:
    """复用参数表和网表校验，并返回预检所需的网表事实。"""
    # 保留明确传入的值，便于区分遗漏字段和显式填入的无效值。
    if isinstance(project, MixerProject):
        project = project.model_dump(exclude_unset=True)
    elif isinstance(project, dict):
        project = deepcopy(project)

    # 1. project 参数表 + epp 校验
    if not isinstance(project, dict) or not project:
        return {}, {}, error_response(
            "INVALID_PARAMETERS",
            "project 必须是非空对象：{\"name\": 工程名, \"epp\": \".epp 绝对路径\", "
            "\"links\": [{\"in_port\": ..., \"out_port\": ..., \"lo\": [...], \"indicators\": [...]}]}；"
            "完整字段表见 describe_tool(run_mixer_simulation)")
    epp = project.get("epp")
    if not isinstance(epp, str) or not epp.strip():
        return {}, {}, error_response("INVALID_PARAMETERS", "project.epp 必须是 .epp 绝对路径字符串")
    resolved_epp, err = require_file(epp, (".epp",))
    if err:
        return {}, {}, err
    links = project.get("links")
    if not isinstance(links, list) or not links:
        return {}, {}, error_response("NO_LINKS", "project.links 必须是非空数组（至少一条链路）",
                                      hint="至少给一条链路：{\"in_port\": ..., \"out_port\": ..., \"lo\": [...], \"indicators\": [...]}；"
                                           "结构见 describe_tool(run_mixer_simulation)")
    if not all(isinstance(x, dict) for x in links):
        return {}, {}, error_response("LINK_JSON_INVALID",
                                      "project.links 每项必须是对象（含 in_port/out_port/lo/indicators）")
    if err := _check_project(project):
        return {}, {}, err

    # 1b. 工程布局预检（使用说明「前置条件」）：netlist.log 必须在 epp 同目录，exe 固定从这里读、
    #     没有 CLI 覆盖；提前拦掉可省一次子进程启动与含糊的失败。
    #     2026-12-01 版 exe 已不读 component.json（整包无该字符串），所以它只作为可选的
    #     「开关类实例」提示来源，缺了不拦。
    epp_dir = Path(resolved_epp).parent
    netlist = epp_dir / "netlist.log"
    evidence = {"epp": resolved_epp, "netlist": str(netlist)}
    if not netlist.is_file():
        return project, evidence, error_response(
            "FILE_NOT_FOUND",
            f"{epp_dir} 下缺少 netlist.log（exe 固定从 epp 同目录读网表，无 CLI 覆盖）",
            hint="在 EDI 里导出工程后把 netlist.log 放到 .epp 同目录；也可用 export_project_netlist 生成",
            expected_path=str(netlist))

    facts = _read_netlist_facts(netlist)
    evidence["netlist_facts"] = facts
    return project, evidence, _check_netlist_consistency(project, netlist, facts=facts)


def _check_mixer_execution_parameters(workers: int, timeout_seconds: int) -> dict | None:
    # 2. 校验执行参数
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        return error_response("INVALID_PARAMETERS", "workers 必须是正整数")
    if (isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int)
            or not 1 <= timeout_seconds <= 3600):
        return error_response("INVALID_PARAMETERS", "timeout_seconds 必须是 1 到 3600 之间的整数")
    return None


def _check_mixer_edi() -> dict | None:
    # EDI gRPC 必须就绪，默认地址为 127.0.0.1:50055。
    host, _, port = EDA_GRPC_SERVER.rpartition(":")
    host = host.strip("[]")
    try:
        grpc_port = int(port)
    except ValueError:
        grpc_port = 0
    if not host or not 1 <= grpc_port <= 65535:
        return error_response("INVALID_EDI_GRPC_TARGET", "EDI gRPC 地址格式或端口无效",
                              hint="检查 EDA_GRPC_SERVER，默认地址为 127.0.0.1:50055。",
                              target=EDA_GRPC_SERVER)
    if not tcp_port_open(host, grpc_port):
        return error_response(
            "EDA_GRPC_OFFLINE",
            f"EDI 的 gRPC 服务未就绪（{EDA_GRPC_SERVER} 连不上），混频仿真需要从 EDI 取网表，请先启动 EDI 软件",
            hint="启动 EDI（或先用 launch_edi）并确认 /ready 的 grpc 为 online 后重试",
            next_actions=[{"tool": "get_service_status", "arguments": {}}])
    return None


@mcp.tool()
def preflight_mixer_simulation(project: MixerProject) -> dict[str, Any]:
    """只读预检混频参数、网表端口和控制项，以及 EDI、仿真程序和 ADS 安装环境。

    本地检查与 EDI 连通检查分开执行。返回 `ready`、`blockers`、`warnings`、
    `checks` 和可用的网表事实。无需运行 ADS 或创建结果目录。

    Args:
        project: 与 run_mixer_simulation 相同的工程参数表（name、epp、links）。
    """
    normalized, evidence, local_error = _inspect_mixer_project(project)
    facts = evidence.pop("netlist_facts", None)
    edi_error = _check_mixer_edi()
    executable_present = Path(MIXER_SIMULATION_PATH).is_file()
    ads_path = detect_ads_path()
    if not executable_present:
        exe_error = error_response("EXE_NOT_FOUND", "未找到混频仿真程序",
                                   path=MIXER_SIMULATION_PATH)
    else:
        exe_error = None
    blockers = [error for error in (local_error, edi_error, exe_error) if error]
    warnings = []
    if facts is not None and not facts.get("ports"):
        warnings.append("未从网表识别出端口号，无法离线核对链路端口。")
    if not ads_path:
        warnings.append("未探测到 ADS 安装目录，核对 EDI 中的 ADS 配置。")
    if facts:
        evidence["netlist_facts"] = {
            "ports": sorted(facts["ports"]),
            "control_instances": sorted(facts["controls"]),
            "legacy_bits_instances": sorted(facts["legacy_controls"]),
            "mixer_instances": facts["mixer_instances"],
        }
    if normalized:
        evidence["links"] = normalized["links"]
    ready = not blockers and bool(facts and facts["ports"])
    edi_status = "reachable"
    if edi_error:
        edi_status = "offline" if edi_error["error_code"] == "EDA_GRPC_OFFLINE" else "invalid_configuration"
    return {
        "success": True,
        "ready": ready,
        "message": "混频预检通过" if ready else "混频预检未通过，请查看阻断项和提示",
        "checks": {
            "project_and_netlist": "blocked" if local_error else (
                "checked" if facts and facts["ports"] else "unverified"),
            "edi_grpc": edi_status,
            "mixer_executable": "present" if executable_present else "missing",
            "ads_installation": "detected" if ads_path else "unverified",
            "ads_license": "unchecked",
            "frequency_plan": "unchecked",
        },
        "blockers": blockers,
        "warnings": warnings,
        "project": evidence,
        "ads_path": ads_path,
    }


@mcp.tool()
@per_tool_mutex
@prune_empty_default_dirs
def run_mixer_simulation(
        project: MixerProject,
        out_dir: str = "",
        workers: int = 10,
        timeout_seconds: int = 1800,
) -> dict[str, Any]:
    """批量仿真 EDI 混频链路，支持上变频、下变频、多级、多通道和独立扫 LO。纯射频用 run_tr_simulation。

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


    """
    project, _, error = _inspect_mixer_project(project)
    if error:
        return error
    if error := _check_mixer_execution_parameters(workers, timeout_seconds):
        return error
    if error := _check_mixer_edi():
        return error

    # 5. 先序列化参数表，再为本轮分配输出目录。
    try:
        project_json = json.dumps(project, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        return error_response("LINK_JSON_INVALID", f"project 含无法 JSON 序列化的值: {exc}")

    requested_dir = out_dir
    try:
        if isinstance(requested_dir, str) and requested_dir.strip():
            destination = Path(requested_dir)
            try:
                destination.mkdir(parents=True)
            except FileExistsError:
                if not destination.is_dir():
                    raise
                out_dir = result_subdir(f"{destination.name}_run", parent=destination.parent)
        else:
            out_dir = result_subdir("run_mixer_simulation")
    except (OSError, RuntimeError) as exc:
        return error_response("OUTPUT_DIR_CREATE_FAILED", f"无法创建混频仿真结果目录: {exc}",
                              requested_out_dir=requested_dir)

    # 6. exe 只接收参数表文件、实际输出目录和 worker 数。
    try:
        with tempfile.TemporaryDirectory(prefix="edi_mixer_", dir=result_dir(),
                                         ignore_cleanup_errors=True) as tmp_dir:
            project_file = Path(tmp_dir) / "project.json"
            project_file.write_text(project_json, encoding="utf-8")
            args = ["--project", str(project_file), "--out", out_dir, "--workers", str(workers)]
            run = run_exe(MIXER_SIMULATION_PATH, args, timeout_seconds)
    except ExeNeedsElevation as exc:
        return error_response(
            "EXE_NEEDS_ELEVATION", str(exc), retryable=True,
            exe=MIXER_SIMULATION_PATH, winerror=740,
            hint="核对仿真程序的部署版本和运行账户权限")
    except RuntimeError as exc:
        response = error_response(
            "TOOL_TIMEOUT", str(exc), out_dir=out_dir,
            hint="求解结果未知。先检查本轮产物和 ADS 求解进程，确认任务已结束后再决定是否重跑。",
            next_actions=[
                {"tool": "get_service_logs", "arguments": {"source": "mcp", "keyword": "run_mixer_simulation"}}],
        )
        response["outcome_known"] = False
        return response
    except ValueError as exc:
        return error_response("INVALID_PARAMETERS", str(exc))
    except FileNotFoundError as exc:
        return error_response("EXE_NOT_FOUND", str(exc), mixer_simulation_path=MIXER_SIMULATION_PATH,
                              hint="确认 EDI 安装目录下 simulation_tool/mixer_simulation/mixer_simulation.exe 存在")
    except OSError as exc:
        return error_response("EXE_START_FAILED", str(exc), mixer_simulation_path=MIXER_SIMULATION_PATH)

    # 7. 解析结果：新版 exe 的 stdout 只有摘要 {status, condition_count, runs}，
    #    全量 results[]/indicators[] 在 <out>/response.json 里，要单独读。
    summary = run["json"] if isinstance(run["json"], dict) else {}
    data = _read_out_json(out_dir, "response.json") or summary
    if not data:
        return error_response(
            "SIMULATION_EXECUTION_FAILED",
            run["json_error"] or "exe 未输出合法 JSON 且 <out>/response.json 不存在",
            stdout=run["stdout"], stderr=run["stderr"], return_code=run["returncode"], out_dir=out_dir,
        )
    status = data.get("status") or summary.get("status", "")
    results = data.get("results") or []
    failures = _extract_failures(results)
    indicators = data.get("indicators") or []
    # 合法 0（无工况）不能当缺失：or 会把 0 当 falsy 去取 summary 的陈旧非零值
    condition_count = data.get("condition_count")
    if condition_count is None:
        condition_count = summary.get("condition_count")

    # 8. 失败判定（2026-12-01 版 exe 口径）：
    #    ① 命令级失败（参数/工程预检）：只回 {status:failed, errors[]}，没有 results/indicators → 报错；
    #    ② 频率规划没推出工况（condition_count=0）且无任何指标 → 报错；
    #    ③ 其余 status=failed 只是「有指标 incomplete/failed」——带内杂散无产物、P1dB 无压缩点这类
    #       都是 exe 明示的有效状态，结果仍可用 → 走成功分支，status 原样带出并在 warnings 点名。
    out_path = Path(out_dir)
    error_tail = ""
    if out_path.is_dir():
        err_file = out_path / "error.json"
        if err_file.is_file():
            try:
                error_tail = err_file.read_text(encoding="utf-8", errors="replace")[:2000]
            except OSError:
                error_tail = ""
    # 命令级失败（参数/工程预检）写 error.json 的 errors[]；仿真级失败在 results[].failure
    err_items = data.get("errors") or []
    if not err_items and error_tail:
        try:
            err_items = (json.loads(error_tail) or {}).get("errors") or []
        except (json.JSONDecodeError, AttributeError):
            err_items = []
    no_useful_result = not indicators and (condition_count in (0, None) or bool(failures))
    # 所有工况都失败（每个 results[] 都带 failure）也算没结果 —— 别让 agent 对着一堆空指标猜
    all_conditions_failed = bool(results) and len(failures) == len(results)
    if err_items or no_useful_result or all_conditions_failed:
        fail_msg = _failure_message(data, failures, err_items, error_tail)
        resp = error_response(
            "SIMULATION_EXECUTION_FAILED",
            fail_msg,
            hint=("先看 failures 里各工况的 error（或 error.json）——器件/模型问题通常不可重试；"
                  "其次确认 EDI 已打开目标工程、epp 同目录有最新 netlist.log、ADS 许可可用"),
            mixer_failures=failures, out_dir=out_dir, return_code=run["returncode"],
        )
        if err_items:
            resp["errors"] = err_items
        return resp

    # 9. 成功（status 可能仍是 failed：那是「指标非 ok」，不是「没结果」）
    artifacts, _report_artifacts, truncated = collect_simulation_artifacts(
        out_dir, "run_mixer_simulation", _KEY_EXT, _MAX_ARTIFACTS)

    non_ok = _non_ok_indicators(indicators)
    gain_points = _gain_points(results)
    warnings: list[str] = []
    if failures:
        warnings.append(f"有 {len(failures)} 个工况失败，详见 failures 字段。")
    if non_ok:
        head = "、".join(f"{x['indicator']}({x['status']})" for x in non_ok[:6])
        more = f" 等 {len(non_ok)} 项" if len(non_ok) > 6 else ""
        warnings.append(
            f"status={status or 'failed'} 来自 {len(non_ok)} 项非 ok 指标：{head}{more}。"
            "incomplete 多为「无有效产物 / 数值底 / 依赖缺失」，是 exe 判定的有效状态，结果仍可用；"
            "逐项原因见 non_ok_indicators[].detail（包装层已从嵌套里捞出），原始明细见 indicators[]。")
    if truncated:
        warnings.append(f"结果目录文件较多，artifacts 只列了前 {_MAX_ARTIFACTS} 个关键文件（完整清单见 out_dir）。")
    if model_limited := _model_limit_note(non_ok):
        warnings.append(model_limited)
    if floor_warn := _numeric_floor_warning(indicators):
        warnings.append(floor_warn)

    summary_parts = [f"{condition_count or 0} 个工况"]
    if indicators or not gain_points:
        summary_parts.append(f"{len(indicators)} 项指标汇总")
    if gain_points:
        summary_parts.append(f"返回 {len(gain_points)} 个变频增益点")
    message = "混频仿真完成：" + "、".join(summary_parts)
    if status == "failed":
        message += "（status=failed：有指标非 ok，见 warnings / non_ok_indicators）"
    elif failures:
        message += "（有工况失败，详见 failures）"

    resp: dict[str, Any] = {
        "success": True,
        "out_dir": out_dir,
        "status": status or "ok",
        "condition_count": condition_count,
        "indicators": indicators,
        "non_ok_indicators": non_ok,
        "gain_points": gain_points,
        "failures": failures,
        "artifacts": artifacts,
        "message": message,
    }
    if warnings:
        resp["warnings"] = warnings
    return resp


def _read_out_json(out_dir: str, filename: str) -> dict:
    """读 `<out>/<filename>`（UTF-8 JSON），读不到/解析失败返回空 dict。"""
    try:
        return json.loads((Path(out_dir) / filename).read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError, AttributeError):
        return {}


def _extract_failures(results: list) -> list:
    """从新版 `results[]` 提取失败工况，映射成旧 `{id, indicator, error}` 口径。

    新版 exe 把「失败工况」从独立的 `failures[]` 改成了 `results[]`（每个工况一条，
    失败时带 `failure:{stage,code,reason}`）。这里把 `status!="ok"` 或带 `failure` 的挑出来，
    给 `_fmt_failures` 与返回体的 `failures` 用。
    """
    out: list[dict] = []
    for r in results or []:
        if not isinstance(r, dict):
            continue
        failure = r.get("failure")
        if r.get("status") == "ok" and not failure:
            continue
        if isinstance(failure, dict):
            reason = failure.get("reason") or failure.get("code") or failure.get("stage") or ""
        else:
            reason = ""
        out.append({"id": r.get("condition_id", ""),
                    "indicator": r.get("indicator", ""), "error": reason})
    return out


def _failure_message(data: dict, failures: list, err_items: list, error_tail: str) -> str:
    """失败原因按可信度择优：errors[] > failures[] > error.json 原文 > 空工况推断 > 兜底。

    exe 对「频率规划推不出工况」不给 errors（实测 input_freq=[50,55] 时只回
    status=failed + condition_count=0），这时补一句可操作的判断，别只丢「混频仿真失败」。
    """
    if err_items:
        return _fmt_errors(err_items)
    if failures:
        return _fmt_failures(failures)
    if error_tail:
        return error_tail[:500]
    if isinstance(data, dict) and data.get("condition_count") == 0:
        return ("工况矩阵为空（condition_count=0）：频率规划没推出任何工况 —— "
                "通常是 input_freq_ghz 与 lo 的组合超出器件/滤波器范围，或 out_port 频段对不上")
    return "混频仿真失败（exe 未给出 errors/failures 明细）"


def _fmt_errors(errors: list) -> str:
    """把 exe 的 errors[{location, reason}] 拼成「字段: 原因」，最多 3 条。"""
    parts: list[str] = []
    for e in errors[:3]:
        if isinstance(e, dict):
            parts.append(f"{e.get('location', '?')}: {e.get('reason', '?')}")
        else:
            parts.append(str(e))
    tail = f"（另有 {len(errors) - 3} 条）" if len(errors) > 3 else ""
    return "；".join(parts) + tail


#: 非 ok 指标没给原因时，按指标类型补一句可操作判断（exe 只报状态，不解释原因）
_INCOMPLETE_HINTS: dict[str, str] = {
    "输入P1dB": "扫描范围内没出现 1 dB 压缩点：把 input_power_sweep_dbm.stop 调高，覆盖压缩区",
    "输出P1dB": "扫描范围内没出现 1 dB 压缩点：把 input_power_sweep_dbm.stop 调高，覆盖压缩区",
    "Psat": "扫描范围内没出现饱和平台：把 input_power_sweep_dbm.stop 调高，让输出进入平台区",
    "带内杂散": "output_freq_ghz 频带内没有非主信号产物（属有效状态）",
    "带外杂散": "output_freq_ghz 之外没有有效产物（属有效状态）",
    "带内杂散抑制": "缺少可用的「带内杂散」结果",
    "带外杂散抑制": "缺少可用的「带外杂散」结果",
    "本振泄漏": "LO 分量低于数值底（−300 dBm），当前配置判读不出",
    "噪声": "噪声系数计算失败或落在数值底",
    "镜像抑制": "镜像产物低于数值底，判读不出抑制量",
    "增益平坦度": "至少需要两个输入频点",
    "单通道线性动态范围": "依赖的 输入P1dB / 噪声 / 末级 output_bw_ghz 不完整",
    "通道间隔离度": "源/受害链路的外部 LO 端口不匹配，或受害输出低于数值底",
}

#: 这些指标的 incomplete 常常是「理想模型没有该效应」，不是仿真失败。
#: 判定看 `detail` 的文本特征（不是看它是否等于提示）—— exe 有时确实会给一句
#: `LO line below -300 dBm` 这类「低于数值底」的原因，那同样属于模型没有该效应；
#: 而真是接线/端口问题（如 LO 端口不匹配）时文本不含这些特征，不会被误归因。
_MODEL_LIMIT_INDICATORS: dict[str, str] = {
    "本振泄漏": "理想 Mixer2 不产生 LO 泄漏分量",
    "输入P1dB": "器件模型没有压缩特性（Psat / GainComp 未设或阈值过高）",
    "输出P1dB": "器件模型没有压缩特性（Psat / GainComp 未设或阈值过高）",
    "Psat": "器件模型没有饱和特性",
    "镜像抑制": "镜像产物低于数值底，模型未给镜频响应",
    "带内杂散": "理想模型不产生杂散产物",
    "带外杂散": "理想模型不产生杂散产物",
    "噪声": "模型未给 NF / NFmin",
}

#: 每个指标「模型没有该效应」时 detail 里会出现的特征串
_MODEL_LIMIT_PATTERNS: dict[str, tuple[str, ...]] = {
    "本振泄漏": ("below -300", "低于数值底", "数值底"),
    "输入P1dB": ("没出现 1 dB 压缩点", "无压缩点"),
    "输出P1dB": ("没出现 1 dB 压缩点", "无压缩点"),
    "Psat": ("没出现饱和平台", "无饱和"),
    "镜像抑制": ("低于数值底", "数值底"),
    "带内杂散": ("属有效状态", "没有非主信号产物"),
    "带外杂散": ("属有效状态", "没有有效产物"),
    "噪声": ("数值底", "计算失败"),
}


def _model_limit_note(non_ok: list) -> str:
    """把「模型没有该效应」导致的 incomplete 单独归因，避免被读成仿真失败。"""
    hits: list[str] = []
    for item in non_ok or []:
        name = item.get("indicator")
        detail = str(item.get("detail") or "")
        patterns = _MODEL_LIMIT_PATTERNS.get(name) or ()
        if name in _MODEL_LIMIT_INDICATORS and any(p in detail for p in patterns):
            hits.append(f"{name}（{_MODEL_LIMIT_INDICATORS[name]}）")
    if not hits:
        return ""
    return ("以下 incomplete 属**器件模型能力限制**、不是仿真失败：" + "、".join(hits) +
            "。要拿到这些指标，换用带相应特性的模型（Psat / NF / LO 泄漏 / 镜频参数），"
            "或按 detail 提示调整功率扫描范围 / 输出频带后重跑；同批其它指标仍然可信。")


#: 嵌套结构里值得做「数值底」判定的键（min/max 是旧版口径，保留兼容）。
#: 刻意不含 `lo_dbm` / `carrier_dbm`：LO 泄漏量本身就以 −300 dBm 表示「低于数值底」，
#: 那是正常状态，算进来会对每个无泄漏工程误报「规划与边带不一致」。
_NESTED_NUM_KEYS = ("value", "value_dbc", "min", "max", "min_gain_db", "max_gain_db",
                    "mean_gain_db", "worst_suppression", "gain_db", "pout_dbm")


def _nested_values(obj: object, keys: tuple[str, ...], depth: int = 0):
    """递归收集 `keys` 里的数值（新版 exe 的数值/原因常埋在 per_lo/per_point/points 里）。"""
    if depth > 4:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and isinstance(v, (int, float)) and not isinstance(v, bool):
                yield k, v
            else:
                yield from _nested_values(v, keys, depth + 1)
    elif isinstance(obj, list):
        for v in obj[:50]:
            yield from _nested_values(v, keys, depth + 1)


def _first_nested_text(obj: object, keys: tuple[str, ...] = ("reason", "message"),
                       depth: int = 0) -> str:
    """从指标的嵌套结构里捞第一条非空原因（顶层没有时用）。"""
    if depth > 4:
        return ""
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        for v in obj.values():
            if found := _first_nested_text(v, keys, depth + 1):
                return found
    elif isinstance(obj, list):
        for v in obj[:50]:
            if found := _first_nested_text(v, keys, depth + 1):
                return found
    return ""


def _non_ok_indicators(indicators: list) -> list[dict]:
    """`indicators[]` 里 status != ok 的项，压成 {link_index, indicator, status, detail}。

    新版 exe 的非 ok 指标通常**顶层不带 reason**：本振泄漏的原因在 `per_lo[].points[].reason`，
    P1dB/Psat 干脆只有 points（没有压缩点/平台本身就是要解释的事）。所以这里
    ① 先递归找 reason/message，② 找不到再按指标类型补一句可操作判断。
    """
    out: list[dict] = []
    for ind in indicators or []:
        if not isinstance(ind, dict):
            continue
        st = str(ind.get("status") or "")
        if st in ("", "ok"):
            continue
        name = str(ind.get("indicator") or "")
        detail = _first_nested_text(ind)
        if not detail:
            deps = ind.get("incomplete_dependencies") or ind.get("failed_dependencies") or []
            if isinstance(deps, list) and deps:
                names = [str(d.get("indicator")) for d in deps if isinstance(d, dict) and d.get("indicator")]
                if names:
                    detail = "依赖不完整：" + "、".join(names)
        if not detail:
            detail = _INCOMPLETE_HINTS.get(name, "")
        out.append({"link_index": ind.get("link_index"), "indicator": ind.get("indicator"),
                    "status": st, "detail": detail})
    return out


def _gain_points(results: list, limit: int = 2000) -> list[dict]:
    """从 `results[]` 抽 变频增益 的逐点数据 —— 新版 exe 不把它放进 `indicators[]`。

    保留输入频率、输出频率、增益和可用的 LO 扫频坐标，最多 `limit` 点。
    """
    out: list[dict] = []
    for r in results or []:
        if not isinstance(r, dict) or r.get("indicator") != "变频增益":
            continue
        pp = r.get("postprocess") or {}
        for p in pp.get("points") or []:
            if len(out) >= limit:
                return out  # 全局上限：多链路多 result 时也最多 limit 点，别让首条 result 占满
            if not isinstance(p, dict):
                continue
            point = {"link_index": r.get("link_index"),
                     "input_freq_ghz": p.get("input_freq_ghz"),
                     "output_freq_ghz": p.get("output_freq_ghz"),
                     "gain_db": p.get("gain_db")}
            if "sweep_freq_ghz" in p:
                point["sweep_freq_ghz"] = p["sweep_freq_ghz"]
                sweep_var = p.get("sweep_var") or pp.get("sweep_var")
                if sweep_var is not None:
                    point["sweep_var"] = sweep_var
            out.append(point)
    return out


def _numeric_floor_warning(indicators: list) -> str:
    """指标全是数值底（−939 dB 这类）时给可操作诊断。

    实测：规划把 2 GHz 按**和频**升到 22 GHz，而网表里 `Mixer2` 的
    `SideBand=0` 让模型只出**差频**（20−2=18 GHz）⇒ 22 GHz 无能量 ⇒ 变频增益 100 点全 −939 dB，
    末级带通后面自然也没信号。包装层若只说「数值底」会让人去查滤波器/器件模型，查不到点上。

    新版 exe 的数值埋得很深（本振泄漏在 `per_lo[].points[].lo_dbm`、增益在 `points[].gain_db`），
    所以这里递归扫，而不是只看顶层 value/min/max。
    """
    floors: list[str] = []
    for ind in indicators or []:
        if not isinstance(ind, dict) or ind.get("status") not in ("incomplete", "failed"):
            continue
        if any(v <= -300 or v >= 300 for _k, v in _nested_values(ind, _NESTED_NUM_KEYS)):
            floors.append(str(ind.get("indicator") or "?"))
    if not floors:
        return ""
    return (f"{'、'.join(floors)} 全是数值底（|dB| ≥ 300），说明该频点没有信号通过，不是器件损耗："
            "最常见是**频率规划与混频器边带/接法不一致** —— 规划按和频（LO+RF）出中频，"
            "而网表里 Mixer2/TableMixer 的 SideBand、或混频器 RF/IF 引脚接法让模型只出差频（|LO−RF|）。"
            "核对顺序：① run.json 里每级的 direction/f_out 是否等于网表模型的输出频率；"
            "② 混频器 SideBand/ReferToInput 与 RF/IF 接线；③ 输出频点是否落在末级滤波器通带内。")


def _fmt_failures(failures: list) -> str:
    """把 failures 列表拼成可读字符串（最多前 3 条）。"""
    if not failures:
        return ""
    parts = []
    for f in failures[:3]:
        if isinstance(f, dict):
            ind = f.get("indicator", "")
            err = f.get("error") or f.get("message") or ""
            parts.append(f"[{ind}] {err}" if ind else str(err))
        else:
            parts.append(str(f))
    text = "；".join(p for p in parts if p)
    if len(failures) > 3:
        text += f"（共 {len(failures)} 条）"
    return text
