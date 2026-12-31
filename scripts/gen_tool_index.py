"""生成工具清单 —— 从注册表自动渲染。

- docs/TOOL_INDEX.md          全量工具清单（所有已注册工具）
- docs/TOOL_INDEX_FILTERED.md 过滤内部工具后的清单（排除 registry_server._INTERNAL_TOOLS）

用法（仓库根）: python scripts/gen_tool_index.py
清单漂移时 tests/test_tool_index.py 会 FAIL，提示重跑本脚本。
"""
import os
import re
import sys
from html import escape
from pathlib import Path

from doc_navigation import with_document_toc

sys.path.insert(0, str(Path(__file__).parent.parent))

# 强制跑在「全量」态再生成：否则 .env 里若开了 MCP_HIDE_INTERNAL_TOOLS=1，
# 注册表里内部工具已被 pop，全量清单会误生成成过滤版。
os.environ["MCP_HIDE_INTERNAL_TOOLS"] = "0"

from servers import mcp  # noqa: E402
from servers.common.utils import registered_tools  # noqa: E402
import servers.tooling.registry_server  # noqa: E402, F401 — 触发工具注册
from servers.tooling.registry_server import (  # noqa: E402
    _CALC_TOOLS, _CROSS_ENGINE_TOOLS, _EXE_HIDDEN_TOOLS, _INTERNAL_TOOLS, _MODE3_TOOLS,
)


_MODULE_SECTIONS = {
    "eda.project_manage": "EDI project management",
    "eda.simulation_components": "Simulation components",
    "eda.simulation": "EDI simulations",
    "eda.design_export": "Design export and models",
    "eda.signal_chain": "Netlists and signal paths",
    "eda.model_library": "Model and schematic libraries",
    "eda.model_replace": "Model and schematic libraries",
    "eda.soft_ip": "Soft IP design",
    "eda.workspace_ops": "Workspace and schematic",
    "eda.schematic_ops": "Workspace and schematic",
    "eda.edi_launcher": "Startup and diagnostics",
    "eda.modeling": "Device modeling",
    "ansys": "HFSS and CST engines",
    "cst": "HFSS and CST engines",
    "laspcem": "LASPCEM scripts and tasks",
    "microwave": "Microwave and RF calculations",
    "rf_analysis": "Microwave and RF calculations",
    "rf_analysis.snp_compare_tool": "Touchstone comparison and verification",
    "rf_analysis.snp_spec": "Touchstone comparison and verification",
    "simulation_tool": "Standalone simulation programs",
    "simulation_tool.mixer_tasks": "Mixer preflight and tasks",
    "turbocharts": "RAW charts",
    "multimodal_vision": "Images and documents",
    "tasks.task_history": "Task recovery",
    "tooling.describe_tool": "Tool discovery and schemas",
    "tooling.tool_readiness": "Startup and diagnostics",
}

_TOOL_SECTIONS = {
    "fetch_artifact": "Artifact delivery",
    "get_service_logs": "Service logs",
    "preflight_mixer_simulation": "Mixer preflight and tasks",
}


def implementation_section(name: str, module: str) -> str:
    if name in _TOOL_SECTIONS:
        return _TOOL_SECTIONS[name]
    module = module.removeprefix("servers.")
    return _MODULE_SECTIONS.get(module) or _MODULE_SECTIONS[module.split(".")[0]]


def _implementation_anchor(heading: str) -> str:
    return re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")


def index_tools():
    return sorted((tool.name, tool.description or "", tool.fn.__module__)
                  for tool in registered_tools(mcp))


def _tool_line(name: str, description: str, module: str) -> str:
    desc = escape(description.split("\n")[0].strip(), quote=False).replace("~", "&#126;")
    anchor = _implementation_anchor(implementation_section(name, module))
    return f"[`{name}`](TOOLS_API.md#{name}) — {desc} · [实现原理](IMPLEMENTATION.md#{anchor})"


def render_tool_index(tools: list[tuple[str, str, str]],
                      title: str = "EDI gRPC MCP 工具清单",
                      note: str = "权威数量见 /ready 的 tool_count") -> str:
    """把工具列表渲染成带参数和实现章节链接的清单。"""
    lines = [f"# {title}", ""]
    lines.append(f"> 自动生成，勿手改。{note}。")
    lines.append("")
    lines.extend(["## 工具清单", ""])
    lines.append(f"共 {len(tools)} 个工具：")
    lines.append("")
    lines.extend(f"{number}. {_tool_line(*tool)}" for number, tool in enumerate(tools, 1))
    return with_document_toc("\n".join(lines) + "\n", max_depth=2)


def _mode_tools(tools, predicate) -> list[tuple[str, str, str]]:
    """按工具名过滤，保留索引链接所需的模块信息。"""
    return [tool for tool in tools if predicate(tool[0])]


def render_mode_index(tools: list[tuple[str, str, str]]) -> str:
    """渲染按 MCP_HIDE_INTERNAL_TOOLS 模式分组的清单（口径与 _hide_internal_tools 一致）。"""
    keep_mode2 = _INTERNAL_TOOLS | _CALC_TOOLS | _CROSS_ENGINE_TOOLS
    sections = [
        ("mode=0（全量暴露，默认）",
         "所有已注册工具；exe 打包版（frozen）会在此基础上无条件去掉 analyze_image。",
         tools),
        ("mode=1（下架内部工具 _INTERNAL_TOOLS）",
         "对外可见面 = 全量 − 内部工具（依赖 EDI gRPC / 独立 exe / 诊断）。",
         _mode_tools(tools, lambda n: n not in _INTERNAL_TOOLS)),
        ("mode=2（内部工具、无依赖计算和通用查询）",
         "白名单 = _INTERNAL_TOOLS | _CALC_TOOLS | _CROSS_ENGINE_TOOLS。",
         _mode_tools(tools, lambda n: n in keep_mode2)),
        ("mode=3（下架软 IP + LASPCEM）",
         "全量 − design_chip − LASPCEM 电磁仿真工具。",
         _mode_tools(tools, lambda n: n not in _MODE3_TOOLS)),
        ("exe 打包版（frozen 无条件下架）",
         "全量 − analyze_image（不暴露第三方图片上传），与 mode 无关。",
         _mode_tools(tools, lambda n: n not in _EXE_HIDDEN_TOOLS)),
    ]

    lines = ["# EDI gRPC MCP 工具清单（按 MCP_HIDE_INTERNAL_TOOLS 模式分组）", "",
             "> 自动生成，勿手改。权威数量见 /ready 的 tool_count。", ""]
    for title, note, group in sections:
        lines.append(f"## {title}")
        lines.append("")
        lines.append(f"> {note}")
        lines.append("")
        lines.append(f"共 {len(group)} 个工具：")
        lines.append("")
        lines.extend(f"{number}. {_tool_line(*tool)}" for number, tool in enumerate(group, 1))
        lines.append("")
    return with_document_toc("\n".join(lines) + "\n", max_depth=2)


def main() -> None:
    """从注册表生成全量工具清单与按模式分组的过滤清单。"""
    tools = index_tools()
    full_out = Path(__file__).parent.parent / "docs" / "TOOL_INDEX.md"
    full_out.write_text(render_tool_index(tools), encoding="utf-8")
    print(f"wrote {full_out} ({len(tools)} tools)")

    filtered_out = Path(__file__).parent.parent / "docs" / "TOOL_INDEX_FILTERED.md"
    filtered_out.write_text(render_mode_index(tools), encoding="utf-8")
    print(f"wrote {filtered_out} ({len(tools)} tools)")


if __name__ == "__main__":
    main()
