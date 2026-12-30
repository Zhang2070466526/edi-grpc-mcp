"""MCP 工具注册中心 — 导入即可自动注册所有 @mcp.tool() 工具。

权威工具清单由 scripts/gen_tool_index.py 生成 → docs/TOOL_INDEX.md（勿手改清单）。
权威数量见 /ready 的 tool_count。
"""

from __future__ import annotations

import sys

from starlette.responses import PlainTextResponse

from servers import mcp  # noqa: E402 — 全局 MCP 实例
from servers.common.metrics import get_tool_metrics
from servers.common.settings import get_settings
from servers.tooling.tool_catalog import TOOLS, tool_metadata, tool_visible
from servers.common.utils import registered_tools, server_uptime_seconds

# 导入工具模块即可触发 @mcp.tool() 装饰器注册
import servers.eda.project_manage       # noqa: F401
import servers.eda.simulation            # noqa: F401
import servers.eda.simulation_components # noqa: F401
import servers.eda.design_export         # noqa: F401
import servers.eda.signal_chain          # noqa: F401
import servers.eda.model_replace         # noqa: F401
import servers.eda.model_library          # noqa: F401
import servers.eda.soft_ip                # noqa: F401
import servers.eda.workspace_ops         # noqa: F401
import servers.eda.schematic_ops         # noqa: F401
import servers.eda.edi_launcher          # noqa: F401
import servers.turbocharts.compare_results  # noqa: F401
import servers.turbocharts.convert_raw   # noqa: F401
import servers.turbocharts.resource      # noqa: F401 — edi://reference/turbocharts-guide（RAW 转图说明）
import servers.ansys.project_manage       # noqa: F401
import servers.ansys.run_analysis         # noqa: F401
import servers.ansys.tasks                # noqa: F401 — hfss_task_list + hfss_task_cancel
import servers.laspcem                    # noqa: F401 — launch/open/solve/export_snp/report/get_setup
import servers.multimodal_vision          # noqa: F401 — show_image + analyze + open_document
import servers.protocol.mcp_arg_guard            # noqa: F401 — 缺参/参数名拼错回统一信封（包装 ToolManager.call_tool）
import servers.cst                        # noqa: F401 — cst_solve + cst_export_snp
import servers.microwave                # noqa: F401 — calculate_transline + design_wilkinson + filter_order_* + wilkinson_marchand_order
import servers.rf_analysis                        # noqa: F401 — analyze_mixer_spur + calculate_rf_dynamic_range
import servers.simulation_tool           # noqa: F401 — export_simulation_report + run_tr_simulation + run_mixer_simulation + draw_chart
import servers.simulation_tool.resource  # noqa: F401 — edi://reference/{mixer,tr,netlist,report,xy}-guide（exe 说明文档原文）
import servers.tooling.describe_tool             # noqa: F401 — describe_tool（工具自描述：完整参数 + 可抄示例）
import servers.tasks.task_history              # noqa: F401 — 跨引擎任务历史
import servers.tooling.tool_readiness            # noqa: F401 — 按工具查询运行条件

# Resources & Prompts
import servers.resources_prompts      # noqa: F401 — @mcp.resource() / @mcp.prompt()

# 工具全部注册完成后，把各工具 docstring 的 Args: 段注入 inputSchema 参数 description
# （FastMCP 默认不解析 docstring，此处统一补上，见 servers/tooling/schema_descriptions.py）
from servers.tooling.schema_descriptions import (
    inject_tool_descriptions,
    trim_tool_descriptions,
    inline_tool_schemas,
    inject_model_param_schemas,
)  # noqa: E402
inject_tool_descriptions(mcp)
trim_tool_descriptions(mcp)
# pydantic 模型参数（如 run_mixer_simulation.project）：FastMCP 生成的 $ref 会缺 $defs，
# 用模型自己的 JSON Schema 覆盖（否则参数在 tools/list 里只剩 additionalProperties:true）。
inject_model_param_schemas(mcp)
# 嵌套模型（如 run_tr_simulation.links 的 TrLink）会被 pydantic 生成成 $ref + $defs；
# 扁平成自包含 schema，客户端/模型不必跟 $ref 就能看到元素字段。
inline_tool_schemas(mcp)


# 对外保留分模式清单所需的集合，全部由注册元数据生成。
_INTERNAL_TOOLS = frozenset(name for name, meta in TOOLS.items() if meta.visibility == "internal")
_CALC_TOOLS = frozenset(name for name, meta in TOOLS.items() if meta.visibility == "calculation")
_CROSS_ENGINE_TOOLS = frozenset(name for name, meta in TOOLS.items() if meta.visibility == "shared")
_EXE_HIDDEN_TOOLS = frozenset(name for name, meta in TOOLS.items() if meta.source_only)
_MODE3_TOOLS = frozenset(
    tool.name for tool in registered_tools(mcp)
    if not tool_visible(tool.name, getattr(tool.fn, "__module__", ""), 3)
)


# 与 gRPC 通信相关的 prompt（引导调用上面这些 gRPC 工具的流程模板）
_INTERNAL_PROMPTS: frozenset[str] = frozenset({
    "configure_simulation_component", "select_component",
    "analyze_signal_chain", "run_and_review_simulation",
    "create_simulation_report", "troubleshoot_edi_error",
})

# 与 gRPC 通信相关的 resource（错误码 / 仿真器件参数 / 操作规则 / 服务状态 / 工程目录）
# 以及配套已下架工具的指南（TR 仿真 / RAW 转图）
_INTERNAL_RESOURCES: frozenset[str] = frozenset({
    "edi://reference/error-codes",
    "edi://reference/simulation-components",
    "edi://reference/operation-guide",
    "edi://service/status",
    "edi://service/overview",
    "edi://projects",
    "edi://reference/tr-simulation-guide",
    "edi://reference/turbocharts-guide",
})

def _hide_exe_hidden_tools() -> None:
    """exe 打包版（PyInstaller frozen）无条件下架 _EXE_HIDDEN_TOOLS，与 mode 无关。"""
    if getattr(sys, "frozen", False):
        for name in _EXE_HIDDEN_TOOLS:
            mcp._tool_manager._tools.pop(name, None)


def _hide_internal_tools() -> None:
    """按开关下架工具/prompt/resource（从注册表 pop，代码保留、可逆）。

    mode = get_settings().mcp_hide_internal_tools：
      0 = 全量暴露（不动）；
      1 = 下架内部工具（_INTERNAL_TOOLS 黑名单 + 配套 prompt/resource）；
      2 = 只保留「内部工具 + 无依赖计算工具」，其余（ANSYS/CST/LASPCEM/图片/文档等）全下架；
      3 = 下架软 IP（design_chip）+ LASPCEM 电磁仿真工具。
    """
    _hide_exe_hidden_tools()
    mode = get_settings().mcp_hide_internal_tools
    for name, tool in list(mcp._tool_manager._tools.items()):
        if not tool_visible(name, getattr(tool.fn, "__module__", ""), mode):
            mcp._tool_manager._tools.pop(name, None)

    if mode in (1, 2):
        for manager, entries in ((mcp._prompt_manager._prompts, _INTERNAL_PROMPTS),
                                 (mcp._resource_manager._resources, _INTERNAL_RESOURCES)):
            for name in list(manager):
                if (mode == 1 and name in entries) or (mode == 2 and name not in entries):
                    manager.pop(name, None)

_hide_internal_tools()


# MCP 客户端按注册元数据显示只读、破坏性和幂等性标注。
def _apply_tool_annotations() -> None:
    from mcp.types import ToolAnnotations

    for name, tool in mcp._tool_manager._tools.items():
        meta = tool_metadata(name)
        readonly = meta.access == "read"
        destructive = meta.access in {"destructive", "destructive_once"}
        tool.annotations = ToolAnnotations(
            title=(meta.annotation_title or meta.label or name) if destructive else name,
            readOnlyHint=readonly,
            destructiveHint=destructive,
            idempotentHint=meta.access in {"read", "destructive"},
            openWorldHint=False,
        )

_apply_tool_annotations()

# Web 路由
from servers.chat.routes import (  # noqa: E402
    ui_page, health_check, chat_endpoint, tool_list, upload_file,
    tool_browser_page, tool_browser_api, tool_browser_detail,
)
from servers.multimodal_vision import serve_image  # noqa: E402
from servers.multimodal_vision import serve_document  # noqa: E402


async def metrics_endpoint(request):
    """GET /metrics — 输出 Prometheus 格式的运行时指标。"""
    from servers.eda.simulation import sim_task_count

    metrics = get_tool_metrics()
    lines = []

    # 工具调用总次数 / 失败次数 / 总耗时
    lines.append("# HELP edi_tool_calls_total 工具调用总次数")
    lines.append("# TYPE edi_tool_calls_total counter")
    for tool in sorted(metrics):
        lines.append(f'edi_tool_calls_total{{tool="{tool}"}} {metrics[tool]["count"]}')

    lines.append("# HELP edi_tool_errors_total 工具调用失败次数")
    lines.append("# TYPE edi_tool_errors_total counter")
    for tool in sorted(metrics):
        lines.append(f'edi_tool_errors_total{{tool="{tool}"}} {metrics[tool]["errors"]}')

    lines.append("# HELP edi_tool_duration_ms_sum 工具调用总耗时(毫秒)")
    lines.append("# TYPE edi_tool_duration_ms_sum counter")
    for tool in sorted(metrics):
        lines.append(f'edi_tool_duration_ms_sum{{tool="{tool}"}} {metrics[tool]["total_ms"]:.0f}')

    # 当前异步仿真任务数
    lines.append("# HELP edi_sim_tasks 当前异步仿真任务数")
    lines.append("# TYPE edi_sim_tasks gauge")
    lines.append(f"edi_sim_tasks {sim_task_count()}")

    # 服务运行时长
    lines.append("# HELP edi_uptime_seconds 服务运行时长(秒)")
    lines.append("# TYPE edi_uptime_seconds gauge")
    lines.append(f"edi_uptime_seconds {server_uptime_seconds():.0f}")

    return PlainTextResponse("\n".join(lines) + "\n")


mcp.custom_route("/", methods=["GET"])(ui_page)
mcp.custom_route("/ui", methods=["GET"])(ui_page)
mcp.custom_route("/health", methods=["GET"])(health_check)
mcp.custom_route("/chat", methods=["POST"])(chat_endpoint)
mcp.custom_route("/tools/list", methods=["GET"])(tool_list)
mcp.custom_route("/tools", methods=["GET"])(tool_browser_page)
mcp.custom_route("/tools/grouped", methods=["GET"])(tool_browser_api)
mcp.custom_route("/tools/detail", methods=["GET"])(tool_browser_detail)
mcp.custom_route("/images/{token}", methods=["GET"])(serve_image)
mcp.custom_route("/documents/{token}", methods=["GET"])(serve_document)
mcp.custom_route("/upload", methods=["POST"])(upload_file)
mcp.custom_route("/metrics", methods=["GET"])(metrics_endpoint)

