"""LASPCEM 异步任务层：只有「求解」是慢操作，后处理（导出/建报告）挂在同一个任务上。

设计：
- **求解**是最耗时的能力（150 s – 数十分钟），单独做成异步任务；
- 调用方**不需要自己串流程**：提交时用 `then_export=True` / `then_report=True` 声明后处理，
  服务端在求解完成后自动接着做，一个 `task_id` 查到底；
- `export_laspcem_snp` / `build_laspcem_report` 保持**同步快工具**（5–6 s），
  它们只在工程已求解时可用，未求解直接返回 `SOLVE_REQUIRED`（不阻塞、不起 GUI）。

状态机（TaskRunner 维护）：QUEUED → RUNNING → SUCCEEDED / FAILED / CANCELLED，
RUNNING 期间 `phase` 依次是 solving → exporting → reporting。
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import psutil

from servers import mcp
from servers.laspcem import project_registry
from servers.laspcem.launcher import (
    _busy_response,
    _check_explicit_setup,
    _ctx_event,
    _kill_orphan_mpi_since,
    _project_in_use,
    build_laspcem_report,
    clear_task_context,
    export_laspcem_snp,
    run_laspcem_solve,
    set_task_context,
    solve_progress,
)
from servers.laspcem.setup_reader import is_solved
from servers.tasks.task_runner import TaskRunner
from servers.common.utils import (
    bounded_wait,
    error_response,
    queue_full_response,
    submitted_response,
    validate_file,
)

#: 单 worker：LASPCEM 一次只跑一个作业，队列串行化避免多实例抢工程/CPU
_runner = TaskRunner(name_prefix="laspcem", max_workers=1, ttl_seconds=6 * 3600, max_tasks=20,
                     history_engine="laspcem")

#: task_id → 取消信号（传给 run_laspcem_solve，让等待循环立刻收手）
_cancel_events: dict[str, threading.Event] = {}
#: task_id → 进程句柄（proc/script_path，取消时用来精确定位 GUI）
_handles: dict[str, dict] = {}
#: task_id → 链式进度（phase / steps），查询时回传
_phases: dict[str, dict] = {}
#: sem_path → (时间戳, solve_progress 结果)：轮询时避免重复扫盘/枚举进程
_progress_cache: dict[tuple[str, float], tuple[float, dict]] = {}
_events_lock = threading.Lock()


def _terminate_pid(pid: int) -> None:
    """尽力终止进程；已退出或权限不足都静默跳过。"""
    try:
        psutil.Process(pid).terminate()
    except (psutil.Error, OSError):
        pass


def _related_pids(script_path: str, sem_path: str) -> list[int]:
    """找出该任务相关的进程 pid：LASPCEM GUI（按 /session 脚本路径或工程名）+ mpiexec/phofem。

    实测：`_spawn_script` 起的是 `laspcem.exe /session <临时脚本>`，cmdline 里
    **没有 .sem 路径**，所以按工程名找不到 GUI —— 必须按脚本路径匹配。
    """
    script = (script_path or "").replace("\\", "/").lower()
    stem = Path(sem_path).stem.lower()
    out: list[int] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        name = (proc.info.get("name") or "").lower()
        cmd = " ".join(proc.info.get("cmdline") or []).replace("\\", "/").lower()
        is_gui = name in ("laspcem.exe", "laspcemapp.exe") and (
            (script and script in cmd) or (stem and stem in cmd))
        is_solver = name in ("mpiexec.exe", "phofem.exe") and bool(stem) and stem in cmd
        if is_gui or is_solver:
            out.append(proc.info["pid"])
    return out



def _kill_task(handle: dict[str, Any], sem_path: str) -> None:
    """取消时彻底停掉一次作业：GUI 进程树 + mpiexec/phofem + MPI 代理，15 s 内反复补杀。

    只 terminate GUI 会留下孤儿求解器；只杀求解器，GUI 会立刻开始下一轮自适应 —— 两头都要。
    """
    started = time.time()
    proc = handle.get("proc")
    if proc is not None:
        with contextlib.suppress(psutil.Error):
            for child in psutil.Process(proc.pid).children(recursive=True):
                _terminate_pid(child.pid)
        with contextlib.suppress(OSError, psutil.Error):   # 句柄可能已退出，杀不掉不算失败
            proc.kill()

    deadline = time.time() + 15
    while time.time() < deadline:
        left = _related_pids(handle.get("script_path", ""), sem_path)
        if not left:
            break
        for pid in left:
            # 先杀子进程（mpiexec 的子树里有 hydra_pmi_proxy / phofem），再杀本体
            with contextlib.suppress(psutil.Error):
                for child in psutil.Process(pid).children(recursive=True):
                    _terminate_pid(child.pid)
            _terminate_pid(pid)
        time.sleep(0.5)
    _kill_orphan_mpi_since(started)


def _entry_with_context(func, event: threading.Event, handle: dict,
                        owner: str = "", sem_path: str = ""):
    """把内部实现包一层：进线程先设上下文（取消信号/句柄 + 工程占用），出来清掉。

    工程占用登记是 P0 修复的关键：求解期间该 .sem 在 `project_registry` 里被登记，
    同步 export/report 的入口据此回 PROJECT_IN_USE，避免起第二个实例抢工程
    （`_project_in_use` 看不到 /session 实例，见模块 docstring）。
    """
    def entry(*args, **kwargs):
        """任务真正入口：进线程先设上下文并登记工程占用，出线程清掉。"""
        set_task_context(event, handle)
        project_registry.bind_thread(owner)
        if owner and sem_path:
            project_registry.acquire(sem_path, owner, "solve")
        try:
            return func(*args, **kwargs)
        finally:
            if owner and sem_path:
                project_registry.clear_owner(owner)
            project_registry.bind_thread("")
            clear_task_context()
    return entry


def _reap(task_id: str, snap: dict[str, Any] | None) -> None:
    """任务进入终态后丢掉取消信号/句柄/进度引用，避免长跑服务里几张表只增不减。"""
    if not snap or not snap.get("finished_at"):
        return
    with _events_lock:
        _cancel_events.pop(task_id, None)
        _handles.pop(task_id, None)
        _phases.pop(task_id, None)


def _reap_stale() -> int:
    """清掉「已从 TaskRunner 淘汰、却还留在本地三张表里」的条目。

    本地表（_phases/_cancel_events/_handles）原本只在 `laspcem_solve_query` 读到终态时
    才回收；调用方"提交后从不查询"或任务被 TTL/max_tasks 淘汰时，条目会永久残留。这里以 TaskRunner 的存活任务为基准兜底回收。
    """
    alive = {t.get("task_id") for t in _runner.list()}
    reaped = 0
    with _events_lock:
        stale = [tid for tid in _phases if tid not in alive]
        for tid in stale:
            _phases.pop(tid, None)
            _cancel_events.pop(tid, None)
            _handles.pop(tid, None)
            reaped += 1
    if len(_progress_cache) > 50:
        _progress_cache.clear()
    return reaped


def _cached_progress(sem_path: str, ttl: float = 2.0, since: float = 0.0) -> dict[str, Any]:
    """带 2 s 缓存的求解进度：`solve_progress` 要扫结果目录 + 枚举全表进程，
    轮询密集时太贵。读写都持 `_events_lock`，与其它表一致。

    `since`（任务 started_at）进缓存 key：同一工程前后两个任务的进度不能混用。
    """
    now = time.time()
    key = (sem_path, round(since, 3))
    with _events_lock:
        hit = _progress_cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = solve_progress(sem_path, since=since)
    with _events_lock:
        _progress_cache[key] = (now, value)
    return value


def kill_running_tasks(reason: str = "服务停止") -> int:
    """进程退出前收掉所有 RUNNING 的 LASPCEM 任务，返回处理条数。

    不做这件事的后果（审查）：`TaskRunner` 的 worker 是非 daemon 线程，
    `sys.exit` 后解释器会等它跑完（可能 30 分钟）；强杀则留下孤儿 GUI + mpiexec，
    而重启后内存任务表已丢，`laspcem_task_cancel` 拿不到 task_id 就再也清不掉。
    """
    handled = 0
    try:
        for task in _runner.list():
            if task.get("finished_at") is not None or task.get("status") != "RUNNING":
                continue
            tid = task.get("task_id") or ""
            sem = (task.get("metadata") or {}).get("sem_path") or ""
            event = _cancel_events.get(tid)
            if event is not None:
                event.set()
            if sem:
                _kill_task(_handles.get(tid) or {}, sem)
                handled += 1
    except Exception:  # noqa: BLE001 — 退出路径绝不能抛
        return handled
    return handled


def _submit_laspcem_task(func, resolved: str, metadata: dict[str, Any],
                         state: dict | None = None, **kwargs) -> dict[str, Any]:
    """校验后把任务丢进队列：返回 submitted_response 或错误响应。

    事件/句柄必须在 submit 之前建好并传进去 —— 否则 cancel 打不到已经在跑的任务。
    """
    # 与 TaskRunner 的 max_tasks 构成双闸门：这里先快速拒（不占 submit 路径、不进日志噪声），
    # 保留是有意的防御性冗余 —— 有测试 `test_queue_full_rejected` 锁定该行为。
    if _runner.pending_count() >= 20:
        return queue_full_response("LASPCEM_QUEUE_FULL", message="排队任务过多，请稍后再提交")
    event = threading.Event()
    handle: dict = {}
    state = state if state is not None else {}
    # state 必须显式传进任务体：它是"同一个 dict"，任务体写 phase/steps，查询读同一份
    owner = f"task:{uuid.uuid4().hex[:8]}"
    task_id = _runner.submit(_entry_with_context(func, event, handle, owner, resolved), resolved,
                             metadata=metadata, state=state, **kwargs)
    if task_id is None:
        return queue_full_response("LASPCEM_QUEUE_FULL", message="提交失败，请稍后重试")
    with _events_lock:
        _cancel_events[task_id] = event
        _handles[task_id] = handle
        _phases[task_id] = state
    resp = submitted_response(task_id, message="任务已提交（后台串行执行）", sem_path=resolved)
    if state.get("steps"):
        resp["steps"] = state["steps"]
    return resp


def _mark(steps: list[dict], name: str, status: str) -> None:
    """把 steps 里指定名字那一步的状态改成 status。"""
    for step in steps:
        if step["name"] == name:
            step["status"] = status


_DONE_STATES = ("SUCCEEDED", "SKIPPED")


def _steps_from_result(result: Any) -> list[dict]:
    """从任务体返回值里还原 steps（内存 state 被回收后的唯一来源）。

    `laspcem_solve_query` 拿到终态时会 `_reap(task_id, snap)` —— 顺手 pop 掉 `_phases`,
    于是之后 `laspcem_task_list` 读不到 steps，`_aggregate_steps([])` 返回 UNKNOWN，
    再回退到 runner 的 SUCCEEDED ⇒ **失败任务在列表里显示成功**（实测 SOLVE_NOT_SAVED
    的任务就是这样被报成 SUCCEEDED 的）。任务体 return 的 dict 里带着 steps，用它兜底。
    """
    if isinstance(result, dict):
        steps = result.get("steps")
        if isinstance(steps, list):
            return [s for s in steps if isinstance(s, dict)]
    return []


def _aggregate_steps(steps: list[dict]) -> str:
    """按 steps 聚合任务状态（顶层 runner status 只表示「任务体是否正常返回」，不聚合步骤）。

    实测：solve 失败时 TaskRunner 仍把任务记为 SUCCEEDED（任务体正常 return 了
    一个 success=False 的结果），`laspcem_task_list` 直接透传该状态会误报成功。
    """
    states = [str(s.get("status") or "").upper() for s in steps]
    if not states:
        return "UNKNOWN"
    if "FAILED" in states:
        return "FAILED"
    if "CANCELLED" in states:
        return "CANCELLED"
    if all(s in _DONE_STATES for s in states):
        return "SUCCEEDED"
    if any(s == "RUNNING" for s in states):
        return "RUNNING"
    return "PENDING"


def _should_retry_solve(result: dict) -> bool:
    """该不该自动重跑一次求解。

    实测（Rect400 / RectGSG8 两个工程）：求解器偶发在自适应阶段被掐断，只跑十几到几十秒，
    模型与设置都没有任何报错；同一工程重跑一次通常就能一路跑到 FREQ-SWEEP 结束。
    `run_laspcem_solve` 现在把这种情形判成 `SOLVER_EXITED_EARLY`（retryable），这里只认它。
    """
    return str(result.get("error_code") or "") == "SOLVER_EXITED_EARLY"


#: 每次尝试要留档的诊断键（提层后都在顶层；`post_dir_files` 是早退的关键信号）
_ATTEMPT_KEYS = ("error_code", "message", "stage", "solver_seconds",
                 "adapt_2d_iterations", "adapt_3d_iterations",
                 "post_dir_files", "last_solver_cmdline")


def _solve_attempt_summary(result: dict) -> dict:
    """把一次失败尝试压成可回溯的摘要（提层后的字段在顶层，直接读）。"""
    return {k: result.get(k) for k in _ATTEMPT_KEYS}


def _run_solve_chain(
    sem_path: str,
    setup_name: str = "",
    timeout_seconds: int = 7200,
    stall_seconds: float = 900.0,
    file_quiet_seconds: float = 300.0,
    then_export: bool = False,
    then_report: bool = False,
    export_path: str = "",
    report_name: str = "Sparameter_1",
    port_count: int = 0,
    state: dict | None = None,
    retry_on_early_exit: bool = True,
    retry_attempts: int = 2,
) -> dict[str, Any]:
    """任务体：求解 →（可选）导出 →（可选）建报告。后处理由服务端串，失败不吞前一步结果。"""
    steps = [{"name": "solve", "status": "PENDING"}]
    if then_export:
        steps.append({"name": "export", "status": "PENDING"})
    if then_report:
        steps.append({"name": "report", "status": "PENDING"})
    if state is not None:
        state["steps"] = steps
        state["phase"] = "solving"
    _mark(steps, "solve", "RUNNING")

    # 后处理要独占工程 ⇒ 求解这一步始终关 GUI（否则导出会撞 PROJECT_IN_USE）
    solve_r = run_laspcem_solve(sem_path, setup_name=setup_name,
                                timeout_seconds=timeout_seconds, close_gui=True,
                                stall_seconds=stall_seconds,
                                file_quiet_seconds=file_quiet_seconds)
    attempts = 1
    history: list[dict[str, Any]] = []
    # 早退（求解器在自适应阶段被掐）自动重跑：模型/设置没有任何报错，重跑通常能过。
    # 实测同一工程可能连续失败两次（ATT1dB：13:38 失败、13:39 重试又失败、14:00 第三次才过），
    # 所以默认给 2 次重试（合计最多 3 次），每次失败都留档到 attempts_history。
    try:                                  # schema 是 integer，但显式传 null/字符串不该炸
        extra_attempts = max(0, int(retry_attempts or 0))
    except (TypeError, ValueError):
        extra_attempts = 0
    max_attempts = 1 + extra_attempts
    while (retry_on_early_exit and _should_retry_solve(solve_r)
           and attempts < max_attempts):
        history.append({**_solve_attempt_summary(solve_r), "attempt": attempts})
        _mark(steps, "solve", "RUNNING")
        solve_r = run_laspcem_solve(sem_path, setup_name=setup_name,
                                    timeout_seconds=timeout_seconds, close_gui=True,
                                    stall_seconds=stall_seconds,
                                    file_quiet_seconds=file_quiet_seconds)
        attempts += 1
    # 恒给这两个键：只重试过才出现的话，消费方每次都要判空（契约成本）。
    # 没重试时 attempts=1、attempts_history=[]。
    solve_r["attempts"] = attempts
    solve_r["attempts_history"] = history
    solved_ok = solve_r.get("success") is True
    if not solved_ok:
        # “本来就已经求解过、被 LASPCEM 跳过”不算失败：工程里的解还在，后处理可以继续
        skipped = (solve_r.get("error_code") == "SOLVE_NOT_TRIGGERED"
                   and solve_r.get("skipped_likely") and is_solved(sem_path))
        solved_ok = bool(skipped)
    _mark(steps, "solve", "SUCCEEDED" if solved_ok else "FAILED")
    if not solved_ok:
        if state is not None:
            state["phase"] = "failed"
        # 失败后不执行的后续步骤要标 SKIPPED，不能留 PENDING（读起来像"还在跑"）
        for rest in ("export", "report"):
            _mark(steps, rest, "SKIPPED")
        return {"success": False,
                "error_code": solve_r.get("error_code") or "LASPCEM_SOLVE_FAILED",
                "message": f"求解失败，后续步骤未执行：{solve_r.get('message')}",
                "retryable": bool(solve_r.get("retryable")),
                "steps": steps, "solve_result": solve_r,
                "solve_attempts": attempts}

    out: dict[str, Any] = {"success": True, "steps": steps, "solve_result": solve_r,
                           "solve_attempts": attempts,
                           "solve_skipped": solve_r.get("success") is not True}

    # 后处理必须用**求解实际用的那个 setup**：求解脚本按 `RF` 跑，导出却按默认 `Setup1`
    # 拼解名（FEM_Setup1）⇒ LASPCEM 只报 "calculation result is no longer valid"、产物 0 字节
    used_setup = str(solve_r.get("setup_name") or setup_name or "")

    if then_export:
        if state is not None:
            state["phase"] = "exporting"
        _mark(steps, "export", "RUNNING")
        exp = export_laspcem_snp(sem_path, output_path=export_path, setup_name=used_setup)
        out["export_result"] = exp
        if exp.get("success") is not True:
            _mark(steps, "export", "FAILED")
            if state is not None:
                state["phase"] = "failed"
            # 导出失败后不会建报告 ⇒ 标 SKIPPED，别留 PENDING 像"还在跑"
            _mark(steps, "report", "SKIPPED")
            out.update({"success": False,
                        "error_code": exp.get("error_code") or "LASPCEM_EXPORT_FAILED",
                        "message": f"求解已完成，但导出失败：{exp.get('message')}",
                        "retryable": bool(exp.get("retryable"))})
            return out
        _mark(steps, "export", "SUCCEEDED")

    if then_report:
        if state is not None:
            state["phase"] = "reporting"
        _mark(steps, "report", "RUNNING")
        rep = build_laspcem_report(sem_path, setup_name=used_setup,
                                   report_name=report_name, port_count=port_count)
        out["report_result"] = rep
        if rep.get("success") is not True:
            _mark(steps, "report", "FAILED")
            if state is not None:
                state["phase"] = "failed"
            out.update({"success": False,
                        "error_code": rep.get("error_code") or "LASPCEM_REPORT_FAILED",
                        "message": f"求解已完成，但建报告失败：{rep.get('message')}",
                        "retryable": bool(rep.get("retryable"))})
            return out
        _mark(steps, "report", "SUCCEEDED")

    if state is not None:
        state["phase"] = "done"
    return out


def _run_solve_batch_chain(
    sem_path: str,
    sem_paths: list[str] | None = None,
    setup_name: str = "",
    timeout_seconds: int = 7200,
    stall_seconds: float = 900.0,
    file_quiet_seconds: float = 300.0,
    then_export: bool = True,
    export_dir: str = "",
    state: dict | None = None,
    retry_on_early_exit: bool = True,
    retry_attempts: int = 2,
) -> dict[str, Any]:
    """任务体：一批 .sem（一个 aedt 的多个 design）逐个「求解 → 导出」，部分失败不影响下游。

    为什么要有它：多 design 的 aedt 一次导入会出 N 个 .sem，以前得调 N 次
    run_laspcem_solve_async、各自成败还要人来汇总；这里一个 task_id 串完，
    失败项落到 per_sem[*].error_code，成功的产物直接给在 snp_paths。

    ⚠️ 第一个位置参数是 TaskRunner 固定塞进来的工程路径（= sem_paths[0]），
    真正的批量清单走 `sem_paths` 关键字参数；两者都给时以 sem_paths 为准。
    """
    paths = list(sem_paths) if sem_paths else ([sem_path] if sem_path else [])
    owner = project_registry.thread_owner()
    total = len(paths)
    steps = [{"name": Path(p).stem, "status": "PENDING"} for p in paths]
    if state is not None:
        state["steps"] = steps
        state["phase"] = "solving"
    per_sem: list[dict[str, Any]] = []
    for idx, (sem, step) in enumerate(zip(paths, steps, strict=False)):
        event = _ctx_event()
        if event is not None and event.is_set():
            step["status"] = "CANCELLED"
            for rest in steps[idx + 1:]:
                rest["status"] = "CANCELLED"
            per_sem.append({"sem_path": sem, "design": Path(sem).stem, "success": False,
                            "error_code": "TASK_CANCELLED", "message": "任务被取消，未执行"})
            break
        step["status"] = "RUNNING"
        if state is not None:
            state["phase"] = "solving"
            state["current_sem"] = sem       # 查询按它展示"当前在跑哪个 design"的进度
            state["index"] = idx + 1
        export_path = str(Path(export_dir) / f"{Path(sem).stem}.snp") if export_dir else ""
        if owner:
            project_registry.acquire(sem, owner, "solve")   # 逐个登记，别让并发的 export 抢同一个 .sem
        try:
            r = _run_solve_chain(sem, setup_name=setup_name, timeout_seconds=timeout_seconds,
                                 stall_seconds=stall_seconds,
                                 file_quiet_seconds=file_quiet_seconds,
                                 then_export=then_export, then_report=False,
                                 export_path=export_path, state=None,
                                 retry_on_early_exit=retry_on_early_exit,
                                 retry_attempts=retry_attempts)
        finally:
            if owner:
                project_registry.release(sem, owner)
        exp = r.get("export_result") or {}
        ok = r.get("success") is True
        per_sem.append({
            "sem_path": sem, "design": Path(sem).stem, "success": ok,
            "error_code": r.get("error_code"), "message": r.get("message"),
            "snp_path": exp.get("output_path") if ok else None,
            "data_rows": exp.get("data_rows"),
            "solve_attempts": r.get("solve_attempts"),
            "steps": r.get("steps"),
            "solve_result": r.get("solve_result"),
            "export_result": r.get("export_result"),
        })
        step["status"] = "SUCCEEDED" if ok else "FAILED"
    ok_n = sum(1 for rec in per_sem if rec.get("success"))
    if state is not None:
        state["phase"] = "done" if ok_n == total and len(per_sem) == total else "failed"
        state.pop("current_sem", None)
    failed = [rec for rec in per_sem if not rec.get("success")]
    out: dict[str, Any] = {
        "success": ok_n == total and len(per_sem) == total,
        "total": total, "succeeded": ok_n, "failed": total - ok_n,
        "per_sem": per_sem,
        "snp_paths": [rec["snp_path"] for rec in per_sem if rec.get("snp_path")],
        "steps": steps,
        "message": (f"批量求解：{ok_n}/{total} 个 design 完成"
                    + ("" if not failed else "（失败项看 per_sem[*].error_code）")),
    }
    if failed:
        # 顶层也要给个错误码，否则 laspcem_solve_query 只能落到兜底的 LASPCEM_SOLVE_FAILED
        out["error_code"] = str(failed[0].get("error_code") or "LASPCEM_BATCH_PARTIAL")
        out["retryable"] = any(bool((rec.get("solve_result") or {}).get("retryable")) for rec in failed)
    return out


@mcp.tool()
def run_laspcem_solve_async(
    sem_path: str,
    setup_name: str = "",
    timeout_seconds: int = 7200,
    stall_seconds: int = 900,
    file_quiet_seconds: int = 300,
    then_export: bool = False,
    then_report: bool = False,
    export_path: str = "",
    report_name: str = "Sparameter_1",
    port_count: int = 0,
    retry_on_early_exit: bool = True,
    retry_attempts: int = 2,
) -> dict[str, Any]:
    """提交 LASPCEM 求解任务（异步，立即返回 task_id）。

    用法：后台跑这个 sem 的求解；求解完顺便导出 sNp（then_export=True）；求解完建报告

    求解是最耗时的操作，所以只有它做成异步；**后处理由服务端串起来**：
    `then_export=True` / `then_report=True` 声明后，服务端会在求解完成后自动接着做，
    调用方只提交一次、用 `laspcem_solve_query` 查同一个 task_id 就能拿到全部结果。

    Args:
        sem_path: `.sem` 工程绝对路径。
        setup_name: 求解 setup 名；留空自动探测。传错名字会**立刻**返回 SETUP_NOT_FOUND（不进队列）。
        timeout_seconds: 求解超时（后台线程内生效）。
        stall_seconds: 卡死判定：求解器还在、但日志/工程文件这么久没写入 ⇒ SOLVE_STALLED；0 = 关闭。
            CPU 满烧但零 I/O（自旋/MPI 死等）也算卡死，判据见 file_quiet_seconds。
        file_quiet_seconds: CPU 在涨但文件这么久（默认 300 s）没写 ⇒ 开始怀疑自旋，累计到
            stall_seconds 判 `cpu_spin_no_io`。调小更早发现卡死，调大更宽容（长模态/超大网格）。
        then_export: 求解完成后自动导出 sNp（服务端执行，结果在 `export_result`）。
        then_report: 求解完成后自动建报告（结果在 `report_result`）。
        export_path: 指定 sNp 输出路径；留空落到默认产物目录（<result_dir>/export_laspcem_snp_<时间戳>.sNp，实际后缀按端口数 .s2p/.s4p）。
        report_name: 报告名，默认 Sparameter_1。
        port_count: 报告曲线端口数；0 = 自动（按 sNp 后缀推断，兜底 2）。
        retry_on_early_exit: 求解器在自适应阶段被提前终止（`SOLVER_EXITED_EARLY`）时自动重跑
            （默认 True）。实测这类中断模型/设置都没有报错，重跑通常能过。
        retry_attempts: 最多重跑几次（默认 2，合计最多 3 次）。实测同一工程可能连续失败两次，
            所以别设成 1。返回体 `solve_attempts` 是实际次数，`solve_result.attempts_history`
            是触发重试的每次失败摘要（阶段/轮数/产物数/当时命令行；不含最终一次，最终结果见 `solve_result` 本身）。

    Returns:
        {"success": True, "task_id": "…", "status": "QUEUED", "steps": ["solve","export"],
         "sem_path": "…", "message": "任务已提交"}
    """
    try:
        resolved = validate_file(sem_path, (".sem",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    # 参数校验在提交阶段同步做：错名字不该先占一个队列位、跑起来才失败
    bad_setup = _check_explicit_setup(resolved, setup_name)
    if bad_setup:
        return bad_setup

    steps = [{"name": "solve"}]
    if then_export:
        steps.append({"name": "export"})
    if then_report:
        steps.append({"name": "report"})

    resp = _submit_laspcem_task(
        _run_solve_chain, resolved,
        metadata={"sem_path": resolved, "setup_name": setup_name, "operation": "solve",
                  "steps": [s["name"] for s in steps]},
        state={"phase": "queued", "steps": steps},
        setup_name=setup_name, timeout_seconds=timeout_seconds,
        stall_seconds=stall_seconds, file_quiet_seconds=file_quiet_seconds,
        then_export=then_export, then_report=then_report,
        export_path=export_path, report_name=report_name, port_count=port_count,
        retry_on_early_exit=retry_on_early_exit,
        retry_attempts=retry_attempts,
    )
    if resp.get("success"):
        resp["setup_name"] = setup_name
        resp["steps"] = [s["name"] for s in steps]
    return resp


@mcp.tool()
def run_laspcem_solve_batch_async(
    sem_paths: list[str],
    setup_name: str = "",
    then_export: bool = True,
    export_dir: str = "",
    timeout_seconds: int = 7200,
    stall_seconds: int = 900,
    file_quiet_seconds: int = 300,
    retry_on_early_exit: bool = True,
    retry_attempts: int = 2,
) -> dict[str, Any]:
    """批量求解 + 导出：一次提交多个 .sem（如 import_aedt_as_sem 返回的 sem_paths），串行跑完逐个出 sNp。

    用法：把 Rect400 的两个 design 一起求解并导出

    多 design 的 aedt 导入后会得到 N 个 .sem，用这个工具一个 task_id 串完：
    不需要逐个提交、也不用自己汇总成败 —— 失败项看 `per_sem[*].error_code`，
    成功的产物直接给在 `snp_paths`。

    Args:
        sem_paths: `.sem` 绝对路径列表（≥1，重复项自动去重）。
        setup_name: setup 名；留空各自自动探测。显式传时**每个**工程都必须有这个 setup，否则立刻报错。
        then_export: 每个工程求解完成后自动导出 sNp（默认 True）。
        export_dir: sNp 输出目录；空 = 默认产物目录。非空时文件名取 `<sem 文件名>.s<N>p`。
        timeout_seconds: 单个工程求解超时。
        stall_seconds: 单个工程卡死判定（0 = 关闭）。
        file_quiet_seconds: CPU 在涨但文件这么久没写 ⇒ 开始算自旋，累计到 stall_seconds 判卡死。
        retry_on_early_exit: 求解器在自适应阶段被提前终止（SOLVER_EXITED_EARLY）时自动重跑。
        retry_attempts: 最多重跑几次（默认 2，合计最多 3 次），策略同 run_laspcem_solve_async。

    Returns:
        {"success": True, "task_id": "…", "status": "QUEUED", "total": 2,
         "sem_paths": [...], "steps": ["<design1>", "<design2>"], "message": "…"}
        查询用 `laspcem_solve_query(task_id=…)`；完成体里 `per_sem` 每项含
        sem_path/design/success/snp_path/data_rows/error_code，另有 `snp_paths` 汇总。
    """
    if not sem_paths:
        return error_response("INVALID_PARAMETERS", "sem_paths 不能为空",
                              hint="先 import_aedt_as_sem 拿 sem_paths，或直接传 .sem 路径列表")

    resolved_list: list[str] = []
    for raw in sem_paths:
        try:
            one = validate_file(raw, (".sem",))
        except (FileNotFoundError, ValueError) as exc:
            return error_response("INVALID_PATH", str(exc), sem_path=str(raw or ""))
        if one not in resolved_list:
            resolved_list.append(one)
    if not resolved_list:
        return error_response("INVALID_PARAMETERS", "sem_paths 里没有可用的 .sem")

    # 导出目录提前建好：LASPCEM 只认已存在的目录，否则每个 design 都会白跑一次求解才报导出失败
    if export_dir:
        try:
            Path(export_dir).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return error_response("INVALID_PATH", f"export_dir 不可用：{exc}", export_dir=export_dir)

    # 显式 setup 名要每个都认；不认就别排队（等半小时才发现名字错最贵）
    for one in resolved_list:
        bad_setup = _check_explicit_setup(one, setup_name)
        if bad_setup:
            bad_setup["sem_path"] = one
            return bad_setup
    for one in resolved_list:
        held = _project_in_use(one)
        if held:
            return _busy_response(held, "批量求解")

    steps = [{"name": Path(p).stem, "status": "PENDING"} for p in resolved_list]
    resp = _submit_laspcem_task(
        _run_solve_batch_chain, resolved_list[0],
        metadata={"sem_paths": resolved_list, "sem_path": resolved_list[0],
                  "setup_name": setup_name, "operation": "solve_batch",
                  "steps": [Path(p).stem for p in resolved_list]},
        state={"phase": "queued", "steps": steps},
        setup_name=setup_name, timeout_seconds=timeout_seconds,
        stall_seconds=stall_seconds, file_quiet_seconds=file_quiet_seconds,
        then_export=then_export, export_dir=export_dir,
        sem_paths=resolved_list,          # 第一个位置参数由 TaskRunner 塞 sem_paths[0]
        retry_on_early_exit=retry_on_early_exit, retry_attempts=retry_attempts,
    )
    if resp.get("success"):
        resp["total"] = len(resolved_list)
        resp["sem_paths"] = resolved_list
        resp["steps"] = [Path(p).stem for p in resolved_list]
        resp["message"] = f"批量求解任务已提交（{len(resolved_list)} 个 design，后台串行执行）"
    return resp


# 具体实现已提到公共层（CST / EDI 的 query 复用同一套），旧名保留给既有测试与调用方
_bounded_wait = bounded_wait


@mcp.tool()
def laspcem_solve_query(task_id: str, wait_seconds: int = 0) -> dict[str, Any]:
    """查询 LASPCEM 求解任务（配合 run_laspcem_solve_async 的 task_id）。

    运行中回传 `phase`（solving/exporting/reporting）、`elapsed_seconds`、`adapt_iterations`、
    `last_log_line`，以及三个「还在动吗」的判据：`log_age_seconds`（日志多久没写）、
    `sem_age_seconds`、`solver_cpu_busy_pct`（≈100 且日志不动 ⇒ 在自旋，不是在算），
    还有 `solver_rank_expected/actual`（mpiexec -n N 与实际 phofem 数）。
    完成后回传 `solve_result` 以及服务端串出来的 `export_result` /
    `report_result`（取决于提交时的 then_* 参数）；批量任务的完成体是
    `per_sem[]` + `snp_paths`，运行中另有 `batch_index` 表示在跑第几个 design。

    Args:
        task_id: run_laspcem_solve_async 返回的 task_id。
        wait_seconds: 阻塞等待上限（秒），默认 0 = 立即返回快照；会被 clamp 到 [0, 120]。
            短求解（导出、已完成的求解）可以用它一次拿到终态；超过 120 s 的求解仍应轮询。
    """
    _bounded_wait(task_id, wait_seconds, _runner.snapshot)
    snap = _runner.snapshot(task_id)
    if snap is None:
        # 顶层 status 与 CST/EDI 的 *_query 对齐（那边都回 status），按 status 判断的
        # 调用方不会拿到 None（实测：只有这里缺）
        resp = error_response("TASK_NOT_FOUND", "任务不存在、已过期或服务已重启",
                             task_id=task_id)
        resp["status"] = "UNKNOWN"
        return resp

    status = snap.get("status")
    if status == "CANCELLED":
        _reap(task_id, snap)
        resp = error_response("TASK_CANCELLED", snap.get("error") or "任务已取消",
                             task_id=task_id)
        resp["status"] = "CANCELLED"
        return resp

    with _events_lock:
        state = dict(_phases.get(task_id) or {})
    if not snap.get("finished_at"):
        out: dict[str, Any] = {"success": True, "task_id": task_id, "status": status,
                               "completed": False, "message": "任务进行中"}
        if state.get("phase"):
            out["phase"] = state["phase"]
        if state.get("steps"):
            out["steps"] = state["steps"]
        if snap.get("started_at"):
            out["elapsed_seconds"] = round(time.time() - snap["started_at"], 1)
        # 批量任务：取任务体登记的「当前在跑哪个 design」，否则进度永远停在第一个工程
        sem = state.get("current_sem") or (snap.get("metadata") or {}).get("sem_path")
        if sem:
            # 只算本次任务开始后的日志，避免把上一个任务的 Iter/末行当成本次进度
            out.update(_cached_progress(sem, since=snap.get("started_at") or 0.0))
            if state.get("index"):
                out["batch_index"] = state["index"]
        return out

    _reap(task_id, snap)
    result = snap.get("result")
    if isinstance(result, dict) and result.get("success") is False:
        resp = error_response(result.get("error_code") or "LASPCEM_SOLVE_FAILED",
                              result.get("message") or "任务失败",
                              task_id=task_id)
        # 业务失败：任务本身可能记为 SUCCEEDED（跑完了但求解/导出结果失败），
        # 顶层 status 按业务结论给 FAILED，原始任务态留在 details 里
        resp["status"] = "FAILED"
        resp["details"]["task_status"] = status
        # 失败体也要透出"跑了几次/可不可重试"：只透 steps+各阶段结果的话，
        # 调用方拿到 SOLVER_EXITED_EARLY 还得再翻 solve_result 才知道重试过几次。
        for key in ("steps", "solve_result", "export_result", "report_result",
                    "solve_attempts", "solve_skipped", "retryable",
                    "per_sem", "snp_paths", "total", "succeeded", "failed", "sem_paths"):
            if key in result:
                resp[key] = result[key]
        # 外层 hint 是错误码词典查的（SOLVE_TIMEOUT → do_not_retry），内层 solve_result
        # 明确 retry_safe；不覆盖会让 agent 误判「不可重试」
        inner_hint = (result.get("solve_result") or {}).get("hint")
        if inner_hint:
            resp["hint"] = inner_hint
        return resp

    out = {"success": True, "task_id": task_id, "status": status, "completed": True,
           "phase": "done", "message": "任务完成"}
    if isinstance(result, dict):
        for key in ("steps", "solve_result", "export_result", "report_result",
                    "solve_skipped", "solve_attempts",
                    "per_sem", "snp_paths", "total", "succeeded", "failed", "sem_paths"):
            if key in result:
                out[key] = result[key]
    return out


@mcp.tool()
def laspcem_task_cancel(task_id: str) -> dict[str, Any]:
    """取消 LASPCEM 求解任务（求解/导出/建报告 任一阶段都能取消）。

    取消后：等待循环立刻收手、跳过补保存，并结束 LASPCEM GUI 与它的 mpiexec/phofem/MPI 代理。

    Args:
        task_id: run_laspcem_solve_async 返回的 task_id。
    """
    snap = _runner.snapshot(task_id)
    if snap is None:
        return error_response("TASK_NOT_FOUND", "任务不存在、已过期或服务已重启", task_id=task_id)
    if snap.get("finished_at"):
        return error_response("TASK_ALREADY_FINISHED", "任务已结束，无法取消",
                             task_id=task_id, status=snap.get("status"))

    sem = (snap.get("metadata") or {}).get("sem_path", "")
    handle = _handles.get(task_id) or {}
    event = _cancel_events.get(task_id)

    def _do_kill() -> None:
        """取消回调：置取消信号并杀该任务相关的 GUI/求解器进程。"""
        if event is not None:
            event.set()
        if sem:
            _kill_task(handle, sem)

    ok, cancel_msg = _runner.cancel(task_id, kill=_do_kill)
    if not ok:
        return error_response("TASK_ALREADY_FINISHED", cancel_msg or "任务已结束，无法取消",
                             task_id=task_id, status=(_runner.snapshot(task_id) or {}).get("status"))
    with _events_lock:
        # 三张表一起回收：_reap_stale 以 _phases 为基准找 stale，只 pop _phases
        # 会让 _handles（含 GUI 句柄）/_cancel_events 永远扫不到
        _phases.pop(task_id, None)
        _cancel_events.pop(task_id, None)
        _handles.pop(task_id, None)
    return {"success": True, "task_id": task_id, "status": "CANCELLED",
            "message": cancel_msg}


@mcp.tool()
def laspcem_task_list() -> dict[str, Any]:
    """列出 LASPCEM 后台任务（含 operation=solve、phase、steps、状态与耗时）。

    返回 `{success, total, tasks, reaped_stale}`。
    """
    reaped = _reap_stale()
    tasks = []
    for snap in _runner.list():
        meta = snap.get("metadata") or {}
        with _events_lock:
            state = dict(_phases.get(snap.get("task_id")) or {})
        result = snap.get("result")
        steps_detail = state.get("steps") or _steps_from_result(result)
        status = _aggregate_steps(steps_detail)
        # 排队/未开始时 steps 还没状态（UNKNOWN/PENDING），回退到 runner 的真实状态（QUEUED/RUNNING）；
        # 但「任务体已返回 success=false」必须报 FAILED —— runner 那条 SUCCEEDED 只代表任务体正常返回
        if status in ("UNKNOWN", "PENDING"):
            status = "FAILED" if isinstance(result, dict) and result.get("success") is False else snap.get("status")
        item = {
            "task_id": snap.get("task_id"),
            # status = 按 steps 聚合的真实状态（steps 还没状态时回退 runner_status）
            "status": status,
            "runner_status": snap.get("status"),
            "operation": meta.get("operation", ""),
            "sem_path": meta.get("sem_path", ""),
            # metadata.steps 存的是名字列表；state.steps 是 [{name,status}]
            "steps": meta.get("steps") or [s.get("name") for s in steps_detail],
            "steps_detail": steps_detail,
            "created_at": snap.get("created_at"),
            "started_at": snap.get("started_at"),
            "finished_at": snap.get("finished_at"),
            "error": snap.get("error"),
        }
        if state.get("phase"):
            item["phase"] = state.get("phase")
        if isinstance(result, dict) and result.get("success") is False:
            item["error_code"] = result.get("error_code")
            item["message"] = result.get("message")
        # 恒给这三个键（没失败时 None）：只在失败任务上出现的话，按 status 扫表的调用方
        # 每次都要 item.get(...) 判空 —— 今天统一成固定字段。
        item["error_code"] = item.get("error_code")
        item["message"] = item.get("message")
        item["retryable"] = result.get("retryable") if isinstance(result, dict) else None
        tasks.append(item)
    return {"success": True, "total": len(tasks), "tasks": tasks,
            "reaped_stale": reaped}


# ── 孤儿进程清理（服务重启/强杀后唯一的收拾手段）────────────────────────

#: LASPCEM 求解器相关进程名 —— 它们的 cmdline 常常不含工程路径（判不出归属）
_SOLVER_NAMES = frozenset({"mpiexec.exe", "phofem.exe", "hydra_pmi_proxy.exe"})

_SEM_RE = re.compile(r'[^\s"\']+\.sem\b', re.IGNORECASE)


def _sem_of_process(cmd: str) -> str:
    """尽力判定一个 LASPCEM 相关进程属于哪个 .sem（判不出返回空串）。

    两种 GUI 形态：cmdline 直接带 .sem；或 `laspcem.exe /session <临时脚本>` ——
    工程路径只写在脚本内容里（`async_solve._related_pids` 的实测注释就是这点）。
    """
    hits = _SEM_RE.findall(cmd)
    if hits:
        return hits[0]
    if "/session" in cmd.lower():
        parts = cmd.split()
        for i, tok in enumerate(parts):
            if tok.lower() == "/session" and i + 1 < len(parts):
                script = parts[i + 1].strip('"')
                try:
                    text = Path(script).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    return ""
                inner = _SEM_RE.findall(text)
                if inner:
                    return inner[0]
    return ""


@mcp.tool()
def laspcem_cleanup_orphans(sem_path: str = "", dry_run: bool = False,
                            include_unattributed: bool = False) -> dict[str, Any]:
    """清理残留的 LASPCEM 进程（GUI / mpiexec / phofem / MPI 代理）。

    服务重启或强杀后内存任务表已丢失，`laspcem_task_cancel` 拿不到 task_id，
    这些孤儿会一直占 CPU 和工程目录。本工具按工程精确定位并终止它们。

    用法：服务重启后收拾残留；求解卡死时手工清场

    Args:
        sem_path: 只清理这个工程的残留；留空 = 清理所有「能判定归属、且不属于在跑任务」的进程。
        dry_run: True 只报告要杀谁、不动手（建议先跑一次看清）。
        include_unattributed: True 时连**判定不出归属**的 `laspcem.exe` 也清（cmdline 里没有
            工程路径的实例，例如 `open_laspcem_project` 起的、LASPCEM re-exec 后丢掉参数的）。
            默认 False：用户自己 File→Open 打开的窗口 cmdline 同样是纯 `laspcem.exe`，
            默认保守跳过；确认没有人工窗口时再开这个开关。

    Returns:
        {"success": True, "dry_run": False, "killed": [{pid,name,sem_path,reason}],
         "skipped": [...], "active_sems": [...]}
    """
    want = project_registry.canon(sem_path)
    try:
        want_stem = Path(sem_path).stem.lower() if sem_path else ""
    except (OSError, ValueError):
        want_stem = ""

    active_sems: set[str] = set()
    for task in _runner.list():
        if task.get("finished_at") is not None:
            continue
        active_sems.add(project_registry.canon((task.get("metadata") or {}).get("sem_path", "")))
    active_stems = {Path(s).stem.lower() for s in active_sems if s}

    killed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        name = (proc.info.get("name") or "").lower()
        if name not in ("laspcem.exe", "laspcemapp.exe", "mpiexec.exe",
                        "phofem.exe", "hydra_pmi_proxy.exe"):
            continue
        cmd = " ".join(proc.info.get("cmdline") or [])
        pid = proc.info.get("pid")
        owner_sem = _sem_of_process(cmd)
        owner_key = project_registry.canon(owner_sem) if owner_sem else ""

        # 求解器类进程（mpiexec / phofem / hydra）的 cmdline 里常常**没有工程路径**：
        # 实测 `phofem Design ADAPTIVE-MESH`、`hydra_pmi_proxy --usize -1 --auto-cleanup 1`。
        # 这类既判不出归属、也匹配不到工程 stem，旧代码直接静默 continue ⇒
        # 「重启后清理孤儿」这个主用途正好漏掉最关键的求解器本体。
        if not owner_key and name in _SOLVER_NAMES:
            if want:
                skipped.append({"pid": pid, "name": proc.info.get("name"), "sem_path": "",
                                "reason": "求解器类进程但 cmdline 无工程路径，无法确认属于该工程，保守跳过"})
                continue
            if active_sems:
                skipped.append({"pid": pid, "name": proc.info.get("name"), "sem_path": "",
                                "reason": "当前有在跑的任务，无法确认归属，保守跳过"})
                continue
            item = {"pid": pid, "name": proc.info.get("name"), "sem_path": "",
                    "reason": "dry_run" if dry_run else "terminated"}
            if dry_run:
                killed.append(item)          # dry_run 里 killed = 「将要清掉的」
                continue
            try:
                psutil.Process(pid).terminate()
                killed.append(item)
            except (psutil.Error, OSError) as exc:
                item["reason"] = f"terminate 失败：{exc}"
                skipped.append(item)
            continue

        # 目标筛选：给了工程 ⇒ 只动归属该工程的（判不出归属时用 stem 兜底）
        if want:
            if owner_key:
                if owner_key != want:
                    continue
            elif not (want_stem and want_stem in cmd.lower()):
                continue
        else:
            # 未指定工程：只动「能判定归属」的；判不出归属的不碰（保守，避免误杀手动开的窗口）。
            # 但必须**记录**下来：cmdline 读不出工程路径的实例（如 /session 的临时脚本已被删）
            # 属于"我看到了但没敢动"，不能静默吞掉（复核，与 solver 分支口径一致）。
            if not owner_key:
                if include_unattributed and name == "laspcem.exe":
                    # reason 与其它分支保持同一口径：dry_run 就写 "dry_run"，
                    # 否则报告里看不出"这只是个预览"
                    killed.append({"pid": pid, "name": proc.info.get("name"), "sem_path": "",
                                   "reason": "dry_run" if dry_run
                                   else "显式要求清理无归属实例（include_unattributed）"})
                    if not dry_run:
                        _terminate_pid(pid)
                    continue
                skipped.append({"pid": pid, "name": proc.info.get("name"), "sem_path": "",
                                "reason": "cmdline 无工程路径（可能 /session 脚本已删），保守跳过"})
                continue
            if owner_key in active_sems:
                skipped.append({"pid": pid, "name": proc.info.get("name"),
                                "sem_path": owner_sem, "reason": "有正在跑的任务，别杀"})
                continue

        # 该工程的求解任务正在跑时一律不动（活任务应走 laspcem_task_cancel）。
        # 复核：原来的 `and owner_key != want` 让「显式指定正在求解的工程」
        # 这个**最该保护**的场景漏过守卫 —— want 分支里 owner_key 已等于 want，
        # 条件恒 False，于是会 terminate 掉活着的求解器。
        if owner_key in active_sems:
            skipped.append({"pid": pid, "name": proc.info.get("name"), "sem_path": owner_sem,
                            "reason": "该工程有正在跑的任务，别杀（要停请用 laspcem_task_cancel）"})
            continue
        if not owner_key and want_stem and want_stem in active_stems:
            skipped.append({"pid": pid, "name": proc.info.get("name"),
                            "sem_path": "", "reason": "该工程有正在跑的任务，别杀"})
            continue

        item = {"pid": pid, "name": proc.info.get("name"), "sem_path": owner_sem,
                "reason": "dry_run" if dry_run else "terminated"}
        if dry_run:
            killed.append(item)
            continue
        try:
            psutil.Process(pid).terminate()
            killed.append(item)
        except (psutil.Error, OSError) as exc:
            item["reason"] = f"terminate 失败：{exc}"
            skipped.append(item)

    return {"success": True, "dry_run": bool(dry_run), "killed": killed, "skipped": skipped,
            "active_sems": sorted(s for s in active_sems if s),
            "message": ("仅报告（dry_run），未终止任何进程" if dry_run
                        else f"已终止 {len(killed)} 个残留进程")}
