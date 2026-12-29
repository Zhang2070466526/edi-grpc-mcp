"""MCP 参数守门 —— 缺参/参数名拼错时回统一信封，而不是 SDK 的英文校验堆栈。

为什么要有它：

    open_edi_project() 缺 project_path 时，FastMCP 直接抛
        ToolError("Error executing tool open_edi_project: 1 validation error ... project_path Field required")
    → MCP 客户端只能拿到 `isError: true` + 一段英文堆栈：没有 `missing` 字段、没有
      「去哪查参数」的提示 ⇒ agent 只能瞎猜参数或去翻仓库/反编译。这是「参数凑不齐」
      最主要的技术原因。

做法：包装 `ToolManager.call_tool`，在真正执行前用 `tool.fn_metadata.arg_model` 先校验一次；
失败就地返回与业务工具**同构**的 dict 信封（走 structuredContent，`isError` 保持 false）：

    {"success": False,
     "error_code": "MISSING_REQUIRED_ARGUMENT",     # 词典里已有的码，不是新造
     "missing": ["project_path"],                    # 缺哪些
     "unexpected": {"projectpath": "project_path"},  # 拼错的参数 + 相似名建议
     "invalid": [{"field": "timeout_seconds", "reason": "..."}],
     "hint": "参数说明与可抄示例：describe_tool(\\"open_edi_project\\")",
     "next_actions": [{"tool": "describe_tool", "arguments": {"name": "open_edi_project"}}]}

命中条件只限「参数校验失败」：工具名不存在、工具内部报错等一律交还原逻辑处理。
"""

from __future__ import annotations

import difflib
from time import perf_counter
from typing import Any

from mcp.types import CallToolResult
from pydantic import ValidationError

from servers import _as_error_result, mcp
from servers.metrics import record_tool_call
from servers.utils import error_response

#: 用实例反查具体类，避免依赖 SDK 内部的模块路径（不同版本搬过家）
_ToolManager = type(mcp._tool_manager)
_ORIG_CALL_TOOL = _ToolManager.call_tool

#: pydantic 会给自定义 ValueError 加上英文前缀，信封里去掉，只留中文提示
_MSG_PREFIXES = ("Value error, ", "Assertion failed, ")


def _loc_path(loc: tuple) -> str:
    """把 pydantic 的 loc 转成可读路径：``links[0].phase_step``。

    嵌套错误（如 links 元素的字段类型错）只取 loc[0] 的话，调用方只知道 links 有问题、
    不知道是第几条链路的哪个字段 —— 这正是「改了还是错」的来源。
    """
    out = ""
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out = f"{out}.{part}" if out else str(part)
    return out


def _clean_msg(msg: str) -> str:
    """去掉 pydantic 加的英文前缀，只留中文提示。"""
    for prefix in _MSG_PREFIXES:
        if msg.startswith(prefix):
            return msg[len(prefix):]
    return msg


def _build_envelope(tool_name: str, arguments: dict, model: Any,
                    exc: ValidationError) -> dict[str, Any]:
    """把 pydantic 校验错误翻译成 agent 能直接照做的信封。"""
    fields = list(getattr(model, "model_fields", {}) or {})
    missing: list[str] = []
    invalid: list[dict[str, str]] = []
    for err in exc.errors():
        loc = tuple(err.get("loc") or ())
        field = _loc_path(loc)
        if err.get("type") == "missing":
            if field and field not in missing:
                missing.append(field)
        else:
            invalid.append({"field": field, "reason": _clean_msg(str(err.get("msg", "")))})

    unexpected: dict[str, str | None] = {}
    for key in arguments:
        if key not in fields:
            close = difflib.get_close_matches(key, fields, n=1, cutoff=0.6)
            unexpected[key] = close[0] if close else None

    parts: list[str] = []
    if missing:
        parts.append("缺少必填参数：" + "、".join(missing))
    if invalid:
        parts.append("参数取值不合法：" + "、".join(f"{i['field']}（{i['reason']}）" for i in invalid))
    if unexpected:
        parts.append("无法识别的参数：" + "、".join(
            (f"{k} → 是否想传 {v}？" if v else k) for k, v in unexpected.items()))

    resp = error_response(
        "MISSING_REQUIRED_ARGUMENT" if missing else "INVALID_PARAMETERS",
        "；".join(parts) or "参数校验未通过",
        hint=f'参数说明与可抄示例：describe_tool("{tool_name}")',
    )
    resp["tool"] = tool_name
    resp["missing"] = missing
    if invalid:
        resp["invalid"] = invalid
    if unexpected:
        resp["unexpected"] = unexpected
    resp["received"] = sorted(arguments)
    resp["next_actions"] = [{"tool": "describe_tool", "arguments": {"name": tool_name}}]
    return resp


def _unexpected_envelope(tool_name: str, arguments: dict, fields: list[str]) -> dict[str, Any]:
    """参数名不认识时直接拒绝，而不是静默忽略。

    为什么要有它：pydantic 的 arg_model 默认 ``extra="ignore"``，
    所以 ``describe_tool(query="寻路")``、``describe_tool(tool_name="x")`` 这类把参数名
    写错的调用会**校验通过**，工具按空 name 执行 → 返回全部 101 个工具；agent 于是
    以为「关键词检索得到 101 个候选」，把全量列表当成检索结果用。

    这里把未知键挑出来拒绝，并给出最近似的正确参数名（同 _build_envelope 的 unexpected）。
    """
    unexpected: dict[str, str | None] = {}
    for key in arguments:
        if key in fields:
            continue
        close = difflib.get_close_matches(key, fields, n=1, cutoff=0.6)
        unexpected[key] = close[0] if close else None

    resp = error_response(
        "INVALID_PARAMETERS",
        "无法识别的参数：" + "、".join(
            (f"{k} → 是否想传 {v}？" if v else k) for k, v in unexpected.items()),
        hint=f'参数说明与可抄示例：describe_tool("{tool_name}")',
    )
    resp["tool"] = tool_name
    resp["unexpected"] = unexpected
    resp["received"] = sorted(arguments)
    resp["accepted"] = sorted(fields)
    resp["next_actions"] = [{"tool": "describe_tool", "arguments": {"name": tool_name}}]
    return resp


async def _guarded_call_tool(self, name: str, arguments: dict[str, Any],
                             context: Any = None, convert_result: bool = False) -> Any:
    """校验参数、执行工具，并为每次已注册工具的 MCP 调用记录指标。"""
    tool = None
    getter = getattr(self, "get_tool", None)
    if callable(getter):
        try:
            tool = getter(name)
        except Exception:  # noqa: BLE001 — 取不到工具就交还原逻辑报「未知工具」
            tool = None

    if tool is None:
        return await _ORIG_CALL_TOOL(self, name, arguments, context, convert_result)

    tool_name = tool.name or name
    started = perf_counter()
    success = False
    try:
        model = getattr(getattr(tool, "fn_metadata", None), "arg_model", None)
        if model is not None and isinstance(arguments, dict):
            fields = list(getattr(model, "model_fields", {}) or {})
            try:
                model.model_validate(arguments)
            except ValidationError as exc:
                return _as_error_result(_build_envelope(tool_name, arguments, model, exc))
            # 校验通过但带了模型里没声明的键 ⇒ 参数名写错，不能静默吞掉
            if any(key not in fields for key in arguments):
                return _as_error_result(_unexpected_envelope(tool_name, arguments, fields))
        result = await _ORIG_CALL_TOOL(self, name, arguments, context, convert_result)
        success = not (isinstance(result, CallToolResult) and result.isError
                       or isinstance(result, dict) and result.get("success") is False)
        return result
    finally:
        record_tool_call(tool_name, success, (perf_counter() - started) * 1000)


def install() -> None:
    """幂等安装（重复 import 不会叠加包装）。"""
    if _ToolManager.call_tool is not _guarded_call_tool:
        _ToolManager.call_tool = _guarded_call_tool


install()
