"""混频仿真的异步提交、轮询和排队取消。"""

from __future__ import annotations

import json
import logging
import threading
import time
from hashlib import sha256
from typing import Any

from servers import mcp
from servers.simulation_tool.mixer_models import MixerProject
from servers.simulation_tool.mixer_simulation import (
    _check_mixer_execution_parameters,
    _inspect_mixer_project,
    run_mixer_simulation,
)
from servers.task_runner import TaskRunner
from servers.utils import error_response, submitted_response

_logger = logging.getLogger(__name__)
_runner = TaskRunner(max_tasks=16, name_prefix="mixer", history_engine="mixer")
_submit_lock = threading.Lock()


def _task_status(snapshot: dict[str, Any]) -> str:
    result = snapshot["result"]
    if isinstance(result, dict) and not result.get("success"):
        if result.get("outcome_known") is False:
            return "UNKNOWN"
        return "FAILED"
    return snapshot["status"]


def _submission(task_id: str, status: str, reused: bool) -> dict[str, Any]:
    return submitted_response(
        task_id, status=status, reused=reused,
        message="已找到本次提交对应的任务" if reused else "混频任务已提交",
        next_actions=[{"tool": "get_mixer_simulation_status", "arguments": {"task_id": task_id}}],
    )


def _find_submission(key: str, fingerprint: str) -> dict[str, Any] | None:
    """在提交锁内检查现存任务，去重记录与任务使用同一个 TTL。"""
    if not key:
        return None
    for task in _runner.list():
        if task["metadata"].get("key") != key:
            continue
        if task["metadata"]["fingerprint"] != fingerprint:
            return error_response("IDEMPOTENCY_KEY_CONFLICT", "提交标识已用于不同的混频参数",
                                  hint="查询原任务，或为新的仿真使用不同的 idempotency_key。",
                                  task_id=task["task_id"])
        return _submission(task["task_id"], _task_status(task), reused=True)
    return None


@mcp.tool()
def start_mixer_simulation_async(
    project: MixerProject,
    out_dir: str = "",
    workers: int = 10,
    timeout_seconds: int = 1800,
    idempotency_key: str = "",
) -> dict[str, Any]:
    """异步提交混频仿真，返回 task_id。用 get_mixer_simulation_status 查询进度和结果。

    本地参数检查通过后进入串行队列，开始执行时重新检查工程和 EDI 连通性。
    相同的提交标识和参数会复用任务。排队中的任务可用 cancel_mixer_simulation 取消。

    Args:
        project: 与 run_mixer_simulation 相同的工程参数表（name、epp、links）。
        out_dir: 结果目录，默认自动分配。指定已有目录时创建独立的同级目录。
        workers: 单次仿真内的并发进程数，默认 10。
        timeout_seconds: 求解程序执行超时秒数，1 到 3600，等候排队时间单独计。
        idempotency_key: 可选的客户端提交标识，最长 128 字符。断线重试时保留相同标识和参数。
    """
    if not isinstance(idempotency_key, str) or len(idempotency_key) > 128:
        return error_response("INVALID_PARAMETERS", "idempotency_key 必须是最长 128 字符的字符串")
    if error := _check_mixer_execution_parameters(workers, timeout_seconds):
        return error
    if isinstance(project, MixerProject):
        project = project.model_dump(exclude_unset=True)
    try:
        payload = json.dumps([project, out_dir, workers, timeout_seconds],
                             ensure_ascii=True, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        return error_response("LINK_JSON_INVALID", f"混频参数含无法 JSON 序列化的值: {exc}")
    fingerprint = sha256(payload.encode("ascii")).hexdigest() if idempotency_key else ""
    with _submit_lock:
        if previous := _find_submission(idempotency_key, fingerprint):
            return previous

    project, _, error = _inspect_mixer_project(project)
    if error:
        return error
    with _submit_lock:
        if previous := _find_submission(idempotency_key, fingerprint):
            return previous
        try:
            task_id = _runner.submit(
                run_mixer_simulation, project, out_dir, workers, timeout_seconds,
                metadata={"operation": "mixer_simulation", "project_path": project["epp"],
                          "key": idempotency_key, "fingerprint": fingerprint},
            )
        except RuntimeError:
            _logger.exception("混频任务提交失败")
            return error_response("TASK_SUBMIT_FAILED", "混频任务队列当前无法接受任务", retryable=True)
    if task_id is None:
        return error_response("TASK_LIMIT_REACHED", "混频任务队列已满，请稍后再试", retryable=True)
    return _submission(task_id, "QUEUED", reused=False)


@mcp.tool()
def get_mixer_simulation_status(task_id: str) -> dict[str, Any]:
    """查询混频异步任务状态。任务结束时返回完整结果和产物。

    Args:
        task_id: start_mixer_simulation_async 返回的任务 ID。
    """
    snapshot = _runner.snapshot(task_id)
    if snapshot is None:
        response = error_response("TASK_NOT_FOUND", "混频任务不存在、已过期或服务已重启", task_id=task_id)
        return {**response, "task_id": task_id, "status": "UNKNOWN", "outcome_known": False}

    status = _task_status(snapshot)
    completed = snapshot["finished_at"] is not None
    started = snapshot["started_at"]
    elapsed = (snapshot["finished_at"] or time.time()) - started if started is not None else 0.0
    response = {
        "success": True,
        "task_id": task_id,
        "status": status,
        "completed": completed,
        "outcome_known": completed and status != "UNKNOWN",
        "task_success": status == "SUCCEEDED" if completed and status != "UNKNOWN" else None,
        "created_at": snapshot["created_at"],
        "started_at": started,
        "finished_at": snapshot["finished_at"],
        "elapsed_seconds": round(max(0.0, elapsed), 2),
    }
    if completed and snapshot["result"] is not None:
        response["result"] = snapshot["result"]
    elif completed and snapshot["error"]:
        response["message"] = snapshot["error"]
    return response


@mcp.tool()
def cancel_mixer_simulation(task_id: str) -> dict[str, Any]:
    """取消排队中的混频仿真任务。已经开始执行的任务继续运行。

    Args:
        task_id: start_mixer_simulation_async 返回的任务 ID。
    """
    if _runner.snapshot(task_id) is None:
        return error_response("TASK_NOT_FOUND", "混频任务不存在、已过期或服务已重启", task_id=task_id)
    cancelled, message = _runner.cancel(task_id, queued_only=True)
    if not cancelled:
        return error_response("TASK_NOT_CANCELLABLE", message, task_id=task_id)
    return {"success": True, "task_id": task_id, "status": "CANCELLED", "message": message}
