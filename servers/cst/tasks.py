"""CST 任务管理工具 —— 查看 / 取消 CST 异步任务队列。"""

from __future__ import annotations

import time
from typing import Any

from servers import mcp
from servers.cst.cst_api import cst_cancel_active, cst_runner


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
        "op": meta.get("op", ""),
        "model_path": meta.get("model_path", ""),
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
def cst_task_list() -> dict[str, Any]:
    """列出当前所有 CST 异步任务（求解 / 导出）及状态，无需参数直接调。查单个任务进度用 cst_solve_query / cst_export_farfield_query。

    用法："现在有哪些 CST 任务在跑"

    Args:
        （无参数）

    Returns:
        {"success": True, "tasks": [{task_id, status, op, model_path,
         started_at, elapsed_seconds}], "total": N}

        只有这一套键（列表类统一「顶层复数 + total」，不做旧键兼容）。
    """
    tasks = [_fmt_task(t) for t in cst_runner.list()]
    return {"success": True, "tasks": tasks, "total": len(tasks)}


@mcp.tool()
def cst_task_cancel(task_id: str) -> dict[str, Any]:
    """⚠️ 取消一个 CST 异步任务：会终止运行中的求解，未导出的结果作废，CST 引擎进程未必立即释放。

    用法："把那个求解任务停掉"

    注意：运行中的任务只能尽力终止 python worker，真正占资源的 CST 引擎进程未必
    能立即停下（见 tasklist 判断）。取消后任务状态为 CANCELLED（与 FAILED 区分），
    取消原因写在 error 字段。

    Args:
        task_id: cst_task_list 或各 cst_*_async 返回的 task_id。

    Returns:
        {"success": True/False, "cancelled": True/False, "reason": "..."}
    """
    cancelled, reason = cst_runner.cancel(task_id, kill=cst_cancel_active)
    # 任务已结束/不存在 = 没有可取消的活，取消目标已达成，不算操作失败
    success = cancelled or "已结束" in reason or "不存在" in reason
    return {"success": success, "cancelled": cancelled, "reason": reason}
