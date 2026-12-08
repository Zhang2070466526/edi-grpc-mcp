"""失败信封：协议层要 isError=True + structuredContent（含 error_code），并落 WARNING。

回归背景（2026-12-08 P2）：export 拒绝路径曾让客户端只拿到
"Output validation error: outputSchema defined but no structured output returned"，
既无错误码也无日志。这里守住三件事：
  1. 工具的失败 dict（success=false）→ CallToolResult(isError=True) 且带 structuredContent；
  2. 失败必落 WARNING 日志（含工具名 + error_code），不再「日志只有 INFO」；
  3. 工具抛异常也走同一信封（TOOL_EXECUTION_FAILED），不把天书丢给客户端。
"""
import asyncio
import logging

import pytest
from mcp.server.fastmcp.tools.base import Tool

import servers  # noqa: F401 —— 导入即打上 Tool.run 的 monkeypatch（offload + 失败信封）


def _run(tool: Tool):
    return asyncio.run(tool.run({}))


def test_failure_dict_becomes_structured_error(caplog):
    def probe() -> dict:
        return {"success": False, "error_code": "NO_SWEEP_DATA",
                "message": "该 setup 为单频求解，无扫频数据可导"}

    with caplog.at_level(logging.WARNING, logger="mcp.tool"):
        res = _run(Tool.from_function(probe, name="probe_fail"))
    assert res.isError is True
    assert res.structuredContent["error_code"] == "NO_SWEEP_DATA"
    assert "NO_SWEEP_DATA" in caplog.text and "probe_fail" in caplog.text


def test_success_dict_passes_through_unwrapped():
    """成功路径保持原 SDK 行为：返回 dict，由协议层转成 structuredContent（不额外包装）。"""
    def probe() -> dict:
        return {"success": True, "value": 42}

    res = _run(Tool.from_function(probe, name="probe_ok"))
    assert res == {"success": True, "value": 42}


def test_exception_becomes_structured_error():
    def probe() -> dict:
        raise RuntimeError("COM 挂了")

    res = _run(Tool.from_function(probe, name="probe_raise"))
    assert res.isError is True
    assert res.structuredContent["error_code"] == "TOOL_EXECUTION_FAILED"
    assert "COM 挂了" in res.structuredContent["message"]
