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
from servers.common.settings import get_settings
from servers.tooling.tool_catalog import tool_metadata
from servers.simulation_tool import config as sim_config, mixer_tasks
from servers.common.utils import error_response, registered_tools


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


def _hfss(profile: str) -> list[dict]:
    if profile == "hfss_launch":
        return [_file("aedt_executable", AEDT_PATH, "ansysedt.exe", "配置 AEDT_PATH 或检查 AEDT 安装。"),
                _check("aedt_com", "unverified", "AEDT 启动和 COM 会话由工具调用时确认")]
    running = aedt_is_running()
    if running:
        process = _check("aedt_process", "ok", "检测到 AEDT 进程")
    else:
        process = _check("aedt_process", "blocked", "未检测到 AEDT 进程", hint="先打开对应的 AEDT 工程。")
    checks = [process, _check("aedt_com", "unverified", "COM 会话与工程状态由工具调用时确认")]
    if profile == "hfss_async":
        checks.extend([_queue("hfss", hfss_runner.pending_count(), 1),
                       _check("hfss_license", "unverified", "HFSS 许可由求解时确认")])
    return checks


def _cst(profile: str) -> list[dict]:
    try:
        path = cst_python_path()
    except RuntimeError as exc:
        interpreter = _check("cst_python", "blocked", str(exc), hint="检查 CST 安装或 CST_PYTHON_PATH。")
    else:
        interpreter = _check("cst_python", "ok", "已找到 CST 自带解释器", path=path)
    async_tool = profile == "cst_async"
    slots = (_queue("cst", cst_runner.active_count(), cst_runner.max_tasks) if async_tool
             else _queue("cst", cst_runner.pending_count(), 1))
    return [interpreter, slots, _check("cst_runtime", "unverified", "CST 模块、工程兼容性和许可在工具调用时确认")]


def _laspcem(profile: str) -> list[dict]:
    executable = _file("laspcem_executable", find_laspcem_exe(), "laspcem.exe",
                       "检查 LASPCEM 安装或 LASPCEM_PATH。")
    checks = [executable]
    if profile == "laspcem_async":
        runner = laspcem_tasks._runner
        checks.extend([_queue("laspcem", runner.active_count(), runner.max_tasks),
                       _check("laspcem_license", "unverified", "LASPCEM 许可由求解时确认")])
    return checks


def _tool_checks(name: str, module: str) -> list[dict]:
    profile = tool_metadata(name).readiness
    if profile in {"mixer", "mixer_async"}:
        checks = _edi() + [_file("mixer_executable", sim_config.MIXER_SIMULATION_PATH,
                                 "mixer_simulation.exe", "检查 SIMULATION_TOOL_DIR 和混频仿真程序。")]
        if profile == "mixer_async":
            runner = mixer_tasks._runner
            checks.append(_queue("mixer", runner.active_count(), runner.max_tasks))
        return checks + _ads()
    if profile == "tr":
        return _edi() + [_file("tr_executable", sim_config.TR_SIMULATOR_PATH, "TR_Simulator.exe",
                              "检查 SIMULATION_TOOL_DIR 和 TR 仿真程序。")] + _ads()
    if profile == "edi_async":
        return _edi() + [_queue("edi_simulation", *sim_queue_usage())] + _ads()
    if profile == "edi_ads":
        return _edi() + _ads()
    if profile == "edi":
        return _edi()
    if profile in {"hfss", "hfss_async", "hfss_launch"}:
        return _hfss(profile)
    if profile in {"cst", "cst_async"}:
        return _cst(profile)
    if profile in {"laspcem", "laspcem_async"}:
        return _laspcem(profile)
    if profile == "turbocharts":
        return [_file("turbocharts", TURBOCHARTS_PATH, "TurboCharts", "检查 TURBOCHARTS_PATH。")]
    standalone = {
        "edi_executable": (EDI_PATH, "EDI.exe", "检查 EDI_PATH。"),
        "pathfinder": (sim_config.NETLIST_PATHFINDER_PATH, "Netlist_Pathfinder.exe", "检查 SIMULATION_TOOL_DIR。"),
        "report": (sim_config.REPORT_EXPORTER_PATH, "Report_Exporter.exe", "检查 SIMULATION_TOOL_DIR。"),
        "draw_chart": (sim_config.DRAWTOOL_PATH, "drawtool.exe", "检查 SIMULATION_TOOL_DIR。"),
    }
    if profile in standalone:
        return [_file("executable", *standalone[profile])]
    if profile == "vision":
        settings = get_settings()
        if not (settings.vision_api_key and settings.vision_base_url and settings.vision_model):
            return [_check("vision_configuration", "blocked", "缺少视觉服务配置",
                           hint="检查 VISION_API_KEY、VISION_BASE_URL 和 VISION_MODEL。")]
        return [_check("vision_endpoint", "unverified", "视觉服务配置已存在，连通性在调用时确认")]
    if profile == "local" or module.startswith(("servers.microwave.", "servers.rf_analysis.")):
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
