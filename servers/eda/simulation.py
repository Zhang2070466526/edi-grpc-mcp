r"""EDA 仿真引擎 — 同步/异步仿真、网表仿真、ADS 控制器。

异步仿真：ThreadPoolExecutor(1) 串行执行，最多 8 个排队任务。
任务生命周期：QUEUED → ACCEPTED → RUNNING → SUCCEEDED/FAILED → 2h 后清理。


simulate_netlist              仿真网表，自动返回 RAW 结果和仿真器日志
start_simulation_async        启动异步仿真，立即返回 task_id
get_simulation_async_status   查询状态和当前已接收的 ads_output 日志
get_simulation_async_result   获取结果（运行中返回部分日志，完成返回完整日志）

自然语言使用示例：
  帮我对 EDA 工程 C:\...\EDI_TEST.epp 执行仿真
  帮我对 C:\...\netlist.log 执行 ADS 仿真，超时设为 300 秒
  帮我仿真这个工程，日志来源标记为 my_test
  查看仿真进度
  获取仿真结果

参数说明：
  project_path     EDA 服务所在机器上的 .epp 工程文件绝对路径
  netlist_path     网表文件路径（simulate_netlist）
  log_source       调用方日志标识，默认 "mcp_client"
  timeout_seconds  最长等待秒数，无上限，默认 600
"""

from __future__ import annotations

import atexit
import logging
import re
import threading
import time
import uuid
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal

_logger = logging.getLogger("eda.simulation")

from proto import ecserver_pb2
from servers.eda.config import require_project_path
from servers.eda.grpc_client import call_grpc
from servers.tasks.task_history import record_task
from servers.common.utils import (bounded_wait, error_response, queue_full_response,
                           require_file, submitted_response)
from servers import mcp

# -- 异步仿真任务注册表 --
_sim_tasks: dict[str, dict] = {}
_sim_lock = threading.Lock()

# 单工作线程执行器 — EDA 操作串行化，避免大量线程等待
_SIM_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sim")

# 进程退出时不等待正在执行的仿真（非 daemon 工作线程会阻塞退出，最长可达 timeout_seconds）
atexit.register(_SIM_EXECUTOR.shutdown, wait=False)

# 任务保留 2 小时
_TASK_TTL = 7200
_MAX_PENDING_TASKS = 8
_LOG_TAIL_CHARS = 2000
_LOG_PAGE_CHARS = 16000
LogMode = Literal["full", "none", "tail", "delta"]

# list_eda_tasks 的合法状态过滤值（模块级常量，避免每次调用重建）
_VALID_TASK_STATUSES = {
    "QUEUED", "QUEUE_TIMEOUT", "ACCEPTED", "RUNNING", "SUCCEEDED",
    "FAILED", "TIMEOUT", "STREAM_DISCONNECTED", "REJECTED",
    "PROTOCOL_MISMATCH", "GRPC_UNAVAILABLE"
}

# 事件回调里匹配 RUNNING 状态用的名称，从 proto 派生，避免硬编码字符串随枚举改名失效
_RESULT_STATUS_RUNNING = ecserver_pb2.ResultStatus.Name(ecserver_pb2.RESULT_STATUS_RUNNING)


def _prune_tasks_locked() -> None:
    """（需持 _sim_lock）清理过期任务。"""
    now = time.time()
    expired = [
        tid for tid, t in _sim_tasks.items()
        if t.get("finished_at") is not None and now - t["finished_at"] > _TASK_TTL
    ]
    for tid in expired:
        del _sim_tasks[tid]


def _prune_tasks() -> None:
    """清理过期任务（超过 TTL 的已完成/失败任务）。"""
    with _sim_lock:
        _prune_tasks_locked()


def sim_task_count() -> int:
    """返回当前异步仿真任务总数（供 metrics 等只读场景使用，内部持锁）。"""
    with _sim_lock:
        return len(_sim_tasks)


def _pending_tasks_locked() -> int:
    return sum(task.get("status") in ("QUEUED", "ACCEPTED", "RUNNING") for task in _sim_tasks.values())


def sim_queue_usage() -> tuple[int, int]:
    """返回 EDI 异步仿真队列的当前占用和上限。"""
    with _sim_lock:
        return _pending_tasks_locked(), _MAX_PENDING_TASKS


def _task_completed(task: dict[str, Any]) -> bool:
    """任务是否已结束（以 finished_at 为唯一依据）。"""
    return task.get("finished_at") is not None


def _task_log_complete(task: dict[str, Any]) -> bool:
    """日志是否已完整接收。"""
    result = task.get("result")
    return bool(isinstance(result, dict) and result.get("log_complete", False))


def _current_ads_output(task: dict) -> str:
    """获取当前日志：优先已完成的完整 result，否则拼接实时 chunk。"""
    if task.get("result") and isinstance(task["result"], dict):
        return task["result"].get("ads_output", "")
    return "".join(task.get("log_chunks", []))


def _slice_log_chunks(chunks: list[str], ends: list[int], start: int, stop: int) -> str:
    """按累计字符数定位所需分片，只拼接本次返回的日志。"""
    if start == stop:
        return ""
    first = bisect_right(ends, start)
    last = bisect_left(ends, stop)
    parts = []
    for index in range(first, last + 1):
        base = ends[index - 1] if index else 0
        parts.append(chunks[index][max(start - base, 0):stop - base])
    return "".join(parts)


def _bounded_log_fields(task: dict, mode: LogMode, cursor: tuple[int, int] | None) -> dict[str, Any]:
    """在任务锁内读取定长日志尾部，或从游标读取一页增量。"""
    if mode == "none":
        return {"ads_output": ""}

    result = task.get("result")
    final_output = result.get("ads_output", "") if result else None
    ends = task.get("log_chunk_ends", [])
    length = len(final_output) if final_output is not None else (ends[-1] if ends else 0)

    revision = task.get("log_revision", 0)
    cursor_revision, offset = cursor or (revision, 0)
    reset = cursor_revision != revision
    if mode == "tail":
        start, stop = max(0, length - _LOG_TAIL_CHARS), length
    else:
        start = 0 if reset else min(offset, length)
        stop = min(start + _LOG_PAGE_CHARS, length)

    output = (final_output[start:stop] if final_output is not None else
              _slice_log_chunks(task.get("log_chunks", []), ends, start, stop))
    fields: dict[str, Any] = {"ads_output": output}
    if mode == "delta":
        fields.update(next_log_cursor=f"{revision}:{stop}", log_has_more=stop < length, log_reset=reset)
    return fields


def _task_not_found(task_id: str) -> dict[str, Any]:
    """统一的 TASK_NOT_FOUND 响应（status/result 查询共用）。"""
    return {
        "success": False,
        "completed": True,
        "task_success": None,
        "outcome_known": False,
        "error_code": "TASK_NOT_FOUND",
        "retryable": False,
        "next_actions": [{"tool": "list_eda_tasks", "arguments": {}}],
        "task_id": task_id,
        "status": "UNKNOWN",
        "message": "仿真任务不存在、已经过期或服务已经重启",
        "ads_output": "",
        "log_complete": False,
    }


def _get_task_snapshot(task_id: str, *, prune: bool = False, log_mode: LogMode = "full",
                       cursor: tuple[int, int] | None = None) -> dict[str, Any] | None:
    """获取任务快照，避免并发修改问题。prune=True 时在单锁内先清理过期任务。"""
    with _sim_lock:
        if prune:
            _prune_tasks_locked()
        task = _sim_tasks.get(task_id)
        if task is None:
            return None
        snapshot = dict(task)
        if log_mode == "full":
            snapshot["log_chunks"] = list(task.get("log_chunks", []))
        else:
            snapshot.pop("log_chunks", None)
            snapshot["log_fields"] = _bounded_log_fields(task, log_mode, cursor)
        snapshot.pop("log_chunk_ends", None)
        result = task.get("result")
        snapshot["result"] = dict(result) if isinstance(result, dict) else result
        return snapshot


# ---------------------------------------------------------------------------
# 事件回调 — 异步任务实时更新
# ---------------------------------------------------------------------------

def _handle_sim_event(task_id: str, update: dict[str, Any]) -> None:
    """gRPC 事件回调：把增量日志/状态实时写入任务注册表。"""
    with _sim_lock:
        task = _sim_tasks.get(task_id)
        if task is None:
            return

        status = update.get("status", "")
        previous_status = task["status"]
        chunk = update.get("ads_output_chunk", "")
        details = update.get("details", {})

        if chunk:
            ends = task.setdefault("log_chunk_ends", [])
            ends.append((ends[-1] if ends else 0) + len(chunk))
            task["log_chunks"].append(chunk)

        if update.get("message"):
            task["message"] = update["message"]

        if details.get("project_path"):
            task["project_path"] = details["project_path"]

        if details.get("result_path"):
            task["result_path"] = details["result_path"]

        if status == "ACCEPTED":
            if task["status"] == "QUEUED":
                task["status"] = "ACCEPTED"

        elif status == _RESULT_STATUS_RUNNING:
            task["status"] = "RUNNING"
            if task["started_at"] is None:
                task["started_at"] = time.time()
        if task["status"] != previous_status:
            record_task("edi", task)


# ---------------------------------------------------------------------------
# 后台执行
# ---------------------------------------------------------------------------

def _sim_project_result_path(project_path: str) -> str:
    """按 EDI 约定构造异步工程仿真的结果路径：<EDI>/simulation/<工程名>/result.raw。

    SIMULATE_PROJECT 的 SUCCESS 事件 payload 不带 result_path（实测为空），而 EDI 侧固定把
    RAW 写到 <EDI 安装根>/simulation/<工程名>/result.raw。成功分支用它在 result_path 为空时兜底。
    """
    from pathlib import Path
    from servers.simulation_tool.config import EDI_INSTALL_DIR
    return str(Path(EDI_INSTALL_DIR) / "simulation" / Path(project_path).stem / "result.raw")


def _run_sim_task(
        task_id: str,
        client_uuid: str,
        project_path: str,
        log_source: str,
        timeout_seconds: int,
) -> None:
    """后台线程执行体：调用 call_grpc 跑仿真，把最终结果写回任务注册表。"""
    try:
        with _sim_lock:
            task = _sim_tasks.get(task_id)
            if task is not None:
                record_task("edi", {**task, "status": "SUBMITTING",
                                    "message": "正在向 EDI 提交，等待接收确认"})
        result = call_grpc(
            ecserver_pb2.SIMULATE_PROJECT,
            {"project_path": project_path, "log_source": log_source},
            timeout_seconds,
            max_timeout_seconds=3600,
            task_id=task_id,
            client_uuid=client_uuid,
            on_event=lambda update: _handle_sim_event(task_id, update),
        )
        # 成功但 result_path 为空时，按 EDI 约定回填（SIMULATE_PROJECT 的 SUCCESS 事件不带路径，实测）
        if result.get("success") and not result.get("result_path"):
            result["result_path"] = _sim_project_result_path(project_path)

        with _sim_lock:
            task = _sim_tasks.get(task_id)
            if task is None:
                return
            task["status"] = result["status"]
            task["message"] = result["message"]
            task["result_path"] = result.get("result_path", "")
            task["result"] = result
            task["error"] = None if result.get("success") else result.get("message")
            task["finished_at"] = time.time()
            result["completed"] = True
            # 终态日志有时由 EDI 整体替换。仅当前缀发生变化时让增量客户端重读。
            final_output = result.get("ads_output", "")
            if not all(final_output.startswith(chunk, end - len(chunk))
                       for chunk, end in zip(task["log_chunks"], task.get("log_chunk_ends", ()))):
                task["log_revision"] = 1
            # task_success 已由 gRPC 层 _terminal_result 计算，此处不重复推导
            # 最终 result 已含完整拼接日志，清 chunk 避免双份
            task["log_chunks"] = []
            task["log_chunk_ends"] = []
            record_task("edi", task)
        _logger.info("task=%s status=%s outcome_known=%s task_success=%s",
                     task_id[:12], result["status"], result.get("outcome_known"), result.get("task_success"))

    except Exception as exc:
        _logger.exception("task=%s mcp_exception", task_id[:12])
        with _sim_lock:
            task = _sim_tasks.get(task_id)
            if task is None:
                return
            partial_output = "".join(task.get("log_chunks", []))
            task["status"] = "FAILED"
            task["message"] = str(exc)
            task["error"] = str(exc)
            task["finished_at"] = time.time()
            task["result"] = {
                "success": False,
                "completed": True,
                "outcome_known": False,
                "task_success": None,
                "retryable": False,
                "next_actions": [{"tool": "get_service_logs", "arguments": {"source": "mcp", "keyword": task_id}}],
                "failure_source": "mcp",
                "task_id": task_id,
                "client_uuid": client_uuid,
                "status": "FAILED",
                "message": str(exc),
                "project_path": project_path,
                "result_path": task.get("result_path", ""),
                "ads_output": partial_output,
                "log_complete": False,
            }
            task["log_chunks"] = []
            task["log_chunk_ends"] = []
            record_task("edi", task)


# ---------------------------------------------------------------------------
# MCP 工具
# ---------------------------------------------------------------------------

@mcp.tool()
def start_simulation_async(
        project_path: str,
        log_source: str = "mcp_client",
        timeout_seconds: int = 600,
) -> dict[str, Any]:
    """启动异步仿真，立即返回 task_id 供 get_simulation_async_status 查进度；仿真日志在结果查询的 ads_output 字段。

    用法："帮我跑一下这个工程的仿真"、"启动仿真，超时设 10 分钟"

    任务生命周期：QUEUED → ACCEPTED → RUNNING → SUCCEEDED/FAILED → 2h 后自动清理
    最多 8 个排队任务，超限返回 SIMULATION_QUEUE_FULL
    通过 get_simulation_async_status(task_id) 查进度，get_simulation_async_result 取结果

    Args:
        project_path: EDA 服务所在机器上的 .epp 工程文件绝对路径。
        log_source: 调用方日志标识。
        timeout_seconds: 最长等待秒数，默认 600。

    Returns:
        {"success": True, "task_id": "abc123...", "client_uuid": "...", "status": "QUEUED"}
    """
    resolved_path, err = require_project_path(project_path)
    if err:
        return err

    # 与 call_grpc 的范围校验保持一致，避免非法超时值进入后台线程后静默失败
    if timeout_seconds < 1 or timeout_seconds > 3600:
        return error_response("INVALID_PARAMETERS", "timeout_seconds 必须在 1-3600 之间")

    task_id = str(uuid.uuid4())
    client_uuid = str(uuid.uuid4())

    _prune_tasks()

    with _sim_lock:
        # Queue limit: max 8 concurrent tasks (atomic check+insert)
        pending = _pending_tasks_locked()
        if pending >= _MAX_PENDING_TASKS:
            return queue_full_response("SIMULATION_QUEUE_FULL",
                                       message=f"当前已有 {pending} 个仿真任务在进行或排队，请稍后重试")

        task = {
            "task_id": task_id,
            "client_uuid": client_uuid,
            "operation": "simulate_project",
            "project_path": resolved_path,
            "result_path": "",
            "status": "QUEUED",
            "message": "等待执行",
            "log_chunks": [],
            "log_chunk_ends": [],
            "result": None,
            "error": None,
            "created_at": time.time(),
            "started_at": None,
            "finished_at": None,
        }
        _sim_tasks[task_id] = task
        record_task("edi", task)

    try:
        _SIM_EXECUTOR.submit(_run_sim_task, task_id, client_uuid, resolved_path, log_source, timeout_seconds)
    except RuntimeError as exc:
        with _sim_lock:
            _sim_tasks.pop(task_id, None)
            task.update(status="FAILED", error=str(exc), finished_at=time.time())
            record_task("edi", task)
        raise

    _logger.info("task=%s status=QUEUED project=%s timeout=%ds",
                 task_id[:12], resolved_path, timeout_seconds)
    return submitted_response(task_id, client_uuid=client_uuid, message="仿真任务已创建")


@mcp.tool()
def get_simulation_async_status(task_id: str, wait_seconds: int = 0, *, log_mode: LogMode = "full",
                                log_cursor: str | None = None) -> dict[str, Any]:
    """查询异步仿真状态，可按需返回实时日志。

    用法："查一下 task_id 为 xxx 的仿真进度"、"仿真跑完了吗"

    Args:
        task_id: 异步仿真任务 ID（由异步启动接口返回）。
        wait_seconds: 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。
            短仿真可以用它一次拿到终态；长仿真仍应轮询。
        log_mode: full 返回累计日志（默认），none 仅查状态，tail 返回最后 2000 个字符，
            delta 从游标读取最多 16000 个字符。只查进度推荐 none。
        log_cursor: delta 模式下沿用上一次响应的 next_log_cursor。首次读取省略该参数。

    Returns:
        {"success": bool, "completed": bool, "task_success": bool|null,
         "outcome_known": bool, "status": "RUNNING/SUCCEEDED/FAILED/...",
         "ads_output": "...", "log_complete": bool}
        delta 模式还返回 next_log_cursor、log_has_more 和 log_reset。
        log_reset 为 true 时，应从本页开始替换已收集的日志。
        success 反映仿真业务结果（与 get_simulation_async_result 一致）：
        运行中 success=true；终态时 success=task_success（结果未知如 TIMEOUT 时 success=false）。
        completed=True 且 outcome_known=False 表示「没有可用的仿真结论」：EDI 结果未知
        （TIMEOUT / STREAM_DISCONNECTED），或请求压根没被受理（REJECTED，任务没跑）。
        这两种情况 task_success 都是 None，别当成「跑了但失败」；看 status / hint 区分。
    """
    if log_mode not in ("full", "none", "tail", "delta"):
        return error_response("INVALID_PARAMETERS", "log_mode 必须是 full、none、tail 或 delta")
    cursor = None
    if log_cursor is not None:
        match = re.fullmatch(r"([01]):([0-9]{1,12})", log_cursor) if isinstance(log_cursor, str) else None
        if log_mode != "delta" or match is None:
            return error_response("INVALID_PARAMETERS", "log_cursor 必须使用 delta 响应返回的 next_log_cursor")
        cursor = (int(match[1]), int(match[2]))

    bounded_wait(task_id, wait_seconds,
                 lambda t: _get_task_snapshot(t, log_mode="none"),
                 is_done=lambda s: s is None or _task_completed(s))
    task = _get_task_snapshot(task_id, prune=True, log_mode=log_mode, cursor=cursor)

    if task is None:
        return _task_not_found(task_id)

    completed = _task_completed(task)

    grpc_outcome_known = bool(
        completed and task.get("result") is not None
        and isinstance(task["result"], dict)
        and task["result"].get("outcome_known", False)
    )
    grpc_task_success = task["result"].get("task_success") if grpc_outcome_known else None

    # success 反映仿真业务结果（与 get_simulation_async_result 一致）：
    # 终态且 outcome_known 时 = task_success；终态但结果未知（TIMEOUT/断连）= False；运行中 = True
    if completed and grpc_outcome_known:
        business_success = grpc_task_success is True
    elif completed:
        business_success = False
    else:
        business_success = True

    log_fields = {"ads_output": _current_ads_output(task)} if log_mode == "full" else task["log_fields"]
    result = task.get("result") or {}
    return {
        "success": business_success,
        "completed": completed,
        "task_success": grpc_task_success,
        "outcome_known": grpc_outcome_known,
        "task_id": task_id,
        "client_uuid": task["client_uuid"],
        "status": task["status"],
        "message": task["message"],
        "project_path": task["project_path"],
        "result_path": task["result_path"],
        **log_fields,
        "log_complete": _task_log_complete(task),
        "created_at": task["created_at"],
        "started_at": task["started_at"],
        "finished_at": task["finished_at"],
        **{key: result[key] for key in ("next_actions", "retryable") if key in result},
    }


@mcp.tool()
def get_simulation_async_result(task_id: str) -> dict[str, Any]:
    """获取异步仿真最终结果，完整仿真日志在 ads_output 字段。运行中返回部分日志，完成后返回完整结果。

    用法："仿真结果出来了吗"、"把 task_id xxx 的完整日志给我"

    Args:
        task_id: 异步仿真任务 ID（由异步启动接口返回）。

    Returns:
        完成且成功：{"success": True, "completed": True, "outcome_known": True,
                    "status": "SUCCEEDED", "task_success": True,
                    "result_path": ".../result.raw", "ads_output": "..."}
        完成且失败：{"success": False, "completed": True, "outcome_known": True,
                    "status": "FAILED", "task_success": False, "ads_output": "..."}
        运行中：{"success": True, "completed": False, "outcome_known": False,
                "status": "RUNNING", "ads_output": "部分日志..."}
        超时/断连：{"success": False, "outcome_known": False, "task_success": null}
    """
    task = _get_task_snapshot(task_id, prune=True)

    if task is None:
        return _task_not_found(task_id)

    completed = _task_completed(task)

    # 已完成 — 返回完整 result；success 反映仿真业务结果（由 _terminal_result 计算，
    # 与 get_simulation_async_status 一致），权威细粒度信号仍是 task_success / outcome_known
    if task["result"] is not None:
        return dict(task["result"])

    # 运行中 — 返回当前状态和部分日志
    return {
        "success": True,
        "completed": completed,
        "task_success": None,
        "outcome_known": False,
        "task_id": task_id,
        "client_uuid": task["client_uuid"],
        "status": task["status"],
        "message": task["message"],
        "project_path": task["project_path"],
        "result_path": task["result_path"],
        "ads_output": _current_ads_output(task),
        "log_complete": False,
    }


def _require_netlist(netlist_path: str) -> tuple[str, dict[str, Any] | None]:
    """校验网表文件存在；不存在时回 NETLIST_NOT_FOUND（提示先生成网表），而非通用 FILE_NOT_FOUND。

    网表是导出产生的派生文件，simulate_netlist 拿到「文件不存在」绝大多数是「还没生成网表」；
    回 FILE_NOT_FOUND 的默认 hint（确认路径拼写）会把 agent 引向错误方向。
    """
    resolved, err = require_file(netlist_path)
    if err and err.get("error_code") == "FILE_NOT_FOUND":
        return "", error_response(
            "NETLIST_NOT_FOUND",
            f"网表文件不存在（可能尚未生成）：{netlist_path}",
            hint="先生成网表：用 export_project_netlist 导出工程网表，再把返回的网表路径传进来",
        )
    return resolved, err


@mcp.tool()
def simulate_netlist(
        netlist_path: str,
        timeout_seconds: int = 600,
) -> dict[str, Any]:
    """仿真指定 netlist.log 文件，不需打开 .epp 工程。返回 RAW 结果+日志。

    用法："帮我跑一下这个网表文件"、"仿真 C:/test/netlist.log"
    服务端：网表→临时目录→ADS仿真→RAW归档到原网表同级 history/result.raw→清理临时目录

    Args:
        netlist_path: 网表文件路径（如 C:/test/netlist.log）。
        timeout_seconds: 最长等待秒数，默认 600。

    Returns:
        {"success": True, "status": "SUCCEEDED", "result_path": ".../history/result.raw",
         "ads_output": "ADS simulator output..."}
    """
    resolved_netlist, err = _require_netlist(netlist_path)
    if err:
        return err
    return call_grpc(
        ecserver_pb2.SIMULATE_NETLIST,
        {"netlist_path": resolved_netlist},
        timeout_seconds,
        max_timeout_seconds=3600,
    )


@mcp.tool()
def list_eda_tasks(status: str = "") -> dict[str, Any]:
    """列出当前所有 EDI/ADS 异步仿真任务，可选按状态过滤，无需参数直接调。只管 EDI 侧任务——CST / HFSS / LASPCEM 各有自己的 task_list（cst_task_list / hfss_task_list / laspcem_task_list）；查单个用 get_simulation_async_status。

    用法："现在有哪些仿真在跑"、"列出所有失败的任务"

    Args:
        status: 按状态过滤，为空返回全部。
               可选：QUEUED / QUEUE_TIMEOUT / ACCEPTED / RUNNING / SUCCEEDED /
               FAILED / TIMEOUT / STREAM_DISCONNECTED / REJECTED /
               PROTOCOL_MISMATCH / GRPC_UNAVAILABLE。

    Returns:
        {"success": True, "total": 3, "tasks": [
            {"task_id": "abc", "status": "RUNNING", "project_path": "...", ...}]}
    """
    status_filter = status.strip().upper()
    if status_filter and status_filter not in _VALID_TASK_STATUSES:
        return error_response("INVALID_STATUS", f"无效状态: {status}，可选: {sorted(_VALID_TASK_STATUSES)}")
    with _sim_lock:
        _prune_tasks_locked()
        tasks = []
        for task in _sim_tasks.values():
            st = task.get("status", "UNKNOWN")
            if status_filter and st.upper() != status_filter:
                continue
            tasks.append({
                "task_id": task["task_id"],
                "status": st,
                "operation": task.get("operation", ""),
                "project_path": task.get("project_path", ""),
                "message": task.get("message", ""),
                "created_at": task.get("created_at"),
                "started_at": task.get("started_at"),
                "finished_at": task.get("finished_at"),
                "error": task.get("error"),
            })
    return {
        "success": True,
        "total": len(tasks),
        "tasks": tasks,
    }
