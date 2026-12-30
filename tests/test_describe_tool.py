"""describe_tool 注册与返回形状的回归测试。

覆盖（对应「参数凑不齐 → 反编译」问题的修复点）：
  ① 已知工具：返回完整 docstring（长度 > 首行）+ 参数表（含数组元素提示）
  ② 复杂参数（run_mixer_simulation.project）：example 是「可直接照抄」的结构
  ③ 空 name：返回全量工具清单，数量 = 注册表实际数量
  ④ 拼错工具名：TOOL_NOT_FOUND + similar 建议（agent 可自愈）
  ⑤ schema 有 items={} 的参数：必须有 items_hint（否则 agent 无法构造）
"""

from __future__ import annotations

import json

import pytest

import servers.tooling.registry_server  # noqa: F401  触发全部工具注册
from servers import mcp
from servers.tooling.describe_tool import _EXAMPLES, _param_rows, describe_tool
from servers.common.utils import registered_tools


def _tool_names() -> set[str]:

    return {t.name for t in registered_tools(mcp)}


def test_known_tool_returns_full_doc_and_params():
    r = describe_tool("filter_order_lowpass")
    assert r["success"] is True
    assert r["name"] == "filter_order_lowpass"
    # 首行 vs 完整 docstring：必须给完整的那份
    assert len(r["doc"]) > len(r["summary"]) * 3
    assert "Args:" in r["doc"] or "Args" in r["doc"]
    names = {p["name"] for p in r["parameters"]}
    assert {"f_p_ghz", "stopband_specs"} <= names
    by_name = {p["name"]: p for p in r["parameters"]}
    assert by_name["f_p_ghz"]["required"] is True
    assert by_name["f_p_ghz"]["description"]          # 参数说明非空
    assert by_name["rl_db"]["default"] == -20.0


def test_mixer_project_param_has_handwritten_example():
    """run_mixer_simulation 的 project 是复杂对象参数 —— 必须给手写示例（agent 照抄）。"""
    r = describe_tool("run_mixer_simulation")
    assert r["success"] is True and r["example_source"] == "handwritten"
    ex = r["example"]
    assert isinstance(ex["project"], dict) and ex["project"]
    assert {"name", "epp", "links"} <= set(ex["project"])
    link = ex["project"]["links"][0]
    assert {"in_port", "out_port", "input_freq_ghz", "input_power_dbm", "orders", "lo", "indicators"} <= set(link)
    assert {"instance", "freq_ghz", "power_dbm", "direction", "mode", "sweep_mode"} <= set(link["lo"][0])
    assert link["lo"][0]["sweep_mode"] == "sweep"
    assert link["phase_shifter_controls"][0]["control"] == 0
    from servers.simulation_tool.mixer_simulation import _check_project

    assert _check_project(ex["project"]) is None


def test_mixer_project_schema_is_explicit_in_tools_list():
    """`project` 必须是**有结构**的 object：links[] 平铺的字段要出现在 schema 里。

    2026-11-26：`project: dict` 时 schema 只有 `additionalProperties: true`，调用方拿不到
    字段名，只能靠报错反推（另一个会话为此花了 3 轮、38.5 万 tokens）。
    """
    from servers import mcp as m

    tool = next(t for t in registered_tools(m) if t.name == "run_mixer_simulation")
    project = (tool.parameters.get("properties") or {})["project"]
    assert project.get("properties"), f"project 缺结构：{project}"
    links = project["properties"]["links"]
    arr = next(a for a in (links.get("anyOf") or [links]) if a.get("type") == "array")
    link_obj = next(a for a in (arr["items"].get("anyOf") or [arr["items"]]) if a.get("properties"))
    assert {"in_port", "out_port", "input_freq_ghz", "input_power_dbm", "orders", "lo"} <= set(link_obj["properties"])
    lo = link_obj["properties"]["lo"]
    lo_arr = next(a for a in (lo.get("anyOf") or [lo]) if a.get("type") == "array")
    lo_props = lo_arr["items"]["properties"]
    assert {"instance", "freq_ghz", "power_dbm", "direction", "mode", "sweep_mode",
            "step_freq_ghz", "switch_controls"} <= set(lo_props)
    sweep = next(a for a in lo_props["sweep_mode"]["anyOf"] if a.get("type") == "string")
    assert set(sweep["enum"]) == {"fixed", "tracking", "sweep"}
    props = link_obj["properties"]
    assert {"switch_controls", "attenuator_controls", "phase_shifter_controls"} <= props.keys()
    phase = next(a for a in props["phase_shifter_controls"]["anyOf"] if a.get("type") == "array")
    control = next(a for a in phase["items"]["properties"]["control"]["anyOf"] if a.get("type") == "integer")
    assert control["minimum"] == 0
    assert "switch_bits" not in props and "switch_bits" not in lo_props and "attenuator_bits" not in props
    # 自包含：不许留悬空 $ref
    import json as _json
    assert "$ref" not in _json.dumps(tool.parameters, ensure_ascii=False)


def test_describe_tool_gives_field_tree_for_nested_project():
    """describe_tool 要把嵌套字段摊成 `project.links[].in_port` 这种可读行。"""
    r = describe_tool("run_mixer_simulation")
    row = next(p for p in r["parameters"] if p["name"] == "project")
    tree = " | ".join(row.get("field_tree") or [])
    assert "project.links[].in_port" in tree
    assert "project.links[].lo[]" in tree
    assert "project.links[].lo[].step_freq_ghz" in tree
    assert "project.links[].phase_shifter_controls[].control" in tree


def test_empty_name_lists_all_tools():
    r = describe_tool("")
    assert r["success"] is True
    assert r["count"] == len(_tool_names())
    assert {t["name"] for t in r["tools"]} == set(_tool_names())
    assert all(t["summary"] for t in r["tools"])


@pytest.mark.parametrize(("query", "name"), [
    ("混频仿真预检", "preflight_mixer_simulation"),
    ("异步混频", "start_mixer_simulation_async"),
    ("查混频进度", "get_mixer_simulation_status"),
    ("取消混频仿真", "cancel_mixer_simulation"),
    ("S 参数验收", "check_snp_spec"),
])
def test_resolve_new_simulation_workflows(query, name):
    assert describe_tool(query)["detail"]["name"] == name


def test_unknown_tool_gives_similar_names():
    # 名字像但**不是任何工具名的子串** → 走 difflib 相似名建议
    r = describe_tool("filter_order_lowpazz")
    assert r["success"] is False
    assert r["similar"] and r["similar"][0] == "filter_order_lowpass"


def test_every_handwritten_example_is_callable_shape():
    """手写示例必须只用真实参数名（防文档漂移），且覆盖到的工具都存在。"""

    tools = {t.name: t for t in registered_tools(mcp)}
    for name, ex in _EXAMPLES.items():
        assert name in tools, f"示例表中的工具不存在：{name}"
        props = set((tools[name].parameters or {}).get("properties") or {})
        unknown = set(ex) - props
        assert not unknown, f"{name} 的示例含未知参数：{unknown}"


def test_param_rows_marks_untyped_items():
    """items={} 必须转成 items_hint，不能静默丢掉。"""
    schema = {"type": "object",
              "properties": {"links": {"type": "array", "items": {}}},
              "required": ["links"]}
    rows = _param_rows(schema)
    assert rows[0]["items_hint"]


# ── 能力关键词检索（"我想算微带线宽" → 具体工具，而不是自己写脚本）────────────

def test_keyword_single_answer_returns_detail():
    r = describe_tool("微带线宽")
    assert r["success"] is True and r["matched_by"] == "keyword"
    assert r["detail"]["name"] == "calculate_transline"
    assert r["detail"]["parameters"], "命中后要能直接看到参数表"


def test_keyword_ambiguous_lists_candidates_without_picking():
    """滤波器阶数有低通/高通/带阻三个工具 → 不替调用方拍板，只给候选。"""
    r = describe_tool("滤波器阶数")
    assert r["matched_by"] == "keyword"
    names = [c["name"] for c in r["candidates"]]
    assert {"filter_order_lowpass", "filter_order_highpass", "filter_order_bandstop"} <= set(names)
    assert "detail" not in r, "分差不大时不应替调用方选定一个"
    assert "candidates" in r["hint"] or "summary" in r["hint"]


def test_keyword_never_returns_itself():
    for q in ("微带线宽", "滤波器阶数", "混频", "报告"):
        r = describe_tool(q)
        names = [c["name"] for c in (r.get("candidates") or [])]
        assert "describe_tool" not in names, f"{q}: 查询者不该出现在结果里"


def test_keyword_mixer_maps_to_mixer_tool():
    r = describe_tool("混频")
    assert r["detail"]["name"] == "run_mixer_simulation"


def test_prefix_typo_resolves_to_real_tool():
    """工具名前缀/少字母 → 直接给出正确工具的完整说明，而不是让调用方去翻源码。"""
    r = describe_tool("filter_order_lowpas")
    assert r["matched_by"] == "name_fuzzy"
    assert r["resolved_to"] == "filter_order_lowpass"
    assert r["detail"]["name"] == "filter_order_lowpass"


def test_keyword_without_match_is_tool_not_found():
    r = describe_tool("zzz_完全没有的能力_zzz")
    assert r["success"] is False and r["error_code"] == "TOOL_NOT_FOUND"
    assert r["matched_by"] == "none" and r["candidates"] == []


def test_copy_project_gives_only_supported_alternatives():
    r = describe_tool("帮我复制工程")
    assert r["success"] is False and r["matched_by"] == "negative"
    assert r["alternatives"] == ["list_epp_projects", "get_project_summary"]
    assert [action["arguments"]["name"] for action in r["next_actions"]] == r["alternatives"]


def test_weak_text_fragments_do_not_create_candidates():
    r = describe_tool("整理工程日报")
    assert r["success"] is False and r["matched_by"] == "none"
    assert not r["candidates"] and "detail" not in r


def test_route_returns_relevant_tools_only():
    assert [item["name"] for item in describe_tool("微带线宽")["candidates"]] == ["calculate_transline"]
    assert describe_tool("混频报告")["detail"]["name"] == "export_simulation_report"
    assert describe_tool("打开 CST 工程")["detail"]["name"] == "cst_open_project"
    assert describe_tool("draw chart")["detail"]["name"] == "draw_chart"


def test_unavailable_route_does_not_fall_back_to_a_different_operation(monkeypatch):
    from servers.tooling import describe_tool as module

    visible = [tool for tool in registered_tools(mcp) if tool.name != "open_document"]
    monkeypatch.setattr(module, "registered_tools", lambda _: visible)
    r = describe_tool("查看报告")
    assert r["matched_by"] == "unavailable" and r["candidates"] == []


# ── 负向能力路由（「不存在的需求」明确告知替代路径，别让词面打分误导）────

def test_negative_route_start_cst_does_not_leak_laspcem():
    """「启动 CST 软件」曾被词面打分误导向 launch_laspcem（描述带「启动…软件」）。
    负向路由要先拦下，明确回「没有 + 替代」，绝不把 launch_laspcem 塞给调用方。"""
    r = describe_tool("启动 CST 软件")
    assert r["success"] is False
    assert r["matched_by"] == "negative"
    assert "没有" in r["message"]
    assert "launch_laspcem" not in r["alternatives"]
    assert "cst_open_project" in r["alternatives"]


def test_negative_route_close_cst_points_to_task_cancel():
    r = describe_tool("关闭cst")
    assert r["matched_by"] == "negative"
    assert "cst_task_cancel" in r["alternatives"]


def test_negative_route_does_not_swallow_real_launch():
    """负向路由只拦「不存在的需求」，真实存在的 launch_laspcem 照常命中、不被打成 negative。"""
    r = describe_tool("启动 laspcem")
    assert r.get("matched_by") != "negative"
    assert r["success"] is True


def test_negative_route_alternatives_are_real_tools():
    """alternatives 里绝不能写不存在的工具名（否则把智能体从一处误导引向另一处）。"""
    from servers.tooling.describe_tool import _NEGATIVE_ROUTES
    tools = _tool_names()
    for _, _, alts in _NEGATIVE_ROUTES:
        for a in alts:
            assert a in tools, f"负向路由的替代工具不存在：{a}"


#: 已废弃的链路字段 —— 示例里绝不能再出现（新增废弃字段时加到这里）
_DEPRECATED_FIELDS = ("requirements",)


def test_examples_do_not_carry_deprecated_fields():
    """链路级 `requirements` 已于 2026-10-22 废弃（由 indicators + 报告判定取代）。

    示例是 agent 唯一会照抄的东西：留着废弃字段，agent 就会一直传它，
    而参数校验会静默忽略 —— 表现为"我传了却完全没生效"。
    """

    offenders = []
    for name, example in _EXAMPLES.items():
        body = json.dumps(example, ensure_ascii=False)
        for field in _DEPRECATED_FIELDS:
            if field in body:
                offenders.append(f"{name}: {field}")
    assert not offenders, "这些示例仍含已废弃字段: " + ", ".join(offenders)


def test_mixer_example_matches_current_signature():
    """示例里的顶层字段必须都是 run_mixer_simulation 的真实参数。"""

    tool = {t.name: t for t in registered_tools(mcp)}["run_mixer_simulation"]
    params = set(tool.fn_metadata.arg_model.model_fields)
    assert "requirements" not in params, "requirements 已从签名移除"
    assert set(_EXAMPLES["run_mixer_simulation"]) <= params, (
        f"示例含签名外字段: {set(_EXAMPLES['run_mixer_simulation']) - params}"
    )


def test_describe_prompt_returns_prompt_kind():
    """prompts/list 不暴露参数契约 → describe_tool 必须能按 prompt 名兜底。"""
    r = describe_tool("run_and_review_simulation")
    assert r["success"] is True
    assert r["kind"] == "prompt"
    assert "analyze_log" in r["doc"]
    assert "prompts/list" in r["notes"]


def test_description_advertises_prompt_lookup():
    """「也能查 prompt」必须写在首段：tools/list 只把第一段发给模型，写在后面等于没写。"""
    tool = {t.name: t for t in registered_tools(mcp)}["describe_tool"]
    first = (tool.description or "").strip().splitlines()[0]
    assert "prompt" in first.lower(), first
