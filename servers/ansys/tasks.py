"""HFSS 任务管理工具 —— 查看 / 取消 HFSS 异步任务队列。"""

from __future__ import annotations

import time
from typing import Any

from servers import mcp
from servers.ansys.run_analysis import hfss_runner
from servers.common.utils import error_response


def _fmt_task(t: dict[str, Any]) -> dict[str, Any]:
    """把任务快照格式化成列表项。"""
    meta = t.get("metadata") or {}
    now = time.time()
    started = t.get("started_at") or t.get("created_at")
    elapsed = round(max(0.0, (t.get("finished_at") or now) - started), 1)
    # 任务体正常 return 了 success=False 的结果时，runner 仍记 SUCCEEDED（只表示「函数没抛异常」），
    # 这里按 result 的真实结论纠偏，并透出错误码/重试信号（与 laspcem_task_list 口径一致）。
    result = t.get("result")
    item = {
        "task_id": t["task_id"],
        "status": t["status"],
        "op": meta.get("operation", ""),
        "project_path": meta.get("project_path", ""),
        "design_name": meta.get("design_name", ""),
        "setup_name": meta.get("setup_name", ""),
        "started_at": t.get("started_at"),
        "elapsed_seconds": elapsed,
    }
    if isinstance(result, dict) and result.get("success") is False:
        item["status"] = "FAILED"
        item["error_code"] = result.get("error_code")
        item["message"] = result.get("message")
        item["retryable"] = result.get("retryable")
    return item


@mcp.tool()
def hfss_task_list() -> dict[str, Any]:
    """列出当前所有 HFSS 异步任务及状态，无需参数直接调。查单个任务进度用 get_hfss_analysis_status。

    用法："现在有哪些 HFSS 仿真任务在跑"

    Args:
        （无参数）

    Returns:
        {"success": true, "tasks": [{"task_id", "status", "op", "project_path",
         "design_name", "setup_name", "started_at", "elapsed_seconds"}], "total": N}

        只有这一套键（列表类统一「顶层复数 + total」，不做旧键兼容）。
    """
    tasks = [_fmt_task(t) for t in hfss_runner.list()]
    return {"success": True, "tasks": tasks, "total": len(tasks)}


@mcp.tool()
def hfss_task_cancel(task_id: str) -> dict[str, Any]:
    """⚠️ 取消一个 HFSS 异步任务（尽力终止运行中的仿真）。

    用法："把那个 HFSS 求解任务停掉"

    注意：运行中的 HFSS 求解由 AEDT COM 的 Analyze() 阻塞执行，无法真正打断 ——
    取消只把任务标记为 CANCELLED（与 FAILED 区分），后台求解仍会跑完但结果不再记录。

    Args:
        task_id: hfss_task_list 或 start_hfss_analysis_async 返回的 task_id。

    Returns:
        取消成功: {"success": true, "task_id", "status": "CANCELLED", "cancelled": true, "reason"}
        任务不存在: {"success": false, "error_code": "TASK_NOT_FOUND", "message", ...}
        任务已结束: {"success": false, "error_code": "TASK_ALREADY_FINISHED", "message", ...}
    """
    snap = hfss_runner.snapshot(task_id)
    if snap is None:
        return error_response("TASK_NOT_FOUND", "HFSS 仿真任务不存在、已过期或服务已重启", task_id=task_id)
    if snap.get("finished_at") is not None:
        return error_response("TASK_ALREADY_FINISHED", "任务已结束，无法取消",
                              task_id=task_id, status=snap.get("status"))
    cancelled, reason = hfss_runner.cancel(task_id)
    if not cancelled:
        return error_response("TASK_ALREADY_FINISHED", reason,
                              task_id=task_id, status=(hfss_runner.snapshot(task_id) or {}).get("status"))
    return {"success": True, "task_id": task_id, "status": "CANCELLED",
            "cancelled": True, "reason": reason}
