"""持久化仿真任务摘要，独立于各引擎的实时任务队列。"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

import psutil

from servers import mcp
from servers.settings import get_settings
from servers.utils import error_response, registered_tools

_logger = logging.getLogger(__name__)
_RETAINED_TASKS = 2000
_MAX_ARTIFACTS = 30
_ACTIVE = {"QUEUED", "SUBMITTING", "ACCEPTED", "RUNNING"}
_FINAL = {"SUCCEEDED", "FAILED", "CANCELLED", "TIMEOUT", "UNKNOWN", "QUEUE_INTERRUPTED", "TRACKING_INTERRUPTED"}
_ENGINES = {
    "edi": {"start_simulation_async"},
    "hfss": {"start_hfss_analysis_async"},
    "cst": {"cst_solve_async", "cst_export_farfield"},
    "laspcem": {"run_laspcem_solve_async", "run_laspcem_solve_batch_async"},
    "mixer": {"start_mixer_simulation_async"},
}
_PID = os.getpid()
_PROCESS_STARTED = psutil.Process(_PID).create_time()


def _history_path() -> Path:
    configured = get_settings().mcp_task_history_path.strip()
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "edi-mcp" / "task_history.sqlite3"


def _artifact_paths(task: dict, result: dict) -> list[str]:
    paths: dict[str, None] = {}

    def add(value: Any) -> None:
        if isinstance(value, str) and value and len(paths) < _MAX_ARTIFACTS:
            paths[value] = None

    add(task.get("result_path"))
    sections = [result, result.get("details"), result.get("solve_result"),
                result.get("export_result"), result.get("report_result")]
    for section in sections:
        if not isinstance(section, dict):
            continue
        for key in ("result_path", "result_directory", "out_dir", "output_path", "snp_path", "report_path"):
            add(section.get(key))
        for key in ("farfield_txts", "snp_paths", "artifacts"):
            entries = section.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    add(entry.get("path") if isinstance(entry, dict) else entry)
    return list(paths)


def _summary(engine: str, task: dict) -> dict:
    result = task.get("result")
    result = result if isinstance(result, dict) else {}
    meta = task.get("metadata") or {}
    source_status = task["status"]
    status = source_status
    known = False
    if task.get("finished_at") is not None:
        if source_status == "CANCELLED":
            known = task.get("started_at") is None
        elif task.get("timed_out") or result.get("outcome_known") is False:
            code = result.get("error_code") or source_status
            status = "TIMEOUT" if code in {"TIMEOUT", "QUEUE_TIMEOUT", "TOOL_TIMEOUT"} else "UNKNOWN"
        else:
            if status == "QUEUE_TIMEOUT":
                status = "TIMEOUT"
            elif status not in _FINAL or (status == "SUCCEEDED" and result.get("success") is False):
                status = "FAILED"
            known = status != "UNKNOWN"
    return {
        "engine": engine, "task_id": task["task_id"],
        "operation": task.get("operation") or meta.get("operation") or meta.get("op") or "solve",
        "project_path": (task.get("project_path") or meta.get("project_path")
                         or meta.get("model_path") or meta.get("sem_path") or ""),
        "status": status, "source_status": source_status, "outcome_known": known,
        "created_at": task["created_at"], "started_at": task.get("started_at"),
        "finished_at": task.get("finished_at"), "error_code": result.get("error_code"),
        "message": str(task.get("error") or result.get("message") or task.get("message") or "")[:500],
        "artifact_paths": _artifact_paths(task, result),
    }


def record_task(engine: str, task: dict) -> None:
    """在队列的状态锁内记录有限字段，磁盘故障不影响求解。"""
    try:
        row = _summary(engine, task)
        path = _history_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=0.25)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS tasks (
                engine TEXT NOT NULL, task_id TEXT NOT NULL, created_at REAL NOT NULL,
                owner_pid INTEGER NOT NULL, owner_started REAL NOT NULL, summary TEXT NOT NULL,
                PRIMARY KEY (engine, task_id)
            )""")
            db.execute("""INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (engine, task_id) DO UPDATE SET summary=excluded.summary""",
                       (engine, row["task_id"], row["created_at"], _PID, _PROCESS_STARTED,
                        json.dumps(row, ensure_ascii=False)))
            if task["status"] == "QUEUED":
                db.execute("""DELETE FROM tasks WHERE rowid IN (
                    SELECT rowid FROM tasks ORDER BY created_at DESC, rowid DESC LIMIT -1 OFFSET ?
                )""", (_RETAINED_TASKS,))
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        _logger.warning("任务历史写入失败 engine=%s task_id=%s: %s", engine, task.get("task_id"), exc)


def _owner_is_alive(pid: int, started: float) -> bool | None:
    if pid == _PID and started == _PROCESS_STARTED:
        return True
    try:
        return psutil.Process(pid).create_time() == started
    except psutil.NoSuchProcess:
        return False
    except (psutil.AccessDenied, OSError):
        return None


def _read_history(engines: tuple[str, ...], task_id: str) -> list[dict]:
    path = _history_path()
    if not engines:
        return []
    try:
        path.stat()
    except FileNotFoundError:
        return []
    placeholders = ",".join("?" for _ in engines)
    sql = f"SELECT owner_pid, owner_started, summary FROM tasks WHERE engine IN ({placeholders})"
    parameters = engines
    if task_id:
        sql += " AND task_id = ?"
        parameters += (task_id,)
    sql += " ORDER BY created_at DESC, rowid DESC"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)) as db:
        records = db.execute(sql, parameters).fetchall()
    owners: dict[tuple[int, float], bool | None] = {}
    tasks = []
    for pid, started, summary in records:
        task = json.loads(summary)
        if task["status"] in _ACTIVE:
            owner = (pid, started)
            if owner not in owners:
                owners[owner] = _owner_is_alive(*owner)
            if owners[owner] is False:
                queued = task["status"] == "QUEUED"
                task.update(
                    status="QUEUE_INTERRUPTED" if queued else "TRACKING_INTERRUPTED",
                    outcome_known=False,
                    reason_code="SERVICE_PROCESS_EXITED",
                    message=("排队中断：原服务进程已退出，未记录到执行开始。"
                             if queued else
                             "执行跟踪中断：原服务进程已退出，求解器可能仍在处理。重跑前请核对求解器和产物。"),
                )
            elif owners[owner] is None:
                task["reason_code"] = "SERVICE_PROCESS_UNVERIFIED"
                task["message"] = "无法核实原服务进程是否仍运行，当前显示最后记录的状态。"
        tasks.append(task)
    return tasks


@mcp.tool()
def list_simulation_history(
    engine: Literal["", "edi", "hfss", "cst", "laspcem", "mixer"] = "",
    status: str = "",
    task_id: str = "",
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """查询 EDI、HFSS、CST、LASPCEM 和混频异步任务历史，含状态和产物路径，支持跨重启查询。

    Args:
        engine: 引擎名称，留空返回当前可见的全部引擎：edi、hfss、cst、laspcem、mixer。
        status: 留空不限。支持 QUEUED、SUBMITTING、ACCEPTED、RUNNING、SUCCEEDED、FAILED、CANCELLED、TIMEOUT、UNKNOWN、QUEUE_INTERRUPTED、TRACKING_INTERRUPTED。
        task_id: 可选，只查与此 ID 精确匹配的任务。
        limit: 每页条数，1–100，默认 20。
        offset: 跳过的条数，默认 0，从最近提交的任务开始。
    """
    status = status.strip().upper()
    if status and status not in _ACTIVE | _FINAL:
        return error_response("INVALID_STATUS", f"不支持的任务状态：{status}")
    if not 1 <= limit <= 100 or offset < 0:
        return error_response("INVALID_PARAMETERS", "limit 必须在 1–100 内，offset 必须为非负整数")
    visible_names = {tool.name for tool in registered_tools(mcp)}
    visible_engines = tuple(name for name, starts in _ENGINES.items()
                            if starts & visible_names and (not engine or name == engine))
    try:
        tasks = _read_history(visible_engines, task_id.strip())
    except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
        _logger.warning("无法读取仿真任务历史: %s", exc)
        return error_response("TASK_HISTORY_UNAVAILABLE", "仿真任务历史当前不可读",
                              hint="检查任务历史数据库及服务账户的目录权限。", retryable=True)
    if status:
        tasks = [task for task in tasks if task["status"] == status]
    return {"success": True, "total": len(tasks), "tasks": tasks[offset:offset + limit],
            "offset": offset, "limit": limit}
