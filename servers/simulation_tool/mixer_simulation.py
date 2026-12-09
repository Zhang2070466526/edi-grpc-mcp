r"""mixer_simulation.exe 包装 — 混频链路仿真（上下变频/多通道/多级寻路，14 个指标）。

命令（完整参数表见 Resource edi://reference/mixer-simulator-guide）：
    mixer_simulation.exe --project <参数表json> --out <结果目录> [--workers n]
stdout 是 **GBK(cp936)** 单行摘要 JSON `{status, condition_count, runs}`（不是全量结果）；
全量 `results[]` / `indicators[]` 在 `<out>/response.json`（UTF-8），命令级失败才写 `<out>/error.json`。
退出码：0 成功 / 2 参数或工程预检失败、仿真失败 / 1 参数表文件读不了（traceback）。

参数表（--project JSON）结构：{name, epp, links:[{in_port, out_port, input_freq_ghz, input_power_dbm,
orders, lo, switch_bits?, attenuator_bits?, indicators}]}，
网表 netlist.log 固定从 epp 同目录读取，不在命令行传；component.json 不再是前置条件
（2026-12-01 版 exe 已不读它，存在时只用来给「开关类实例」提示排序）。
"""
from __future__ import annotations

import json
import logging
import math
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from servers import mcp
from servers.simulation_tool.config import (
    ExeNeedsElevation,
    MIXER_SIMULATION_PATH,
    run_exe,
)
from servers.eda.config import EDA_GRPC_SERVER
from servers.simulation_tool.mixer_models import MixerProject
from servers.utils import (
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

#: 复跑同一 out_dir 时先清掉的上一轮产物（exe 只会往这几个位置写）
_STALE_ENTRIES = ("response.json", "error.json", "condition_matrix.json", "runs")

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
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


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
        hint="逐项核对 links[i].in_port/out_port/input_freq_ghz/orders/lo/switch_bits/indicators 的结构；字段表见 describe_tool(run_mixer_simulation)",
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


def _check_project(project: dict) -> dict | None:
    """按新版 exe 说明书校验参数表：link 顶层字段 / lo / orders / switch_bits / attenuator_bits / indicators。

    只拦「exe 报错也说不清怎么改」的项：结构、必填字段、指标名、lo 的 direction/mode 枚举、
    victim 形状。功率扫描等形状未固化的字段只校验存在性，形状交给 exe。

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
        if reason := _freq_range_reason(link["input_freq_ghz"]):
            errors.append(_invalid(f"{label}.input_freq_ghz", reason))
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
                if "sweep_mode" in item and item["sweep_mode"] not in ("fixed", "tracking"):
                    errors.append(_invalid(f"{loc}.sweep_mode",
                                           f"只能是 fixed/tracking（当前 {item['sweep_mode']!r}）"))
                bw = item.get("output_bw_ghz")
                if bw is not None and (not _is_num(bw) or bw < 0):
                    errors.append(_invalid(f"{loc}.output_bw_ghz", f"必须是非负数 GHz（当前 {bw!r}）"))

        # ---- switch_bits / attenuator_bits：instance + 只含 0/1 的 bits ----
        # exe 侧硬规则：同链路内实例不能重复；衰减器实例不能出现在 switch_bits 里。
        link_switch_instances: set[str] = set()
        att_instances: set[str] = set()
        for kind in ("switch_bits", "attenuator_bits"):
            bits_arr = link.get(kind)
            if bits_arr is None:
                continue
            if not isinstance(bits_arr, list):
                errors.append(_invalid(f"{label}.{kind}", "必须是数组（无则可省略）"))
                continue
            seen: set[str] = set()
            for j, item in enumerate(bits_arr):
                loc = f"{label}.{kind}[{j}]"
                if not isinstance(item, dict) or "instance" not in item or "bits" not in item:
                    errors.append(_invalid(loc, "必须是对象 {instance, bits}"))
                    continue
                inst = str(item["instance"]).strip()
                if not inst:
                    errors.append(_invalid(f"{loc}.instance", "不能为空（实例名）"))
                elif inst in seen:
                    errors.append(_invalid(
                        f"{loc}.instance",
                        f"{inst!r} 在同一链路 {kind} 里重复（exe 会报「同一链路内不能重复」）"))
                else:
                    seen.add(inst)
                bits = str(item["bits"])
                if not bits or set(bits) - {"0", "1"}:
                    errors.append(_invalid(f"{loc}.bits", f"只能含 0/1 的 Bits 字符串（当前 {bits!r}）"))
            (link_switch_instances if kind == "switch_bits" else att_instances).update(seen)
        for inst in sorted(att_instances & link_switch_instances):
            errors.append(_invalid(
                f"{label}.attenuator_bits",
                f"{inst!r} 同时出现在 switch_bits 与 attenuator_bits（exe 会报「不能与 switch_bits 中的实例重复」）"))

        # ---- lo[].switch_bits：不能与链路 switch_bits 重名；同一实例跨 LO 级 Bits 必须一致 ----
        seen_lo_bits: dict[str, str] = {}
        for j, item in enumerate(lo if isinstance(lo, list) else []):
            if not isinstance(item, dict):
                continue
            for k, sw in enumerate(item.get("switch_bits") or []):
                loc = f"{label}.lo[{j}].switch_bits[{k}]"
                if not isinstance(sw, dict):
                    errors.append(_invalid(loc, "必须是对象 {instance, bits}"))
                    continue
                inst = str(sw.get("instance", "")).strip()
                bits = str(sw.get("bits", "")).strip()
                if not inst:
                    errors.append(_invalid(f"{loc}.instance", "不能为空（实例名）"))
                if not bits or set(bits) - {"0", "1"}:
                    errors.append(_invalid(f"{loc}.bits", f"只能含 0/1 的 Bits 字符串（当前 {bits!r}）"))
                    continue
                if inst and inst in link_switch_instances:
                    errors.append(_invalid(
                        f"{loc}.instance",
                        f"{inst!r} 已出现在链路 switch_bits 里（exe 会报「不能与链路 switch_bits 中的实例重复」）"))
                prev = seen_lo_bits.setdefault(inst, bits)
                if prev != bits:
                    errors.append(_invalid(
                        f"{loc}.bits",
                        f"同一本振开关 {inst!r} 在不同 LO 级的 Bits 必须一致（当前 {prev!r} vs {bits!r}）"))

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
            if name != raw_name:      # 归一化命中（如 `输入 p1db`）：写回 exe 的原名，别让它再拒一次
                ind["name"] = name
                _logger.info("指标名归一化: %r -> %r (%s)", raw_name, name, where)
            if name in seen_indicators:
                errors.append(_invalid(f"{where}.name",
                                       f"同一链路里 {name!r} 重复（exe 会报「同一链路内指标名不能重复」）"))
            seen_indicators.add(name)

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

            if name == "通道间隔离度":
                victim = ind.get("victim")
                if not isinstance(victim, dict) or not isinstance(victim.get("in_port"), int) \
                        or not isinstance(victim.get("out_port"), int):
                    errors.append(_invalid(f"{where}.victim",
                                           "必须是对象 {in_port, out_port, lo, ...}（受害链路）"))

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
    """从 netlist.log 抽端口号、带 Bits 的实例名、混频器数量；读不了返回空 dict（不拦）。

    `switches` 是**所有**带 `Bits=` 的实例，放行判断用它 —— 这个工程里衰减器
    （NC1314C_108A `Bits="00000"`、WSDQ300400 一位衰减）也是靠 Bits 控制的，
    收窄成「只认开关类」会把合法用法判死。`switch_like` 只是给 hint 用的真·开关子集。
    """
    try:
        text = netlist_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}
    comp_types = _read_component_types(netlist_path.parent)
    ports: set[int] = set()
    switches: set[str] = set()
    switch_like: set[str] = set()
    mixers = 0
    for line in text.splitlines():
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
        if ' Bits="' in line:
            switches.add(inst)
            mm = re.search(r'Model="([^"]+)"', line)
            model_type = comp_types.get(mm.group(1), "").upper() if mm else ""
            if any(h in model_type for h in _SWITCH_TYPE_HINTS):
                switch_like.add(inst)
    return {"ports": ports, "switches": switches, "switch_like": switch_like, "mixers": mixers}


def _check_netlist_consistency(project: dict, netlist_path: Path) -> dict | None:
    """端口 / 开关实例 / LO 数量与网表对不上一律提前拦。

    这三类错误 exe 侧表现很差：端口不存在会让 exe 直接崩（只有 traceback），
    开关实例名写错会被当成「没配开关」而默认全导通（结果看起来正常但是错的）。
    """
    facts = _read_netlist_facts(netlist_path)
    if not facts:
        return None
    errors: list[dict] = []
    for i, link in enumerate(project.get("links") or []):
        for field in ("in_port", "out_port"):
            p = link.get(field)
            if facts["ports"] and p not in facts["ports"]:
                errors.append(error_response(
                    "PORT_NOT_FOUND",
                    f"links[{i}].{field}={p} 不在网表端口里",
                    hint=f"网表可用端口号：{sorted(facts['ports'])}（取自 Port 行的 Num= 值）",
                ))
        # 开关 / 衰减器 / LO 链路开关：实例名都必须在网表「带 Bits=」的实例里。
        # 写错时 exe 会沿用网表默认 Bits —— 这类工程常是断路（整条链路 ≈0 dB），
        # 结果看起来正常但其实是错的，所以在启动 exe 前就拦。
        if facts["switches"]:
            switch_like = facts.get("switch_like") or set()
            pool = sorted(switch_like) if switch_like else sorted(facts["switches"])
            non_switch = len(facts["switches"]) - len(switch_like) if switch_like else 0
            shown = pool[:20]
            more = f"（共 {len(pool)} 个，只列前 20）" if len(pool) > 20 else ""
            kind_cn = "开关类实例" if switch_like else "带 Bits= 的实例"
            targets: list[tuple[str, str]] = []
            for j, item in enumerate(link.get("switch_bits") or []):
                targets.append((f"switch_bits[{j}]", str(item.get("instance", "")).strip()))
            for j, item in enumerate(link.get("attenuator_bits") or []):
                targets.append((f"attenuator_bits[{j}]", str(item.get("instance", "")).strip()))
            for k, lo_item in enumerate(link.get("lo") or []):
                if not isinstance(lo_item, dict):
                    continue
                for j, sw in enumerate(lo_item.get("switch_bits") or []):
                    if isinstance(sw, dict):
                        targets.append((f"lo[{k}].switch_bits[{j}]",
                                        str(sw.get("instance", "")).strip()))
            for where, inst in targets:
                if not inst or inst in facts["switches"]:
                    continue
                if where.startswith("attenuator_bits"):
                    advice = "衰减器实例同样必须在网表里带 Bits=；"
                elif where.startswith("lo["):
                    advice = "LO 链路的开关也必须是网表里带 Bits= 的实例；"
                else:
                    advice = (f"另有 {non_switch} 个带 Bits 的非开关器件（如衰减器），"
                              "改用 attenuator_bits 控制；")
                errors.append(error_response(
                    "SWITCH_NOT_FOUND",
                    f"links[{i}].{where}.instance={inst!r} 不在网表带 Bits 的实例里",
                    hint=f"网表里的{kind_cn}：{shown}{more}；{advice}"
                         "实例名写错会**沿用网表默认 Bits=**（这类工程常是断路，整条链路 ≈0 dB，"
                         "结果看起来正常但其实是错的）",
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


@mcp.tool()
@per_tool_mutex
@prune_empty_default_dirs
def run_mixer_simulation(
    project: MixerProject,
    out_dir: str = "",
    workers: int = 10,
    timeout_seconds: int = 1800,
) -> dict[str, Any]:
    """执行混频链路仿真（含混频器、LO 本振、上下变频，14 个指标）。不含变频的纯链路请用 run_tr_simulation。

    用法："仿真这个混频工程的下变频链路，提取变频增益、镜像抑制、本振泄漏、噪声"

    前提：Windows + EDI 已运行（gRPC 127.0.0.1:50055 可用）；网表 netlist.log 必须在 epp 同目录
    （工具先查，缺了直接点名，不启动 exe）。component.json 不再是前置条件（2026-12-01 版 exe 不读它），
    存在时只用来把「开关类实例」排在报错提示前面。

    project 是参数表 JSON（{name, epp, links}），结构如下（2026-12-01 版 exe）：
      links[i] = {in_port, out_port, input_freq_ghz:[start,stop,step], input_power_dbm, orders,
      lo:[{instance, freq_ghz:[min,max], power_dbm, direction, mode, sweep_mode, output_bw_ghz?,
      switch_bits?}], switch_bits?, attenuator_bits?, indicators}；
      orders 是**链路级** HB 阶数（全部 HB 指标共用）：单级 {"FREQ":5,"LO":5}、多级 {"FREQ":5,"LO1":5,"LO2":5}
      （级数按该链路 `lo[]` 长度算，不按网表混频器总数 —— 多通道工程网表可能有多个混频器，但每条路径仍只 1 级，这时仍写 {"FREQ":5,"LO":5}）；
      FREQ2 已随「交调抑制」指标废弃；direction=up/down；mode 下变频 low/high、上变频 sum/difference；
      sweep_mode=fixed（LO 必须点频 min==max）/tracking。
    14 个合法指标名（与 exe 内部常量逐字一致，P1dB 不带空格）：变频增益, 增益平坦度, 镜像抑制, 本振泄漏,
    输入P1dB, 输出P1dB, Psat, 噪声, 带内杂散, 带内杂散抑制, 带外杂散, 带外杂散抑制, 通道间隔离度,
    单通道线性动态范围。指标名做归一化（去空白 + 忽略大小写），`输入 P1dB` / `PSAT` 会自动纠正成标准名
    并写回参数表；同一链路的指标名不能重复。
    必填字段：输入P1dB / 输出P1dB / Psat **各自写两项**
      input_freq_ghz（标量 GHz，须在链路输入频率范围内）+ input_power_sweep_dbm（{start,stop,step} dBm）；
    带内杂散 / 带外杂散需 output_freq_ghz（最终输出频带 [min,max] GHz）；
    通道间隔离度需 victim（受害链路对象 {in_port, out_port, lo, switch_bits?, attenuator_bits?}）；
    单通道线性动态范围需 snr_min_db（并依赖同链路 输入P1dB + 噪声 + 末级 lo[-1].output_bw_ghz>0）。
    指标对象里不要写 orders / frequency_sweep_ghz / tone_frequencies_ghz / peer_link（exe 报「未定义字段」）；
    指标级字段是**逐指标校验**的。参数表在调用 exe 前就会校验（结构/必填字段/指标名/频率正负与范围/
    Bits 冲突/victim 形状），**一次收集全部问题**：顶层 error_code/message 取第一条，另带 error_count
    与 all_errors[]（含 location / missing_field）。
    结果直接读返回的 indicators / artifacts，**新版不生成 PDF/DOCX 报告**，别再去翻报告。

    Args:
        project: 参数表（`MixerProject` 模型，结构已进 tools/list 的 JSON Schema：name / epp / links；
            links[] 平铺 in_port/out_port/input_freq_ghz/input_power_dbm/orders/lo/switch_bits/attenuator_bits/indicators）。
        out_dir: 结果目录；留空则落到默认产物目录下的子目录（<result_dir>/run_mixer_simulation_<时间戳>/）。response.json / condition_matrix.json / runs 都落这里。
        workers: 并发进程数（正整数），默认 10；EDI 不稳定时降到 5。
        timeout_seconds: 最长等待秒数，默认 1800（上限 3600）。

    Returns:
        {"success": True, "out_dir": "...", "status": "ok|failed", "condition_count": N,
         "indicators": [...], "non_ok_indicators": [...], "gain_points": [...],
         "failures": [...], "artifacts": [...], "warnings"?: [...]}
        indicators 是 exe `indicators[]` 的原样透传，实际形状（2026-12-01 版）：
          - 变频增益**不单独出条目**，明细在 `results[].postprocess.points[]` —— 包装层已把它提成
            **`gain_points[]`**（`{link_index, input_freq_ghz, output_freq_ghz, gain_db}`，最多 2000 点），
            要增益曲线直接读这个字段，不用翻 run.json；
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
    # 0. 兼容两种入参：FastMCP 传的是 MixerProject 实例；测试/内部直调可传 dict
    #    （exclude_none ⇒ 未提供的字段不会凭空出现，下游"缺字段"校验照旧生效）
    if hasattr(project, "model_dump"):
        project = project.model_dump(exclude_none=True)

    # 1. project 参数表 + epp 校验
    if not isinstance(project, dict) or not project:
        return error_response(
            "INVALID_PARAMETERS",
            "project 必须是非空对象：{\"name\": 工程名, \"epp\": \".epp 绝对路径\", "
            "\"links\": [{\"in_port\": ..., \"out_port\": ..., \"lo\": [...], \"indicators\": [...]}]}；"
            "完整字段表见 describe_tool(run_mixer_simulation)")
    epp = project.get("epp")
    if not isinstance(epp, str) or not epp.strip():
        return error_response("INVALID_PARAMETERS", "project.epp 必须是 .epp 绝对路径字符串")
    resolved_epp, err = require_file(epp, (".epp",))
    if err:
        return err
    links = project.get("links")
    if not isinstance(links, list) or not links:
        return error_response("NO_LINKS", "project.links 必须是非空数组（至少一条链路）",
                              hint="至少给一条链路：{\"in_port\": ..., \"out_port\": ..., \"lo\": [...], \"indicators\": [...]}；"
                                   "结构见 describe_tool(run_mixer_simulation)")
    if not all(isinstance(x, dict) for x in links):
        return error_response("LINK_JSON_INVALID", "project.links 每项必须是对象（含 in_port/out_port/lo/indicators）")
    if err := _check_project(project):
        return err

    # 1b. 工程布局预检（使用说明「前置条件」）：netlist.log 必须在 epp 同目录，exe 固定从这里读、
    #     没有 CLI 覆盖；提前拦掉可省一次子进程启动与含糊的失败。
    #     2026-12-01 版 exe 已不读 component.json（整包无该字符串），所以它只作为可选的
    #     「开关类实例」提示来源，缺了不拦。
    epp_dir = Path(resolved_epp).parent
    netlist = epp_dir / "netlist.log"
    if not netlist.is_file():
        return error_response(
            "FILE_NOT_FOUND",
            f"{epp_dir} 下缺少 netlist.log（exe 固定从 epp 同目录读网表，无 CLI 覆盖）",
            hint="在 EDI 里导出工程后把 netlist.log 放到 .epp 同目录；也可用 export_project_netlist 生成",
            expected_path=str(netlist))

    # 1c. 网表一致性：端口 / 开关实例 / LO 数量（对不上就别启动 exe）
    if err := _check_netlist_consistency(project, netlist):
        return err

    # 2. out_dir / workers 校验
    if not isinstance(out_dir, str) or not out_dir.strip():
        out_dir = result_subdir("run_mixer_simulation")
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        return error_response("INVALID_PARAMETERS", "workers 必须是正整数")

    # 4. 前置预检：EDI gRPC 必须就绪（exe 固定连 127.0.0.1:50055 取网表/跑仿真）
    host, sep, port = EDA_GRPC_SERVER.rpartition(":")
    if not sep:
        host, port = EDA_GRPC_SERVER, "50055"
    try:
        grpc_port = int(port)
    except ValueError:
        grpc_port = 0
    if grpc_port and not tcp_port_open(host.strip("[]") or "127.0.0.1", grpc_port):
        return error_response(
            "EDA_GRPC_OFFLINE",
            f"EDI 的 gRPC 服务未就绪（{EDA_GRPC_SERVER} 连不上），混频仿真需要从 EDI 取网表，请先启动 EDI 软件",
            hint="启动 EDI（或先用 launch_edi）并确认 /ready 的 grpc 为 online 后重试")

    # 5. 参数表写临时 JSON（--project 要的是文件路径，不是内联 JSON）
    tmp_dir = tempfile.mkdtemp(prefix="edi_mixer_", dir=result_dir())
    project_file = Path(tmp_dir) / "project.json"
    try:
        project_file.write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
    except (TypeError, ValueError) as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return error_response("LINK_JSON_INVALID", f"project 含无法 JSON 序列化的值: {exc}")

    # 6. 构造命令并运行（2026-12-01 版 exe 只认 --project/--out/--workers；
    #    它已删除 --turbocharts-exe，传了会直接 argparse 报错 rc=2、不写任何结果）
    args = ["--project", str(project_file), "--out", out_dir, "--workers", str(workers)]

    # 5b. 复跑同一 out_dir 时先清掉上一轮产物（response/error + condition_matrix/runs）。
    #     只清这几个已知位置，不动用户自己放进来的东西；否则 collect_simulation_artifacts
    #     的 rglob 会把上一轮的指标 JSON 当成本次结果，噪声自检也会读到旧文件误报。
    out_path = Path(out_dir)
    if out_path.is_dir():
        for stale in _STALE_ENTRIES:
            target = out_path / stale
            try:
                if target.is_dir():
                    shutil.rmtree(target, ignore_errors=True)
                else:
                    target.unlink(missing_ok=True)
            except OSError:
                pass

    try:
        run = run_exe(MIXER_SIMULATION_PATH, args, timeout_seconds)
    except ExeNeedsElevation as exc:
        # 2026-12-01 版 exe 清单是 asInvoker，正常不会走到这里；保留是为了换回旧版 exe 时的可读报错。
        return error_response(
            "EXE_NEEDS_ELEVATION", str(exc), retryable=True,
            exe=MIXER_SIMULATION_PATH, winerror=740,
            hint="当前 exe 清单要求管理员（旧版才有），而调用方未提权：以管理员身份重启 EDI MCP 服务后重试")
    except RuntimeError as exc:
        return error_response("TOOL_TIMEOUT", str(exc), retryable=True,
                              hint="链路/指标多时把 timeout_seconds 调大（上限 3600）后重试")
    except ValueError as exc:
        return error_response("INVALID_PARAMETERS", str(exc))
    except FileNotFoundError as exc:
        return error_response("EXE_NOT_FOUND", str(exc), mixer_simulation_path=MIXER_SIMULATION_PATH,
                              hint="确认 EDI 安装目录下 simulation_tool/mixer_simulation/mixer_simulation.exe 存在")
    except OSError as exc:
        return error_response("EXE_START_FAILED", str(exc), mixer_simulation_path=MIXER_SIMULATION_PATH)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    # 7. 解析结果：新版 exe 的 stdout 只有摘要 {status, condition_count, runs}，
    #    全量 results[]/indicators[] 在 <out>/response.json 里，要单独读。
    summary = run["json"] if isinstance(run["json"], dict) else {}
    data = _read_out_json(out_dir, "response.json") or summary
    if not data:
        return error_response(
            "SIMULATION_EXECUTION_FAILED",
            run["json_error"] or "exe 未输出合法 JSON 且 <out>/response.json 不存在",
            stdout=run["stdout"], stderr=run["stderr"], return_code=run["returncode"],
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
    if multistage := _multistage_note(links):
        warnings.append(multistage)
    if floor_warn := _numeric_floor_warning(indicators):
        warnings.append(floor_warn)

    message = f"混频仿真完成：{condition_count or 0} 个工况、{len(indicators)} 项指标"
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


#: 多级链路上 exe 仍按单级反算的指标（噪声 / 镜像抑制）—— 见 `_multistage_note`
_SINGLE_STAGE_ONLY = ("噪声", "镜像抑制")


def _multistage_note(links: list) -> str:
    """多级链路里仍按**单级**反算的指标要点名（exe 限制，包装层补提示）。

    文档里写了「噪声和镜频的逐级反算目前按单级实现」，但接口层原来没有任何提示：
    两三级变频工程请求 `噪声` / `镜像抑制` 时，agent 会直接采信数值。
    """
    hits: list[str] = []
    for i, link in enumerate(links or []):
        if not isinstance(link, dict) or len(link.get("lo") or []) <= 1:
            continue
        names = [str(ind.get("name")) for ind in (link.get("indicators") or [])
                 if isinstance(ind, dict) and ind.get("name") in _SINGLE_STAGE_ONLY]
        if names:
            hits.append(f"links[{i}]（{len(link['lo'])} 级）的 " + "、".join(dict.fromkeys(names)))
    if not hits:
        return ""
    return ("以下指标在多级变频链路上仍由 exe 按**单级**反算，只能当粗估：" + "；".join(hits) +
            "。逐级噪声/镜频请按级联自己算（`calculate_cascade` 或 Friis），"
            "或把链路拆成单级分别仿真后再合成。")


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

    不抽出来，agent 只看返回体就拿不到增益（必须自己翻 run.json）。每点压成
    {link_index, input_freq_ghz, output_freq_ghz, gain_db}，最多 `limit` 点。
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
            out.append({"link_index": r.get("link_index"),
                        "input_freq_ghz": p.get("input_freq_ghz"),
                        "output_freq_ghz": p.get("output_freq_ghz"),
                        "gain_db": p.get("gain_db")})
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
