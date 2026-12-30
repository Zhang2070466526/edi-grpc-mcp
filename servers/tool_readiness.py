"""针对已注册工具查询可验证的运行条件。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from servers import mcp
from servers.ansys.config import AEDT_PATH, aedt_is_running
from servers.ansys.run_analysis import hfss_runner
from servers.cst.cst_api import cst_python_path, cst_runner
from servers.eda.config import EDI_PATH, TURBOCHARTS_PATH
from servers.eda.edi_launcher import get_service_status
from servers.eda.simulation import sim_queue_usage
from servers.laspcem import async_solve as laspcem_tasks
from servers.laspcem.config import find_laspcem_exe
from servers.settings import get_settings
from servers.simulation_tool import config as sim_config, mixer_tasks
from servers.utils import error_response, registered_tools


def _check(name: str, status: str, message: str, **extra: Any) -> dict:
    return {"name": name, "status": status, "message": message, **extra}


def _file(name: str, path: str, label: str, hint: str) -> dict:
    try:
        available = bool(path) and Path(path).is_file()
    except OSError:
        return _check(name, "unverified", f"无法检查 {label} 文件", path=path, hint=hint)
    if available:
        return _check(name, "ok", f"已找到 {label}", path=path)
    return _check(name, "blocked", f"未找到 {label}", path=path, hint=hint)


def _edi() -> list[dict]:
    state = get_service_status()
    available = state["channel_state"]
    if available == "ready":
        channel = _check("edi_grpc", "ok", "EDI gRPC 通道就绪", target=state["grpc_target"])
    else:
        channel = _check("edi_grpc", "blocked" if available == "unhealthy" else "unverified",
                         "EDI gRPC 通道尚未就绪", target=state["grpc_target"],
                         hint="检查 EDI 是否已启动，以及 EDA_GRPC_SERVER 是否正确。")
    queue = _check("edi_grpc_queue", "info", "EDI gRPC 执行槽占用情况", locked=state["queue_locked"])
    return [channel, queue]


def _queue(engine: str, active: int, limit: int) -> dict:
    status = "busy" if active >= limit else "ok"
    message = "当前队列不接收新任务" if status == "busy" else "当前队列可接受新任务"
    return _check(f"{engine}_queue", status, message, active=active, limit=limit)


def _ads() -> list[dict]:
    ads_path = sim_config.detect_ads_path()
    return [
        _check("ads_installation", "info" if ads_path else "unverified",
               "已发现 ADS 安装目录候选" if ads_path else "未发现默认 ADS 安装目录",
               path=ads_path, hint="检查 EDI 的 ADS 配置或 EDI_ADS_PATH。"),
        _check("ads_license", "unverified", "运行条件查询不占用 ADS 许可，许可由求解时确认"),
    ]


def _hfss(tool: str) -> list[dict]:
    if tool in {"launch_aedt", "open_hfss_project"}:
        return [_file("aedt_executable", AEDT_PATH, "ansysedt.exe", "配置 AEDT_PATH 或检查 AEDT 安装。"),
                _check("aedt_com", "unverified", "AEDT 启动和 COM 会话由工具调用时确认")]
    running = aedt_is_running()
    if running:
        process = _check("aedt_process", "ok", "检测到 AEDT 进程")
    else:
        process = _check("aedt_process", "blocked", "未检测到 AEDT 进程", hint="先打开对应的 AEDT 工程。")
    checks = [process, _check("aedt_com", "unverified", "COM 会话与工程状态由工具调用时确认")]
    if tool == "start_hfss_analysis_async":
        checks.extend([_queue("hfss", hfss_runner.pending_count(), 1),
                       _check("hfss_license", "unverified", "HFSS 许可由求解时确认")])
    return checks


def _cst(tool: str) -> list[dict]:
    try:
        path = cst_python_path()
    except RuntimeError as exc:
        interpreter = _check("cst_python", "blocked", str(exc), hint="检查 CST 安装或 CST_PYTHON_PATH。")
    else:
        interpreter = _check("cst_python", "ok", "已找到 CST 自带解释器", path=path)
    async_tool = tool in {"cst_solve_async", "cst_export_farfield"}
    slots = (_queue("cst", cst_runner.active_count(), cst_runner.max_tasks) if async_tool
             else _queue("cst", cst_runner.pending_count(), 1))
    return [interpreter, slots, _check("cst_runtime", "unverified", "CST 模块、工程兼容性和许可在工具调用时确认")]


def _laspcem(tool: str) -> list[dict]:
    executable = _file("laspcem_executable", find_laspcem_exe(), "laspcem.exe",
                       "检查 LASPCEM 安装或 LASPCEM_PATH。")
    checks = [executable]
    if tool in {"run_laspcem_solve_async", "run_laspcem_solve_batch_async"}:
        runner = laspcem_tasks._runner
        checks.extend([_queue("laspcem", runner.active_count(), runner.max_tasks),
                       _check("laspcem_license", "unverified", "LASPCEM 许可由求解时确认")])
    return checks


_MIXER_TOOLS = {"run_mixer_simulation", "start_mixer_simulation_async"}
_CST_TOOLS = {"cst_solve_async", "cst_export_snp", "cst_export_farfield", "cst_open_project",
              "cst_get_model_info", "cst_scan_folder", "cst_list_results"}
_HFSS_TOOLS = {"start_hfss_analysis_async", "open_hfss_project", "export_hfss_snp", "launch_aedt"}
_LASPCEM_TOOLS = {"run_laspcem_solve_async", "run_laspcem_solve_batch_async", "launch_laspcem",
                  "open_laspcem_project", "export_laspcem_snp", "build_laspcem_report", "import_aedt_as_sem"}
_EDI_TOOLS = {"create_project", "open_edi_project", "close_edi_project", "list_schematic_components",
              "get_schematic_component_info", "get_components_static_params", "batch_query_component_rf_params",
              "create_workspace", "switch_workspace", "get_current_workspace_path", "get_current_workspace_summary",
              "get_model_category_params", "search_public_models", "search_personal_models", "replace_schematic_components_from_csv",
              "add_performance_component", "design_schematic_topology", "design_chip", "export_project_netlist",
              "capture_schematic", "export_schematic_components_to_csv", "add_ideal_component", "clear_schematic", "add_wire",
              "delete_wire", "get_schematic_layout_endpoints", "run_schematic_layout", "update_schematic_components_transform",
              "update_components_from_schematic", "delete_component_from_schematic", "set_component_active_state",
              "replace_port_component", "attach_out_component", "load_schematic_from_file",
              "modeling_capabilities", "modeling_get", "modeling_get_input_spec", "modeling_run", "modeling_cancel"}
_LOCAL_TOOLS = {"describe_tool", "check_tool_readiness", "list_simulation_history", "get_project_summary", "analyze_variables",
                "list_epp_projects", "list_ideal_components", "get_simulation_component_schema", "get_service_status",
                "get_service_logs", "get_simulation_async_status", "get_simulation_async_result", "list_eda_tasks",
                "get_mixer_simulation_status", "cancel_mixer_simulation", "preflight_mixer_simulation", "modeling_list_tasks",
                "hfss_task_list", "get_hfss_solve_logs", "cst_task_list", "cst_solve_query", "cst_export_farfield_query",
                "cst_plot_farfield", "laspcem_solve_query", "laspcem_task_list", "open_document", "fetch_artifact", "show_image"}


def _tool_checks(name: str, module: str) -> list[dict]:
    if name in _MIXER_TOOLS:
        checks = _edi() + [_file("mixer_executable", sim_config.MIXER_SIMULATION_PATH,
                                 "mixer_simulation.exe", "检查 SIMULATION_TOOL_DIR 和混频仿真程序。")]
        if name == "start_mixer_simulation_async":
            runner = mixer_tasks._runner
            checks.append(_queue("mixer", runner.active_count(), runner.max_tasks))
        return checks + _ads()
    if name == "run_tr_simulation":
        return _edi() + [_file("tr_executable", sim_config.TR_SIMULATOR_PATH, "TR_Simulator.exe",
                              "检查 SIMULATION_TOOL_DIR 和 TR 仿真程序。")] + _ads()
    if name == "start_simulation_async":
        return _edi() + [_queue("edi_simulation", *sim_queue_usage())] + _ads()
    if name == "simulate_netlist":
        return _edi() + _ads()
    if name in _EDI_TOOLS:
        return _edi()
    if name in _HFSS_TOOLS:
        return _hfss(name)
    if name in _CST_TOOLS:
        return _cst(name)
    if name in _LASPCEM_TOOLS:
        return _laspcem(name)
    if name in {"list_result_curves", "turbocharts_convert", "compare_simulation_results"}:
        return [_file("turbocharts", TURBOCHARTS_PATH, "TurboCharts", "检查 TURBOCHARTS_PATH。")]
    standalone = {
        "launch_edi": (EDI_PATH, "EDI.exe", "检查 EDI_PATH。"),
        "find_netlist_paths": (sim_config.NETLIST_PATHFINDER_PATH, "Netlist_Pathfinder.exe", "检查 SIMULATION_TOOL_DIR。"),
        "export_simulation_report": (sim_config.REPORT_EXPORTER_PATH, "Report_Exporter.exe", "检查 SIMULATION_TOOL_DIR。"),
        "draw_chart": (sim_config.DRAWTOOL_PATH, "drawtool.exe", "检查 SIMULATION_TOOL_DIR。"),
    }
    if name in standalone:
        return [_file("executable", *standalone[name])]
    if name == "analyze_image":
        settings = get_settings()
        if not (settings.vision_api_key and settings.vision_base_url and settings.vision_model):
            return [_check("vision_configuration", "blocked", "缺少视觉服务配置",
                           hint="检查 VISION_API_KEY、VISION_BASE_URL 和 VISION_MODEL。")]
        return [_check("vision_endpoint", "unverified", "视觉服务配置已存在，连通性在调用时确认")]
    if name in _LOCAL_TOOLS or module.startswith(("servers.microwave.", "servers.rf_analysis.")):
        return [_check("local", "ok", "可直接调用，参数和文件在调用时检查")]
    return [_check("tool_conditions", "unverified", "该工具的运行条件依赖具体参数或实时引擎状态")]


@mcp.tool()
def check_tool_readiness(tool_name: str) -> dict[str, Any]:
    """按工具查询运行条件，例如引擎连接、程序路径、队列余量和待验证的许可，供执行前排查。

    Args:
        tool_name: 当前服务注册的准确工具名，例如 run_mixer_simulation 或 cst_solve_async。
    """
    name = tool_name.strip()
    tool = next((item for item in registered_tools(mcp) if item.name == name), None)
    if tool is None:
        return error_response("TOOL_NOT_FOUND", f"当前服务未注册工具：{name}",
                              next_actions=[{"tool": "describe_tool", "arguments": {"name": name}}])
    checks = _tool_checks(name, getattr(tool.fn, "__module__", ""))
    statuses = {check["status"] for check in checks}
    state = next((value for value in ("blocked", "busy", "unverified") if value in statuses), "ready")
    return {"success": True, "tool_name": name, "status": state,
            "ready": None if state == "unverified" else state == "ready", "checks": checks}
