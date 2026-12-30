r"""EDA 启动工具 — 启动 EDI 客户端并等待 gRPC 服务就绪。

如果 EDI 已在运行则跳过启动，避免重复进程。
"""

from __future__ import annotations

import datetime
import re
import subprocess
import time
from pathlib import Path
from typing import Any

import grpc

from servers.eda.config import EDA_GRPC_SERVER, EDI_PATH
from servers.simulation_tool.config import EDI_INSTALL_DIR
from servers.common.settings import get_settings
from servers.eda.grpc_client import get_cached_channel, is_queue_busy, MAX_RECEIVE_MB
from servers.common.utils import error_response, mcp_log_dir, tcp_port_open
from servers import mcp


@mcp.tool()
def launch_edi(
    edi_path: str = "",
    wait_for_grpc: bool = True,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    """启动 EDI 客户端并等待 gRPC 就绪。已运行时跳过启动。

    用法："启动 EDI"、"打开 EDI 客户端"

    Args:
        edi_path: EDI.exe 路径，默认使用配置的 EDI_PATH。
        wait_for_grpc: 是否等待 gRPC 服务端口就绪，默认 True。
        timeout_seconds: 等待 gRPC 就绪的超时秒数，默认 30 秒。

    Returns:
        {"process_started": True, "grpc_ready": True, "success": True,
         "message": "EDI 已在运行（gRPC 127.0.0.1:50055 已就绪）"}
    """
    exe = edi_path or EDI_PATH
    if not exe:
        return error_response("EDI_NOT_FOUND", "未检测到 EDI.exe 路径，请设置 EDI_PATH 或将其放在项目同级目录")
    exe_path = Path(exe).expanduser()
    if not exe_path.is_file():
        return error_response("EDI_NOT_FOUND", f"EDI.exe 不存在: {exe_path}")

    if not EDA_GRPC_SERVER:
        return error_response("INVALID_PATH",
                              "EDA_GRPC_SERVER 未配置（需要 host:port，如 127.0.0.1:50055）")
    try:
        server = EDA_GRPC_SERVER.strip()
        if server.startswith("["):  # IPv6 带方括号：[::1]:50055
            host, _, port_str = server[1:].partition("]:")
            port = int(port_str)
        else:
            host, _, port_str = server.rpartition(":")
            port = int(port_str)
    except (ValueError, TypeError):
        return error_response("INVALID_PATH", f"EDA_GRPC_SERVER 配置无效（需要 host:port）: {EDA_GRPC_SERVER}")
    already_running = tcp_port_open(host, port)

    if already_running:
        return {
            "process_started": True,
            "grpc_ready": True,
            "success": True,
            "message": f"EDI 已在运行（gRPC {EDA_GRPC_SERVER} 已就绪）",
            "edi_path": str(exe_path),
            "grpc_server": EDA_GRPC_SERVER,
        }

    try:
        subprocess.Popen(
            [str(exe_path)],
            cwd=str(exe_path.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        return error_response("LAUNCH_FAILED", f"无法启动 EDI.exe: {exc}")

    result: dict[str, Any] = {
        "process_started": True,
        "grpc_ready": False,
        "success": True,
        "message": "EDI 已启动",
        "edi_path": str(exe_path),
        "grpc_server": EDA_GRPC_SERVER,
    }

    if wait_for_grpc:
        started = time.monotonic()
        while time.monotonic() - started < timeout_seconds:
            if tcp_port_open(host, port):
                result["grpc_ready"] = True
                result["success"] = True
                result["message"] += (
                    f"，gRPC 服务已就绪（{time.monotonic() - started:.1f}s）"
                )
                return result
            time.sleep(1)

        result["success"] = False
        result["message"] += "，gRPC 服务未在规定时间内就绪"

    return result


@mcp.tool()
def get_service_logs(
    lines: int = 50,
    keyword: str = "",
    level: str = "",
    source: str = "edi",
) -> dict[str, Any]:
    """读取日志，检查运行异常（含 ERROR/WARN/异常堆栈分析）。

    用法："看看 EDI 软件有没有报错"、"MCP 服务自己有没有异常"

    ⚠️ `source` 区分两份完全不同的日志，别混：
      - `edi`（默认）：EDI **软件客户端**的日志（`<EDI 安装目录>/logs/{eda,edi}_YYYY-MM-DD.log`），
        看的是工作区扫描 / 建工程 / 求解这类 GUI 侧记录。
      - `mcp`：**本 MCP 服务进程**自己的日志（`%TEMP%/edi/data/log/edi_mcp_YYYYMM.log`），
        工具的 ERROR/WARN、启动自检、exe 调用 rc 都在这里；排查"MCP 工具为什么失败"要看这个。

    Args:
        lines: 返回最后 N 行（默认 50，范围 1-500）。
        keyword: 关键词过滤（空则不过滤，大小写不敏感）。
        level: 日志级别过滤（DEBUG / INFO / WARN / ERROR，空则不过滤）。
        source: `edi`（EDI 客户端日志，默认）或 `mcp`（MCP 服务日志）。

    Returns:
        {"success": True, "source": "edi", "log_file": "...", "total_lines": 123, "lines": [...],
         "matched_lines": 42, "error_count": 5, "warning_count": 8,
         "exception_lines": [...], "message": "..."}
    """
    try:
        lines = max(1, min(int(lines), 500))
    except (TypeError, ValueError):
        return error_response("INVALID_PARAMETERS", "lines 必须是整数（1-500）")
    level = (level or "").strip().upper()
    keyword = (keyword or "").strip()
    source = (source or "edi").strip().lower()
    if source not in ("edi", "mcp"):
        return error_response(
            "INVALID_PARAMETERS",
            f"source 只支持 edi（EDI 客户端日志）或 mcp（MCP 服务日志），收到 {source!r}")

    # EDI 侧的日志文件名有**两种**前缀，都要认：
    #   老版本写 eda_YYYY-MM-DD.log；新版本 / 现场机（star）写 edi_YYYY-MM-DD.log。
    # 本机目录里两种并存（12 个 eda_ + 1 个 edi_）；现场机只有 edi_ ⇒ 只 glob eda_*
    # 会误报 LOG_NOT_FOUND，而文件明明存在（截图故障）。
    # MCP 侧是另一个目录、另一种命名：%TEMP%/edi/data/log/edi_mcp_YYYYMM.log（按月轮转，
    # 见 start_servers._setup_logging）—— 与 EDI 客户端日志混在一起会读错现场。
    today = datetime.date.today()
    if source == "mcp":
        log_dir = mcp_log_dir()
        today_candidates = [log_dir / f"edi_mcp_{today:%Y%m}.log"]
        latest_globs: tuple[str, ...] = ("edi_mcp_*.log",)
    else:
        log_dir = Path(get_settings().edi_log_dir or f"{EDI_INSTALL_DIR}/logs").expanduser()
        today_candidates = [log_dir / f"{prefix}_{today:%Y-%m-%d}.log" for prefix in ("eda", "edi")]
        latest_globs = ("eda_*.log", "edi_*.log")

    # 每次调用都动态检测：优先读今天的日志；当天不存在则回退到最新的一份
    fallback_note = ""
    today_log = next((p for p in today_candidates if p.is_file()), None)
    if today_log is not None:
        log_file = today_log
    else:
        candidates = [p for pattern in latest_globs for p in log_dir.glob(pattern)]
        candidates.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        if not candidates:
            return error_response(
                "LOG_NOT_FOUND",
                f"日志目录下没有日志文件: {log_dir}（source={source}）")
        log_file = candidates[0]
        fallback_note = f"当天日志不存在，已读取最近日志 {log_file.name}"

    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.read().splitlines()
    except OSError as exc:
        return error_response("LOG_READ_ERROR", f"读取日志失败: {exc}")

    total = len(all_lines)

    def _line_level(line: str) -> str:
        """用词边界正则把日志行分类为 ERROR/WARN/INFO/DEBUG。"""
        up = line.upper()
        # 词边界匹配，避免 "no_error"、"information" 等子串误判
        words = set(re.findall(r"\b(TRACEBACK|EXCEPTION|ERROR|FAIL|WARN|WARNING|INFO|DEBUG)\b", up))
        if words & {"TRACEBACK", "EXCEPTION", "ERROR", "FAIL"}:
            return "ERROR"
        if words & {"WARN", "WARNING"}:
            return "WARN"
        if "INFO" in words:
            return "INFO"
        if "DEBUG" in words:
            return "DEBUG"
        return ""

    error_count = 0
    warning_count = 0
    exception_lines: list[str] = []
    matched: list[str] = []

    for ln in all_lines:
        lvl = _line_level(ln)
        if lvl == "ERROR":
            error_count += 1
        elif lvl == "WARN":
            warning_count += 1
        if "EXCEPTION" in ln.upper() or "TRACEBACK" in ln.upper():
            exception_lines.append(ln)

        if level and lvl != level:
            continue
        if keyword and keyword.lower() not in ln.lower():
            continue
        matched.append(ln)

    if error_count or warning_count:
        message = (f"日志共 {total} 行，发现 {error_count} 个错误、"
                   f"{warning_count} 个警告。")
    else:
        message = f"日志共 {total} 行，未发现明显错误。"
    if fallback_note:
        message += " " + fallback_note

    return {
        "success": True,
        "source": source,
        "log_file": str(log_file),
        "total_lines": total,
        "matched_lines": len(matched),
        "lines": matched[-lines:],
        "error_count": error_count,
        "warning_count": warning_count,
        "exception_lines": exception_lines[-20:],
        "message": message,
    }


@mcp.tool()
def get_service_status(tool_name: str = "") -> dict[str, Any]:
    """查询 EDI gRPC 通道和队列占用，或指定工具名检查该工具的运行条件。

    用法："EDI 服务正常吗"、"检查 gRPC 连接状态"、"有没有任务在排队"

    Args:
        tool_name: 留空查询 EDI gRPC 状态。填写已注册工具名时返回 check_tool_readiness 的检查结果。

    Returns:
        {"success": True, "grpc_target": "127.0.0.1:50055",
         "channel_state": "ready/unhealthy/unknown",
         "channel_cached": True, "queue_locked": False, "max_receive_mb": 256}

        `success` 只表示"查询本身成功"，不代表 EDI 健康 —— 通道断了也是 success=True +
        channel_state="unhealthy"，判健康请看 channel_state。
    """
    if tool_name.strip():
        from servers.tooling.tool_readiness import check_tool_readiness

        return check_tool_readiness(tool_name)
    target = EDA_GRPC_SERVER
    ch = get_cached_channel(target)
    cached = ch is not None
    state = "unknown"


    # 懒连接：进程内还没建过通道时（首次调用前）也主动探一次，否则这里恒返回 unknown，
    # 与 /ready 的 grpc=online 自相矛盾（服务健康 + EDI 在跑，本工具报 unknown）。
    probe = ch
    if probe is None:
        try:
            probe = grpc.insecure_channel(target)
        except Exception:
            probe = None
    if probe is not None:
        try:
            grpc.channel_ready_future(probe).result(timeout=1)
            state = "ready"
        except (grpc.FutureTimeoutError, grpc.RpcError):
            state = "unhealthy"
        finally:
            if not cached:
                # 临时探测通道用完即关，不能污染 get_cached_channel 的复用池
                try:
                    probe.close()
                except Exception:
                    pass
    return {
        "success": True,
        "grpc_target": target,
        "channel_state": state,
        "channel_cached": cached,
        "queue_locked": is_queue_busy(),
        "max_receive_mb": MAX_RECEIVE_MB,
    }
