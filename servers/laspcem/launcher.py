"""LASPCEM 工具 — 启动软件 / 打开 .sem 工程 / 求解 / 导出 S 参数 / 建报告。

LASPCEM 无 COM/gRPC 接口，程序化入口是内嵌 Python 脚本（app/cem/report 全局对象），
通过命令行 `laspcem /session <脚本>` 执行（等价于 GUI 的 Run Script，实测会真正跑求解，
FEMAnalyze 会拉起 mpiexec + phofem.exe 求解器）。
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import psutil

from servers import mcp
from servers.laspcem import project_registry
from servers.laspcem.config import (
    find_laspcem_exe,
    find_laspcem_processes,
    laspcem_is_running,
)
from servers.laspcem.script_gen import (
    build_export_snp_script,
    build_import_aedt_script,
    build_report_script,
    build_save_script,
    build_solve_script,
    default_log_path,
)
from servers.laspcem.setup_reader import (
    detect_port_count,
    detect_setup_name,
    detect_setup_names,
    detect_setup_names_from_aedt,
    detect_solution_names,
    extract_design_variables,
    is_solved,
    read_setup_report,
    read_sweep_info,
    split_setup_name,
)
from servers.utils import (
    build_artifact,
    build_file_link,
    default_result_path,
    error_response,
    prune_old_files,
    require_nonempty,
    result_dir,
    validate_file,
)


def _resolve_exe(laspcem_path: str) -> tuple[str | None, dict | None]:
    """定位并校验 laspcem.exe；失败返回 (None, error_dict)。"""
    exe = (laspcem_path or "").strip() or find_laspcem_exe()
    if not exe:
        return None, error_response(
            "LASPCEM_NOT_FOUND",
            "未定位到 laspcem.exe；请设置 LASPCEM_PATH 环境变量，或确认已安装 LASPCEM",
            hint="自动检测顺序：环境变量 LASPCEM_PATH → 注册表卸载项（DisplayName 含 LASPCEM）→ 注册表 .sem 文件关联")
    exe_path = Path(exe).expanduser()
    if not exe_path.is_file():
        return None, error_response("LASPCEM_NOT_FOUND", f"laspcem.exe 不存在: {exe_path}")
    return str(exe_path), None


@mcp.tool()
def launch_laspcem(laspcem_path: str = "") -> dict[str, Any]:
    """启动 LASPCEM 电磁仿真软件。已运行时返回状态，不重复启动。

    用法："打开 LASPCEM"、"启动 laspcem"

    Args:
        laspcem_path: laspcem.exe 路径，默认自动检测（LASPCEM_PATH → 注册表卸载项 → 注册表 .sem 关联）。

    Returns:
        {"success": True, "started": bool, "already_running": bool, "exe": "...", "message": "..."}
    """
    exe, err = _resolve_exe(laspcem_path)
    if err:
        return err

    already = laspcem_is_running()
    if not already:
        try:
            subprocess.Popen([exe], cwd=str(Path(exe).parent),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            return error_response("LAUNCH_FAILED", f"无法启动 laspcem.exe: {exc}")

    return {
        "success": True,
        "started": not already,
        "already_running": already,
        "exe": exe,
        "message": "LASPCEM 已在运行，未重复启动" if already else "LASPCEM 已启动",
    }


def _same_path(a: str, b: str) -> bool:
    """两个路径是否指向同一个文件（大小写/相对路径不敏感）。"""
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except OSError:
        return False


@mcp.tool()
def open_laspcem_project(sem_path: str, laspcem_path: str = "",
                         force_new_instance: bool = False) -> dict[str, Any]:
    """在 LASPCEM 中打开 .sem 工程文件（GUI 打开与后台求解互斥，先求解后打开）。

    等价于双击 .sem 文件：laspcem.exe "<sem_path>"。

    ⚠️ 实测：LASPCEM **没有进程间投递**（无 COM/gRPC/IPC），带文件启动一律新起
    一个 GUI 进程，不会交给已在跑的实例。所以本工具默认做「同工程去重」——目标 .sem 已经在
    某个实例的命令行里就直接复用、不再起新实例（返回 reused_existing=True + 该实例 pid）；
    要强制新开实例传 force_new_instance=True。返回里 running_instances 给出调用后的实例 PID 列表。

    用法："在 LASPCEM 中打开 C:/Users/xx/demo.sem"、"用 laspcem 打开这个工程"

    Args:
        sem_path: .sem 工程文件绝对路径。
        laspcem_path: laspcem.exe 路径，默认自动检测。
        force_new_instance: 该工程已在某实例中打开时也强制再起一个新实例（默认 False）。

    Returns:
        {"success": True, "exe": "...", "project": "<绝对路径>", "reused_existing": bool,
         "new_instance": bool, "pid": int | None, "running_instances": [pid, ...], "message": "..."}
    """
    try:
        resolved = validate_file(sem_path, (".sem",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    exe, err = _resolve_exe(laspcem_path)
    if err:
        return err

    procs = find_laspcem_processes()
    if not force_new_instance:
        for proc in procs:
            if proc["project"] and _same_path(proc["project"], resolved):
                return {
                    "success": True,
                    "exe": exe,
                    "project": resolved,
                    "reused_existing": True,
                    "new_instance": False,
                    "pid": proc["pid"],
                    "running_instances": [p["pid"] for p in procs],
                    "message": f"该工程已在 LASPCEM(PID {proc['pid']}) 中打开，未重复启动",
                }

    try:
        child = subprocess.Popen([exe, resolved], cwd=str(Path(exe).parent),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # 只按 spawn 报成功会误导：实测有实例起来 12 s 就自己退了（锁/工程问题），工具却已回 success。
        # 这里等 3 s 再看一眼，进程没了就如实报错。
        time.sleep(3)
    except OSError as exc:
        return error_response("LAUNCH_FAILED", f"无法启动 laspcem.exe: {exc}")
    if child.poll() is not None:
        return error_response(
            "LAUNCH_EXITED",
            f"LASPCEM 实例启动后 3 s 内就退出了（exit_code={child.returncode}），工程大概率没打开",
            hint=("先用 close_laspcem_project（必要时带 include_script_sessions=True）关掉该工程"
                  "其他实例再试；再不行看 GUI 是否提示缺文件/锁冲突/版本不匹配"),
            pid=child.pid, exit_code=child.returncode)

    existing = ", ".join(str(p["pid"]) for p in procs) or "无"
    return {
        "success": True,
        "exe": exe,
        "project": resolved,
        "reused_existing": False,
        "new_instance": True,
        "pid": child.pid,
        "alive_after_3s": True,          # 只证明"起来后 3 s 还活着"，之后自退工具看不到
        "running_instances": [p["pid"] for p in procs] + [child.pid],
        "message": (f"LASPCEM 无进程间打开接口，已新起实例 PID {child.pid} 打开 {resolved}"
                    f"（此前已有实例：{existing}）"),
    }


@mcp.tool()
def close_laspcem_project(sem_path: str, force: bool = False,
                          include_script_sessions: bool = False) -> dict[str, Any]:
    """关闭在 LASPCEM 中打开某个 .sem 的 GUI 实例（等价于关窗口）。

    LASPCEM 没有进程间 IPC，只能按「谁的 cmdline 里带这个工程」定位实例。
    与 `export_laspcem_snp` / `build_laspcem_report` 的关系：工程被 GUI 打开期间它们一律回
    `PROJECT_IN_USE`，关掉之后立刻可用（不必等到进程自然退出）。

    用法："把这个工程的 LASPCEM 窗口关掉"、"关闭 CPW_SL.sem 的实例"

    Args:
        sem_path: .sem 工程文件绝对路径。**不要求文件仍然存在** —— 工程被删/改名后
            LASPCEM 实例的 cmdline 仍可能指向原路径，这种残留更要能关掉。
        force: True 时 terminate 超时后再 kill；默认只 terminate 并等 5 s。
        include_script_sessions: True 时把 `laspcem.exe /session <脚本>` 起的实例也算进来。
            这类实例 cmdline 里只有脚本路径、没有 .sem（服务端求解/导出就是这么起的），
            按工程路径匹配不到，实测只能强杀。默认 False = 不动它们（避免误关
            别人手工开的窗口）。

    Returns:
        {"success": True, "project": "<绝对路径>", "closed": [pid, ...],
         "remaining": [pid, ...], "message": "..."}
        `closed` 为空 = 没有实例在打开该工程（不算失败）。
    """
    raw = (sem_path or "").strip()
    if not raw:
        return error_response("INVALID_PATH", "sem_path 不能为空")
    if Path(raw).suffix.lower() != ".sem":
        return error_response("INVALID_PATH", f"文件扩展名必须是 ('.sem',): {raw}")
    # 这里**不**调 validate_file：那个会校验文件存在，而"关掉一个文件已被删除的工程"
    # 恰恰是需要的场景。匹配仍走 _same_path（不依赖文件存在）。
    try:
        resolved = os.path.abspath(raw)
    except OSError:
        resolved = raw

    closed: list[int] = []
    failed: list[dict[str, Any]] = []
    matched_scripts: list[int] = []
    for proc in find_laspcem_processes():
        proj = proc.get("project") or ""
        matched = bool(proj) and _same_path(proj, resolved)
        if not matched and include_script_sessions and not proj:
            if "/session" in (proc.get("cmdline") or "").lower():
                matched = True
                matched_scripts.append(int(proc.get("pid")))
        if not matched:
            continue
        pid = proc.get("pid")
        try:
            p = psutil.Process(int(pid))
            p.terminate()
            try:
                p.wait(timeout=5)
            except psutil.TimeoutExpired:
                if not force:
                    failed.append({"pid": pid, "reason": "terminate 超时（需要时传 force=True 强杀）"})
                    continue
                p.kill()
                p.wait(timeout=5)
            closed.append(int(pid))
        except (psutil.Error, OSError) as exc:
            failed.append({"pid": pid, "reason": str(exc)[:60]})

    remaining = [p.get("pid") for p in find_laspcem_processes()
                 if p.get("project") and _same_path(p["project"], resolved)]
    resp: dict[str, Any] = {
        "success": True,
        "project": resolved,
        "closed": closed,
        "remaining": remaining,
        "message": (f"已关闭 {len(closed)} 个打开该工程的实例（PID {closed}）" if closed
                    else "没有实例在打开该工程（可能已关闭）；若这是任务被打断留下的 "
                         "`laspcem.exe /session <脚本>` 实例，传 include_script_sessions=True 再关，"
                         "或直接用 laspcem_cleanup_orphans"),
    }
    if failed:
        resp["details"] = {"failed": failed}
    return resp


#: 脚本临时文件保留时长（秒）。laspcem `/session` 是把脚本喂给 GUI 的 Python 宿主，宿主启动后
#: 可能还会回读文件，所以不能在函数返回时立刻删（会把正在读的脚本抽掉），改为按 TTL 清旧的。
_LASP_PY_TTL = 86400


def _prune_old_scripts(ttl_seconds: int = _LASP_PY_TTL) -> None:
    """清掉 result_dir 里超过 TTL 的 `laspcem_*.py`（mkstemp 产物，没有保留价值）。

    这些脚本以前落在 %TEMP%。挪到 MCP_RESULT_DIR 后不再有系统临时目录的「重启/清理」兜底，
    不主动清就会一直堆在产物目录里。
    """
    prune_old_files(result_dir(), "laspcem_*.py", ttl_seconds)


def _run_script(exe: str, script_text: str, timeout_seconds: int, background: bool = False) -> tuple[str, str | None, int | None]:
    """写脚本到临时文件并执行，阻塞到完成。

    求解用 `/session`（阻塞、会起 GUI），`/background /session` 是非阻塞的、跑完拿不到结果。
    返回 (脚本路径, 错误, 退出码)。错误为 "timeout"（超时被强杀）或 OSError 文本；None = 正常退出。
    ⚠️ 退出码 0 **不代表**脚本里的 API 成功：/session 只是把脚本喂给 GUI 的 Python 宿主，
    API 抛的异常不会反映到进程退出码（实测 FEMAnalyze 被静默跳过时也是 rc=0）。
    """
    _prune_old_scripts()
    fd, tmp = tempfile.mkstemp(prefix="laspcem_", suffix=".py", dir=result_dir())
    os.close(fd)
    Path(tmp).write_text(script_text, encoding="utf-8")
    args = [exe, "/background", "/session", tmp] if background else [exe, "/session", tmp]
    try:
        proc = subprocess.Popen(
            args,
            cwd=str(Path(exe).parent),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        return tmp, f"无法启动 laspcem.exe: {exc}", None
    try:
        rc = proc.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        proc.kill()
        return tmp, "timeout", None
    return tmp, None, rc


def _new_solutions(before: list[str], after: list[str]) -> list[str]:
    """求解后新增的解序号（= 真正产生了新解）。"""
    return [n for n in after if n not in before]


def _read_script_log(path: str, limit: int = 4000) -> str:
    """读脚本日志（宿主不回传 stdout，脚本内写的 BEGIN/OK/traceback 只能这样拿）。

    只取尾部 limit 字符：正常日志很短，出错时 traceback 在末尾。
    """
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text[-limit:]


def _solve_hint(setup: str, script_log: str, sem_path: str) -> str:
    """按工具侧外部日志给失败原因（求解脚本本身不写日志，见 build_solve_script）。"""
    log = script_log or ""
    if "timed_out=True" in log:
        return ("等待超时：求解器进程还在跑或一直没退出。看 scheduler 负载，或加大 timeout_seconds；"
                f"本次 setup={setup}。")
    if "saw_solver=False" in log:
        cands = detect_setup_names(sem_path)[:3]
        extra = ""
        if not cands:
            # setup 名不叫 Setup*（实测 `RF`）时 .sem 里锚不到；这时必须让调用方显式传名，
            # 否则默认的 Setup1 一定空转
            extra = (".sem 里探测不到 setup 名（名字不叫 Setup* 的工程，如 RF/S11）："
                     "请显式传 setup_name —— 值可从 import_aedt_as_sem 返回的 setup_candidates 拿，"
                     "或看源 .aedt 的 SolveSetups 块名。")
        return ("脚本执行了但整个等待期都没出现 mpiexec/phofem ⇒ 求解没被触发。"
                f"重点查 setup 名（本次用 {setup}，.sem 里的候选 {cands}，"
                "传给 API 必须用显示名去掉括号）、"
                "工程是否需要先在 GUI 里 Check/Redo Mesh，以及 GUI 的 Message 面板有没有弹窗报错。"
                + extra)
    return f"见 script_log_tail（脚本路径与进程信息都在里面）；setup={setup}。"


def _spawn_script(exe: str, script_text: str) -> tuple[subprocess.Popen | None, str, str | None]:
    """把脚本写到临时文件并**非阻塞**启动（求解是异步的，必须由调用方去等）。"""
    _prune_old_scripts()
    fd, tmp = tempfile.mkstemp(prefix="laspcem_", suffix=".py", dir=result_dir())
    os.close(fd)
    Path(tmp).write_text(script_text, encoding="utf-8")
    try:
        # ⚠️ 实测注意：
        # 1) 不要重定向 stdout/stderr 到 DEVNULL（`cem.FEMAnalyze` 会不拉起求解器）；
        # 2) 从没有控制台的进程（MCP 服务/uvicorn）里 spawn 时，给一个独立控制台更稳
        #    （不加时出现过脚本不生效的情况；单独复现未完全定论，故保留此 flag）。
        proc = subprocess.Popen(
            [exe, "/session", tmp],
            cwd=str(Path(exe).parent),
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        )
    except OSError as exc:
        return None, tmp, f"无法启动 laspcem.exe: {exc}"
    return proc, tmp, None


def _solver_processes() -> list[dict[str, Any]]:
    """当前在跑的求解器进程（mpiexec / phofem）——「真求解」的硬证据。"""
    out: list[dict[str, Any]] = []
    try:
        for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
            name = (p.info.get("name") or "").lower()
            if name in ("mpiexec.exe", "phofem.exe"):
                out.append({"pid": p.info.get("pid"), "name": p.info.get("name"),
                            "cmdline": " ".join(p.info.get("cmdline") or [])[:200],
                            "create_time": p.info.get("create_time") or 0.0})
    except (psutil.AccessDenied, OSError):
        pass
    return out


#: 异步任务上下文（线程局部）：MCP 工具签名里不能出现 threading.Event（FastMCP 生成不了 JSON Schema），
#: 所以取消信号/进程句柄走这里，由 async_solve 在调用前 set、调用后 clear。
_TASK_CTX = threading.local()


def set_task_context(cancel_event: threading.Event | None = None,
                     handle: dict[str, Any] | None = None) -> None:
    """设置当前线程的任务上下文（供异步队列调用内部实现时使用）。"""
    _TASK_CTX.cancel_event = cancel_event
    _TASK_CTX.handle = handle


def clear_task_context() -> None:
    """清空当前线程的任务上下文。"""
    _TASK_CTX.cancel_event = None
    _TASK_CTX.handle = None


def _ctx_event() -> threading.Event | None:
    """取当前线程任务上下文的取消信号（无则 None）。"""
    return getattr(_TASK_CTX, "cancel_event", None)


def _ctx_handle() -> dict[str, Any] | None:
    """取当前线程任务上下文的进程句柄（无则 None）。"""
    return getattr(_TASK_CTX, "handle", None)


def _solver_ranks(solvers: list[dict[str, Any]]) -> dict[str, Any]:
    """MPI rank 自检：mpiexec 的 `-n N` 是期望值，phofem 进程数才是实际起来的 rank 数。

    实测（2026-12 `Rect400_0and4dB_2020R2-ATT4dB`）：`mpiexec -n 2` 只挂了 1 个
    `phofem`，剩下的 rank 没起来，那个 rank0 在集合通信里单核自旋 —— 满 CPU、零日志、
    零 I/O，求解器永远出不来结果。只看「有没有 mpiexec/phofem」是发现不了的，
    所以把期望/实际 rank 数一起报给调用方。
    """
    expected: int | None = None
    for rec in solvers or []:
        if (rec.get("name") or "").lower() != "mpiexec.exe":
            continue
        m = re.search(r"(?:^|\s)-n\s+(\d+)", rec.get("cmdline") or "")
        if m:
            expected = int(m.group(1))
            break
    actual = sum(1 for r in (solvers or []) if (r.get("name") or "").lower() == "phofem.exe")
    has_mpiexec = any((r.get("name") or "").lower() == "mpiexec.exe" for r in (solvers or []))
    return {"solver_rank_expected": expected, "solver_rank_actual": actual,
            "solver_rank_mismatch": bool(expected and actual and actual < expected),
            # phofem 还在但 mpiexec 已经没了 ⇒ 求解器成了孤儿（实测：自旋的那个 rank，
            # 父 mpiexec 反而先退出，此时解析不到 -n N，只靠 mismatch 会静默失明）
            "solver_mpi_parent_missing": bool(actual and not has_mpiexec)}


def _solver_cpu_total(solvers: list[dict[str, Any]]) -> float:
    """求解器进程的累计 CPU 时间（user+system，秒）。CPU 在涨 = 进程还活着（**不代表在算**）。"""
    total = 0.0
    for rec in solvers or []:
        try:
            t = psutil.Process(rec["pid"]).cpu_times()
            total += float(t.user) + float(t.system)
        except (psutil.Error, OSError, KeyError):
            continue
    return total


def solve_progress(sem_path: str, since: float = 0.0) -> dict[str, Any]:
    """求解进度快照（供异步查询展示）：自适应轮次 + Prog.log 末行 + 日志总量。

    只读文件，不碰 GUI；工程未开始求解时返回空字段。

    `since`：只统计 mtime 不早于该时间戳的日志。传任务 `started_at` 可避免读到**上一个任务**
    留在同一工程目录里的 `Hofem_adapt_itr*.log` / `Prog.log` —— 实测新任务刚提交时
    出现过 `adapt_iterations=0` 却 `last_log_line="Iter3: FEM 2D solver finished"` 的自相矛盾。
    """
    base = Path(sem_path).with_suffix("")
    iters = 0
    log_bytes = 0
    last_line = ""
    newest_log_mtime = 0.0

    def _fresh(path: Path) -> bool:
        """文件 mtime 是否不早于 since（since 为 0 时全部通过）。"""
        if not since:
            return True
        try:
            return path.stat().st_mtime >= since
        except OSError:
            return False

    try:
        for f in base.rglob("*"):
            if not f.is_file() or not _fresh(f):
                continue
            name = f.name.lower()
            if name.startswith("hofem_adapt_itr"):
                iters += 1
            if name.endswith(".log"):
                try:
                    st = f.stat()
                    log_bytes += st.st_size
                    newest_log_mtime = max(newest_log_mtime, st.st_mtime)
                except OSError:
                    continue
        prog = base / "1_Result" / "Prog.log"
        if prog.is_file() and _fresh(prog):
            text = prog.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            last_line = text[-1].strip() if text else ""
    except OSError:
        pass
    # MaxNumberOfPass 只能当参照：adapt_iterations 统计的是 Hofem_adapt_itr*.log 份数，
    # 实测会超过该值（同一 pass 会产出多份日志，观测 12 份 vs MaxNumberOfPass=6），
    # 所以不给百分比，只把上限一并回传，避免把假 ETA 当精确进度。
    max_passes = None
    if iters:   # 求解还没开始就不必读 6 MB 的 .sem（轮询是高频调用，别白花 IO）
        try:
            from servers.laspcem.setup_reader import read_setup_report
            max_passes = (read_setup_report(str(Path(sem_path))).get("setup") or {}).get("MaxNumberOfPass")
        except Exception:  # noqa: BLE001 — 进度展示失败不影响求解
            max_passes = None
    # 扫频阶段 Prog.log 不再前进（末行常年停在 "Iter6: FEM solver finished"），
    # 真正在动的是 1_Result/Design_POST/Design.net：首行 `S <总点数> <p> <p>`，
    # 每算完一个频点就多一行「只有一个数值」的行 ⇒ 用它给扫频进度。
    sweep: dict[str, Any] = {}
    try:
        sweep = read_sweep_info(str(Path(sem_path)))
    except Exception:  # noqa: BLE001
        sweep = {}
    if sweep.get("sweep_total") and sweep.get("sweep_done") is not None:
        sweep["sweep_percent"] = round(100.0 * sweep["sweep_done"] / sweep["sweep_total"], 1)
    # —— 「还在动吗」的三个独立证据 ——
    # 实测坑（2026-12 ATT4dB）：CPU 单核 100%、日志 37 分钟没长、工程零 I/O，
    # 求解器其实卡在 MPI 里自旋。只看 last_log_line 是看不出来的（内容不变 ≠ 没在变），
    # 所以这里把「日志多久没写 / .sem 多久没写 / CPU 占几成 / rank 起齐没」都摊出来。
    now = time.time()
    sem_age: float | None = None
    try:
        sem_age = round(now - Path(sem_path).stat().st_mtime, 1)
    except OSError:
        pass
    solvers = _solver_processes()
    ranks = _solver_ranks(solvers)
    cpu_seconds = _solver_cpu_total(solvers)
    busy_pct: float | None = None
    starts = [float(r.get("create_time") or 0.0) for r in (solvers or [])]
    starts = [s for s in starts if s > 0]
    if starts and cpu_seconds:
        span = now - min(starts)
        if span > 1.0:
            busy_pct = round(100.0 * cpu_seconds / span, 1)
    return {
        "adapt_iterations": iters,
        "log_bytes": log_bytes,
        "last_log_line": last_line[:200],
        "log_age_seconds": round(now - newest_log_mtime, 1) if newest_log_mtime else None,
        "sem_age_seconds": sem_age,
        "solver_count": len(solvers),
        "solver_cpu_seconds": round(cpu_seconds, 1),
        "solver_cpu_busy_pct": busy_pct,
        **ranks,
        "max_passes": max_passes,
        **sweep,
        "progress_note": ("adapt_iterations 是 Hofem_adapt_itr*.log 计数，实测会超过 MaxNumberOfPass"
                          "（同一 pass 可产出多份），只能当粗略进度；"
                          "log_age_seconds 大而 solver_cpu_busy_pct≈100 ⇒ 求解器在自旋，不是真在算"),
    }


def _design_post_snapshot(sem_path: str) -> dict[str, tuple[int, float]]:
    """求解前给 `<stem>/1_Result/Design_POST` 拍个快照（文件名 → 大小+mtime）。

    为什么要它：`_solve_stage` 原本数 `Design_POST` 里**全部**文件，而已求解的工程本来就有
    `Design.net` 等 8 个文件（实测三个工程都是 8）⇒ 再求解时若在自适应阶段被掐，产物数
    照样非 0，`_is_early_exit` 判 False、落 `SOLVE_NOT_SAVED` 且**不重试** —— 恰好把最该
    重试的场景漏掉。有了快照就能只数"本次新增/被改写"的文件。
    """
    post = Path(sem_path).with_suffix("") / "1_Result" / "Design_POST"
    out: dict[str, tuple[int, float]] = {}
    try:
        for f in post.iterdir():
            if f.is_file():
                try:
                    st = f.stat()
                except OSError:
                    continue
                out[f.name] = (st.st_size, st.st_mtime)
    except OSError:
        pass
    return out


def _solve_stage(sem_path: str,
                 post_before: dict[str, tuple[int, float]] | None = None) -> dict[str, Any]:
    """求解停在哪一阶段的落盘证据（供 SOLVE_NOT_SAVED / SOLVER_EXITED_EARLY 定位）。

    `post_before`：求解前用 `_design_post_snapshot()` 拍的快照。给了就只把**本次新增/改写**的
    产物算进 `post_dir_files`（早退判据用它，避免已求解工程的老 `Design_POST` 让"被掐"看起来像
    "跑完了"）；不给则退化为"数全部"，此时 `post_dir_files == post_dir_files_total`。
    两种口径下 `post_dir_files_total` 都是目录里的全部文件数。

    只读 `<stem>/1_Result` 下的文件，不看 GUI：
      * `Design_ADAPT/adapt_2D.log` —— 端口(2D)自适应，`[Goal#1>Iter#N>` 行数
      * `Design_ADAPT/adapt.log`    —— 3D 自适应，同一套行格式
      * `Design_POST/`              —— 扫频产物（`Design.net` 在长大 ⇒ 扫频在算）
    实测：求解器被中断时 2D 会跑完、3D 可能连第一轮都没起，而 `Prog.log` 的最后一行
    仍停在上一阶段的 "FEM solver finished"，光看日志末行根本分不清卡在哪。
    """
    base = Path(sem_path).with_suffix("")
    res = base / "1_Result"

    def _max_iter(path: Path) -> int:
        """该日志里出现过的最大自适应轮次（读不到算 0）。"""
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return 0
        nums = [int(n) for n in re.findall(r"Iter#(\d+)\s*>", text)]
        return max(nums) if nums else 0

    post = res / "Design_POST"
    post_files = 0
    post_files_total = 0
    post_has_net = False
    post_fresh_net = False
    if post.is_dir():
        try:
            for f in post.iterdir():
                if not f.is_file():
                    continue
                post_files_total += 1
                try:
                    st = f.stat()
                    sig = (st.st_size, st.st_mtime)
                except OSError:
                    sig = None
                fresh = (post_before is None
                         or post_before.get(f.name) != sig)     # 未见过的名字或内容变了
                if fresh:
                    post_files += 1
                    if f.name == "Design.net":
                        post_fresh_net = True
                if f.name == "Design.net":
                    post_has_net = True
        except OSError:
            pass
    info: dict[str, Any] = {
        "adapt_2d_iterations": _max_iter(res / "Design_ADAPT" / "adapt_2D.log"),
        "adapt_3d_iterations": _max_iter(res / "Design_ADAPT" / "adapt.log"),
        # post_dir_files = **本次**新增/改写的产物数（早退判据用它）；
        # post_dir_files_total = 目录里全部文件数（老工程本来就有的，供诊断）
        "post_dir_files": post_files,
        "post_dir_files_total": post_files_total,
        "post_has_design_net": post_has_net,
        "post_has_fresh_design_net": post_fresh_net,
    }
    try:
        info.update(read_sweep_info(str(Path(sem_path))))
    except Exception:  # noqa: BLE001 — 只做诊断，读不到不影响主流程
        pass
    return info


#: 早退判定：求解器在自适应/建网格阶段就没了，且没有任何扫频产物
#: （`mesh_build` 是 LASPCEM 另一种启动形态，见 _classify_solve_stage 注释）
_EARLY_EXIT_STAGES = ("port_adaptive_2d", "adaptive_3d", "mesh_build")


def _classify_solve_stage(stage: dict[str, Any], cmdlines: str = "") -> str:
    """把「停在哪一阶段」从落盘证据里判出来。

    顺序按命令行（最直接）→ 产物推断，避免只看 `Prog.log` 末行（它永远停在上一阶段的
    "FEM solver finished"）。
    """
    if "FREQ-SWEEP" in cmdlines:
        return "freq_sweep"
    if "ADAPTIVE-MESH-2D" in cmdlines:
        return "port_adaptive_2d"
    if "ADAPTIVE-MESH" in cmdlines:
        return "adaptive_3d"
    # 实测第二种形态：`mpiexec -n 4 … laspcem /background …/Design_MESH.py`
    # 命令行里没有 ADAPTIVE-MESH 字样，只能靠 Design_MESH 认成"在搭/自适应网格"；
    # 否则 2D/3D 轮数都为 0 时会落到 unknown → 不算早退 → 不重试。
    if "Design_MESH" in cmdlines:
        return "mesh_build"
    if stage.get("adapt_3d_iterations"):
        return "adaptive_3d"
    if stage.get("adapt_2d_iterations"):
        return "port_adaptive_2d"
    return "unknown"


def _is_early_exit(stage_name: str, stage: dict[str, Any],
                   log_finished: bool | None = None) -> bool:
    """求解器是不是「早退」（被掐/崩）而不是正常跑完没保存。

    判据（前提都是"本次没有新增/改写的 `Design_POST` 产物"，`post_dir_files == 0`）：
      ①停在自适应/建网格阶段（`port_adaptive_2d`/`adaptive_3d`/`mesh_build`）；
      ②或者阶段认不出（`unknown`，cmdline 无特征且 2D/3D 轮数都为 0）而求解日志**没能确认**
        正常结束（`log_finished` 不是 True）—— 覆盖"求解器刚起来就崩、日志来不及写轮次"。

    **不看跑了多久**：慢模型光自适应就要几分钟，被掐时 `solver_seconds` 很容易 >120 s，
    拿时长当门槛会把这种情况误判成 `SOLVE_NOT_SAVED` 从而不重跑；而正常跑完的工程
    一定有 `Design_POST` 或有效解（结果只落工作副本时 `post_dir_files > 0`，也进不了这个分支）。
    时长只写进 message，供人判断。
    """
    if int(stage.get("post_dir_files") or 0) != 0:
        return False                                   # 本次有扫频产物 ⇒ 不是早退
    if stage_name in _EARLY_EXIT_STAGES:
        return True
    # 兜底：阶段认不出（cmdline 没有任何特征、2D/3D 轮数都还是 0 —— 例如求解器刚起来就崩、
    # 日志来不及写轮次），只要求解日志**没能确认**正常结束，也按早退处理；
    # 否则这种运行会落 SOLVE_NOT_SAVED 且不重试，正好漏掉最该重试的一类。
    return stage_name == "unknown" and log_finished is not True


def _running_solve_task_for(sem_path: str) -> str | None:
    """该工程是否已有排队/运行中的求解任务（延迟导入 async_solve，避免循环依赖）。"""
    try:
        from servers.laspcem import async_solve as _a

        for task in _a._runner.list():
            meta = task.get("metadata") or {}
            if task.get("finished_at") is None and _same_project(meta.get("sem_path", ""), sem_path):
                return task.get("task_id")
    except Exception:      # noqa: BLE001 —— 只是提示信息，任何异常都不该影响主流程
        return None
    return None


def _progress_sig(sem_path: str) -> tuple[int, float, tuple[int, float] | None]:
    """求解进度指纹：结果目录里所有 `*.log` 的总大小 + **最新 mtime** + `.sem` 指纹。

    卡死检测用（实测 BGA 工程曾停在 `Iter3: Solving 1 out of 1 frequencies`，
    `Prog.log` 不再增长、`phofem` CPU≈0，但进程还在 —— 只能靠"日志不前进"发现）。

    mtime 必须一起算：LASPCEM 的进度行是用 `\\r` 覆盖同一行的，文件大小可以一直不变
    （实测 HOFEM.log 停在 `FILLING FEM MATRIX ... 0%`），只比字节数会把「正在写进度」
    误判成「完全没动静」，再叠加 CPU 判据就成了假卡死。
    """
    base = Path(sem_path).with_suffix("")
    total = 0
    newest = 0.0
    try:
        for f in base.rglob("*.log"):
            try:
                st = f.stat()
                total += st.st_size
                newest = max(newest, st.st_mtime)
            except OSError:
                continue
    except OSError:
        pass
    return (total, round(newest, 1), _file_sig(sem_path))


def _kill_solver_procs(sem_path: str, pids: list[int] | None = None) -> list[int]:
    """杀掉属于该工程的求解器进程（mpiexec / phofem / hydra_pmi_proxy），返回被处理的 pid。

    pids 给出时按 pid **精确**杀（超时路径传 `wait["solver_processes"]` 的实际 pid，最可靠）；
    未给出时按工程 stem 模糊匹配 cmdline 兜底 —— 不同目录的同名工程会互相误伤。
    """
    killed: list[int] = []
    if pids:
        for pid in pids:
            try:
                psutil.Process(pid).terminate()
                killed.append(pid)
            except (psutil.Error, OSError):
                continue
        return killed
    stem = Path(sem_path).stem.lower()
    if not stem:
        return killed
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        name = (proc.info.get("name") or "").lower()
        if name not in ("mpiexec.exe", "phofem.exe", "hydra_pmi_proxy.exe"):
            continue
        cmd = " ".join(proc.info.get("cmdline") or []).replace("\\", "/").lower()
        if stem not in cmd:
            continue
        try:
            psutil.Process(proc.info["pid"]).terminate()
            killed.append(proc.info["pid"])
        except (psutil.Error, OSError):
            continue
    return killed


def _kill_orphan_mpi_since(since: float) -> list[int]:
    """补杀 LASPCEM 的 MPI 代理 `hydra_pmi_proxy.exe`，返回被处理的 pid。

    实测（cancel / 超时现场）：mpiexec 被杀后它会残留，
    cmdline 里**没有工程路径**（只有 `--usize -1 --auto-cleanup 1`），按工程名和 pid
    都够不到，会一直占着结果目录句柄（删目录报 "Device or resource busy"）。
    这里按「exe 在 LASPCEM 目录下 + 启动时间不早于 since」筛，避免误伤其它 MPI 作业。
    """
    killed: list[int] = []
    try:
        for proc in psutil.process_iter(["pid", "name", "exe", "create_time"]):
            if (proc.info.get("name") or "").lower() != "hydra_pmi_proxy.exe":
                continue
            exe = (proc.info.get("exe") or "").lower().replace("\\", "/")
            if "laspcem" not in exe:
                continue
            if (proc.info.get("create_time") or 0) < since - 5:
                continue
            try:
                psutil.Process(proc.info["pid"]).terminate()
                killed.append(proc.info["pid"])
            except (psutil.Error, OSError):
                continue
    except (psutil.Error, OSError):
        pass
    return killed


def _wait_for_solve(sem_path: str, timeout_seconds: int, poll: float = 2.0,
                    quiet_seconds: float = 15.0,
                    no_solver_grace: float = 120.0,
                    no_change_seconds: float = 60.0,
                    cancel_event: threading.Event | None = None,
                    stall_seconds: float = 900.0,
                    file_quiet_seconds: float = 300.0,
                    proc: Any = None) -> dict[str, Any]:
    """等异步求解结束：见过 mpiexec/phofem → 求解器退出且**安静 quiet_seconds 秒**才算完。

    实测：自适应求解有**多轮**（每轮一个 mpiexec + 2×phofem），轮次之间求解器会
    短暂退出。只判「求解器消失」会早停（实测 35 s 就误判完成，把还在跑的求解器搞成孤儿进程），
    所以要求「没有求解器 + .sem 不再变化」持续 quiet_seconds 秒。

    `file_quiet_seconds`：CPU 在涨但日志/工程 `file_quiet_seconds` 秒没写 ⇒ 开始怀疑自旋；
    再累计到 `stall_seconds` 判卡死（`stall_reason=cpu_spin_no_io`）。实测 ATT4dB 就是
    `mpiexec -n 2` 只起 1 个 rank、rank0 在集合通信里单核自旋：CPU 永远在涨，
    旧的「CPU 涨就算在算」判据永远不触发，任务无限 RUNNING。
    """
    t0 = time.time()
    saw_solver = False
    seen: list[dict[str, Any]] = []
    sig = _file_sig(sem_path)
    last_activity = time.time()
    elapsed0 = time.time()
    prog = _progress_sig(sem_path)
    last_progress = time.time()      # 最近一次"确实有进展"（日志增长 / sem 变化 / 求解器变动 / CPU 在涨）
    last_cpu = 0.0
    last_file_progress = time.time()  # 最近一次「日志/工程文件真的被写进去」
    cpu_spin_since: float | None = None   # CPU 在涨但文件一直不写，从什么时候开始
    while True:
        if cancel_event is not None and cancel_event.is_set():
            # 被取消：立刻返回，调用方负责关 GUI 且**不做补保存**（否则会再起一个实例）
            return {"saw_solver": saw_solver, "timed_out": False, "cancelled": True,
                    "solver_seconds": round(time.time() - t0, 1),
                    "solver_processes": seen, "sem_changed": False}
        # GUI 自己退出且从未见到求解器 ⇒ 不可能是"正在建网格"，立刻返回。
        # 不检查的话，未求解工程会白等满宽限期（实测 BPF.sem 在 app.Open 就崩/挂，
        # 旧的 grace=timeout+1 会等 30 分钟才报错）—— 审查。
        if proc is not None and not saw_solver and proc.poll() is not None:
            return {"saw_solver": False, "timed_out": False, "reason": "gui_exited",
                    "gui_exit_code": proc.returncode,
                    "solver_seconds": round(time.time() - t0, 1),
                    "solver_processes": [], "sem_changed": False}
        solvers = _solver_processes()
        now_sig = _file_sig(sem_path)
        now_prog = _progress_sig(sem_path)
        file_moved = False
        if now_prog != prog:
            prog = now_prog
            last_progress = time.time()
            file_moved = True
        if now_sig != sig:
            sig = now_sig
            last_activity = time.time()
            file_moved = True
        if file_moved:                      # 文件真写了 ⇒ 自旋嫌疑清零
            last_file_progress = time.time()
            cpu_spin_since = None
        if solvers:
            cpu = _solver_cpu_total(solvers)
            if cpu > last_cpu + 1.0:            # CPU 时间在涨 ⇒ 进程还活着，还在占核
                last_cpu = cpu
                last_progress = time.time()
                # 但「活着」≠「在算」：文件长时间不写而 CPU 满烧，就是自旋死等。
                # 静默满 file_quiet_seconds 才**开始**计时（此刻 = 怀疑起点），
                # 之后累计满 stall_seconds 才算卡死 —— 总时长 = file_quiet_seconds + stall_seconds。
                if file_quiet_seconds and (time.time() - last_file_progress) >= file_quiet_seconds:
                    cpu_spin_since = cpu_spin_since or time.time()
            if not seen:
                last_progress = time.time()     # 求解器刚起来，算一次进展
            saw_solver = True
            seen = solvers
            last_activity = time.time()
        quiet = time.time() - last_activity
        if saw_solver and not solvers and quiet >= quiet_seconds:
            return {"saw_solver": True, "timed_out": False,
                    "solver_seconds": round(time.time() - t0 - quiet, 1),
                    "solver_processes": seen, "sem_changed": sig is not None}
        # 一直没见到求解器：不要死等到 timeout（实测错 setup 名会白等 30 分钟），
        # 给一个宽限期就返回，让调用方按「未触发求解」报错。
        if not saw_solver and (time.time() - elapsed0) > no_solver_grace and quiet >= no_change_seconds:
            return {"saw_solver": False, "timed_out": False, "reason": "no_solver",
                    "solver_seconds": round(time.time() - t0, 1),
                    "solver_processes": [], "sem_changed": False}
        # 卡死①：求解器还在，但日志/sem 长时间毫无进展（实测 BGA 停 7 分钟无输出）
        if (stall_seconds and saw_solver and solvers
                and (time.time() - last_progress) > stall_seconds):
            return {"saw_solver": True, "timed_out": False, "stalled": True,
                    "stall_reason": "no_progress",
                    "stalled_seconds": round(time.time() - last_progress, 1),
                    "solver_seconds": round(time.time() - t0, 1),
                    "solver_processes": seen, "sem_changed": False,
                    **_solver_ranks(seen)}
        # 卡死②：CPU 一直在涨但文件一直不写（自旋/MPI 死等）。旧判据把「CPU 涨」
        # 当进展，这种情形永远判不出来，任务会无限 RUNNING。
        if (stall_seconds and saw_solver and solvers and cpu_spin_since
                and (time.time() - cpu_spin_since) > stall_seconds):
            return {"saw_solver": True, "timed_out": False, "stalled": True,
                    "stall_reason": "cpu_spin_no_io",
                    "stalled_seconds": round(time.time() - cpu_spin_since, 1),
                    "cpu_spin_seconds": round(time.time() - cpu_spin_since, 1),
                    "solver_seconds": round(time.time() - t0, 1),
                    "solver_processes": seen, "sem_changed": False,
                    **_solver_ranks(seen)}
        if time.time() - t0 > timeout_seconds:
            return {"saw_solver": saw_solver, "timed_out": True,
                    "solver_seconds": round(time.time() - t0, 1),
                    "solver_processes": seen, "sem_changed": False}
        time.sleep(poll)


def _file_sig(path: str) -> tuple[int, float] | None:
    """文件指纹（大小 + mtime），用来判断工程是否还在被写。"""
    try:
        st = Path(path).stat()
        return (st.st_size, st.st_mtime)
    except OSError:
        return None


def _terminate(proc: subprocess.Popen | None, wait_seconds: int = 10) -> None:
    """关掉本次拉起的 GUI（结果已在文件里；GUI 常常 app.Exit() 后仍不退出）。"""
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=wait_seconds)
    except subprocess.TimeoutExpired:
        proc.kill()


def _lock_path(sem_path: str) -> Path:
    """LASPCEM 的锁文件：与 `.sem` 同目录的 `~$<stem>.lock`（GUI 打开工程时生成）。"""
    p = Path(sem_path)
    return p.parent / f"~${p.stem}.lock"


def _clear_stale_lock(sem_path: str) -> str | None:
    """清理残留锁文件：`~$xxx.lock` 存在且**没有实例正持有该工程**时删掉。

    实测：GUI 被 terminate（或崩溃）后锁文件会留在磁盘上。启动前/结束后各清一次，
    避免下次打开工程时被误判为"已被占用"。
    """
    lock = _lock_path(sem_path)
    try:
        if not lock.exists():
            return None
    except OSError:
        return None
    if _project_in_use(sem_path):      # 有实例正开着 ⇒ 锁可能是活的，不动
        return None
    try:
        lock.unlink()
        return str(lock)
    except OSError:
        return None


def _persist_solution(sem_path: str, exe: str, timeout_seconds: int = 180) -> dict[str, Any]:
    """求解后补一次 `Open → SaveAs`，把 `1_Result` 里的结果合并回顶层 `.sem`。

    实测：只跑 Analyze 时结果留在 `<stem>/1_Result/` 的工作副本，顶层 `.sem` 不变
    （`is_solved=False`）；补一次 SaveAs 后 `is_solved` 才为真，后续导出才有数据。
    """
    sig0 = _file_sig(sem_path)
    log = default_log_path("save")
    proc, script_path, err = _spawn_script(exe, build_save_script(sem_path))
    if err:
        return {"saved": False, "error": err, "script_log": log}

    t0 = time.time()
    saved = False
    try:
        while time.time() - t0 < timeout_seconds:
            if is_solved(sem_path):
                saved = True
                break
            sig = _file_sig(sem_path)
            if sig is not None and sig != sig0:
                saved = True
                break
            if proc.poll() is not None:
                break
            time.sleep(1)
    finally:
        _terminate(proc)
        _clear_stale_lock(sem_path)
    elapsed = round(time.time() - t0, 1)
    rc = proc.returncode if proc is not None else None
    Path(log).write_text("\n".join([
        f"exe={exe}",
        f"script={script_path}",
        f"saved={saved}",
        f"is_solved={is_solved(sem_path)}",
        f"sem_size={Path(sem_path).stat().st_size if Path(sem_path).exists() else 0}",
        f"elapsed={elapsed}",
        f"script_exit_code={rc}",
    ]) + "\n", encoding="utf-8")
    return {"saved": saved, "is_solved": is_solved(sem_path), "elapsed_seconds": elapsed,
            "script_path": script_path, "script_log": log,
            "script_log_tail": _read_script_log(log)}


def _check_explicit_setup(sem_path: str, setup_name: str) -> dict[str, Any] | None:
    """调用方**显式**传 setup 名时，先跟 `.sem` 里探测到的名字比对。

    实测痛点：名字写错时 `cem.FEMAnalyze` 静默空转，工具只能报
    SOLVE_NOT_TRIGGERED —— 与"结果已最新被跳过"完全无法区分（同样无 mpiexec、`.sem` 不变）。
    在这里先拦掉，把"名字写错"变成调用前的明确错误 `SETUP_NOT_FOUND`。
    未显式传（空串）或 `.sem` 里探测不到名字时不阻断，交给运行期。
    """
    want = setup_name.strip()
    if not want:
        return None
    detected = detect_setup_names(sem_path)
    if not detected:
        return None
    pool: set[str] = set()
    for name in detected:
        pool.add(name.lower())
        pool.add(split_setup_name(name)[0].lower())
    if want.lower() in pool:
        return None
    return error_response(
        "SETUP_NOT_FOUND",
        f"setup {want!r} 不在工程里（.sem 里探测到：{detected[:5]}）",
        hint=("不传 setup_name 会按算法自动探测；显式传时用候选里的名字即可"
              "（带不带 (FEM) 后缀都接受）。"),
        setup_candidates=detected[:5],
        setup_name=want,
    )


def _results_present(sem_path: str) -> bool:
    """工程目录下是否真的有求解结果（`*Result*` 里的 `Design_*.log` / `_Solver*.log`）。

    实测目录结构不固定：`<stem>/1_Result/_SolverPip_0.log` 与
    `<stem>/1_Result/1_Result/Design_FEM.log` 并存，求解期还会出现 `2_Result_cur`。
    所以这里在 `<stem>` 下按 `*Result*` 目录做**两层**扫描，避免误判"结果缺失"。
    """
    base = Path(sem_path).with_suffix("")

    def _hit(d: Path) -> bool:
        """目录里是否含求解结果日志（Design_* / _Solver*）。"""
        try:
            for f in d.iterdir():
                if f.is_file() and (f.name.startswith("Design_") or f.name.startswith("_Solver")):
                    return True
        except OSError:
            return False
        return False

    dirs: list[Path] = []
    for cand in (base, *(() if not base.is_dir() else base.iterdir())):
        try:
            if cand.is_dir() and ("Result" in cand.name or cand == base):
                dirs.append(cand)
        except OSError:
            continue
    for d in dirs:
        if _hit(d):
            return True
        try:
            for sub in d.iterdir():
                if sub.is_dir() and _hit(sub):
                    return True
        except OSError:
            continue
    return False


def _solve_log_verdict(sem_path: str) -> tuple[bool | None, str]:
    """读最新的 `Design_*.log`，判断求解是否正常结束（含 `successfully finished`）。

    返回 (verdict, log_path)：True=正常结束，False=跑完但没成功，None=找不到日志/读不了。
    """
    base = Path(sem_path).with_suffix("")
    logs: list[Path] = []
    if base.is_dir():
        try:
            for d in base.iterdir():
                if not d.is_dir() or "Result" not in d.name:
                    continue
                logs.extend(d.rglob("Design_*.log"))
        except OSError:
            logs = []
    if not logs:
        return None, ""
    try:
        newest = max(logs, key=lambda p: p.stat().st_mtime)
    except OSError:
        return None, ""
    try:
        text = newest.read_text(encoding="utf-8", errors="replace")[-4000:]
    except OSError:
        return None, str(newest)
    return bool(re.search(r"successfully finished", text, re.IGNORECASE)), str(newest)


def _snp_data_rows(path: str) -> int:
    """数 Touchstone 里的数据行（至少 3 列数值），用来识别"只有表头"的空导出。"""
    rows = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if not s or s[0] in "!#":
                    continue
                parts = s.replace(",", " ").split()
                if len(parts) < 3:
                    continue
                try:
                    for v in parts[:3]:
                        float(v)
                except ValueError:
                    continue
                rows += 1
    except OSError:
        return 0
    return rows


def _registry_busy_response(held: dict[str, Any], action: str) -> dict[str, Any]:
    """后台任务正占用该工程时回 PROJECT_IN_USE（复用既有错误码，不新增词典项）。"""
    kind = held.get("kind") or "后台任务"
    task_id = _running_solve_task_for(held.get("sem_path") or "")
    return error_response(
        "PROJECT_IN_USE",
        f"该工程正被后台任务占用（{kind}），无法{action}",
        hint=("求解与导出/建报告不能同时动同一个 .sem（会互相踩坏结果）。"
              "等任务跑完再调本工具，或先 laspcem_solve_query 看进度 / laspcem_task_cancel 取消；"
              "也可以提交时直接用 then_export / then_report 让服务端串起来。"),
        holder=held,
        running_solve_task=task_id,
    )


def _same_project(a: str, b: str) -> bool:
    """两个 .sem 路径是否指向同一工程（大小写/斜杠/相对路径统一归一化后比较）。

    占用检测与「该工程是否已有求解任务」必须用同一把尺子：一边精确比字符串、
    另一边归一化，路径写法不同就会漏判。
    """
    if not a or not b:
        return False
    try:
        return str(Path(a).resolve()).lower() == str(Path(b).resolve()).lower()
    except OSError:
        return a.replace("\\", "/").lower() == b.replace("\\", "/").lower()


def _project_in_use(sem_path: str) -> list[dict[str, Any]]:
    """是否有 LASPCEM 实例已经打开了这个工程（避免两个实例抢同一 .sem）。"""
    held: list[dict[str, Any]] = []
    try:
        for proc in find_laspcem_processes():
            proj = proc.get("project") or ""
            if not proj:
                continue
            if _same_project(proj, sem_path):
                held.append(proc)
    except Exception:  # noqa: BLE001 — 进程枚举失败不该阻断主流程
        return []
    return held


def _busy_response(held: list[dict[str, Any]], action: str) -> dict[str, Any]:
    """工程正被 LASPCEM 实例占用时回 PROJECT_IN_USE 错误。"""
    pids = ", ".join(str(p.get("pid")) for p in held)
    return error_response(
        "PROJECT_IN_USE",
        f"工程已被 LASPCEM 实例占用（PID {pids}），无法{action}",
        hint=("LASPCEM 没有单实例转发，同时开两个实例操作同一个 .sem 会互相踩。"
              "先调 close_laspcem_project(sem_path) 关掉占用它的那个实例"
              "（按命令行匹配、发 terminate 并等 5 s；closed=[] 表示本来没有实例开着，不算失败），"
              "或直接在 GUI 里关掉窗口，再重试。"),
        pids=[p.get("pid") for p in held],
    )


def _read_text(path: str) -> str:
    """读小日志文件（读不到返回空串）。导出/求解的等待循环每轮都要看日志，统一走这里。"""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _parse_export_solutions(text: str) -> dict[str, Any]:
    """从导出脚本日志文本里取 LASPCEM 回报的真实解名。

    脚本首步会写 `solutions=[...]`（`report.GetAllSolution()` 的原样返回）；
    如果推测名不在里面，还会写 `SOLUTION_FALLBACK want=… picked=…`。
    返回 `{"solutions": [...] | None, "picked": str, "no_solution": bool}`。
    """
    out: dict[str, Any] = {"solutions": None, "picked": "", "no_solution": False}
    m = re.search(r"^solutions=(.*)$", text, re.M)
    if m:
        raw = m.group(1).strip()
        if raw.startswith("[") and raw.endswith("]"):
            out["solutions"] = [s.strip().strip("'\"") for s in raw[1:-1].split(",") if s.strip()]
        elif raw in ("None", ""):
            out["solutions"] = None
    m = re.search(r"SOLUTION_FALLBACK want='?([^'\s]+)'?\s+picked='?([^'\s]+)'?", text)
    if m:
        out["picked"] = m.group(2)
    out["no_solution"] = "NO_SOLUTION" in text
    return out


def _read_export_solutions(log_path: str) -> dict[str, Any]:
    """读日志文件并解析解名（对外保持不变）。"""
    return _parse_export_solutions(_read_text(log_path))


def _read_export_state(log_path: str) -> dict[str, Any]:
    """一次读盘拿到等待循环要的全部信号：脚本是否异常 + 解名/无解。

    原来每轮 poll 分别调 `_script_log_failed` 和 `_read_export_solutions`，同一文件读两遍。
    """
    text = _read_text(log_path)
    state = _parse_export_solutions(text)
    state["failed"] = _text_has_failure(text)
    return state


#: 脚本/日志里能确认"已经失败"的痕迹（导入侧还会多认 LASPCEM 自己的报错串）
_FAILURE_MARKERS: tuple[str, ...] = ("Traceback (most recent call last)",)


def _text_has_failure(text: str, extra: tuple[str, ...] = ()) -> bool:
    """日志文本里有没有失败痕迹。三处等待循环（导入/导出/求解）共用这一份判据。"""
    return any(m in text for m in _FAILURE_MARKERS) or any(m in text for m in extra)


def _script_log_failed(log_path: str) -> bool:
    """脚本日志里已有失败痕迹（traceback）⇒ 不必再等 GUI 退出或等满 timeout。

    `render_script` 会写 `_w('BEGIN …')` / `_w('OK …')`，异常时写 traceback。
    去掉 `app.Exit()` 后 GUI 不再自己退出，等待循环失去 `proc.poll()`
    这个提前结束信号 ⇒ 失败路径会白等满 timeout（实测 report 撞无效工程 600 s，
    并把单 worker 占死，后续异步任务全部排队）。

    实现只剩一条路：直接复用 `_read_export_state`（它一次读盘同时给 failed / 解名 / 无解），
    别再维护第二套 Traceback 判定 —— 两套判据分叉过一次（导入侧还认 `Import AEDT file failed`）。
    """
    return bool(_read_export_state(log_path)["failed"])


def _wait_for_artifact(out: str, proc: subprocess.Popen | None, timeout_seconds: int,
                       before_sig: tuple[int, float] | None = None,
                       poll: float = 1.0, log_path: str = "",
                       settle: float = 1.5, stall_seconds: float = 60.0,
                       reason: dict[str, str] | None = None) -> str | None:
    """等导出产物**真的被本次导出改写且写稳**（不能把上一次遗留的同名文件当成功）。

    实测坑①：目录里已有 `x.s2p` 时，直接 `_resolve_snp_output()` 会立刻返回旧文件 ⇒
    错解名也能 0.1 s 报 success（假成功）。所以要求文件指纹（大小+mtime）与导出前不同。
    实测坑②：LASPCEM 先建文件写表头、随后才灌数据行 —— 只看「文件变了」就返回会在
    半截处收手，`_snp_data_rows` 数到 0 行 ⇒ 假 `EXPORT_EMPTY`（实测 7.3 s 返回 0 行，
    再等一会儿同一文件就是 407 行）。因此要求**大小在 `settle` 秒内保持不变**才认。
    也不能等进程退出：ExportSnpFile 完成后 GUI 常常很久不退。

    另外实测坑③：GUI 弹出模态框（例如输出目录不存在导致导出失败）时，脚本既不打 Traceback
    也不退出，旧逻辑会一路等到 `timeout_seconds`（默认曾是 600 s，比调用方超时还长）⇒ 调用方
    只看到超时、拿不到任何诊断。所以加了停滞判定：脚本日志 `stall_seconds` 内没有新增且无产物
    就立刻收手。`reason["code"]` 回填收手原因（`no_output`/`script_failed`/`exited`/`stalled`/
    `timeout`），供调用方给精确错误码。
    """
    t0 = time.time()
    # settle 不能吃掉整个等待窗口（小 timeout 的调用/单测否则永远等不到"写稳"）
    settle = max(0.05, min(float(settle), max(0.05, timeout_seconds / 2.0)))
    last: tuple[int, float] | None = None
    stable_since = 0.0
    log_sig: int | None = None
    log_changed_at = time.time()
    # 停滞阈值也必须跟窗口缩放：wait_seconds 可能被缩到 30 s（结果失效快速失败），也可能被调用方
    # 设成 20 s —— 固定 60 s 在这种窗口里永远轮不到，等于死逻辑。
    eff_stall = 0.0 if not stall_seconds else max(
        1.0, min(float(stall_seconds), max(1.0, timeout_seconds * 0.5)))

    def _done(code: str) -> None:
        if reason is not None:
            reason["code"] = code
    while True:
        actual = _resolve_snp_output(out)
        if actual:
            sig = _file_sig(actual)
            if sig is not None and sig != before_sig and sig[0] > 0:
                if sig != last:                    # 还在写 ⇒ 重新计时
                    last, stable_since = sig, time.time()
                elif time.time() - stable_since >= settle:
                    return actual
        if proc is not None and proc.poll() is not None:
            time.sleep(2)
            actual = _resolve_snp_output(out)
            sig = _file_sig(actual) if actual else None
            if sig is not None and sig != before_sig and sig[0] > 0:
                return actual
            _done("exited")
            return None
        if log_path:
            # 脚本异常 / 判定"工程里没有解" ⇒ 不会再有产物，立刻收手（别再等满 timeout）。
            # 一次读盘拿两个信号，别每轮读两遍同一个文件。
            st = _read_export_state(log_path)
            if st["failed"]:
                _done("script_failed")
                return None
            if st["no_solution"]:
                _done("no_output")
                return None
            # 停滞判定：GUI 卡在模态框时脚本既不打 Traceback、进程也不退，只能靠日志不长来判断
            try:
                size = Path(log_path).stat().st_size
            except OSError:
                size = log_sig or 0
            if size != log_sig:
                log_sig, log_changed_at = size, time.time()
            elif eff_stall and (time.time() - log_changed_at) >= eff_stall:
                _done("stalled")
                return None
        if time.time() - t0 > timeout_seconds:
            _done("timeout")
            return None
        time.sleep(poll)


# ⚠️ 不是 MCP 工具：求解只对外提供异步版（run_laspcem_solve_async，见 async_solve.py）。
# 本函数保留为**内部实现** —— 异步队列、export_laspcem_snp、build_laspcem_report 都复用它。
def run_laspcem_solve(
    sem_path: str,
    setup_name: str = "",
    timeout_seconds: int = 7200,
    close_gui: bool = True,
    cancel_event: threading.Event | None = None,
    handle: dict[str, Any] | None = None,
    stall_seconds: float = 900.0,
    file_quiet_seconds: float = 300.0,
) -> dict[str, Any]:
    """对 .sem 工程跑 FEM 求解（打开工程 → cem.FEMAnalyze → 等求解器跑完 → 关 GUI）。

    实测机制（录制 + 真跑）：`cem.FEMAnalyze` 是**异步**的，脚本结束后 GUI 继续跑
    mpiexec + phofem（约 2 分钟），跑完 GUI 自己把结果写回 .sem。所以本工具按「**是否真的
    出现了求解器进程**」判成败，而不是看解序号（同一 setup 重解是覆盖，序号不变）。

    用法：用 LASPCEM 求解这个工程；对 C:/demo.sem 跑一次 FEM

    Args:
        sem_path: .sem 工程文件绝对路径。
        setup_name: setup 名；默认从 .sem 自动探测（存的是 Setup1(FEM)，传给 API 时用显示名 Setup1）。
        timeout_seconds: 最长等待秒数，默认 7200（2 h）。
        close_gui: 求解结束后是否关掉本次拉起的 GUI 实例（结果已写回工程，默认 True）。
    Returns:
        {"success": True, "sem_path": "...", "setup_name": "Setup1(FEM)", "solved": True,
         "saw_solver": True, "solver_seconds": 128.4, "solver_processes": [...],
         "solutions_before": [...], "solutions_after": [...], "sem_size_before": int,
         "sem_size_after": int, "script_log": "...", "script_log_tail": "..."}
        没有出现求解器 ⇒ success=False + error_code="SOLVE_NOT_TRIGGERED"（工程已有解时
        skipped_likely=True，说明大概率被 LASPCEM 判定"结果已最新"而跳过）；
        求解器跑完但 Design_*.log 里没有 "successfully finished" ⇒ "SOLVE_INCOMPLETE"。
        显式传入的 setup_name 在 .sem 里找不到 ⇒ "SETUP_NOT_FOUND"（调用前就拦，不启动 LASPCEM）。
        求解后顶层 .sem 仍无解记录（补了 SaveAs 也没有）⇒ "SOLVE_NOT_SAVED"；
        求解器还在但 15 分钟内日志/工程毫无进展 ⇒ "SOLVE_STALLED"（会先结束求解器）。
    """
    try:
        resolved = validate_file(sem_path, (".sem",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    exe, err = _resolve_exe("")
    if err:
        return err

    bad_setup = _check_explicit_setup(resolved, setup_name)
    if bad_setup:
        return bad_setup
    setup, setup_source = _resolve_setup_name_ex(resolved, setup_name)
    held = _project_in_use(resolved)
    if held:
        return _busy_response(held, "求解")
    locks_removed = [p for p in [_clear_stale_lock(resolved)] if p]   # 开跑前清残留锁
    was_solved = is_solved(resolved)
    before = detect_solution_names(resolved)
    size_before = Path(resolved).stat().st_size
    results_dir_before = _dir_stat(_results_dir(resolved))
    # 早退判定只认"本次新增/改写的产物"：已求解工程本来就有 8 个 Design_POST 文件，
    # 直接数全部会把"自适应阶段被掐"误判成"跑完了没存"
    post_before = _design_post_snapshot(resolved)
    log = default_log_path("solve")

    proc, script_path, spawn_err = _spawn_script(
        exe, build_solve_script(resolved, setup_name=setup))
    if spawn_err:
        return error_response("SOLVE_FAILED", spawn_err)
    handle = handle if handle is not None else _ctx_handle()
    if handle is not None:
        # 把 GUI 句柄/脚本路径交给调用方（异步取消要靠它精确杀进程：
        # `/session <脚本>` 的 cmdline 里没有 .sem 路径，按工程名找不到）
        handle["proc"] = proc
        handle["script_path"] = script_path

    # 未求解工程首次 Analyze 要先建网格，mpiexec 可能 120 s 后才出现，且这段时间 .sem 不变，
    # 所以不能用「无求解器就早退」的窄宽限。但也不能像以前那样给 timeout+1（=30 分钟）：
    # 工程打不开/脚本崩退时调用方会白等半小时（BPF.sem）。
    # 折中：上限 10 分钟，并且 GUI 进程退出时立即返回（_wait_for_solve 里的 proc 检测）。
    grace = 120.0 if was_solved else min(float(timeout_seconds), 600.0)
    try:
        wait = _wait_for_solve(resolved, timeout_seconds, no_solver_grace=grace,
                               cancel_event=cancel_event or _ctx_event(),
                               stall_seconds=stall_seconds,
                               file_quiet_seconds=file_quiet_seconds, proc=proc)
    finally:
        if close_gui:
            _terminate(proc)
        after_lock = _clear_stale_lock(resolved)                      # 结束后再清一次
        if after_lock:
            locks_removed.append(after_lock)

    after = detect_solution_names(resolved)
    size_after = Path(resolved).stat().st_size
    # 超时/卡死时必须**先**把求解器（含 MPI 代理）清掉，再考虑补保存：
    # 否则会一边有求解器在写结果、一边起新 GUI 去 SaveAs 同一个工程。
    # 1800 s 超时现场：persist.saved=true 且 phofem/mpiexec 仍在跑，
    # 杀完还留下 hydra_pmi_proxy 占着结果目录。
    solver_pids = [p.get("pid") for p in wait["solver_processes"] if p.get("pid")]
    killed_solver_pids: list[int] = []
    if wait.get("timed_out") or wait.get("stalled"):
        killed_solver_pids = _kill_solver_procs(resolved, pids=solver_pids)
        killed_solver_pids += _kill_orphan_mpi_since(
            time.time() - float(wait.get("solver_seconds") or 0.0) - 120)
        time.sleep(1.0)                     # 让 OS 释放文件句柄，再决定要不要 SaveAs
    # 结果常常只落在 <stem>/1_Result 的工作副本里 ⇒ 补一次 Open+SaveAs 合并回顶层 .sem
    persist = None
    if wait["saw_solver"] and not wait.get("cancelled") and not is_solved(resolved):
        # ⚠️ 早退的工程补 SaveAs 只会把半成品网格写进原 .sem（实测 337 KB → 395 KB 仍无解，
        # 下次还得 Redo Mesh 重算、工程越写越大）⇒ 先留字节快照，补保存后仍"无解"就回滚。
        try:
            sem_backup: bytes | None = Path(resolved).read_bytes()
        except OSError:
            sem_backup = None
        persist = _persist_solution(resolved, exe)
        if sem_backup is not None and not is_solved(resolved):
            try:
                Path(resolved).write_bytes(sem_backup)
                persist["rolled_back"] = True
            except OSError:
                persist["rolled_back"] = False
        after = detect_solution_names(resolved)
        size_after = Path(resolved).stat().st_size
    # 求解脚本本身不写日志（包装会抑制异步求解），这里把关键事实落到工具侧日志
    Path(log).write_text("\n".join([
        f"exe={exe}",
        f"script={script_path}",
        f"setup={setup}",
        f"saw_solver={wait['saw_solver']}",
        f"timed_out={wait['timed_out']}",
        f"solver_seconds={wait['solver_seconds']}",
        f"sem_size_before={size_before}",
        f"sem_size_after={size_after}",
        f"solutions_before={before}",
        f"solutions_after={after}",
        *[f"solver_pid={p.get('pid')} {p.get('name')} {p.get('cmdline', '')}"
          for p in wait["solver_processes"]],
    ]) + "\n", encoding="utf-8")
    script_log = _read_script_log(log)
    orphans = _solver_processes()          # 关 GUI 后不该还有求解器；有就是孤儿进程
    finished, solve_log_path = _solve_log_verdict(resolved)
    evidence = {
        "setup_name": setup,
        # 名字来源：explicit / detected / fallback_default（兜底那一档最可疑，成功体也要带，
        # 否则调用方无法判断"这个 RF 是探测到的还是我方硬塞的 Setup1"）
        "setup_name_source": setup_source,
        "was_solved": was_solved,
        "saw_solver": wait["saw_solver"],
        "solver_seconds": wait["solver_seconds"],
        "solver_processes": wait["solver_processes"],
        "solutions_before": before,
        "solutions_after": after,
        "new_solutions": _new_solutions(before, after),
        "sem_size_before": size_before,
        "sem_size_after": size_after,
        "results_dir_before": results_dir_before,
        "results_dir_after": _dir_stat(_results_dir(resolved)),
        "script_path": script_path,
        "script_log": log,
        "script_log_tail": script_log,
        "orphan_solvers": orphans,
        "solve_log": solve_log_path,
        "solve_log_finished": finished,
        "persist": persist,
        "stale_lock_removed": locks_removed,
    }

    if wait["timed_out"]:
        resp = error_response("SOLVE_TIMEOUT", f"{timeout_seconds}s 内未等到求解结束",
                              retryable=True, script_log=log, saw_solver=wait["saw_solver"],
                              killed_solver_pids=killed_solver_pids)
        resp.update(evidence)
        resp["orphan_solvers_after_kill"] = _solver_processes()
        return resp

    if wait.get("stalled"):
        # 求解器还在跑但长时间零进展：已在上面清掉求解器，这里只如实报卡死
        spin = wait.get("stall_reason") == "cpu_spin_no_io"
        resp = error_response(
            "SOLVE_STALLED",
            (f"求解卡住：{wait.get('stalled_seconds')}s 内日志与工程文件没有任何写入，"
             f"但求解器仍占满 CPU（自旋/MPI 死等，不是真在算）"
             if spin else
             f"求解卡住：{wait.get('stalled_seconds')}s 内日志与工程文件都没有任何进展（求解器进程仍在）"),
            hint=(("看 solve_log 与 <工程名>/1_Result/Prog.log 末尾；已尝试结束求解器进程。"
                   "CPU 满烧但零 I/O 的典型原因是 MPI rank 没起齐（mpiexec -n N 只挂了部分 phofem，"
                   "剩下的 rank 在集合通信里死等）——看 solver_rank_expected/actual，"
                   "确认无误就原样重跑一次（多为偶发启动失败）。")
                  if spin else
                  ("看 solve_log 与 <工程名>/1_Result/Prog.log 末尾；已尝试结束求解器进程。"
                   "常见原因：网格规模异常、内存不足、求解器死锁。")),
            killed_solver_pids=killed_solver_pids,
            stalled_seconds=wait.get("stalled_seconds"),
            stall_reason=wait.get("stall_reason") or "no_progress",
        )
        resp.update(evidence)
        resp.update(_solver_ranks(wait.get("solver_processes") or []))
        if wait.get("cpu_spin_seconds") is not None:
            resp["cpu_spin_seconds"] = wait.get("cpu_spin_seconds")
        return resp

    if not wait["saw_solver"]:
        # 不报成功：没见求解器就等于「没有发生求解」。工程里已有解时，大概率是 LASPCEM 认为
        # 结果已是最新而跳过（Message: already calculated）——这是正常优化，重算需让模型真的变化。
        if wait.get("reason") == "gui_exited":
            # 求解脚本刻意不包装（包装会抑制异步求解）⇒ 脚本内异常拿不到；
            # 只能靠 GUI 退出码 + 让调用方去 GUI Message 面板看（BPF.sem）
            resp = error_response(
                "SOLVE_NOT_TRIGGERED",
                (f"LASPCEM GUI 执行求解脚本时自行退出（exit_code={wait.get('gui_exit_code')}），"
                 "没有出现 mpiexec/phofem 求解器"),
                hint=("求解脚本刻意不做日志包装（实测包装会抑制异步求解），脚本内异常拿不到。"
                      "先用 open_laspcem_project 手动打开该工程、点 Analyze 看 Message 面板；"
                      "常见原因：工程打不开（引用的材质/文件缺失、从别处拷贝的工程）、"
                      "setup 与算法不匹配、.sem 版本过旧。"),
            )
            resp.update(evidence)
            resp["reason"] = "gui_exited"
            resp["gui_exit_code"] = wait.get("gui_exit_code")
            return resp
        hint = _solve_hint(setup, script_log, resolved)
        if before:
            hint += (f"（工程里已有解 {', '.join(before)}：也可能是 LASPCEM 认为结果已是最新而跳过；"
                     "要重算请先让模型发生变化——改变量/几何后它会自己重算）")
        # setup 名是"探测不到、退用 Setup1"时，本分支的根因很可能就是名字错（静默空转）：
        # 别让调用方去猜"结果已最新"还是"名字不对"，直接给可操作错误码。
        code = "SETUP_NAME_UNKNOWN" if setup_source == "fallback_default" else "SOLVE_NOT_TRIGGERED"
        if code == "SETUP_NAME_UNKNOWN":
            hint = (f"`.sem` 里探测不到 setup 名，已退用 \"{setup}\"。请显式传 setup_name —— "
                    "用 get_laspcem_setup 看 `setup_candidates`（未求解工程会从 .aedt 的 SolveSetups 块回源）。"
                    "实测 setup 名不叫 Setup1 时，传裸 Setup1 会让 cem.FEMAnalyze 静默空转。")
        resp = error_response(
            code,
            "脚本执行完毕但没有出现 mpiexec/phofem 求解器进程，判定没有真正求解",
            hint=hint,
        )
        resp.update(evidence)
        resp["skipped_likely"] = bool(before)
        return resp

    if wait.get("cancelled"):
        # 取消优先：不再往下判 finished / 补保存，避免"取消后又起一个 GUI 去 SaveAs"
        resp = error_response(
            "SOLVE_CANCELLED",
            "求解任务被取消（已跳过补保存）",
            sem_path=resolved,
        )
        resp.update(evidence)
        return resp

    # 「停在哪一阶段 / 是否早退」只在真要报失败时才算：成功路径不该多读一遍结果目录。
    solved_after = is_solved(resolved)
    stage: dict[str, Any] = {}
    where = "unknown"
    early = False
    if finished is False or not solved_after:
        stage = _solve_stage(resolved, post_before=post_before)
        cmds = " | ".join(str(p.get("cmdline", "")) for p in (wait.get("solver_processes") or []))
        where = _classify_solve_stage(stage, cmds)
        early = _is_early_exit(where, stage, finished)

    # A 方案：`finished=False` 只说明"日志没写 finished"，其中有两种完全不同的情形 ——
    #   ① 跑完了但没收敛/结果残缺：有扫频产物 ⇒ 重跑白等，保持 SOLVE_INCOMPLETE、不重试；
    #   ② 死在自适应阶段且零产物（和"被掐"没有区别）⇒ 按 SOLVER_EXITED_EARLY 重试，
    #      这正是原来"日志写半截就死"永远不重试的那个洞。
    if finished is False and not early:
        resp = error_response(
            "SOLVE_INCOMPLETE",
            "求解器进程跑完了，但求解日志里没有 \"successfully finished\"（可能不收敛或中途失败）",
            hint="看 solve_log 末尾的报错；必要时调整网格/收敛设置后重跑。",
            retryable=False,          # 有产物仍不收敛 ⇒ 重跑白等（与零产物早退区分开）
            solve_log=solve_log_path,
        )
        resp["stage"] = where
        resp.update(stage)
        resp.update(evidence)
        return resp

    if not solved_after or early:
        # 求解跑过、也补了 SaveAs，但顶层 .sem 仍无解记录 ⇒ 不能报成功。
        # 光说「没保存」调用方没法判断下一步，所以把「停在哪一阶段」一起给出来；
        # 停在自适应且没有任何扫频产物 = 求解器被提前终止（早退），属**可重试**，给独立错误码。
        code = "SOLVER_EXITED_EARLY" if early else "SOLVE_NOT_SAVED"
        # 诊断字段统一放**顶层**（与 evidence 同层），别一半在 details、一半在顶层让消费方猜：
        # `stage` 是阶段名字符串，`**stage` 是 _solve_stage() 的 dict（轮数/产物），
        # 两者都展开进同一个 update；persist 只从 evidence 走，不再单独传给 error_response。
        resp = error_response(
            code,
            (f"求解器只跑了 {round(wait.get('solver_seconds') or 0, 1)}s 就在 {where} 阶段消失，"
             f"顶层 .sem 无解记录" if early else
             "求解结束（并已补一次 SaveAs），但顶层 .sem 里仍没有解记录")
            + (f"（2D 自适应 {stage['adapt_2d_iterations']} 轮 / 3D 自适应 "
               f"{stage['adapt_3d_iterations']} 轮 / 扫频产物 {stage['post_dir_files']} 个文件）"),
            hint=("求解器在自适应阶段被提前终止（LASPCEM 侧行为，模型/设置没有任何报错），"
                  "**重跑通常能过**；工具已回滚那次 SaveAs，原工程没有被半成品污染。"
                  if early else
                  "扫频有产物但无解记录 ⇒ 结果只写在工作副本，先看 persist.script_log。"),
            retryable=bool(early),
        )
        resp.update({"stage": where, "early_exit": early,
                     "last_solver_cmdline": cmds[:400], **stage})
        resp.update(evidence)
        return resp

    return {
        "success": True,
        "sem_path": resolved,
        "solved": True,
        "skipped": False,
        **evidence,
        "message": (f"求解完成（setup={setup}，求解器跑了 {wait['solver_seconds']}s），"
                    f"工程 {size_before} → {size_after} 字节"),
    }


def _resolve_setup_name_ex(sem_path: str, setup_name: str) -> tuple[str, str]:
    """确定 setup 名，并说明它的来源。返回 `(名字, 来源)`。

    来源三档：`explicit`（调用方给的）/ `detected`（`.sem` 里探测到）/ `fallback_default`
    （**探测不到**，退用 `"Setup1"` —— 这一档很可疑：实测 setup 若叫 `RF` 之类，传裸 `Setup1`
    会让 `cem.FEMAnalyze` 静默空转（3 s 返回、无 mpiexec/phofem、无新解），所以调用方
    （`run_laspcem_solve`）在这种来源下拿不到求解器时会回 `SETUP_NAME_UNKNOWN` 而不是
    含糊的 `SOLVE_NOT_TRIGGERED`。
    """
    explicit = (setup_name or "").strip()
    if explicit:
        return explicit, "explicit"
    detected = detect_setup_name(sem_path)
    if detected:
        return detected, "detected"
    return "Setup1", "fallback_default"


def _resolve_setup_name(sem_path: str, setup_name: str) -> str:
    """只取名字（保留老接口）。"""
    return _resolve_setup_name_ex(sem_path, setup_name)[0]


def _resolve_solution_name(sem_path: str, setup_name: str,
                           solution_name: str) -> tuple[str, list[str]]:
    """确定 report 族 API 用的解名称：调用方给的优先，否则 = 算法_<setup 基名>。

    实测：`Setup1(FEM)` 对应的解名是 `FEM_Setup1`（s2p 头 / 图例 / GUI Solution 字段三处一致）。
    .sem 里的 `FEM_1`/`FEM_2` 是内部结果 id，只作排查候选回传，不参与取名。

    Returns:
        (解名称, .sem 里探测到的内部解候选)。
    """
    candidates = detect_solution_names(sem_path)
    explicit = (solution_name or "").strip()
    if explicit:
        return explicit, candidates
    base, algo = split_setup_name(setup_name)
    return f"{algo}_{base}", candidates


def _resolve_snp_output(requested: str) -> str | None:
    """找到 Touchstone 的实际产物：LASPCEM 按端口数命名（请求 x.sNp → 2 端口落地 x.s2p）。

    先看请求路径本身；不存在则同目录按 `<stem>.s<N>p`（不分大小写）找，多份取最新。
    找不到返回 None。
    """
    p = Path(requested)
    if p.is_file():
        return str(p)
    stem = p.with_suffix("")
    parent = stem.parent
    if not parent.is_dir():
        return None
    # ⚠️ 真机双重不匹配（复现）：① LASPCEM 把请求串里的 "snp" 整段替换成 "s2p"
    # （export_laspcem_snp_<ts>.sNp → 落地 export_laspcem_s2p_<ts>.sNp），stem 变了；
    # ② 落地文件的扩展名就是 ".sNp"（N 不是端口数字），原 `\.s\d+p` 也匹配不上。
    # 两者叠加 ⇒ 永远等不到产物，白等满 export timeout、任务假 RUNNING、export_result 拿不到路径。
    frag = re.escape(stem.name).replace("snp", r"s(?:np|\d+p)")
    pat = re.compile(frag + r"\.s(?:np|\d+p)", re.IGNORECASE)
    cands = [f for f in parent.iterdir() if f.is_file() and pat.fullmatch(f.name)]
    return str(max(cands, key=lambda f: f.stat().st_mtime)) if cands else None


_SNP_SUFFIX_RE = re.compile(r"^\.s(\d+)p$", re.IGNORECASE)


def _snp_port_count(path: str) -> int | None:
    """从 Touchstone 数据推端口数：一行的数值个数 = 1（频率）+ 2·N²（S 的实虚）⇒ N=√(cols/2)。"""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if not s or s[0] in "!#":
                    continue
                parts = s.replace(",", " ").split()
                try:
                    nums = [float(v) for v in parts]
                except ValueError:
                    continue
                cols = len(nums) - 1                      # 去掉首列频率
                if cols <= 0 or cols % 2:
                    return None
                n = int(round((cols // 2) ** 0.5))
                return n if n >= 1 and 2 * n * n == cols else None
    except OSError:
        return None
    return None


def _normalize_snp_filename(path: str, requested: str = "") -> str:
    """把 LASPCEM 落地的 `*.sNp` 改名成标准 `.s<N>p`（内容本来就是标准 Touchstone）。

    实测：请求 `x.snp` → LASPCEM 把串里的 "snp" 替成 "s2p"，扩展名却留 `.sNp`
    （`export_laspcem_snp_<ts>.sNp` → `export_laspcem_s2p_<ts>.sNp`），ADS 之类不认这个后缀。
    端口数从数据列数推；调用方明确给了 `.s<N>p` 就照它。改名失败（被占用等）原样返回，
    不冒充成功。
    """
    src = Path(path)
    if not re.fullmatch(r"\.snp", src.suffix, re.IGNORECASE):
        return str(src)
    req_ext = Path(requested).suffix if requested else ""
    if _SNP_SUFFIX_RE.match(req_ext or ""):
        ext = req_ext.lower()
    else:
        n = _snp_port_count(str(src))
        if not n:
            return str(src)
        ext = f".s{n}p"
    dst = src.with_suffix(ext)
    if dst == src:
        return str(src)
    try:
        if dst.exists():
            dst.unlink()
        src.rename(dst)
    except OSError:
        return str(src)
    return str(dst)


@mcp.tool()
def export_laspcem_snp(
    sem_path: str,
    output_path: str = "",
    setup_name: str = "",
    solution_name: str = "",
    sweeping_parameters: dict | None = None,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """导出 .sem 工程的 S 参数为 Touchstone 文件（后缀按端口数落成标准 .s<S>p）。

    **只导已求解的工程**：没求解就立刻返回 `SOLVE_REQUIRED`（不起 GUI、不阻塞），
    提示调用方提交 `run_laspcem_solve_async(then_export=True)` —— 求解与导出由服务端串起来。
    产物按端口数命名（2 端口 → `.s2p`）。LASPCEM 自己会把请求名里的 "snp" 替成 "s2p"、
    扩展名却留 `.sNp`，所以导出成功后工具会把它改名成标准 `.s2p/.s4p`（原路径记在 `renamed_from`）。

    ⚠️ 不做「强制重解」：LASPCEM 对模型未变化的工程会跳过重算，这是正常行为。
    需要重算就让模型真的变化（改变量/几何）。

    用法：导出这个工程的 S 参数；把 C:/demo.sem 的 S 参数导成 Touchstone

    Args:
        sem_path: .sem 工程文件绝对路径。
        output_path: 输出路径（可写 .s2p/.sNp）；空则落到默认产物目录。实际后缀由端口数决定。
        setup_name: setup 名；默认从 .sem 探测（求解过的是 Setup1(FEM) 这种，带算法后缀）。
        solution_name: 解名称；默认 = 算法_<setup 基名>（如 FEM_Setup1）。
        sweeping_parameters: 扫参变量 {变量名: ['nominal',...]}，默认按工程变量取标称值。
        timeout_seconds: 导出阶段最长等待秒数，默认 120（正常 8–11 s；旧默认 600 与 MCP 客户端
            超时同值，会让调用方先超时、拿不到工具自己的错误码）。

    Returns:
        {"success": True, "output_path": "...s2p", "requested_output_path": "...",
         "exported": True, "setup_name": "Setup1(FEM)", "solution_name": "FEM_Setup1",
         "solved_first": bool, "attempts": ["export-only"], "script_exit_code": int,
         "warning"/"note": str, "message": "..."}
    """
    out_path_raw = (output_path or "").strip()
    if out_path_raw and Path(out_path_raw).is_dir():
        return error_response(
            "INVALID_PARAMETERS",
            f"output_path 必须是文件路径，收到的是目录: {out_path_raw}",
            hint=("传 .../xxx.sNp 或 .../xxx.s2p。只给目录时 LASPCEM 导不出文件，"
                  "工具会白等 30 s 才报 EXPORT_NO_OUTPUT。"),
        )
    try:
        resolved = validate_file(sem_path, (".sem",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    exe, err = _resolve_exe("")
    if err:
        return err

    bad_setup = _check_explicit_setup(resolved, setup_name)
    if bad_setup:
        return bad_setup
    setup = _resolve_setup_name(resolved, setup_name)
    held = _project_in_use(resolved)
    if held:
        return _busy_response(held, "导出")
    busy = project_registry.conflict(resolved)   # 后台求解任务正在动这个工程
    if busy:
        return _registry_busy_response(busy, "导出")
    locks_removed = [p for p in [_clear_stale_lock(resolved)] if p]
    out = output_path.strip() or default_result_path("export_laspcem_snp", ".sNp")
    if output_path.strip():
        # 实测坑：目录不存在时不报错，LASPCEM 弹模态框等人 ⇒ 一路等到超时、调用方零诊断。
        # 先建父目录并确认可写，坏路径绝不启动 GUI。
        out_dir = Path(out).parent
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return error_response(
                "INVALID_PATH", f"输出目录无法创建：{out_dir}（{exc}）",
                hint="传一个可写目录下的文件名，例如 C:/Users/<你>/Desktop/x.sNp")
        if not os.access(out_dir, os.W_OK):
            return error_response(
                "INVALID_PATH", f"输出目录不可写：{out_dir}",
                hint="换一个可写目录（桌面/临时目录），或先修权限")
    sn, candidates = _resolve_solution_name(resolved, setup, solution_name)
    # ⚠️ 判「是否已求解」必须以 is_solved()（SolutionId 记录）为准，不能用解 id 候选是否非空：
    # 未求解的工程里也会残留 FEM_1/FEM_2 这类旧字符串（实测：is_solved=False 但
    # detect_solution_names 返回 ['FEM_1','FEM_2']），用它当判据会直接跳过求解、导出必然无产物。
    solved_first = False

    solved_now = is_solved(resolved)
    # 实测：结果目录 `1_Result` 被删也能导出 —— .sem 自带结果数据，
    # 打开工程时 LASPCEM 会把目录重建（BGA 工程实测 4.2 s 出 91 行）。
    # 所以这里**不设硬门槛**，只把事实记在返回体里；真导不出来由 EXPORT_NO_OUTPUT 兜底。
    results_present = _results_present(resolved)
    results_dir_before = _dir_stat(_results_dir(resolved))

    if not solved_now:
        # 不在导出里偷偷跑求解（那会让工具耗时从 5 s 变成 4 分钟、占死 MCP 请求）。
        # 把"先求解"交给求解任务：服务端会在求解完成后自动接着导出。
        resp = error_response(
            "SOLVE_REQUIRED",
            "工程尚未求解（.sem 里没有解记录），导出需要已求解的工程",
            hint=("先调 run_laspcem_solve_async(sem_path=…) 求解；想一把串完就加 then_export=True，"
                  "完成后用同一个 task_id 查结果（那时导出只需 5 秒）"
                  + ("。results_present=true：工程目录里有结果日志但 .sem 无解记录"
                     "（可能被回滚/替换过），重跑前先确认旧结果是否还有效" if results_present else "")),
            sem_path=resolved,
        )
        resp["suggested"] = {"tool": "run_laspcem_solve_async",
                             "arguments": {"sem_path": resolved, "then_export": True}}
        resp["running_solve_task"] = _running_solve_task_for(resolved)
        resp["results_present"] = results_present
        return resp

    sweeping_auto = sweeping_parameters is None
    if sweeping_auto:
        sweeping_parameters = {v: ["nominal"] for v in extract_design_variables(resolved)}
    # 「探测不到变量」≠「导出的数据不全」：绝大多数工程本来就没有扫参变量（单维数据），
    # 拿它当 warning 会让每次导出都顶着一条不存在的风险。只有「读不出 setup」才算真风险。
    empty_sweep_warning = ""
    empty_sweep_note = ""
    if sweeping_auto and not sweeping_parameters:
        try:
            from servers.laspcem.setup_reader import read_setup_report
            read_setup_report(str(Path(resolved)))
            empty_sweep_note = ("工程里没有可扫的设计变量，导出按标称值（单维）落盘；"
                                "确有多维扫参请显式传 sweeping_parameters。")
        except Exception:  # noqa: BLE001 — 连 setup 都读不出来才是真风险
            empty_sweep_warning = ("读不出 .sem 的 setup/变量信息，导出的数据维度可能不全；"
                                   "如需指定请传 sweeping_parameters。")

    log = default_log_path("export")
    script = build_export_snp_script(
        resolved, out, setup_name=setup, solution_name=sn,
        sweeping_parameters=sweeping_parameters, log_path=log,
    )
    # 不等进程退出（GUI 常常不退），改为轮询产物；拿到文件后主动关 GUI
    proc, script_path, spawn_err = _spawn_script(exe, script)
    if spawn_err:
        return error_response("EXPORT_FAILED", spawn_err, script_log=log)
    ctx_handle = _ctx_handle()
    if ctx_handle is not None:
        ctx_handle["proc"] = proc
        ctx_handle["script_path"] = script_path
    # 导出前先给已有同名产物拍指纹：只有被本次改写过的才算成功（否则旧文件会造成假成功）
    existing = _resolve_snp_output(out)
    before_sig = _file_sig(existing) if existing else None
    # 实测：`is_solved=True` 但结果目录被清空的工程，LASPCEM 会报
    # error 892（calculation result is no longer valid；旧版报 167）并且**不会产出** Touchstone，
    # 同时弹一个模态「Do you want to exit the program?」确认框。这种情形最多等 30 s 就判失败。
    wait_seconds, results_invalid_suspect = timeout_seconds, False
    if solved_now and not results_present:
        wait_seconds = min(int(timeout_seconds), 30)
        results_invalid_suspect = True
    t0 = time.time()
    wait_reason: dict[str, str] = {}
    try:
        actual = _wait_for_artifact(out, proc, wait_seconds, before_sig=before_sig,
                                    log_path=log, reason=wait_reason)
    finally:
        _terminate(proc)
        after_lock = _clear_stale_lock(resolved)
        if after_lock and after_lock not in locks_removed:   # 开头可能已清过同一个锁，别重复上报
            locks_removed.append(after_lock)
    results_dir_after = _dir_stat(_results_dir(resolved))
    elapsed = round(time.time() - t0, 1)
    rc = proc.returncode if proc is not None else None

    # 脚本自己会往同一个 log 写 BEGIN/OK/traceback；下面写摘要前先留存原文，
    # 否则脚本异常栈被摘要覆盖，script_log_tail 里只剩摘要
    script_output = _read_script_log(log)
    runtime = _read_export_solutions(log)
    candidates_source = "runtime" if runtime["solutions"] else "sem"   # 真解名 vs .sem 推断
    if runtime["solutions"]:
        # LASPCEM 报回来的才是真解名：推测名不在其中说明 setup 名与工程约定不一致，
        # 脚本已经自动切到它给的那个解，这里把结论落到返回体里（别谎报推测名）
        candidates = runtime["solutions"]
        if sn not in candidates:
            sn = runtime["picked"] or candidates[0]
    with Path(log).open("a", encoding="utf-8") as fh:
        fh.write("\n".join([
            f"exe={exe}",
            f"script={script_path}",
            f"setup={setup}",
            f"solution={sn}",
            f"runtime_solutions={runtime['solutions']}",
            f"runtime_picked={runtime['picked']}",
            f"requested={out}",
            f"artifact={actual}",
            f"artifact_sig_before={before_sig}",
            f"stale_lock_removed={locks_removed}",
            f"elapsed={elapsed}",
            f"script_exit_code={rc}",
        ]) + "\n")

    renamed_from = None
    if actual:
        fixed = _normalize_snp_filename(actual, out)
        if fixed != actual:
            renamed_from, actual = actual, fixed
    rows = _snp_data_rows(actual) if actual else 0
    if actual and rows == 0:
        return error_response(
            "EXPORT_EMPTY",
            f"导出文件 {actual} 只有表头/没有数据行（0 行数值）",
            hint=("解名或扫频参数可能不对；也可能是该解本身没有插值数据。"
                  "看 script_log_tail 与 GUI 的 Message 面板。"),
            output_path=actual,
            solution_name=sn,
            script_log=log,
            script_log_tail=_read_script_log(log),
            script_output=script_output,
        )

    if actual:
        result = {
            "success": True,
            "sem_path": resolved,
            "output_path": actual,
            "requested_output_path": out,
            "exported": True,
            "data_rows": rows,
            "setup_name": setup,
            "solution_name": sn,
            "solution_candidates": candidates,
            "solution_candidates_source": candidates_source,
            "sweeping_variables": sorted(sweeping_parameters),
            "sweeping_parameters_auto": sweeping_auto,
            "solved_first": solved_first,
            "results_present_before": results_present,
            "results_dir_before": results_dir_before,
            "results_dir_after": results_dir_after,
            "results_dir_changed": results_dir_before != results_dir_after,
            "elapsed_seconds": elapsed,
            # LASPCEM 脚本正常跑完也是 exit_code=1（脚本内 app.Exit() 的固定行为），
            # 当失败判据会误报；成败一律看产物。键名刻意不叫 exit_code，免被当退出码解读。
            "script_exit_code": rc,
            "stale_lock_removed": locks_removed,
            "script_path": script_path,
            "script_log": log,
            "script_log_tail": _read_script_log(log),
            "script_output": script_output,
            "artifacts": [build_artifact("snp", actual, "export_laspcem_snp")],
            "message": (f"已导出 {actual}（{rows} 行数据）"
                        + ("（导出前自动求解）" if solved_first else "")),
            **build_file_link(actual, "打开 S 参数文件"),
        }
        if renamed_from:
            result["renamed_from"] = renamed_from
        if empty_sweep_warning:
            result["warning"] = empty_sweep_warning
        elif empty_sweep_note:
            result["note"] = empty_sweep_note
        return result

    if runtime["no_solution"]:
        resp = error_response(
            "EXPORT_NO_SOLUTION",
            "工程里没有任何可用解（report.GetAllSolution() 返回空），导出已跳过",
            hint=("先求解：run_laspcem_solve_async(sem_path=…, then_export=True)。"
                  "若工程明明算过，多半是结果已被回滚/替换（.sem 被换掉、1_Result 被清空）——重跑一次求解。"),
            sem_path=resolved, setup_name=setup, solution_name=sn,
            script_log=log, script_log_tail=_read_script_log(log),
            script_output=script_output,
        )
        return resp

    stalled = wait_reason.get("code") == "stalled"
    resp = error_response(
        "EXPORT_STALLED" if stalled else "EXPORT_NO_OUTPUT",
        ("导出停摆：脚本日志长时间没有新增、也没有任何产物（GUI 大概率卡在模态框 —— "
         "输出路径无权限/磁盘满/路径非法，或 LASPCEM Message 面板有报错等人确认）"
         if stalled else
         (f"{wait_seconds}s 内没有产生 Touchstone 文件（请求 {out}，也未找到同名 .s<N>p）"
          + ("；工程有解记录但结果目录为空，疑似结果已失效（GUI Message 面板实测 error 892，旧版 167）"
             if results_invalid_suspect else ""))),
        hint=(("先看 GUI 的 Message 面板有没有弹窗/报错；确认输出目录可写、磁盘有空间；"
               "同样参数重试一次通常就能过（停摆多由模态框或瞬时占用引起）")
              if stalled else
              (("工程有解记录但结果目录为空，GUI Message 面板实测 error 892（旧版 167，结果已失效）；"
                "此时 GUI 会弹「Do you want to exit the program?」模态框，工具等 30 s 后强杀。"
                "重新求解一次（模型真的变化才会重算：改变量/几何），或从源 .aedt 重新导入；"
                "本工具不做强制重解。")
               if results_invalid_suspect else
               (f"setup={setup}, solution={sn}, 是否先求解={solved_first}, elapsed={elapsed}s；"
                "看 script_log_tail 与 GUI 的 Message 面板"))),
        script_log=log,
        script_log_tail=_read_script_log(log),
        solution_candidates=candidates,
        solution_candidates_source=candidates_source,   # 成功/失败体同一个契约，别只在一半里有
    )
    resp["wait_reason"] = wait_reason.get("code", "")
    resp["results_present_before"] = results_present
    resp["results_dir_before"] = results_dir_before
    resp["results_dir_after"] = results_dir_after
    resp["results_dir_changed"] = results_dir_before != results_dir_after
    resp["waited_seconds"] = wait_seconds
    resp["script_output"] = script_output
    return resp


@mcp.tool()
def build_laspcem_report(
    sem_path: str,
    setup_name: str = "",
    report_name: str = "Sparameter_1",
    solution_name: str = "",
    timeout_seconds: int = 600,
    port_count: int = 0,
) -> dict[str, Any]:
    """给已求解的 .sem 工程建 S 参数网络报告（没求解就返回 SOLVE_REQUIRED）。

    通过 `laspcem /session <脚本>` 执行，report.CreateNetworkPlot 建矩形坐标网络报告。

    用法："给这个工程建 S 参数报告"、"对 C:/demo.sem 建网络报告"

    Args:
        sem_path: .sem 工程文件绝对路径。
        setup_name: setup 名；默认从 .sem 自动探测（求解过的是 Setup1(FEM) 这种）。
        report_name: 报告名，默认 "Sparameter_1"。
        solution_name: 解名称；默认 = 算法_<setup 基名>（如 FEM_Setup1）。
        timeout_seconds: 建报告阶段最长等待秒数，默认 600。
        port_count: 端口数（决定画哪些 S(i,j)）；0 = 自动（看同目录 Touchstone 后缀，兜底 2）。

    Returns:
        {"success": True, "sem_path": "...", "report_name": "...", "setup_name": "Setup1(FEM)",
         "solution_name": "FEM_Setup1", "solution_candidates": ["FEM_1", "FEM_2"],
         "solved_first": bool, "verified": False, "message": "..."}
        solution_candidates 是 .sem 里的内部结果 id（`FEM_1`/`FEM_2` 这种），仅供排查，
            不是 report API 的解名 —— 与 export_laspcem_snp 返回的运行时解名（`FEM_RF`）不是同一类，
            所以本工具额外带 `solution_candidates_source="sem"`。
    """
    report_name, name_err = require_nonempty(report_name, label="report_name")
    if name_err:
        return name_err
    try:
        resolved = validate_file(sem_path, (".sem",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    exe, err = _resolve_exe("")
    if err:
        return err

    bad_setup = _check_explicit_setup(resolved, setup_name)
    if bad_setup:
        return bad_setup
    setup = _resolve_setup_name(resolved, setup_name)
    held = _project_in_use(resolved)
    if held:
        return _busy_response(held, "建报告")
    busy = project_registry.conflict(resolved)   # 后台求解任务正在动这个工程
    if busy:
        return _registry_busy_response(busy, "建报告")
    locks_removed = [p for p in [_clear_stale_lock(resolved)] if p]
    sn, candidates = _resolve_solution_name(resolved, setup, solution_name)
    # 遗留字段：旧版「导出前自动求解」删掉后 solved_first 永远是 False，
    # message 里的「（导出前自动求解）」分支永不触发（复核，保留字段以免破坏调用方）
    solved_first = False
    solved_now = is_solved(resolved)
    results_present = _results_present(resolved)   # 同上：只记录，不阻断
    if not solved_now:
        # 同导出：不在建报告里偷偷求解，交给求解任务（服务端串起来，完成后自动接着建报告）
        resp = error_response(
            "SOLVE_REQUIRED",
            "工程尚未求解（.sem 里没有解记录），建报告需要已求解的工程",
            hint=("先调 run_laspcem_solve_async(sem_path=…) 求解；想一把串完就加 then_report=True，"
                  "完成后用同一个 task_id 查结果（那时建报告只需 6 秒）"
                  + ("。results_present=true：工程目录里有结果日志但 .sem 无解记录"
                     "（可能被回滚/替换过），重跑前先确认旧结果是否还有效" if results_present else "")),
            sem_path=resolved,
        )
        resp["suggested"] = {"tool": "run_laspcem_solve_async",
                             "arguments": {"sem_path": resolved, "then_report": True}}
        resp["running_solve_task"] = _running_solve_task_for(resolved)
        resp["results_present"] = results_present
        return resp
    sweeping_parameters = {v: ["nominal"] for v in extract_design_variables(resolved)}
    results_dir_before = _dir_stat(_results_dir(resolved))
    log = default_log_path("report")
    ports = int(port_count) if port_count else detect_port_count(resolved)
    script = build_report_script(
        resolved, setup_name=setup, report_name=report_name,
        solution_name=sn, port_count=ports, sweeping_parameters=sweeping_parameters,
        log_path=log,
    )
    # 不等进程退出（GUI 常常 app.Exit() 后仍不退），用 .sem 是否被 SaveAs 改写当完成信号
    sig0 = _file_sig(resolved)
    proc, script_path, spawn_err = _spawn_script(exe, script)
    if spawn_err:
        return error_response("REPORT_FAILED", spawn_err, script_log=log)
    t0 = time.time()
    verified = False
    try:
        while time.time() - t0 < timeout_seconds:
            sig = _file_sig(resolved)
            if sig is not None and sig != sig0:
                verified = True
                break
            if _script_log_failed(log):
                break          # 脚本已抛异常 ⇒ 工程不会再有改动，立刻收手
            if proc.poll() is not None:
                break
            time.sleep(1)
    finally:
        _terminate(proc)
        after_lock = _clear_stale_lock(resolved)
        if after_lock and after_lock not in locks_removed:   # 开头可能已清过同一个锁，别重复上报
            locks_removed.append(after_lock)
    elapsed = round(time.time() - t0, 1)
    rc = proc.returncode if proc is not None else None
    # 同 export：摘要覆盖前先留存脚本原文
    script_output = _read_script_log(log)
    Path(log).write_text("\n".join([
        f"exe={exe}", f"script={script_path}", f"setup={setup}", f"solution={sn}",
        f"report={report_name}", f"sem_saved={verified}", f"elapsed={elapsed}", f"script_exit_code={rc}",
        f"stale_lock_removed={locks_removed}",
    ]) + "\n", encoding="utf-8")

    if not verified and elapsed >= timeout_seconds:
        return error_response("REPORT_TIMEOUT", f"{timeout_seconds}s 内没看到工程被改写（SaveAs）",
                              retryable=True, script_log=log, elapsed=elapsed,
                              script_output=script_output)

    if not verified:
        # GUI 提前退出（proc.poll() 有值）或循环异常结束 ⇒ 无法确认报告真的建上，
        # 不能报 success。复核：原来只在 message 里写「请到 GUI 确认」，
        # 读 success 的 agent 会当成「建报告成功」。
        return error_response(
            "REPORT_NOT_VERIFIED",
            (f"建报告脚本已执行，但工程没有被改写，无法确认报告 {report_name} 是否真的建上"
             f"（elapsed={elapsed}s，script_exit_code={rc}）"),
            hint=("看 script_output / script_log 与 GUI Message 面板；常见原因：解名或 setup 不匹配、"
                  "工程打不开、报告脚本报错。必要时到 GUI 手工建一次确认。"),
            retryable=True, script_log=log, elapsed=elapsed, script_exit_code=rc,
            report_name=report_name, verified=False, script_output=script_output,
            port_count=ports, setup_name=setup, solution_name=sn,
        )

    return {
        "success": True,
        "sem_path": resolved,
        "report_name": report_name,
        "setup_name": setup,
        # 同 export/import：脚本宿主 app.Exit() 后恒为 1，不是成败判据（成败看 verified）
        "script_exit_code": rc,
        "verified": verified,
        "port_count": ports,
        "results_dir_before": results_dir_before,
        "results_dir_after": _dir_stat(_results_dir(resolved)),
        "results_present_before": results_present,
        "elapsed_seconds": elapsed,
        "stale_lock_removed": locks_removed,
        "solution_name": sn,
        "solution_candidates": candidates,
        "solution_candidates_source": "sem",   # .sem 里的内部结果 id，与 export 的运行时解名不是一类
        "solved_first": solved_first,
        "script_path": script_path,
        "script_log": log,
        "script_log_tail": _read_script_log(log),
        "script_output": script_output,
        "artifacts": [build_artifact("report", resolved, "build_laspcem_report")],
        "message": (f"已在 LASPCEM 中创建报告 {report_name}（注意：本工具会 SaveAs 改写该 .sem，"
                    f"文件会变大）"
                    f"（verified={verified}：{'工程已被 SaveAs 改写' if verified else '未见工程改写，请到 GUI 确认'}）"),
        **build_file_link(resolved, "打开报告"),
    }


def _snapshot(directory: Path, pattern: str) -> dict[str, tuple[int, float]]:
    """目录里符合 pattern 的文件的 (size, mtime) 快照。"""
    snap: dict[str, tuple[int, float]] = {}
    try:
        for f in directory.glob(pattern):
            try:
                st = f.stat()
            except OSError:
                continue
            snap[str(f)] = (st.st_size, st.st_mtime)
    except OSError:
        pass
    return snap


def _sem_snapshot(directory: Path) -> dict[str, tuple[int, float]]:
    """OutputDir 里现有 .sem 的 (size, mtime) 快照，用来判断导入产出了哪个文件。"""
    return _snapshot(directory, "*.sem")


def _remove_generated_script(sem_path: str, before: dict[str, tuple[int, float]]) -> list[str]:
    """删掉导入时 LASPCEM 自动生成的同名建模脚本 `<stem>.py`。

    实测：每次 aedt→sem 都会在输出目录留下 `<工程名>.py`（与 .sem 同 stem）。
    只删**本次新建或被改写**的那份（与 before 快照比对），用户原有的同名脚本不动。
    """
    script = Path(sem_path).with_suffix(".py")
    try:
        st = script.stat()
    except OSError:
        return []
    if before.get(str(script)) == (st.st_size, st.st_mtime):
        return []                      # 本来就存在且未变 ⇒ 不是本次生成
    try:
        script.unlink()
        return [str(script)]
    except OSError:
        return []


def _aedt_design_count(aedt_path: str) -> int:
    """`.aedt` 里的 design 个数（`DesignName='…'` 去重计数；读不到返回 0 = 未知）。"""
    try:
        text = Path(aedt_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return len(set(re.findall(r"DesignName='([^']*)'", text)))


def _wait_for_new_sems(output_dir: str, before: dict[str, tuple[int, float]],
                       proc: subprocess.Popen | None, timeout_seconds: int,
                       poll: float = 2.0, script_log: str = "",
                       settle_seconds: float = 8.0, expected: int = 0) -> list[str]:
    """等 `aedt.Import` 把**这个 .aedt 里的所有 design** 都导完，返回新/被改写的 `.sem` 列表。

    产物文件名由 aedt 内的 design 名决定（`CPWG-1.aedt` → `CPWG-1-HFSSDesign1.sem`），
    所以靠"目录里哪些 .sem 是新的/变过的"来认定，不按输入文件名硬推。

    ⚠️ 一次 Import 会**按 design 逐个**产出 `.sem`：实测 5 个 design 在 8 秒内连出 5 份
    （每份间隔 ~2 s），全部导完才算完成。原实现取第一个就返回，紧接着 `_terminate(proc)`
    关掉 GUI ⇒ 后面 4 个 design 直接被掐掉（表现为「多设计只导出一个」）。
    因此这里改成「出现过新 .sem 后，连续 `settle_seconds` 没有新文件/大小变化」才收工。

    `expected`（= `.aedt` 里的 design 数，未知传 0）给了就按数量收工：**没凑够不按 settle 收手**，
    继续等（靠 GUI 退出 / 脚本报错 / 总超时兜底）。起因是异构 `.aedt`（小衰减器 + 大天线阵）
    慢 design 落地间隔可能 >8 s，纯 settle 判据会提前收工、紧接着 `_terminate(proc)` 把后面
    的 design 掐掉且**毫无提示**。凑不够时最后仍会返回已收到的部分，由调用方给 warning。

    `script_log` 给了就顺便盯脚本日志：**出现 Traceback/Import failed 立刻收手**。
    实测：导入失败时脚本抛 `Exception: Import AEDT file failed`，但 GUI 没有 Exit 会一直活着
    ⇒ 只看进程/超时要白等 600 s，看日志 10 s 就结束。
    """
    directory = Path(output_dir)
    t0 = time.time()
    collected: dict[str, tuple[int, float]] = {}
    last_change = 0.0

    def _snapshot_changed() -> dict[str, tuple[int, float]]:
        """新产生或被改写的 .sem（大小+mtime 与导入前不同的）。"""
        now = _sem_snapshot(directory)
        return {p: sig for p, sig in now.items() if before.get(p) != sig and sig[0] > 0}

    def _script_failed() -> bool:
        """脚本日志是否已有失败痕迹（Traceback / LASPCEM 的 Import failed）。"""
        if not script_log:
            return False
        text = _read_script_log(script_log) or ""
        return _text_has_failure(text, extra=("Import AEDT file failed",))

    def _done() -> list[str]:
        now = _sem_snapshot(directory)
        return sorted(collected, key=lambda p: now.get(p, (0, 0))[1])

    while True:
        changed = _snapshot_changed()
        if changed != collected:
            collected = changed
            last_change = time.time()
        if collected:
            short = expected > 0 and len(collected) < expected          # 还差几个 design
            # 收齐了（或无法预知该收几个）⇒ 再等一小段确认落盘稳定
            window = min(settle_seconds, 2.0) if expected > 0 else settle_seconds
            if not short and (time.time() - last_change) >= window:
                return _done()
            # 明明知道该收几个却长时间没新文件（导入失败/该 design 导不出）⇒ 别死等，
            # 返回已收到的部分，缺几个由调用方在 warning 里说清楚
            if short and (time.time() - last_change) >= max(settle_seconds * 4, 30.0):
                return _done()
        if _script_failed():
            time.sleep(2)          # 给宿主留一点落盘时间，再确认一次
            return _done()
        if proc is not None and proc.poll() is not None:
            time.sleep(2)          # 给宿主流盘留点时间
            return _done()
        if time.time() - t0 > timeout_seconds:
            return _done()
        time.sleep(poll)


@mcp.tool()
def import_aedt_as_sem(
    aedt_path: str,
    output_dir: str = "",
    ansys_version: str = "2020.2",
    with_geometry_parameters: bool = True,
    delete_operand_parts: bool = True,
    delete_coordinate_systems: bool = False,
    background: bool = True,
    compatible: bool = True,
    timeout_seconds: int = 900,
    settle_seconds: int = 8,
    expected_designs: int = 0,
) -> dict[str, Any]:
    """把 ANSYS HFSS `.aedt` 导入 LASPCEM 并生成 `.sem` 工程（等价于 GUI 的 Import）。

    脚本照抄 GUI 录制：`app.New(0)` → 关掉空的 "Untitled 0" → `aedt.Import({...})`。
    因为 `background=True` 时导入是**异步**的，本工具会轮询 OutputDir 里新出现的 `.sem`，
    拿到文件后关闭 GUI，并回报该工程的求解状态（新导入的工程应为未求解）。
    导入过程会顺带生成同名建模脚本 `<工程名>.py`，本工具事后会删除本次生成的那份
    （`removed_scripts` 可见）；同时清理残留的 `~$<工程名>.lock`。

    用法：把这个 aedt 转成 sem；把 C:/demo.aedt 导入 LASPCEM 并给我 .sem 路径

    Args:
        aedt_path: 源 `.aedt` 文件绝对路径。
        output_dir: `.sem` 输出目录，默认与 `.aedt` 同目录。
        ansys_version: 源文件 ANSYS 版本，默认 "2020.2"。
        with_geometry_parameters: 是否带上几何参数（默认 True）。
        delete_operand_parts: 是否删除布尔运算的 operand 体（默认 True）。
        delete_coordinate_systems: 是否删除坐标系（默认 False）。
        background: 后台导入（异步，默认 True）。
        compatible: 兼容模式（默认 True）。
        timeout_seconds: 等 `.sem` 出现的最长秒数，默认 900。
        settle_seconds: 多设计导出的收尾窗口：出现过 .sem 后连续这么多秒没有新 design 落地才算导完
            （默认 8 s；单个 design 的 aedt 也可以传 0 求最快返回）。
        expected_designs: 该 `.aedt` 有几个 design；0 = 自动从 `.aedt` 里扫（启发式，二进制文件靠
            ASCII 串数 `DesignName`，可能数错）。确认过个数就直接传，返回体 `design_count_source`
            会标明用的是 `caller` 还是 `aedt_scan`。

    **多设计**：一次 Import 会把 aedt 里**所有 design** 都导成各自的 `.sem`
    （实测 5 个 design 8 秒内连出 5 份），全部产物在 `sem_paths` 里，`sem_path` 是第一个。

    Returns:
        {"success": True, "sem_path": "...-HFSSDesign1.sem", "sem_paths": ["...", "..."],
         "sem_count": 2, "design_count": 2, "expected_designs": 2, "received_designs": 2,
         "settle_window_used": 2.0, "settle_stall_timeout_seconds": 30.0,
         "output_dir": "...", "elapsed_seconds": 41.2, "is_solved": False,
         "setup_name": "Setup1", "setup_candidates": [...], "script_path": "...",
         "script_log": "...", "message": "...", "warning"?: "只收到 N 个 .sem …"}
        数量对账：`expected_designs`（`.aedt` 里数出的 design 数）/ `received_designs`（实收 `.sem`）/
        `sem_count`（= received）。`received < expected` 时必带 `warning`，**不再静默漏设计**；
        收尾窗口 `settle_window_used` 与"凑不齐就放弃"的 `settle_stall_timeout_seconds` 都是实际生效值。
        失败码：`IMPORT_NO_OUTPUT`（没产出 .sem）、`INVALID_PATH`、`IMPORT_FAILED`（启动失败）。
    """
    try:
        resolved = validate_file(aedt_path, (".aedt",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    exe, err = _resolve_exe("")
    if err:
        return err

    out_dir = output_dir.strip() or str(Path(resolved).parent)
    try:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return error_response("INVALID_PATH", f"输出目录不可用: {exc}")

    before = _sem_snapshot(Path(out_dir))
    before_py = _snapshot(Path(out_dir), "*.py")     # 用于事后删掉自动生成的同名建模脚本
    log = default_log_path("import")                 # 工具自己的汇总日志
    script_log = default_log_path("import_script")    # 脚本内部 BEGIN/OK + traceback
    script = build_import_aedt_script(
        resolved, out_dir, ansys_version=ansys_version,
        with_geometry_parameters=with_geometry_parameters,
        delete_operand_parts=delete_operand_parts,
        delete_coordinate_systems=delete_coordinate_systems,
        background=background, compatible=compatible, log_path=script_log,
    )
    proc, script_path, spawn_err = _spawn_script(exe, script)
    if spawn_err:
        return error_response("IMPORT_FAILED", spawn_err, script_log=log)

    # 单设计的 aedt 没必要等满 8 s 收尾窗口（实测 2 个 design 用 18.4 s，其中 8 s 纯等待）
    # design 数以调用方给的为准（启发式在二进制 .aedt 里可能数错，尤其是残留已删 design 名）
    scanned = _aedt_design_count(resolved)
    if expected_designs and expected_designs > 0:
        n_designs, design_source = int(expected_designs), "caller"
    else:
        n_designs, design_source = scanned, ("aedt_scan" if scanned else "unknown")
    settle = min(settle_seconds, 2) if 0 < n_designs <= 1 else settle_seconds
    # 实际"收齐后确认落盘稳定"的窗口是 min(settle, 2)（见 _wait_for_new_sems），
    # 和入参不是一回事；凑不齐时的放弃阈值是 max(4×settle, 30)。两个都要如实报。
    settle_window = min(settle, 2.0) if n_designs > 0 else settle
    settle_stall = max(settle * 4, 30.0)
    t0 = time.time()
    try:
        sems = _wait_for_new_sems(out_dir, before, proc, timeout_seconds,
                                  script_log=script_log, settle_seconds=settle,
                                  expected=n_designs)
    finally:
        _terminate(proc)
    sem_path = sems[0] if sems else None
    lock_removed = [p for p in (_clear_stale_lock(s) for s in sems) if p]   # 导入后清残留锁
    removed_scripts: list[str] = []
    for s in sems:
        removed_scripts += _remove_generated_script(s, before_py)
    elapsed = round(time.time() - t0, 1)
    # proc 就是 _spawn_script() 拉起的 laspcem.exe /session <导入脚本> 进程，returncode 是那个宿主进程的退出码。
    # 但是rc固定是1 这是 LASPCEM 的固定行为（脚本调 app.Exit() 后宿主进程恒返回 1），
    rc = proc.returncode if proc is not None else None

    Path(log).write_text("\n".join([
        f"exe={exe}",
        f"script={script_path}",
        f"source={resolved}",
        f"output_dir={out_dir}",
        f"sem={sem_path}",
        f"sem_count={len(sems)}",
        f"sem_paths={sems}",
        f"stale_lock_removed={lock_removed}",
        f"removed_scripts={removed_scripts}",
        f"elapsed={elapsed}",
        f"script_exit_code={rc}",
    ]) + "\n", encoding="utf-8")

    if not sems:
        tail = _read_script_log(script_log)
        # LASPCEM 导入失败时会先吐出半成品建模脚本（`<aedt名>-<design>.py`），是重要证据
        partial = [f for f, sig in _snapshot(Path(out_dir), "*.py").items()
                   if before_py.get(f) != sig]
        import_failed = "Import AEDT file failed" in tail or "drawing failed" in tail
        resp = error_response(
            "IMPORT_FAILED" if import_failed else "IMPORT_NO_OUTPUT",
            (f"LASPCEM 导入失败：{Path(resolved).name} 无法转换（见 script_log_tail）"
             if import_failed else
             f"{timeout_seconds}s 内 {out_dir} 里没有出现新的 .sem"),
            hint=("源 .aedt 里有 LASPCEM 转换不了的对象（常见：几何操作按 face ID 引用，"
                  "跨版本后 ID 变了，报 'Cannot find face(ID=…)'）；在 AEDT 里另存为目标版本"
                  f"（ansys_version={ansys_version}）、或删掉报错的那个对象后重试。"
                  if import_failed else
                  "看 script_log_tail 与 GUI 的 Message 面板；也确认 aedt 版本与 "
                  f"ansys_version={ansys_version} 是否匹配。"),
            output_dir=out_dir,
            script_log=script_log,
        )
        resp["script_log_tail"] = tail
        resp["partial_outputs"] = partial
        return resp

    # setup 名：.sem 里能锚定就用它；锚不到（名字不叫 `Setup*`，如 `RF`）再回源 .aedt 的
    # SolveSetups 块 —— aedt 是纯文本，比 .sem 的二进制可靠。
    setups: list[str] = []
    for s in sems:
        for name in detect_setup_names(s):
            if name not in setups:
                setups.append(name)
    if not setups:
        setups = detect_setup_names_from_aedt(resolved)
    return {
        "success": True,
        "aedt_path": resolved,
        "sem_path": sem_path,
        "sem_paths": sems,
        "sem_count": len(sems),
        "design_count": n_designs,
        "expected_designs": n_designs or None,
        "design_count_source": design_source,
        "received_designs": len(sems),
        "settle_window_used": settle_window,
        "settle_stall_timeout_seconds": settle_stall,
        "output_dir": out_dir,
        "sem_size": Path(sem_path).stat().st_size,
        "is_solved": is_solved(sem_path),
        "setup_name": setups[0] if setups else "",
        "setup_candidates": setups[:5],
        "elapsed_seconds": elapsed,
        # 同上：LASPCEM 导入脚本正常结束也返回 1，成败看 sem_paths / 产物，别拿它当判据
        "script_exit_code": rc,
        "stale_lock_removed": lock_removed,
        "removed_scripts": removed_scripts,
        "script_path": script_path,
        "script_log": script_log,
        "script_log_tail": _read_script_log(script_log),
        "message": (f"已导入生成 {len(sems)} 个 .sem（{elapsed}s，未求解={not is_solved(sem_path)}）："
                    + "、".join(Path(s).name for s in sems)),
        # 少收 design 必须显式说出来，别让调用方以为导全了
        **({"warning": (f".aedt 里有 {n_designs} 个 design，只收到 {len(sems)} 个 .sem："
                        "慢 design 可能还没落地（可加大 settle_seconds / timeout_seconds 重试），"
                        "或该 design 转换失败（看 script_log_tail / GUI Message 面板）。"
                        "以实收的 sem_paths 为准，别按 design 名推断缺哪个")}
           if n_designs and len(sems) < n_designs else {}),
    }


def _dir_stat(path: Path, max_depth: int = 3, cap_files: int = 5000) -> dict[str, Any]:
    """只读统计一个目录：是否存在 / 文件数 / 总字节。

    给"结果目录审计"和"工程状态判定"共用；不改动任何东西。
    `cap_files` 兜底，避免在超大目录（或网络盘）上把一次工具调用拖慢。
    """
    out: dict[str, Any] = {"exists": False, "files": 0, "bytes": 0}
    try:
        if not path.is_dir():
            return out
        out["exists"] = True
    except OSError:
        return out

    files = 0
    total = 0
    try:
        stack = [(path, 0)]
        while stack:
            cur, depth = stack.pop()
            try:
                entries = list(cur.iterdir())
            except OSError:
                continue
            for e in entries:
                try:
                    if e.is_dir():
                        if depth + 1 < max_depth:
                            stack.append((e, depth + 1))
                        continue
                    total += e.stat().st_size
                    files += 1
                except OSError:
                    continue
                if files >= cap_files:
                    out["truncated"] = True
                    break
            if files >= cap_files:
                break
    except OSError:
        pass
    out["files"] = files
    out["bytes"] = total
    return out


def _results_dir(sem_path: str) -> Path:
    """LASPCEM 的结果目录：与 `.sem` 同名的目录（`x.sem` → `x/`）。"""
    p = Path(sem_path)
    return p.parent / p.stem


def _project_state(sem_path: str, results_present: bool | None = None) -> dict[str, Any]:
    """工程状态三态：solved_ok / results_missing / unsolved + 推荐下一步。

    实测（BGA）：结果目录被删后 `.sem` 里仍留着 SolutionId，
    `is_solved=True` 但数据没了 —— LASPCEM 报 error 892（旧版 167）、导出拿不到东西。
    这个组合必须能提前识别，否则调用方要等到导出失败才知道。
    """
    solved = is_solved(sem_path)
    present = _results_present(sem_path) if results_present is None else results_present
    if not solved:
        return {"state": "unsolved", "is_solved": False, "results_present": present,
                "next_action": "run_laspcem_solve_async",
                "hint": "工程还没求解；用 run_laspcem_solve_async(then_export=True / then_report=True) "
                        "让服务端先求解再后处理"}
    if not present:
        return {"state": "results_missing", "is_solved": True, "results_present": False,
                "next_action": "run_laspcem_solve_async",
                "hint": "解记录在但结果目录为空（数据被删/只拷了 .sem）；导出与建报告都会失败"
                        "（LASPCEM error 892，旧版 167）。需重新求解（模型要真的变化）或从源 .aedt 重新导入"}
    return {"state": "solved_ok", "is_solved": True, "results_present": True,
            "next_action": "export_laspcem_snp",
            "hint": "工程已求解且结果数据在；导出/建报告可直接调（5–6 秒）"}


@mcp.tool()
def get_laspcem_setup(sem_path: str) -> dict[str, Any]:
    """读取 .sem 工程当前配置的求解设置参数（cem.EditSolution 那套键，约 64 个）。

    直接从 .sem 二进制文件里按参数名提取，不需要打开 LASPCEM。用于在跑仿真前查看工程
    已配好的求解器设置（算法、扫频、网格、并行等）。

    ⚠️ double 型字段（扫频 RangeStart/RangeEnd/RangeStep、Frequency）在 .sem 记录里**只有
    一个引用序号、没有 8 字节数值**，无法从记录直接读出，故值为 null 并列入
    unresolved_double_keys —— 早前的实现按字符串布局硬解，会返回 1.9e-312 这类无意义次正规数。
    真实扫频范围请以 LASPCEM GUI 里的 setup 为准。其余字符串/布尔字段均已按记录正确解析。

    用法："看看这个 LASPCEM 工程的求解设置"、"这个 .sem 用的什么算法和扫频"

    Args:
        sem_path: .sem 工程文件绝对路径。

    Returns:
        {"success": True, "sem_path": "...", "setup": {...}, "count": N, "resolved_count": M,
         "unresolved_double_keys": [...], "setup_name": "...", "setup_candidates": [...],
         "sweep": {"sweep_total": 407, "sweep_done": 407, "sweep_first_mhz": 1.0,
                   "sweep_last_completed_mhz": 20000.0, "sweep_end_mhz": 20000.0,
                   "sweep_range_complete": True, "sweep_source": "Design_POST/Design.net"},
         "warning"?: "..."}

    `sweep` 是**实测的**扫频概况（来自结果文件 `Design_POST/Design.net`，
    求解前则退化为 `samplepoints_*.spt` 的点数）—— 弥补 RangeStart/End/Step 读不出的缺口。
    """
    try:
        resolved = validate_file(sem_path, (".sem",))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    try:
        report = read_setup_report(resolved)
    except OSError as exc:
        return error_response("READ_FAILED", f"无法读取工程: {exc}")

    unresolved = report["unresolved_double_keys"]
    out: dict[str, Any] = {
        "success": True,
        "sem_path": resolved,
        "setup": report["setup"],
        "count": report["count"],
        "resolved_count": report["resolved_count"],
        "unresolved_double_keys": unresolved,
    }
    # 工程状态三态 + 结果目录审计（只读）：让调用方动手前就知道该不该先求解
    out.update(_project_state(resolved))
    out["results_dir"] = _dir_stat(_results_dir(resolved))
    # setup 名 / 扫频概况：RangeStart/End/Step 那些 double 键读不出来，但「到底扫多少点、
    # 扫到哪个频率」可以从结果文件里拿到实测值，比 null 有用
    out["setup_candidates"] = detect_setup_names(resolved)[:5]
    out["setup_name"] = out["setup_candidates"][0] if out["setup_candidates"] else ""
    sweep = _solve_stage(resolved)
    # 只放扫频相关字段：`post_dir_files` 在"没有快照"时是**总数**口径，放进 sweep 会被误读成
    # "本次产物数"（求解失败诊断里那个才是增量口径），所以这里一律不带 post_* 。
    out["sweep"] = {k: v for k, v in sweep.items() if k.startswith("sweep")}
    if out["sweep"].get("sweep_total") and out["sweep"].get("sweep_done") is not None:
        out["sweep"]["sweep_percent"] = round(
            100.0 * out["sweep"]["sweep_done"] / out["sweep"]["sweep_total"], 1)
    if unresolved:
        out["warning"] = (f"{len(unresolved)} 个 double 型字段在 .sem 记录里只有引用序号、无数值，"
                          f"已从 setup 中省略：{', '.join(unresolved)}；扫频实际范围与点数见 `sweep`"
                          "（来自结果文件；求解前退化为 samplepoints 点数）")
    return out