"""工具自描述 —— 一次调用拿到「完整参数说明 + 可抄示例 + 常见坑」，替代读源码/反编译。

为什么需要它：

* MCP `tools/list` 只暴露 docstring **首行**（`Tool.description`，例：`filter_order_lowpass`
  只有 24 字），完整 docstring（603 字，含「用法」、Args、Returns）agent 看不到。
* 参数级 description 已由 FastMCP 从 docstring 的 `Args:` 自动生成，所以**简单参数能填对**。
* 对复杂参数，字段树和整套示例可以补足调用上下文。例如混频工程的控制项、独立扫 LO 约束，
  以及 `filter_order_*` 的 `[f, A]` 和 `[f_lo, f_hi, A]` 阻带规范。

本模块把这些缺口补上：`describe_tool(name)` 回完整 docstring + 参数表（含数组元素提示）
+ **最小可运行示例**（复杂参数手写，其余自动骨架）+ 相似名建议（工具名拼错也能自愈）。
"""

from __future__ import annotations

import difflib
import re
from typing import Any

from servers import mcp
from servers.common.utils import error_response, registered_tools

#: 手写示例：只覆盖「结构复杂 / 高频被问」的工具；其余走自动骨架。
#: 原则：示例必须能直接被调用（路径类用占位，但字段名/层次/类型全对）。
_EXAMPLES: dict[str, Any] = {
    "get_simulation_async_status": {"task_id": "<task_id>", "log_mode": "none"},
    # ── 独立仿真（三层 JSON，最容易卡住）────────────────────────────
    "run_mixer_simulation": {
        "project": {
            "name": "68",
            "epp": "C:/Users/<user>/EDI-Workspace/projects/68/68.epp",
            "links": [
                {
                    "in_port": 1,
                    "out_port": 2,
                    "input_freq_ghz": [1.1, 1.1, 1.0],
                    "input_power_dbm": -30,
                    "orders": {"FREQ": 5, "LO": 5},
                    "lo": [{"instance": "<混频器实例名>", "freq_ghz": [4.8, 5.6], "power_dbm": 2.2,
                            "direction": "up", "mode": "difference", "sweep_mode": "sweep",
                            "step_freq_ghz": 0.2}],
                    "switch_controls": [{"instance": "<开关实例名>", "control": 1}],
                    "attenuator_controls": [{"instance": "<衰减器实例名>", "control": 0}],
                    "phase_shifter_controls": [{"instance": "<移相器实例名>", "control": 0}],
                    "indicators": [
                        {"name": "变频增益"},
                        {"name": "增益平坦度"},
                        {"name": "带外杂散", "output_freq_ghz": [3.7, 4.5]},
                    ],
                }
            ],
        },
        "out_dir": "C:/Users/<user>/edi_tmp/mixer_out",
        "workers": 10,
    },
    "export_simulation_report": {
        "report": {
            "title": "混频链路仿真报告",
            "links": [{"name": "下变频链路", "electrical_parameters": [
                {"indicator": "变频增益", "minimum": "25.19", "typical": "26.45",
                 "maximum": "27.10", "unit": "dB"}
            ]}],
        },
        "output_dir": "C:/Users/<user>/edi_tmp/report_out",
    },
    "run_tr_simulation": {
        "epp_path": "C:/Users/<user>/EDA-PMDS-Workspace/projects/11/11.epp",
        "links": [{"name": "接收链路", "min_freq": 29, "max_freq": 31,
                   "input_port": 1, "output_port": 2,
                   "phase_step": 5.625, "atten_step": 0.5,
                   "phase_devices": ["<移相器实例名>"], "atten_devices": ["<衰减器实例名>"],
                   "freq_rx": 30, "pwr_rx": -20,
                   "freq_pout": 30, "pwr_pout": -20}],
        "indicators": "输出增益,噪声系数,IP1dB,移相误差RMS,衰减误差RMS",
    },
    "find_netlist_paths": {
        "netlist_path": "C:/Users/<user>/EDI-Workspace/projects/<工程>/netlist.log",
        "ep_path": "C:/Users/<user>/EDI-Workspace/projects/<工程>/schematics/main/schematic.ep",
        "pairs": [{"input": 1, "output": 2}, {"input": 2, "output": 1}],
    },
    # ── 微波本地计算 ────────────────────────────────────────────
    "filter_order_lowpass": {
        "f_p_ghz": 1.0,
        "stopband_specs": [[2.0, 40], [3.0, 40]],   # 也可 [[2.0, 3.0, 40]] 频段形式
        "rl_db": -20.0,
        "max_notches": 4,
    },
    "filter_order_highpass": {
        "f_p_ghz": 1.0,
        "stopband_specs": [[0.3, 0.5, 40]],          # 频率须 < f_p_ghz
        "rl_db": -20.0,
    },
    "filter_order_bandstop": {
        "f_s1_ghz": 2.1,
        "f_s2_ghz": 2.2,
        "stopband_specs": 20,                        # 浮点=整段抑制；也可 [[2.1, 2.2, 20]]
        "passband_specs": [2.0, 1, 2.3, 1],          # [f_p1, A_p1, f_p2, A_p2]，须 f_p1<f_s1<f_s2<f_p2
        "q_unloaded": 500,
    },
    "filter_order_bandpass": {
        "f_p1_ghz": 1.95, "f_p2_ghz": 2.05,
        "stopband_specs": [[1.85, 35], [2.20, 25]],  # 阻带须在通带两侧
        "q_unloaded": 500,
    },
    "wilkinson_marchand_order": {"ratio": 6, "rl_db": 15},   # rl_db 是正数（隔离度 dB）
    "calculate_transline": {"transline_type": "microstrip", "er": 4.4, "freq": 2.45,
                            "z0": 50, "h": 0.8},
    "design_wilkinson": {"h_mm": 0.8, "er": 4.4, "f0_ghz": 2.45, "n_sections": 2,
                         "ripple_db": 20},
    # ── 工程 / 器件 ────────────────────────────────────────────
    "open_edi_project": {"project_path": "C:/Users/<user>/EDI-Workspace/projects/11/11.epp"},
    "add_ideal_component": {"project_path": "C:/Users/<user>/EDA-PMDS-Workspace/projects/11/11.epp",
                            "component_type": "P_nToneG", "position": {"x": 0, "y": 0}},
    "add_wire": {"project_path": "C:/path/11.epp",
                 "first_instance_name": "PORT1", "first_pin_index": 0,
                 "second_instance_name": "AMP1", "second_pin_index": 0},
    "update_components_from_schematic": {"project_path": "C:/path/11.epp",
                                    "instance_name": "SP1",
                                    "parameters": {"Start": {"value": "29", "unit": "GHz"}}},
    # 批量变换：对外只有 project_path + components（内部 payload 顶层另有 sub_type/filters，
    # 属 EDI 侧 DTO 必填残留，不由调用方提供，示例里不出现）
    "update_schematic_components_transform": {
        "project_path": "C:/Users/<user>/EDI-Workspace/projects/11/11.epp",
        "components": [
            {"instance_name": "TermG2", "position": {"x": 1400, "y": 125}, "rotation_deg": 90},
            {"uuid": "11111111-1111-4111-8111-111111111111", "mirrored_horizontal": True},
            {"instance_name": "SP1", "rotation_deg": 180},
        ],
    },
    # ── 模型库 / 拓扑 / 软 IP ──────────────────────────────────
    "search_public_models": {"sub_type": "62", "filters": [{"key": "gain", "min": 20}],
                             "limit": 10},
    "design_chip": {"description": "2阶PCB带通", "save_path": "C:/Users/<user>/edi_tmp/chip.aedt",
                    "freq": 16.675535},
    "design_schematic_topology": {"requirement": "设计一个 Ka 波段八通道 TR 组件的收发链路"},
    # ── 出图 / 报告 ────────────────────────────────────────────
    "turbocharts_convert": {"raw_path": "C:/path/history/result.raw",
                            "output_path": "C:/Users/<user>/edi_tmp/curve.png",
                            "chart_type": "SP", "linename": "DB_S[2,1]"},
    "list_result_curves": {"raw_path": "C:/path/history/result.raw"},
    "compare_simulation_results": {"raw_paths": ["C:/a/result.raw", "C:/b/result.raw"],
                                   "curve": "DB_S[2,1]",
                                   "output_path": "C:/Users/<user>/edi_tmp/compare.png"},
    # ── CST / HFSS ────────────────────────────────────────────
    "cst_solve_async": {"model_path": "C:/Users/<user>/Desktop/CST/demo_horn_24GHz.cst"},
    "open_hfss_project": {"project_path": "C:/Users/<user>/Desktop/demo.aedt"},
    # ── 图表 / 纯算法（纯 JSON，无 exe、无 EDI 依赖）─────────────────
    "draw_chart": {
        "series": [
            {"name": "增益-25C", "points": [[1.0, 10.2], [2.0, 12.8], [3.0, 15.4], [4.0, 13.1]]},
            {"name": "增益-85C", "points": [[1.0, 9.5], [2.0, 12.1], [3.0, 14.7], [4.0, 12.5]]},
        ],
        "image_path": "C:/Users/<user>/edi_tmp/plots",
        "chart_title": "三温度放大器增益曲线",
        "x_axis_title": "频率 (GHz)",
        "y_axis_title": "增益 (dB)",
        "marks": [{"series": "增益-25C", "point": [3.0, 15.4], "label": "峰值"}],
        "file_stem": "gain_vs_freq",
        "image_format": "png",
    },
    "analyze_mixer_spur": {
        "mixers": [{"name": "MIX1", "enabled": True, "relation": "low_side",
                    "rf_center_mhz": 5000.0, "rf_bandwidth_mhz": 200.0,
                    "if_bandwidth_mhz": 2.0, "rf_power_dbm": -10.0, "lo_power_dbm": 7.0}],
        "if_candidates_mhz": [100.0, 150.0, 200.0],
        "max_order": 3,
        "direction": "receive",
        "require_all_mixers": True,
        "chart_if_candidates_mhz": [100.0, 110.0, 120.0, 130.0, 140.0],
        "if_candidate_step_mhz": 1.0,
        "chart_candidate_step_mhz": 10.0,
        "maximum_detail_count": 12,
    },
    "calculate_rf_dynamic_range": {
        "noise_figure_db": 3.0,
        "input_p1dbm": -10.0,
        "bandwidth": 1.0,
        "bandwidth_unit": "mhz",
        "required_snr_db": 10.0,
        "target_dynamic_range_db": 60.0,
    },
}

_EXAMPLES["preflight_mixer_simulation"] = {"project": _EXAMPLES["run_mixer_simulation"]["project"]}
_EXAMPLES["start_mixer_simulation_async"] = {
    **_EXAMPLES["run_mixer_simulation"], "idempotency_key": "mixer-68-first-run",
}
_EXAMPLES["check_snp_spec"] = {
    "path": "C:/Users/<user>/edi_tmp/filter.s2p",
    "rules": [{"output_port": 1, "input_port": 1, "start_ghz": 8, "stop_ghz": 12,
               "operator": "<=", "limit_db": -15}],
}
_EXAMPLES["list_simulation_history"] = {"engine": "mixer", "limit": 10}
_EXAMPLES["check_tool_readiness"] = {"tool_name": "run_mixer_simulation"}


def _type_of(spec: dict) -> str:
    """把 JSON Schema 片段压成一个可读类型串。"""
    if "type" in spec:
        return str(spec["type"])
    if "anyOf" in spec:
        return " | ".join(str(x.get("type", "?")) for x in spec["anyOf"])
    return "?"


def _pick_object(spec: dict) -> dict:
    """从 anyOf 里挑出带 properties 的对象分支（Optional/Union 包装用）。"""
    if spec.get("properties"):
        return spec
    for alt in (spec.get("anyOf") or []):
        if isinstance(alt, dict):
            if alt.get("properties"):
                return alt
    return {}


def _pick_array_items(spec: dict) -> dict:
    """从 anyOf 里挑出数组分支的 items。"""
    if spec.get("type") == "array" and isinstance(spec.get("items"), dict):
        return spec["items"]
    for alt in (spec.get("anyOf") or []):
        if isinstance(alt, dict) and alt.get("type") == "array" and isinstance(alt.get("items"), dict):
            return alt["items"]
    return {}


def _field_tree(spec: dict, prefix: str, depth: int, out: list[str], max_depth: int = 5) -> None:
    """把嵌套对象/数组元素摊成 `links[].defaults.in_port: integer — 说明` 形式的可读行。

    `project` 这类复杂参数过去在 describe_tool 只显示 `object`，
    agent 看不到 defaults/lo 的字段名，只能靠报错反推（3 轮、38.5 万 tokens）。
    """
    if depth > max_depth:
        return
    obj = _pick_object(spec)
    items = _pick_array_items(spec)
    if items:
        _field_tree(items, prefix + "[]", depth + 1, out, max_depth)
        return
    for name, child in (obj.get("properties") or {}).items():
        if not isinstance(child, dict):
            continue
        cobj = _pick_object(child)
        citems = _pick_array_items(child)
        desc = (child.get("description") or cobj.get("description") or "").strip()
        required = name in set(obj.get("required") or [])
        if citems:
            line = f"{prefix}.{name}[]: {_type_of(citems)}"
        elif cobj:
            line = f"{prefix}.{name}: object"
        else:
            line = f"{prefix}.{name}: {_type_of(child)}"
        if required:
            line += "（必填）"
        if desc:
            line += f" — {desc}"
        out.append(line)
        if cobj or citems:
            _field_tree(child, f"{prefix}.{name}", depth + 1, out, max_depth)


def _param_rows(schema: dict | None) -> list[dict[str, Any]]:
    """把 inputSchema 摊平成参数表，并对「数组元素结构缺失」显式标注。"""
    schema = schema or {}
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    rows: list[dict[str, Any]] = []
    for pname, spec in props.items():
        if not isinstance(spec, dict):
            spec = {}
        row: dict[str, Any] = {
            "name": pname,
            "type": _type_of(spec),
            "required": pname in required,
            "description": (spec.get("description") or "").strip(),
        }
        if "default" in spec:
            row["default"] = spec["default"]
        items = spec.get("items")
        if items is None:
            # `list[dict] | None` 这类 Optional 参数：pydantic 把元素结构放进 anyOf 分支，
            # 只看 spec["items"] 会误判成「元素结构未声明」。
            for alt in (spec.get("anyOf") or []):
                if isinstance(alt, dict) and "items" in alt:
                    items = alt["items"]
                    break
        if isinstance(items, dict):
            if not items:  # {"items": {}} —— agent 拿不到元素结构，这是最常踩的坑
                row["items_hint"] = ("数组元素结构未在 schema 中声明；"
                                     "请照本工具 example 里的同名字段填")
            else:
                row["items_type"] = _type_of(items)
                if items.get("properties"):
                    row["items_fields"] = list(items["properties"].keys())
                    if items.get("required"):
                        row["items_required"] = list(items["required"])
        # 嵌套结构（对象参数 / 对象数组）：给出可读字段树，agent 不必再猜或反推
        tree: list[str] = []
        if _pick_object(spec) or _pick_array_items(spec):
            _field_tree(spec, pname, 0, tree)
        if tree:
            row["field_tree"] = tree[:40]              # 上限 40 行，避免超大 schema 撑爆返回
        rows.append(row)
    return rows


_PLACEHOLDER = {"string": "<string>", "integer": 0, "number": 0.0,
                "boolean": False, "array": [], "object": {}}


def _skeleton(schema: dict | None) -> dict[str, Any]:
    """无手写示例时，按 required 生成占位骨架（只保证字段名/类型对）。"""
    schema = schema or {}
    props = schema.get("properties") or {}
    out: dict[str, Any] = {}
    for pname in schema.get("required") or []:
        spec = props.get(pname) or {}
        base = spec.get("type")
        if base is None and "anyOf" in spec:
            base = (spec["anyOf"][0] or {}).get("type")
        out[pname] = _PLACEHOLDER.get(base, "<value>")
    return out


# ── 能力关键词检索（"我想算微带线宽" → calculate_transline）─────────────────
_KEYWORD_LIMIT = 5
_KEYWORD_ROUTE_SCORE = 10.0   # 直连表命中的分数
_KEYWORD_AMBIGUOUS_RATIO = 1.5  # top1 领先不足 1.5 倍 → 不替调用方拍板，只给候选

#: 高频能力 → 工具直连。通用打分对"这个词组在两个工具的描述里都合理"无能为力
#: （实测："微带线宽" 会先命中 design_wilkinson，因为它的描述写了"输出各级微带线宽"），
#: 所以把最常用的一批做成显式路由；未命中再走通用打分兜底。
_KEYWORD_ROUTES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("任务历史", "仿真历史", "历史仿真任务", "跨引擎任务"), ("list_simulation_history",)),
    (("运行条件", "工具就绪", "工具能否运行", "现在能跑混频"), ("check_tool_readiness",)),
    (("打开cst工程", "打开cst项目", "cst打开工程"), ("cst_open_project",)),
    (("查看报告", "打开报告", "阅读报告", "查看pdf"), ("open_document",)),
    (("混频报告", "变频报告"), ("export_simulation_report",)),
    (("导出网表", "网表导出", "取网表"), ("export_project_netlist",)),
    (("滤波器阶数", "阶数估计", "几阶", "要几阶"),
     ("filter_order_lowpass", "filter_order_highpass", "filter_order_bandpass", "filter_order_bandstop")),
    (("微带线宽", "线宽", "阻抗计算", "传输线", "微带"), ("calculate_transline",)),
    (("功分器", "威尔金森", "wilkinson", "隔离电阻", "功分"), ("design_wilkinson", "wilkinson_marchand_order")),
    (("混频预检", "混频仿真预检", "混频参数校验"), ("preflight_mixer_simulation",)),
    (("混频任务状态", "查询混频任务", "查混频进度"), ("get_mixer_simulation_status",)),
    (("取消混频任务", "取消混频仿真"), ("cancel_mixer_simulation",)),
    (("异步混频", "混频异步", "提交混频仿真"), ("start_mixer_simulation_async",)),
    (("混频", "变频", "混频器", "本振", "镜像抑制"), ("run_mixer_simulation",)),
    (("异步仿真", "提交edi仿真", "启动ads仿真"), ("start_simulation_async",)),
    (("查询仿真状态", "edi仿真进度"), ("get_simulation_async_status",)),
    (("噪声系数", "tr仿真", "收发链路", "p-1db", "抗烧毁"), ("run_tr_simulation",)),
    (("寻路", "信号路径", "开关状态", "开关bits", "netlist", "路径分析"), ("find_netlist_paths",)),
    (("s参数验收", "s参数规格", "s参数达标", "touchstone验收"), ("check_snp_spec",)),
    (("s参数", "sparameter", "曲线", "画图", "raw"), ("list_result_curves", "turbocharts_convert")),
    (("生成报告", "导出报告", "生成pdf", "导出pdf"), ("export_simulation_report",)),
    (("报告", "pdf", "docx"), ("export_simulation_report", "open_document")),
    (("查器件", "型号", "封装", "器件参数", "成本"), ("search_public_models", "search_personal_models", "get_components_static_params")),
)


def _norm(text: str) -> str:
    """小写并去掉空白 —— "S参数" 要能匹配 "S 参数"。"""
    return re.sub(r"\s+", "", text.lower())


def _contains_keyword(text: str, keyword: str) -> bool:
    """英文短词按词匹配，中文短语按规范化文本匹配。"""
    if re.fullmatch(r"[a-z0-9_-]+", keyword):
        return re.search(rf"(?<![a-z0-9_]){re.escape(keyword)}(?![a-z0-9_])", text.lower()) is not None
    return _norm(keyword) in _norm(text)


def _route_hits(query: str, tools: dict[str, Any]) -> list[str] | None:
    """返回命中能力已注册的工具；None 表示查询未命中直连表。"""
    for keys, names in _KEYWORD_ROUTES:
        if any(_contains_keyword(query, k) for k in keys):
            return [n for n in names if n in tools]
    return None


def route_tool_names(query: str, available: set[str]) -> set[str]:
    """供 Chat 选取明确提到的工具和能力，支持同一条消息内的多个步骤。"""
    exact_names = set(re.findall(r"\b[a-z_][a-z0-9_]*\b", query.lower(), flags=re.ASCII))
    route_names = {name for keys, names in _KEYWORD_ROUTES
                   if any(_contains_keyword(query, key) for key in keys) for name in names}
    return available & (exact_names | route_names)


#: 常见「不存在的需求」→ (触发短语组, 提示文本, 替代工具名)。
#: 词面打分会把「启动 CST」误导向 launch_laspcem（描述里带「启动…软件」），
#: 这类明确没有的能力要先拦下、明确告知替代路径，别让智能体去猜或误用隔壁工具。
_NEGATIVE_ROUTES: tuple[tuple[tuple[str, ...], str, tuple[str, ...]], ...] = (
    (("复制工程", "工程复制", "克隆工程", "工程克隆", "复制项目", "克隆项目", "工程另存为",
      "copyproject", "cloneproject"),
     "没有独立的复制工程工具。可先在原 EDA 软件中保存独立副本；EDI 工程副本可用工程列表和工程概览核对。",
     ("list_epp_projects", "get_project_summary")),
    (("启动cst", "打开cst软件", "cst启动", "cst打开软件", "launchcst", "startcst", "开启cst"),
     "没有「启动/打开 CST 软件」的独立工具：CST 是无会话一次性作业，引擎由 cst_* 工具按需拉起"
     "（cst_open_project 解包、cst_solve_async 求解、cst_export_snp 导出）。要开 CST 桌面请手动双击 CST Studio Suite。",
     ("cst_open_project", "cst_solve_async", "cst_export_snp", "cst_get_model_info")),
    (("关闭cst", "退出cst", "cst关闭", "cst退出", "quitcst", "closecst"),
     "没有「关闭/退出 CST」的独立工具：求解/导出结束引擎会自动收掉；要取消正在跑的任务用 cst_task_cancel。",
     ("cst_task_cancel", "cst_task_list")),
)


def _negative_hit(query: str, tools: dict[str, Any]) -> dict[str, Any] | None:
    """负向路由：查询命中「不存在的需求」时回明确提示 + 替代工具，不落回词面打分。"""
    q = _norm(query or "")
    for phrases, hint, alts in _NEGATIVE_ROUTES:
        if any(_norm(p) in q for p in phrases):
            alternatives = [a for a in alts if a in tools]
            result = error_response(
                "TOOL_NOT_FOUND", hint,
                hint='查看 alternatives 了解可用入口，或通过 describe_tool("") 查看工具清单',
                next_actions=[{"tool": "describe_tool", "arguments": {"name": name}} for name in alternatives],
            )
            result.update({
                "matched_by": "negative",
                "query": query,
                "alternatives": alternatives,
            })
            return result
    return None


def _keyword_match(query: str, tools: dict[str, Any],
                   limit: int = _KEYWORD_LIMIT) -> list[tuple[float, str]]:
    """仅接受名称、摘要中的完整短语或全部有效检索词。"""
    q = _norm(query)
    terms = {_norm(t) for t in re.split(r"[\s,，、/]+", query) if len(t.strip()) > 1}
    hits: list[tuple[float, str]] = []
    for name, tool in tools.items():
        if name == "describe_tool":
            continue
        desc = tool.description or ""
        searchable = f"{name.replace('_', ' ')} {desc}"
        if len(q) >= 3 and q in _norm(name):
            hits.append((6.0, name))
        elif len(q) >= 2 and _contains_keyword(desc, q):
            hits.append((3.5, name))
        elif len(terms) > 1 and all(_contains_keyword(searchable, term) for term in terms):
            hits.append((3.0, name))
    return sorted(hits, key=lambda hit: (-hit[0], hit[1]))[:limit]


def _build_detail(tool: Any, key: str) -> dict[str, Any]:
    """产出 describe_tool 的详情结构（精确命中与关键词命中共用，避免两套实现漂移）。"""
    doc = (tool.fn.__doc__ or "").strip()
    example = _EXAMPLES.get(key)
    source = "handwritten"
    if example is None:
        example = _skeleton(tool.parameters)
        source = "skeleton"
    notes = [
        "example 的路径类字段是占位（C:/path/...），换成你机器上的真实路径。",
        "参数说明里若提到「必须 <」「必须 >」等关系，先校验再调用，别等工具报错。",
    ]
    if source == "skeleton":
        notes.append("本工具暂无手写示例，example 是按必填字段生成的占位骨架；"
                     "数组/对象字段请按 parameters 里的 items_hint 与 doc 填写。")
    return {
        "success": True,
        "name": key,
        "summary": (tool.description or "").strip(),
        "doc": doc,
        "parameters": _param_rows(tool.parameters),
        "example": example,
        "example_source": source,
        "notes": notes,
    }


def _keyword_result(key: str, hits: list[tuple[float, str]], tools: dict[str, Any]) -> dict[str, Any]:
    """能力关键词命中的响应：候选列表 + （分差够大时）最匹配工具的完整说明。"""
    body: dict[str, Any] = {
        "success": True,
        "matched_by": "keyword",
        "query": key,
        "candidates": [
            {"name": n, "score": round(s, 1),
             "summary": (tools[n].description or "").strip()}
            for s, n in hits
        ],
    }
    # 分差太小说明「这个词组在多个工具里都合理」→ 不替调用方拍板，只给候选
    ambiguous = len(hits) > 1 and hits[0][0] < hits[1][0] * _KEYWORD_AMBIGUOUS_RATIO
    if ambiguous:
        body["hint"] = ("多个工具都与该能力相关，未替你选定：先看 candidates 的 summary 选一个，"
                        "再 describe_tool(candidates[].name) 拿参数与示例。")
        body["next_actions"] = [
            {"tool": "describe_tool", "arguments": {"name": name}} for _, name in hits
        ]
    else:
        body["detail"] = _build_detail(tools[hits[0][1]], hits[0][1])
        body["hint"] = (f"按能力关键词命中 {len(hits)} 个工具，detail 是最匹配的那个；"
                        "换工具就把 candidates[].name 传给 describe_tool。")
    return body


def _prompt_detail(prompt: Any, key: str) -> dict[str, Any]:
    """描述一个 prompt：prompts/list 不暴露参数类型/描述，这里返回完整 docstring（含 Args）。"""
    fn = getattr(prompt, "fn", None)
    doc = (getattr(fn, "__doc__", "") or "").strip()
    summary = (getattr(prompt, "description", "") or "").strip()
    return {
        "success": True,
        "name": key,
        "kind": "prompt",
        "summary": summary,
        "doc": doc,
        "notes": "prompts/list 不暴露参数类型/描述；参数契约以本 doc 的 Args 段为准",
    }


@mcp.tool()
def describe_tool(name: str = "") -> dict:
    """查工具或 prompt 的参数/示例，或按能力关键词找工具（留空 name=列全部）；先查它，别猜也别读源码。

    用法：
    - `describe_tool("calculate_transline")` → 完整 docstring、参数表（含数组元素结构提示）、
      可直接照抄的 example。
    - `describe_tool("run_and_review_simulation")` → **prompt 同样支持**：返回 `kind: "prompt"`、
      该 prompt 的 Args 契约与说明（prompts/list 不暴露参数类型/描述，参数一律以这里为准）。
    - `describe_tool("微带线宽")` / `describe_tool("滤波器阶数")` → **按能力检索**：返回有明确匹配的候选工具。
      无法可靠选定单个工具时给候选摘要和参数查询入口。没有匹配时返回 `TOOL_NOT_FOUND`。
    - `name` 留空 → 全部工具名 + 一句话说明。

    为什么要有它：MCP 只把 docstring 首行发给模型，且 list 型参数的元素结构在 schema 里是空的
    （如 links / stopband_specs）⇒ 不看这个工具就只能猜参数、猜不中就去翻仓库。

    Args:
        name: 工具名（与 tools/list 一致）、prompt 名（与 prompts/list 一致）或能力关键词
            （如 "微带线宽"）。留空返回全部工具清单。

    Returns:
        精确命中 → {"success": True, "name", "summary", "doc", "parameters", "example",
                    "example_source", "notes"}
        命中 prompt → {"success": True, "kind": "prompt", "name", "summary", "doc", "notes"}
        关键词命中 → {"success": True, "matched_by": "keyword", "candidates", "detail", "hint"}
        负向能力命中 → {"success": False, "matched_by": "negative", "message", "alternatives"}
            （如「启动 CST」这类不存在的需求，直接回「没有 + 正确替代」，不误导）
        都不命中 → TOOL_NOT_FOUND（附 similar 相似名建议）。
    """
    tools = {t.name: t for t in registered_tools(mcp)}
    key = (name or "").strip()

    # 空 name：给出全量清单（agent 想知道「有哪些工具」时不必去翻 /tools/list）
    if not key:
        items = [
            {"name": n, "summary": (t.description or "").strip().splitlines()[0][:80] if t.description else ""}
            for n, t in sorted(tools.items())
        ]
        # 按「一级分组 → 二级领域」归类（与 chat 工具浏览器同套口径），让 agent 先定位大类再细看，
        # 别对着 113 个平铺名一条条扫。
        from servers.tooling.tool_classify import classify_tool
        grouped: dict[str, dict[str, list[str]]] = {}
        for n, t in sorted(tools.items()):
            fn = getattr(t, "fn", None)
            group, domain = classify_tool(getattr(fn, "__module__", "") or "")
            grouped.setdefault(group, {}).setdefault(domain, []).append(n)
        return {
            "success": True,
            "count": len(items),
            "tools": items,
            "categories": [
                {"group": g, "domains": [
                    {"domain": d, "count": len(names), "tools": names}
                    for d, names in sorted(domains.items())
                ]}
                for g, domains in sorted(grouped.items())
            ],
            "message": f"共 {len(tools)} 个工具；传入具体 name 查看参数与示例，或按 categories 先定位大类",
        }

    tool = tools.get(key)
    if tool is not None:
        return _build_detail(tool, key)

    # 工具没命中 → 查 prompt（prompts/list 不暴露参数类型/描述，describe_tool 兜底）
    prompt = getattr(getattr(mcp, "_prompt_manager", None), "_prompts", {}).get(key)
    if prompt is not None:
        return _prompt_detail(prompt, key)

    # 精确名没命中：先查负向路由（「不存在的需求」明确告知，别让词面打分误导向隔壁工具），
    # 再能力词直连，其次名字命中（拼错/前缀），再其次通用打分，最后相似名建议
    neg = _negative_hit(key, tools)
    if neg is not None:
        return neg

    routes = _route_hits(key, tools)
    if routes:
        return _keyword_result(key, [(_KEYWORD_ROUTE_SCORE, route) for route in routes], tools)
    if routes == []:
        response = error_response("TOOL_NOT_FOUND", f"当前实例未启用与「{key}」匹配的工具",
                                  hint='describe_tool("") 可列出当前实例启用的工具')
        response.update(matched_by="unavailable", query=key, candidates=[], total_tools=len(tools))
        return response

    hits = _keyword_match(key, tools)
    name_hits = [n for _, n in hits if len(_norm(key)) >= 3 and _norm(key) in _norm(n)]
    if len(name_hits) == 1:
        top = name_hits[0]
        return {
            "success": True,
            "matched_by": "name_fuzzy",
            "query": key,
            "resolved_to": top,
            "hint": f"没有名为 {key!r} 的工具；名字最接近的是 {top}，已返回它的完整说明",
            "candidates": [{"name": n, "score": round(s, 1),
                            "summary": (tools[n].description or "").strip()} for s, n in hits],
            "detail": _build_detail(tools[top], top),
        }

    if hits:
        return _keyword_result(key, hits, tools)

    similar = (difflib.get_close_matches(key, list(tools), n=3, cutoff=0.6)
               if re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", key) else [])
    if similar:
        resp = error_response(
            "TOOL_NOT_FOUND",
            f"没有名为 {key!r} 的工具；你是不是想要：{', '.join(similar)}",
            hint='describe_tool("") 可列出全部工具名',
            next_actions=[{"tool": "describe_tool", "arguments": {"name": n}} for n in similar],
        )
        resp["similar"] = similar
        resp["total_tools"] = len(tools)
        return resp

    resp = error_response(
        "TOOL_NOT_FOUND",
        f"没有名为 {key!r} 的工具，也没有匹配「{key}」的能力",
        hint='describe_tool("") 列出全部工具名；或换一个能力关键词，如 "微带线宽"、"滤波器阶数"',
    )
    resp.update(matched_by="none", query=key, candidates=[], total_tools=len(tools))
    return resp
