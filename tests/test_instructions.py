"""MCP instructions 回归测试（2026-10-21）。

背景：`servers/__init__.py` 的 instructions 原本写「先用 tool_search 按关键词搜工具名，
再用 tool_describe 查看具体参数」—— 这两个是 **Hermes 客户端**的概念，本服务根本没有，
而服务端真正的自描述工具 `describe_tool` 一个字没提。结果：agent 不知道该调什么来查工具
用法，换到 Claude Code / Cursor 这类客户端更是直接找不到入口。
"""

from __future__ import annotations

from servers import mcp


def _ins() -> str:
    return mcp.instructions or ""


def test_instructions_point_to_describe_tool():
    ins = _ins()
    assert "describe_tool" in ins, "instructions 必须告诉 agent 用 describe_tool 自查工具用法"
    # 两种用法都要写清楚：留空列全部、传名字看细节
    assert "describe_tool()" in ins
    assert 'describe_tool("工具名")' in ins or "describe_tool(\"工具名\")" in ins


def test_instructions_do_not_reference_client_only_tools():
    ins = _ins()
    for wrong in ("tool_search", "tool_describe"):
        assert wrong not in ins, (
            f"instructions 提到了服务端不存在的客户端工具 {wrong!r}；"
            "服务端的自描述工具是 describe_tool"
        )


def test_instructions_do_not_hardcode_filterable_tool_names():
    """instructions 不枚举工具名/resource URI（尤其不泄漏可被下架的内部项）。

    工具清单以 describe_tool("") 的返回为准；instructions 里写死名字会在下架后仍然「漏名字」。
    """
    from servers.tooling.registry_server import _INTERNAL_RESOURCES, _INTERNAL_TOOLS

    ins = _ins()
    for hidden in _INTERNAL_TOOLS:
        assert hidden not in ins, f"instructions 泄漏了可下架的工具名 {hidden!r}"
    for uri in _INTERNAL_RESOURCES:
        assert uri not in ins, f"instructions 泄漏了可下架的 resource {uri!r}"


def test_instructions_do_not_reveal_hide_mechanism():
    """下架机制本身不能让智能体知道：instructions 不能出现开关名/内部工具/下架/隐藏/过滤等字眼。"""
    ins = _ins()
    for leak in ("MCP_HIDE_INTERNAL_TOOLS", "内部工具", "下架", "隐藏", "过滤", "屏蔽"):
        assert leak not in ins, f"instructions 泄漏了下架机制 {leak!r}"


def test_tr_is_not_described_as_self_reporting():
    """回归：instructions 里绝不能出现「TR 自带报告 / 直接交付 report_artifacts」的表述。"""
    ins = _ins()
    assert "run_tr_simulation → 自带" not in ins
    assert "结果里的 report_artifacts" not in ins


def test_instructions_forbid_reimplementation():
    """必须明确禁止「自己写脚本重实现」——这是 agent 跑偏的主要形式。"""
    ins = _ins()
    assert "不要写脚本重实现" in ins or "别自己实现" in ins
    assert "不要凭经验套公式" in ins


def test_instructions_mention_keyword_search():
    """要告诉 agent 可以用能力关键词问 describe_tool（否则它只会按工具名找）。"""
    ins = _ins()
    assert "能力关键词" in ins
    assert "微带线宽" in ins


def test_instructions_list_script_escape_hatches():
    """允许写脚本的两种情形要写清，否则模型会自己放宽边界。"""
    ins = _ins()
    assert "两种情况" in ins and "批量编排" in ins
