"""参数守门 + 默认 hint 的回归测试。

对应「agent 参数凑不齐就翻源码」的两处修复：
  ① 缺参不再回 SDK 英文 ToolError，而是 `MISSING_REQUIRED_ARGUMENT` + missing/next_actions
  ② 参数名拼错时给出相似名建议（unexpected）
  ③ 284 处 error_response 默认 hint 变成可执行动作（不再只有 do_not_retry）
"""

from __future__ import annotations

import asyncio

import pytest

import servers.tooling.registry_server  # noqa: F401  注册全部工具 + 安装守门
from servers import mcp


def _call(name: str, arguments: dict) -> dict:
    """走真实 ToolManager 路径（与 MCP 客户端调用一致）。

    2026-11-17：失败信封改为 ``CallToolResult(isError=True)``（正文 JSON 同时放在
    ``structuredContent`` 与 ``content[0].text``），成功路径仍返回 (content, structured)
    二元组。这里统一解回业务 dict，断言继续针对业务字段而不是传输形态。
    """
    r = asyncio.run(mcp._tool_manager.call_tool(name, arguments))
    if isinstance(r, dict):
        return r
    if isinstance(r, tuple) and len(r) == 2 and isinstance(r[1], dict):
        return r[1]
    structured = getattr(r, "structuredContent", None)
    if isinstance(structured, dict):
        return structured
    for item in getattr(r, "content", []) or []:
        text = getattr(item, "text", "")
        if text:
            import json
            return json.loads(text)
    return {}


# ── ① 缺参 ───────────────────────────────────────────────────

def test_missing_required_returns_structure():
    r = _call("open_edi_project", {})
    assert r["success"] is False
    assert r["error_code"] == "MISSING_REQUIRED_ARGUMENT"
    assert r["missing"] == ["project_path"]
    assert r["tool"] == "open_edi_project"
    # 必须告诉 agent 下一步做什么
    assert r["next_actions"] == [{"tool": "describe_tool", "arguments": {"name": "open_edi_project"}}]
    assert "describe_tool" in r["hint"]
    assert r["received"] == []


def test_missing_multiple_fields_all_listed():
    r = _call("filter_order_lowpass", {})
    assert r["error_code"] == "MISSING_REQUIRED_ARGUMENT"
    assert set(r["missing"]) == {"f_p_ghz", "stopband_specs"}


# ── ② 参数名拼错 ─────────────────────────────────────────────

def test_misspelled_param_gets_suggestion():
    r = _call("open_edi_project", {"projectpath": "C:/x.epp"})
    assert r["error_code"] == "MISSING_REQUIRED_ARGUMENT"
    assert r["missing"] == ["project_path"]
    assert r["unexpected"].get("projectpath") == "project_path"
    assert "是否想传 project_path" in r["message"]


def test_unknown_param_without_close_match():
    r = _call("open_edi_project", {"whatever_xyz": 1})
    assert r["unexpected"] == {"whatever_xyz": None}
    assert r["missing"] == ["project_path"]


# ── ③ 类型错 ─────────────────────────────────────────────────

def test_wrong_type_returns_invalid_parameters():
    r = _call("open_edi_project", {"project_path": "C:/x.epp", "timeout_seconds": "abc"})
    assert r["error_code"] == "INVALID_PARAMETERS"
    assert r["invalid"] and r["invalid"][0]["field"] == "timeout_seconds"
    assert r["missing"] == []


# ── ④ 正常参数不被拦截 ────────────────────────────────────────

def test_valid_args_not_intercepted():
    """参数齐全时守门必须放行（交给业务逻辑，哪怕业务层随后报错）。"""
    r = _call("filter_order_lowpass", {"f_p_ghz": 1.0, "stopband_specs": [[2.0, 40.0]]})
    assert r.get("success") is True and r["N"] >= 3


# ── ⑤ 默认 hint 表 ───────────────────────────────────────────

def test_default_hints_are_actionable():
    from servers.common.utils import error_response

    for code in ("INVALID_PARAMETERS", "PATH_NOT_FOUND", "PROJECT_NOT_FOUND", "NO_SOLUTION"):
        hint = error_response(code, "x")["hint"]
        assert hint not in ("do_not_retry", "retry_safe"), f"{code} 仍是无信息的默认 hint"

    # 未知码保持旧行为（不破坏既有调用方与测试）
    assert error_response("SOME_UNKNOWN_CODE", "x")["hint"] == "do_not_retry"
    assert error_response("SOME_UNKNOWN_CODE", "x", retryable=True)["hint"] == "retry_safe"
    # 显式 hint 永远优先
    assert error_response("INVALID_PARAMETERS", "x", hint="自定义")["hint"] == "自定义"


@pytest.mark.parametrize("code", ["MISSING_REQUIRED_ARGUMENT", "DEPENDENCY_MISSING", "CURVE_NOT_FOUND"])
def test_hints_registered_in_chat_dictionary(code):
    """chat 词典必须覆盖守门会返回的码，否则 chat 里显示裸英文码。"""
    from servers.chat.service import ERROR_CODES

    assert code in ERROR_CODES


def test_legacy_suggested_is_available_as_next_action():
    from servers.common.utils import error_response

    suggested = {"tool": "get_service_status", "arguments": {}}
    error = error_response("X", "fixture", suggested=suggested)
    assert error["suggested"] == suggested
    assert error["next_actions"] == [suggested]


def test_tool_level_invalid_parameters_guide_the_caller():
    body = _call("get_simulation_async_status", {"task_id": "t1", "log_cursor": "0:0"})
    assert body["error_code"] == "INVALID_PARAMETERS" and body["retryable"] is False
    assert body["next_actions"] == [{"tool": "describe_tool", "arguments": {"name": "get_simulation_async_status"}}]


# ── ⑥ 失败必须在协议层标错（2026-11-17）──────────────────────

def test_failed_envelope_sets_iserror():
    """失败信封必须同时是 isError=True —— 否则客户端把失败当成功结果渲染。"""
    r = asyncio.run(mcp._tool_manager.call_tool("open_edi_project", {}))
    assert not isinstance(r, dict), "失败必须回 CallToolResult(isError=True)，不能是普通 dict"
    assert r.isError is True
    assert isinstance(r.structuredContent, dict)
    assert r.structuredContent["error_code"] == "MISSING_REQUIRED_ARGUMENT"
    assert "MISSING_REQUIRED_ARGUMENT" in r.content[0].text


def test_unknown_argument_key_is_rejected():
    """参数名写错不能被静默忽略。

    曾经 `describe_tool(query="寻路")` 校验通过 → 按空 name 执行 → 返回全部 101 个工具，
    agent 以为「关键词检索得到 101 个候选」。
    """
    r = asyncio.run(mcp._tool_manager.call_tool("describe_tool", {"query": "寻路"}))
    assert r.isError is True
    body = r.structuredContent
    assert body["error_code"] == "INVALID_PARAMETERS"
    assert body["unexpected"] == {"query": None}
    assert body["accepted"] == ["name"]
    assert body["tool"] == "describe_tool"


def test_metrics_count_direct_mcp_success_and_errors(monkeypatch):
    from servers.common import metrics
    from servers.tooling.registry_server import metrics_endpoint

    monkeypatch.setattr(metrics, "_tool_metrics", {})

    async def exercise_mcp():
        manager = mcp._tool_manager
        success = await manager.call_tool("describe_tool", {"name": "get_service_status"}, convert_result=True)
        rejected = await manager.call_tool("describe_tool", {"query": "status"}, convert_result=True)
        failed = await manager.call_tool("describe_tool", {"name": "zzzz_nonexistent_tool_zzzz"}, convert_result=True)
        assert not getattr(success, "isError", False)
        assert rejected.isError and failed.isError
        return (await metrics_endpoint(None)).body.decode("utf-8")

    payload = asyncio.run(exercise_mcp())
    assert 'edi_tool_calls_total{tool="describe_tool"} 3\n' in payload
    assert 'edi_tool_errors_total{tool="describe_tool"} 2\n' in payload
    assert metrics.get_tool_metrics()["describe_tool"]["total_ms"] > 0
