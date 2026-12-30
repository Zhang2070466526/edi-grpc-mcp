"""CST 作业调度层 —— 定位 CST 自带解释器，并以独立子进程执行 CST 作业。

背景：CST 官方 cst 库自带版本闸门（`cst/__init__.py` 只接受 Python 3.6~3.9），
而本服务跑在 3.12 上 —— 同进程 `sys.path.insert` 后 import 必失败：
    The cst package supports only Python 3.6/3.7/3.8/3.9
因此所有真正触碰 CST 的调用（开会话 / 求解 / 读结果 / VBA 导出）都交给
`servers/cst/cst_worker.py`，由 CST 自带的 `AMD64\\python\\python.exe` 执行。

本模块只负责三件事：
  1. 定位那个解释器（环境变量 `CST_PYTHON_PATH` → 注册表）
  2. 写作业 JSON → 起子进程 → 读结果 JSON（超时兜底）
  3. 向工具层暴露统一的串行队列 `cst_runner`（CST 一次只能跑一个会话）
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import threading
import tempfile
import time
import winreg

from servers.tasks.task_runner import TaskRunner
from servers.common.utils import decode_local_text, error_response, result_dir

_log = logging.getLogger("cst_api")

# CST 全局串行队列：求解（simulate）和结果导出（result_export）共用。
# CST 一次只能跑一个会话，run_solver 与 execute_vba 不能并发。
cst_runner = TaskRunner(name_prefix="cst", max_run_seconds=7200, history_engine="cst")


def cst_busy_response(what: str = "该操作") -> dict:
    """CST 忙（队列里有未完成的求解/导出）时的统一响应。

    CST 一次只能跑一个会话：同步读类工具排在求解后面会一直等到客户端超时，并在队列里
    留下「幽灵任务」，所以忙时立即回 CST_BUSY 而不是排队（全量体检）。
    """
    return error_response(
        "CST_BUSY",
        f"CST 正忙（有求解/导出任务在排队或执行中），{what}未开始 —— CST 一次只能跑一个会话",
        retryable=True,
        hint="先用 cst_task_list 查看队列与进度；稍后重试，或改用对应的 *_async / *_query 工具",
    )

def non_ascii_model_path_response(model_path: str, what: str = "该操作") -> dict | None:
    """模型路径含非 ASCII 字符时统一拒绝，返回 None 表示路径可用。

    CST 自带库（cst.results / cst.interface）用 ANSI 路径查文件：路径里带中文/全角字符时
    一律「读不到这个文件」。过去各工具表现不一致 —— info/list_results 静默返回空结果树
    且 `success=True`，open/solve/export 直接 `does not exist`，同一个模型两种口径
    （实测：`D:/EDI/data/data/案例数据/.../MSLINE_V2020.cst` 全灭，拷到
    纯英文目录后 open 36 s / solve 197 s / export_snp 438 ms 全通）。这里入口统一拦下，
    让调用方拿到一致且可执行的结论。
    """
    try:
        str(model_path).encode("ascii")
    except UnicodeEncodeError:
        return error_response(
            "NON_ASCII_PATH",
            "模型路径含非 ASCII 字符（中文/全角），CST 自带库按 ANSI 路径查文件会报 "
            "\"does not exist\"，%s未开始：%s" % (what, model_path),
            hint="把 .cst 拷到纯英文目录（如 C:/cst_work/model.cst）后再调用；"
                 "CST 侧所有工具（info/list/open/solve/export）都受这条限制",
            model_path=str(model_path),
        )
    return None


# 单个作业的整体超时（秒）：求解可能很久，给足余量（与 cst_runner 的兜底一致）
JOB_TIMEOUT_SECONDS = 7200

# Windows 进程创建标志：给 worker 单独一个进程组，便于取消时按进程树收拾
_CREATE_NEW_PROCESS_GROUP = 0x00000200
# GUI 子系统（console=False）的 exe 里启动控制台子进程会弹新窗口 ⇒ 统一带 NO_WINDOW
_CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW

# 当前正在运行的 CST 子进程（Popen）。CST 串行，同一时刻至多一个；供取消工具 kill 用。
_active_proc = None
_proc_lock = threading.Lock()

# 同目录下的独立执行器（以脚本方式启动，不 import 包，避免 3.6 侧解析不了本包依赖）
# frozen 模式下 __file__ 指向 PYZ.pyz 虚拟路径，须切到 _MEIPASS 才能拿到真实磁盘文件
import sys as _sys
if getattr(_sys, "frozen", False):
    _WORKER_SCRIPT = os.path.join(_sys._MEIPASS, "servers", "cst", "cst_worker.py")
else:
    _WORKER_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cst_worker.py")

_CST_APP_PATHS_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\CST DESIGN ENVIRONMENT_AMD64.exe"


def _cst_install_dir() -> str:
    """从注册表定位 CST 安装目录（CST DESIGN ENVIRONMENT_AMD64.exe 所在目录）。"""
    exe_path = ""
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _CST_APP_PATHS_KEY, 0, winreg.KEY_READ | view) as key:
                exe_path, _ = winreg.QueryValueEx(key, "")
                if exe_path:
                    break
        except OSError:
            continue
    if not exe_path:
        raise RuntimeError("CST not found in registry (%s)" % _CST_APP_PATHS_KEY)
    return os.path.dirname(str(exe_path).strip().strip('"'))


def cst_python_path() -> str:
    """定位 CST 自带的 Python 解释器（cst 库官方支持的 3.6~3.9 版本）。

    优先级：环境变量 `CST_PYTHON_PATH`（便于现场换版本/排查）→ 注册表推断
    `<CST 安装目录>\\python\\python.exe`。
    """
    override = os.environ.get("CST_PYTHON_PATH", "").strip()
    if override:
        if not os.path.isfile(override):
            raise RuntimeError("CST_PYTHON_PATH 指向的文件不存在: %s" % override)
        return override
    candidate = os.path.join(_cst_install_dir(), "python", "python.exe")
    if not os.path.isfile(candidate):
        raise RuntimeError(
            "CST 自带解释器不存在: %s（可用环境变量 CST_PYTHON_PATH 指定）" % candidate
        )
    return candidate


def run_cst_job(op: str, *, timeout: float = JOB_TIMEOUT_SECONDS, **payload):
    """在 CST 自带解释器的子进程里执行一个 CST 作业，返回其结果字段。

    作业与结果都走临时目录下的 JSON 文件（不靠 stdout 传数据，避免 CST 原生输出污染）。
    失败时抛 RuntimeError，并把子进程给的真实原因（含 traceback 尾部）带出来 ——
    这样工具层能把它落进 `CST_*_FAILED` 的 message，而不是只留一句「失败」。

    Args:
        op: "solve" / "export_snp" / "export_farfield" / "info" / "open"（见 cst_worker._OPS）。
        timeout: 子进程整体超时（秒）。
        **payload: 作业参数（model_path / output_dir / port_count 等）。
    """
    global _active_proc
    python_path = cst_python_path()
    payload["op"] = op
    tmp_dir = tempfile.mkdtemp(prefix="cst_job_", dir=result_dir())
    job_path = os.path.join(tmp_dir, "job.json")
    result_path = os.path.join(tmp_dir, "result.json")
    payload["result_path"] = result_path
    # worker 是 CST 自带 Python 3.6 进程、只能 stdlib，读不到 settings；把只读模型的
    # 可写副本根目录（result_dir/cst_solve）经 job.json 传下去，两边 cst_solve 路径才一致。
    payload["tmp_root"] = result_dir()
    try:
        with open(job_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        _log.info("cst job op=%s python=%s timeout=%ss", op, python_path, timeout)
        # ⚠️ 输出不能走 PIPE：CST 自带的 DE / 求解进程是 worker 的子进程，会**继承**
        # 管道句柄；当取消/超时只杀掉 worker 时，管道仍被 CST 持着 ⇒ communicate()
        # 永不返回 ⇒ 单 worker 线程被占死、后续任务永远停在 QUEUED、只能重启服务
        # 改为把 stdout/stderr 重定向到临时文件，再用
        # wait(timeout) 等待 —— 它只等直接子进程退出，不依赖管道关闭。
        stdout_path = os.path.join(tmp_dir, "stdout.txt")
        stderr_path = os.path.join(tmp_dir, "stderr.txt")
        with open(stdout_path, "wb") as out_fh, open(stderr_path, "wb") as err_fh:
            proc = subprocess.Popen(
                [python_path, _WORKER_SCRIPT, "--job", job_path],
                stdout=out_fh,
                stderr=err_fh,
                creationflags=_CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW,

            )  # _CREATE_NO_WINDOW不创建控制台窗口
            with _proc_lock:
                _active_proc = proc
            try:
                deadline = time.monotonic() + timeout
                watch = op in _STALL_WATCH_OPS
                model_path = str(payload.get("model_path") or "")
                last_sig = _progress_signature(model_path) if watch else None
                last_cpu = _proc_cpu_seconds(proc.pid) if watch else None
                stall_since = None
                while True:
                    remain = deadline - time.monotonic()
                    if remain <= 0:
                        kill_process_tree(proc)
                        raise RuntimeError("CST 作业执行超时（>%ss，op=%s）"
                                           % (_fmt_seconds(timeout), op))
                    try:
                        proc.wait(timeout=min(_STALL_POLL_SECONDS, remain))
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    if not watch:
                        continue
                    # 停滞判据：工程目录零写入 **且** 进程树 CPU 不涨。
                    # 卡在 CST 模态框（Frequency Range Settings / 结构信息不一致）时正好是
                    # 这两个都不动，而正常求解即便暂时不写盘 CPU 也在涨。
                    sig = _progress_signature(model_path)
                    cpu = _proc_cpu_seconds(proc.pid)
                    moved = sig != last_sig or (
                        cpu is not None and last_cpu is not None and cpu - last_cpu > 1.0)
                    last_sig, last_cpu = sig, cpu
                    if moved:
                        stall_since = None
                        continue
                    stall_since = stall_since or time.monotonic()
                    if time.monotonic() - stall_since >= _STALL_QUIET_SECONDS:
                        kill_process_tree(proc)
                        raise RuntimeError(
                            "CST 作业停滞：%s 秒内工程目录零写入且 CPU 未增长（op=%s）—— "
                            "CST 很可能弹了模态框在等人处理（常见 Frequency Range Settings 的 "
                            "Min/Max 为 0，或「Inconsistent model information」）；"
                            "到 CST 界面把框处理掉后重试"
                            % (_fmt_seconds(_STALL_QUIET_SECONDS), op))
            finally:
                with _proc_lock:
                    _active_proc = None

        out = _read_result(result_path)
        if out is None:
            # 结果文件缺失（子进程崩在写盘之前）→ 用 stdout/stderr 兜底诊断
            detail = (_tail(decode_local_text(_read_bytes(stdout_path)))
                      or _tail(decode_local_text(_read_bytes(stderr_path)))
                      or "(无输出)")
            raise RuntimeError(
                "CST 作业进程未产出结果（exit=%s, op=%s）: %s" % (proc.returncode, op, detail)
            )
        if not out.get("success"):
            reason = out.get("error") or "unknown error"
            tb = _tail(str(out.get("traceback") or ""))
            raise RuntimeError("%s%s" % (reason, "\n" + tb if tb else ""))
        return out.get("result")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def cst_cancel_active() -> bool:
    """终止当前正在运行的 CST 子进程（含其子进程树），返回是否确有进程被终止。"""
    with _proc_lock:
        proc = _active_proc
    if proc is None or proc.poll() is not None:
        return False
    kill_process_tree(proc)
    return True


def kill_process_tree(proc) -> None:
    """终止作业进程**及其子进程树**（CST DE / 求解进程是它的子进程）。

    只 `proc.kill()` 会留下 CST 进程继续跑（实测残留 `CST DESIGN ENVIRONMENT_AMD64.exe`
    占内存/许可），所以优先用 `taskkill /T /F /PID` 按进程树收拾，失败再退回 `kill()`。
    """
    if proc is None or proc.poll() is not None:
        return
    try:
        # check=False：taskkill 的退出码无所谓（进程可能已自行退出），失败走下面的兜底
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False,
            creationflags=_CREATE_NO_WINDOW,   # 冻结态无控制台，避免弹黑窗
        )
    except Exception:  # noqa: BLE001 — 收拾进程失败不能反过来打断调用方
        _log.warning("taskkill /T failed for pid=%s", getattr(proc, "pid", "?"))
    try:
        proc.wait(timeout=10)
    except Exception:  # noqa: BLE001 — 兜底：真死不掉就再 kill 一次
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


def _read_bytes(path: str) -> bytes:
    """读文件原始字节（诊断用，文件不存在回空 bytes）。"""
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return b""


def _read_result(result_path: str):
    """读取结果 JSON；文件不存在或不是合法 JSON 时返回 None。"""
    if not os.path.isfile(result_path):
        return None
    try:
        with open(result_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        _log.warning("cst job result unreadable: %s", exc)
        return None
    return data if isinstance(data, dict) else None


def _fmt_seconds(value: float) -> str:
    """把秒数格式化成整数/小数都好看的字符串。"""
    if float(value).is_integer():
        return str(int(value))
    return "%.1f" % value


def _tail(text: str, limit: int = 600) -> str:
    """取文本尾部若干字符（错误诊断用），保留最后几行 traceback。"""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return "..." + text[-limit:]


#: CST 侧原始报错 → 可操作错误码。求解/导出走同一套底层的 cst 库，同样的报错两处都会出现。
_CST_ERROR_RULES: tuple[tuple[str, str], ...] = (
    ("CST 作业执行超时", "CST_JOB_TIMEOUT"),
    ("File version mismatch", "CST_VERSION_MISMATCH"),
    ("Incomplete S-matrix", "S_MATRIX_INCOMPLETE"),
    ("Model has no results", "CST_SOLVE_REQUIRED"),
    ("No S-Parameter results found", "NO_S_PARAMETER_RESULTS"),
    ("No valid S-Parameter items parsed", "NO_S_PARAMETER_RESULTS"),
    ("CST 作业停滞", "CST_JOB_STALLED"),
)


def classify_cst_error(message: str | None) -> str | None:
    """把 CST 原始报错归到具体错误码（未命中原样返回 None，由调用方用通用码）。"""
    text = str(message or "")
    for needle, code in _CST_ERROR_RULES:
        if needle in text:
            return code
    return None


#: 只有真会跑求解的作业才做停滞检测（其余几秒就结束，白扫目录）
_STALL_WATCH_OPS = frozenset({"solve", "export_farfield"})
#: 判停滞的门槛：CPU 不涨 且 工程目录连续这么久零写入
_STALL_QUIET_SECONDS = 300.0
_STALL_POLL_SECONDS = 5.0


def _progress_roots(model_path: str) -> list[str]:
    """求解会写哪几个目录：原工程目录 +（只读文件时）TEMP 里的可写副本目录。"""
    path = os.path.abspath(str(model_path or ""))
    roots = [os.path.splitext(path)[0]]
    tmp_model = os.path.join(
        result_dir(), "cst_solve",
        "%s_%s" % (hashlib.md5(path.encode("utf-8")).hexdigest()[:8], os.path.basename(path)),
    )
    roots.append(os.path.splitext(tmp_model)[0])
    return [r for r in roots if os.path.isdir(r)]


def _progress_signature(model_path: str) -> tuple:
    """工程进度指纹：(最近写入时间, 文件数)。任一目录有写入/新增文件即视为有进展。"""
    latest, count = 0.0, 0
    for root in _progress_roots(model_path):
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                try:
                    stat = os.stat(os.path.join(dirpath, name))
                except OSError:
                    continue
                count += 1
                if stat.st_mtime > latest:
                    latest = stat.st_mtime
    return (round(latest, 1), count)


def _proc_cpu_seconds(pid: int) -> float | None:
    """作业进程树累计 CPU 秒数（CST DE / 求解进程是它的子进程）；取不到返回 None。"""
    try:
        import psutil
    except Exception:  # noqa: BLE001 — 没装 psutil 就只靠文件指纹判定
        return None
    try:
        total = 0.0
        stack = [psutil.Process(pid)]
        while stack:
            proc = stack.pop()
            try:
                times = proc.cpu_times()
                total += float(times.user) + float(times.system)
                stack.extend(proc.children())
            except Exception:  # noqa: BLE001 — 进程刚退出属正常
                continue
        return round(total, 2)
    except Exception:  # noqa: BLE001
        return None


def query_task(
    task_id: str,
    snap: dict | None,
    *,
    not_found_msg: str,
    running_msg: str,
    success_key: str,
    success_msg: str,
    fail_code: str,
    fail_msg: str,
) -> dict:
    """统一的异步任务查询返回体：进度 + 完成时附结果字段。

    snap 为 None 返回 TASK_NOT_FOUND；运行中返回进度快照；成功时在快照上附
    success_key 字段；失败返回 error_response。供各 *_query 工具复用，消除同构模板。
    """
    if snap is None:
        resp = error_response("TASK_NOT_FOUND", not_found_msg)
        resp["status"] = "UNKNOWN"  # 顶层 status：与其它 *_query 一致，按 status 判断的调用方不会拿到 None
        return resp
    payload = {
        "success": True,
        "task_id": task_id,
        "status": snap["status"],
        "completed": snap.get("finished_at") is not None,
        "error": snap["error"],
        "started_at": snap["started_at"],
        "finished_at": snap["finished_at"],
    }
    if snap.get("finished_at") is None:
        payload["message"] = running_msg
        return payload
    if snap["status"] == "SUCCEEDED":
        result = snap["result"]
        # 结果有两种形态，用「自身是否已带 success_key」区分：
        # ① 裸值（solve 的 model_path、snp 的 snp_path）→ 塞进 payload[success_key]；
        # ② 已含 success_key 的结构化 dict（远场导出的 {farfield_txts, solved_now,
        #    solve_seconds, note}）→ 整体展开，让诊断字段一起透出，别压成一个裸值。
        if isinstance(result, dict) and success_key in result:
            payload.update(result)
        else:
            payload[success_key] = result
        payload["message"] = success_msg
        return payload
    # FAILED：error_response 没有顶层 status，这里补上（如 "No S-Parameter results found" 时
    # 只有 message 没 status，按 status 判断的调用方会拿到 None）
    err_text = snap.get("error") or fail_msg
    resp = error_response(classify_cst_error(err_text) or fail_code, err_text)
    resp["status"] = snap["status"]
    return resp
