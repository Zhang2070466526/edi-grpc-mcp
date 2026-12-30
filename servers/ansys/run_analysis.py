"""ANSYS HFSS 异步仿真工具 — 复用通用 TaskRunner 串行队列，不阻塞 MCP。"""

from __future__ import annotations

import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from servers.ansys.config import (
    aedt_is_running, get_setup_module,
    com_session,
    _attach_aedt,
    logger,
)
from servers.tasks.task_runner import TaskRunner
from servers.common.utils import (
    bounded_wait,
    build_artifact,
    build_file_link,
    default_result_path,
    submitted_response,
    validate_file,
    error_response,
)
from servers import mcp

# HFSS 全局串行队列：AEDT 是单实例桌面程序，同一时间只能跑一个仿真。
# max_tasks 与原 _MAX_HFSS_TASKS=50 对齐；TTL 用 TaskRunner 默认 2h。
hfss_runner = TaskRunner(name_prefix="hfss", max_tasks=50, max_run_seconds=7200, history_engine="hfss")


# ── HFSS 求解日志采集（Message Manager）────────────────────────────────────
# 只采 AEDT 的 **Message Manager** 文本（GUI 消息窗口里那份），做法同 edi-server
# `apps/star/hfss/hfss_export.py` 的 `_start_hfss_message_pump`：
#   Analyze 期间每 0.8 s 读一轮 GetMessages（4 个 level × 3 个 scope，按归一文本去重），
#   Analyze 结束后再整体读一遍收尾。
# 不采 hf3d/mesher 文件日志、不按内容过滤、不判断求解成败 —— 成败看
# get_hfss_analysis_status（task_success / result_verified / outcome_known）。
#
# 缓冲按 log_token 存在 _HFSS_MSG_BUFFERS；log_token 在 submit 前生成、作为实参传进任务
# 函数，规避 task_id 回传竞态。

_HFSS_MSG_BUFFERS: dict[str, dict[str, Any]] = {}
_HFSS_MSG_LOCK = threading.Lock()

#: 单个任务保留的消息条数上限（环形，超出丢最旧的）。Message Manager 正常就几条到几十条，
#: 但病态求解（每步都 warning）能刷出成千上万条，无上限会一直涨内存；
#: 被丢掉的条数在响应里用 `messages_dropped` 如实回报。
_HFSS_MSG_MAX = 2000

#: 消息缓冲存活时长（秒）—— 与 TaskRunner 的 ttl_seconds 默认值（2h）对齐。
#: ⚠️ 按**最后一次活动**计时而不是创建时间：按创建时间算，2 小时的求解正好在收尾时过期，
#: 而任务本身还要再挂 2 小时才查不到，中间窗口只能回空消息。
_HFSS_MSG_TTL = 7200.0


def _hfss_msg_prune_locked(now: float) -> None:
    """（需持锁）删掉超过 TTL 未活动的消息缓冲。"""
    expired = [tok for tok, b in _HFSS_MSG_BUFFERS.items()
               if now - b.get("last", b.get("created", now)) > _HFSS_MSG_TTL]
    for tok in expired:
        _HFSS_MSG_BUFFERS.pop(tok, None)


def _hfss_msg_buffer_locked(log_token: str) -> dict:
    """（需持锁）取或建某个 log_token 的消息缓冲；顺手按 TTL 清过期项。"""
    _hfss_msg_prune_locked(time.time())
    buf = _HFSS_MSG_BUFFERS.get(log_token)
    if buf is None:
        now = time.time()
        buf = {"messages": [], "seen": set(), "closed": False,
               "marshal_ok": True, "created": now, "last": now, "dropped": 0}
        _HFSS_MSG_BUFFERS[log_token] = buf
    return buf


def _hfss_msg_buffer(log_token: str) -> dict:
    """取（或建）某个 log_token 的消息缓冲。"""
    with _HFSS_MSG_LOCK:
        return _hfss_msg_buffer_locked(log_token)


def _hfss_msg_append(log_token: str, messages: list[str] | None = None) -> int:
    """把消息**去重后**追加进缓冲，返回新增条数（4 level × 3 scope 会重复给同一批）。"""
    added = 0
    with _HFSS_MSG_LOCK:
        buf = _hfss_msg_buffer_locked(log_token)
        for text in messages or []:
            key = _normalize_hfss_msg(text)
            if not key or key in buf["seen"]:
                continue
            buf["seen"].add(key)
            buf["messages"].append(text)
            added += 1
        if added:
            overflow = len(buf["messages"]) - _HFSS_MSG_MAX
            if overflow > 0:                  # 环形上限：丢最旧的，如实记丢了多少条
                del buf["messages"][:overflow]
                buf["dropped"] = int(buf.get("dropped", 0)) + overflow
            buf["last"] = time.time()          # TTL 按最后一次活动算（见 _HFSS_MSG_TTL）
    return added


class _HfssMessagePump:
    """Analyze 期间实时读 Message Manager（daemon 线程，每 `interval` 秒一轮）。

    COM 对象不能跨线程直接用，所以先把 desktop 的 IDispatch 用
    `CoMarshalInterThreadInterfaceInStream` marshal 给子线程（同 edi-server 的实现）。
    marshal 失败只降级成「收尾一次性读」，不影响求解。
    """

    def __init__(self, desktop, project_name: str, design_name: str,
                 log_token: str, interval: float = 0.8) -> None:
        self._project = project_name
        self._design = design_name
        self._token = log_token
        self._interval = interval
        self._stop = threading.Event()
        self._stream = None
        try:
            import pythoncom                                   # noqa: PLC0415
            self._stream = pythoncom.CoMarshalInterThreadInterfaceInStream(
                pythoncom.IID_IDispatch, desktop._oleobj_)
        except Exception as exc:                               # noqa: BLE001
            logger.warning("hfss_message_pump_marshal_failed: %s", exc)
            with _HFSS_MSG_LOCK:
                _hfss_msg_buffer_locked(log_token)["marshal_ok"] = False
        self._worker = threading.Thread(
            target=self._pump, daemon=True, name=f"hfss-msg-{log_token}")

    def start(self) -> "_HfssMessagePump":
        if self._stream is not None:
            self._worker.start()
        return self

    def _pump(self) -> None:
        try:
            import pythoncom                                   # noqa: PLC0415
            import win32com.client                             # noqa: PLC0415
            pythoncom.CoInitialize()
        except Exception as exc:                               # noqa: BLE001
            logger.warning("hfss_message_pump_com_init_failed: %s", exc)
            return
        try:
            ole = pythoncom.CoGetInterfaceAndReleaseStream(
                self._stream, pythoncom.IID_IDispatch)
            desktop = win32com.client.Dispatch(ole)
        except Exception as exc:                               # noqa: BLE001
            logger.warning("hfss_message_pump_unmarshal_failed: %s", exc)
            return
        try:
            while not self._stop.is_set():
                try:
                    _hfss_msg_append(self._token, _collect_hfss_messages(
                        desktop, self._project, self._design))
                except Exception:                              # noqa: BLE001 —— 只降级实时性
                    pass
                self._stop.wait(self._interval)
        finally:
            try:
                pythoncom.CoUninitialize()
            except Exception:                                  # noqa: BLE001
                pass

    def close(self, join_timeout: float = 2.0) -> None:
        self._stop.set()
        if self._worker.is_alive():
            self._worker.join(timeout=join_timeout)


def _normalize_hfss_msg(text: str) -> str:
    """去时间戳/线程号/设计作用域噪声后归一，供 GetMessages 结果去重。

    同一句话会以 `Design: X` 和 `Design: X (DrivenModal)` 两种作用域各出现一次（实测
    CPW_SL 的 4 条 info 会变成 8 条），所以先把 "(…)" 这种求解器后缀折掉再比。
    """
    normalized = str(text).strip()
    normalized = re.sub(
        r"(Design:\s*[^,\n]+?)\s+\([^)\r\n]+\)(?=,|\s+\[|$)", r"\1", normalized,
        flags=re.IGNORECASE,
    )
    normalized = re.sub(
        r"\b\d{1,2}:\d{2}:\d{2}(?:[.,]\d{1,6})?\b"
        r"|(?<=\[)\d{1,5}(?=\])",
        "", normalized,
    )
    normalized = re.sub(r"\[\s*\]", "", normalized)     # 剥掉线程号后只剩 "[]" 的也去掉
    return re.sub(r"\s+", " ", normalized).strip()     # 去完时间戳会留下首尾空格，最后再 strip


def _collect_hfss_messages(desktop, project_name: str, design_name: str,
                           levels=(0, 1, 2, 3)) -> list[str]:
    """Analyze 结束后一次性读 Message Manager（与 edi-server GetMessages 同口径）。

    只按「去时间戳/线程号归一后的文本」去重（4 个 level × 3 个 scope 会重复返回同一批消息），
    不做内容筛选 —— 原样返回，成功/失败不在这里判断。
    """
    out: list[str] = []
    seen: set[str] = set()
    scopes = [(project_name, design_name), (project_name, ""), ("", "")]
    for level in levels:
        for sp, sd in scopes:
            try:
                msgs = desktop.GetMessages(sp, sd, level)
            except Exception:                          # noqa: BLE001
                continue
            if isinstance(msgs, str):
                msgs = [msgs]
            for m in msgs or []:
                text = str(m).strip()
                if not text:
                    continue
                key = _normalize_hfss_msg(text)
                if key in seen:
                    continue
                seen.add(key)
                out.append(text)
    return out


def _hfss_su_evidence(aedt_results_dir: str, design_name: str,
                      since_ts: float | None = None, include_su: bool = True,
                      sweep_enabled: bool | None = None) -> dict:
    """扫 `<工程>.aedtresults/<设计>.results/` 里的求解记录，判本次求解是否真成功。

    求解器落盘的记录有两种，内容同构（`VersionID / Frequency / Success 1 / NumTets`），
    成功即正文里有一行 `Success 1`，区别只在产生时机（2026-12 真机实验矩阵）：

    - `*_SU.txt`：**Discrete 扫频**的每个离散频点一份
      （`DV.._S<setup>_V<var>_F<频点>_SU.txt`，各点共用收敛网格）；
      `HfssDrivenAuto` 的自动扫频也会落（CPW_SL.aedt 8 份）
    - `*.su`：**自适应 pass** 记录（`DV.._S<setup>_SD<pass>_V0.su`，同一频率、NumTets
      逐 pass 递增）。Fast / Interpolating 扫频**只落这个，不落 `*_SU.txt`**

    所以只认 `*_SU.txt` 等于只认 Discrete —— 软 IP 模板（Fast）和单频求解永远判
    FAILED。默认 `include_su=True` 两种都算。

    `since_ts` 用来排除上一次求解留下的旧文件（不传则只看有没有历史成功记录，
    供导出预检用）。返回体里 `observed` 是目录中实际存在的两类文件数（不受
    `include_su`/`since_ts` 影响），排障时用来看清「到底缺什么」。

    ⚠️ 形参名不要叫 result_dir（历史写法），会遮蔽模块级 result_dir()。
    """
    root = Path(aedt_results_dir) / f"{design_name}.results"
    observed = {"*_SU.txt": 0, "*.su": 0}
    if not root.is_dir():
        return {"found": False, "files": [], "count": 0, "directory": str(root),
                "observed": observed,
                "sweep_solution": {"found": False, "count": 0, "newest_mtime": None},
                "evidence_kind": "none", "in_window": since_ts is not None}

    observed["*_SU.txt"] = len(list(root.glob("*_SU.txt")))
    observed["*.su"] = len(list(root.glob("*.su")))

    # 扫频解产物：`<DV>_SOL<setup号>_M<idx>_V<var>.sd`。Fast / Interpolating 出解靠它。
    # ⚠️ 两个坑（2026-12 回归 BPF5_SINGLE 实测踩到）：
    #   1. `_M<idx>` 且 idx ≥ 1 的是**自适应 pass 解**，不是扫频解 —— 7LP_1 里
    #      `SOL1088_M1..M8` 各 3.1 KB，宽带解是 `SOL1090_M0` 的 27 KB。必须排除，
    #      否则「只有 pass 解」的工程会被算成有扫频解。
    #   2. sweep 被禁用 / setup 没有 sweep 时这些文件照样存在，光看文件名分不出来 ——
    #      所以调用方已知「没有启用的 sweep」（sweep_enabled=False）时直接判无，不猜。
    if sweep_enabled is False:
        sweep_solution = {"found": False, "count": 0, "newest_mtime": None,
                          "reason": "setup 没有启用的 sweep"}
    else:
        sol_hits = []
        for cand in root.glob("*_SOL*.sd"):
            idx = re.search(r"_M(\d+)_", cand.name)
            if idx and int(idx.group(1)) >= 1:      # pass 解，不是扫频解
                continue
            sol_hits.append(cand)
        sol_newest = None
        for cand in sol_hits:
            try:
                m = cand.stat().st_mtime
            except OSError:
                continue
            sol_newest = m if sol_newest is None else max(sol_newest, m)
        sweep_solution = {"found": bool(sol_hits), "count": len(sol_hits),
                          "newest_mtime": sol_newest}

    tol = 2.0  # 文件系统 mtime 精度留 2 s 容差
    hits: list[str] = []
    for pat in (("*_SU.txt", "*.su") if include_su else ("*_SU.txt",)):
        for f in sorted(root.glob(pat)):
            try:
                if since_ts is not None and f.stat().st_mtime < since_ts - tol:
                    continue
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if re.search(r"^\s*Success\s+1\s*$", text, re.MULTILINE):
                hits.append(str(f))
    # `found` 的语义要说清：它是「**本次窗口内**（传了 since_ts 时）有没有 Success 1
    # 记录」，不是「目录里有没有某类文件」。evidence_kind 才描述证据形态，别混着读
    # —— 回归报告里「同样文件形态却 found 相反」就是复用解（窗口内无新记录）造成的。
    kind = ("su_txt" if any(h.endswith("_SU.txt") for h in hits)
            else "pass_su" if hits
            else "sweep_sd" if sweep_solution["found"] else "none")
    return {"found": bool(hits), "files": hits, "count": len(hits),
            "directory": str(root), "observed": observed,
            "sweep_solution": sweep_solution,
            "evidence_kind": kind, "in_window": since_ts is not None}


_SWEEP_TYPES_CACHE: dict[tuple[str, float, int, str], list[str] | None] = {}
#: 缓存条目上限：真实使用只会命中「一个工程 + 一两个 setup」，超过就整体清空（简单可靠）。
_SWEEP_TYPES_CACHE_MAX = 32


def _setup_sweep_types(project_path: str, setup_name: str) -> list[str] | None:
    """读 setup 的扫频类型（只读 .aedt 文本，不碰 COM）。

    返回 sweep 的 `Type` 列表（`'Discrete'` / `'Fast'` / `'Interpolating'`；工程里没写
    `Type` 的按 `'auto'` 记，对应 `HfssDrivenAuto` 的自动扫频）；setup 没有扫频时返回
    `[]`；读不到 / 多个设计里有同名 setup 说不清时返回 `None`。

    用途只有一个：判断「这个 setup 有没有扫频」。证据形态本身不靠类型推，靠磁盘上
    实际落了什么（见 `_hfss_su_evidence`）——真机实测同一台机上 Discrete 落
    `*_SU.txt`、Fast/Interpolating 不落、Auto 会落（CPW_SL.aedt 8 份），按类型推
    容易推错，按文件判不会。

    工程文件可能几十 MB，本函数在任务判定和导出预检各调一次，所以按
    `(路径, mtime, 文件大小, setup 名)` 记忆化 —— 工程一保存 mtime/size 就变，缓存自然失效。
    """
    try:
        st = Path(project_path).stat()
    except OSError:
        return None
    key = (str(project_path), round(st.st_mtime, 3), st.st_size, setup_name)
    if key in _SWEEP_TYPES_CACHE:
        return _SWEEP_TYPES_CACHE[key]
    result = _parse_setup_sweep_types(project_path, setup_name)
    if len(_SWEEP_TYPES_CACHE) >= _SWEEP_TYPES_CACHE_MAX:
        _SWEEP_TYPES_CACHE.clear()
    _SWEEP_TYPES_CACHE[key] = result
    return result


def _parse_setup_sweep_types(project_path: str, setup_name: str) -> list[str] | None:
    """（无缓存）解析 .aedt 文本，见 `_setup_sweep_types`。"""
    try:
        text = Path(project_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found: list[list[str]] = []
    pos = 0
    while True:
        i = text.find("$begin 'AnalysisSetup'", pos)
        if i < 0:
            break
        j = text.find("$end 'AnalysisSetup'", i)
        seg = text[i:j if j > 0 else len(text)]
        pos = i + 1
        name = re.escape(setup_name)
        m = re.search(rf"\$begin '{name}'\r?\n(.*?)\r?\n\s*\$end '{name}'", seg, re.S)
        if not m:
            continue
        types: list[str] = []
        sm = re.search(r"\$begin 'Sweeps'(.*?)\$end 'Sweeps'", m.group(1), re.S)
        if sm:
            for s in re.finditer(r"\$begin '([^']+)'\r?\n(.*?)\r?\n\s*\$end '\1'", sm.group(1), re.S):
                body = s.group(2)
                # ⚠️ 被禁用的 sweep 不算「有扫频」：真机 BPF5_SINGLE.aedt 把 Sweep 的
                # IsEnabled 改成 false 后，sweep 块仍在工程文本里，只看 Type 会误判成 fast。
                if re.search(r"^\s*IsEnabled\s*=\s*false", body, re.M | re.IGNORECASE):
                    continue
                t = re.search(r"^\s*Type='([^']+)'", body, re.M)
                types.append(t.group(1).lower() if t else "auto")
        found.append(types)
    if len(found) != 1:
        return None
    return found[0]


_EVIDENCE_HINT = {
    "sweep": "求解记录（扫描频点的 *_SU.txt 或自适应 pass 的 *.su，Success 1）",
    "adaptive_only": "自适应 pass 的 *.su Success 1",
    "unknown": "求解记录（*_SU.txt 或 *.su，Success 1）",
}

#: Message Manager 里的「未收敛」字样（2020.2 实测原文：
#: `Adaptive Passes did not converge based on specified criteria`）。
#: 命中不代表没有数据 —— Fast/离散扫频照样会落解并导出，只是精度没到 MaxDeltaS。
_NONCONVERGE_RE = re.compile(
    r"did not converge"                      # 2020.2 实测原文
    r"|not converged"
    r"|did not meet (?:the )?(?:convergence|specified) (?:criteria|criterion)"
    r"|reached the maximum number of passes"
    r"|maximum number of passes (?:reached|exceeded)"
    r"|convergence (?:criteria )?not (?:met|satisfied)"
    r"|未收敛|未达到收敛|收敛判据", re.IGNORECASE)


def _hfss_nonconverged(log_token: str) -> list[str]:
    """从本次求解的 Message Manager 缓冲里挑出「未收敛」告警（只读，不改缓冲）。"""
    with _HFSS_MSG_LOCK:
        buf = _HFSS_MSG_BUFFERS.get(log_token)
        msgs = list(buf["messages"]) if buf else []
    return [m for m in msgs if _NONCONVERGE_RE.search(m)]


def _evidence_mode(sweep_types: list[str] | None) -> str:
    if sweep_types is None:
        return "unknown"
    return "adaptive_only" if not sweep_types else "sweep"


#: 证据超过这个时长算「旧解」：只在响应里告警，不阻断导出（导旧解是合法用法）。
_STALE_EVIDENCE_SECONDS = 86400.0


def _evidence_setup_numbers(files: list[str]) -> list[str]:
    """证据文件名里的 setup 号（`DV1_S1605_V2037_F2174_SU.txt` 里的 `1605`）。

    用来发现「结果目录里混着多个 setup 的记录」。S 号是 AEDT 内部编号，**不能**可靠
    反推 setup 名（真机 CPW_SL 现存只有一个 setup，却留着 S63/S65/S66 三组记录），
    所以只能告警、不能拿来过滤。
    """
    nums: list[str] = []
    for f in files:
        m = re.search(r"_S(\d+)_", Path(f).name)
        if m and m.group(1) not in nums:
            nums.append(m.group(1))
    return sorted(nums, key=int)


def _evidence_warnings(su: dict, setup_name: str, newest: float | None) -> list[str]:
    """证据本身的疑点：旧解 / 多 setup 混放 / 只有自适应解没看到扫频解产物。"""
    out: list[str] = []
    if newest is not None:
        age = time.time() - newest
        if age > _STALE_EVIDENCE_SECONDS:
            out.append(f"求解记录是 {age / 86400:.1f} 天前的（工程之后又保存过），导出的是旧解；"
                       "要新结果请重新 start_hfss_analysis_async")
    nums = _evidence_setup_numbers(su["files"])
    if len(nums) > 1:
        out.append(f"该设计的结果目录里混着多个 setup 号的记录（S{'/S'.join(nums)}），"
                   f"无法确认哪份属于 {setup_name}；导出结果以 AEDT 返回为准")
    if not any(str(f).endswith("_SU.txt") for f in su["files"]) and \
            not su.get("sweep_solution", {}).get("found"):
        out.append("只有自适应 pass 记录（*.su），没看到扫频解产物（*_SOL*.sd）："
                   "Fast/Interpolating 扫频若还没跑完，导出会拿不到数据")
    return out


def _solved_evidence_or_error(project_path: str, design_name: str, setup_name: str):
    """导出前的求解预检：没有求解记录就别去调 ExportNetworkData。

    证据按磁盘实际落盘判（`*_SU.txt` 或 `*.su` 里有 `Success 1`），不按扫频类型推：
    真机实测 Discrete 落 `*_SU.txt`、Fast/Interpolating 只落自适应 pass 的 `*.su`、
    `HfssDrivenAuto` 的自动扫频落 `*_SU.txt` —— 按类型推会漏。唯一的语义陷阱是
    单频 setup（没有扫频）的 `*.su` 全 `Success 1`，那时并没有可导出的扫频数据，
    所以「setup 没有扫频」这一条单独拒掉（`NO_SWEEP_DATA`）。

    三个**不阻断、只告警**的疑点放进返回体的 `warnings`：证据是旧解、结果目录混着
    多个 setup 号、只有自适应解没看到扫频解产物（`*_SOL*.sd`）。

    返回 (evidence, None) 或 (None, error_response)。
    """
    aedt_results_dir = str(Path(project_path).with_suffix(".aedtresults"))
    sweep_types = _setup_sweep_types(project_path, setup_name)
    su = _hfss_su_evidence(aedt_results_dir, design_name, include_su=True,
                           sweep_enabled=(bool(sweep_types) if sweep_types is not None else None))
    mode = _evidence_mode(sweep_types)
    newest = _newest_su_mtime(su)

    if not su["found"]:
        # 没有任何求解记录（Success 1）→ 先求解，别管 setup 有没有扫频
        return None, error_response(
            "SOLVE_REQUIRED",
            f"没找到 {design_name}/{setup_name} 的求解记录（{su['directory']} 里"
            f"实际有 {su['observed']['*_SU.txt']} 个 *_SU.txt、{su['observed']['*.su']} 个 *.su，"
            f"本次没有一个带 Success 1）",
            hint="先 start_hfss_analysis_async 跑完该 setup 的扫频，再导出",
            evidence_directory=su["directory"],
            evidence_mode=mode,
            evidence_sweep_types=sweep_types,
            evidence_observed=su["observed"],
            evidence_sweep_solution=su["sweep_solution"],
        )

    # 磁盘上已出现扫频证据（*_SU.txt / *_SOL*.sd）时，.aedt 文本说「没扫频」多半是
    # 文本过期/漏解析 —— 别按 adaptive_only 硬拒，否则误拒真实存在的扫频数据。
    has_sweep_evidence = (su["observed"]["*_SU.txt"] > 0
                          or su["sweep_solution"]["found"])
    if mode == "adaptive_only" and not has_sweep_evidence:
        return None, error_response(
            "NO_SWEEP_DATA",
            f"{design_name} 的 {setup_name} 是单频求解（没有扫频），只有自适应解，"
            "没有可导出的扫频 S 参数",
            hint="要导扫频 S 参数：给该 setup 添加 sweep 后重解，或改用有 sweep 的 setup；"
                 "若刚在 GUI 里改过 setup，请先保存工程（预检读的是磁盘上的 .aedt）",
            evidence_mode=mode,
        )
    return {
        **su,
        "mode": mode,
        "sweep_types": sweep_types,
        "age_seconds": (round(time.time() - newest, 1) if newest else None),
        "setup_numbers": _evidence_setup_numbers(su["files"]),
        "warnings": _evidence_warnings(su, setup_name, newest),
    }, None


def _solution_reused(aedt_results_dir: str, design_name: str, since_ts: float) -> dict:
    """判断「本次 Analyze 复用了已有解」：窗口内没有新记录，但结果确实被本轮碰过。

    AEDT 2020.2 实测（7LP_1）：对**已解且已保存**的工程再调 Analyze，会重跑自适应判定
    （Message Manager 照样出现本轮的「未收敛」行），但**不重写** `.su` / `*_SOL*.sd`，
    只更新 `<设计>.asol` 与结果目录 mtime。若仍用「窗口内有没有新记录」判成败，这种
    复用会把有效解判成 FAILED —— 与「真实求解被判失败」是同一类假失败。

    判据三条缺一不可：① 窗口内无新记录；② 历史有 `Success 1`；③ 结果目录或 `.asol`
    的 mtime 落在本窗口内（证明这轮确实动过这个解，不是凭空认定）。
    """
    history = _hfss_su_evidence(aedt_results_dir, design_name, include_su=True)
    base = {"reused": False, "touched": [], "history_found": history["found"],
            "history_count": history["count"], "newest_mtime": _newest_su_mtime(history)}
    if not history["found"]:
        return {**base, "reason": "历史也没有 Success 1 记录"}
    design_dir = Path(aedt_results_dir) / f"{design_name}.results"
    asol = Path(aedt_results_dir) / f"{design_name}.asol"
    touched: list[str] = []
    for p in (design_dir, asol):
        try:
            if p.stat().st_mtime >= since_ts - 2.0:      # 容差同 _hfss_su_evidence
                touched.append(p.name)
        except OSError:
            continue
    return {**base, "reused": bool(touched), "touched": touched}


def _project_key(name: str) -> str:
    """工程名归一：`GetProjectList()` 可能回 `P`、`P.aedt` 或全路径。

    直接比字符串会出现「明明只有自己一个工程，却被判成还有别的」→ 从不收 AEDT。
    （这是防御性归一：真机实测返回的是不带后缀的工程名，但跨版本没保证。）
    """
    return Path(str(name).strip().strip('"')).stem.casefold()


def _existing_snp(path: Path) -> Path | None:
    """同名导出是否已存在；`.sNp` 占位按 `.s*p` 通配判（端口数未知）。"""
    try:
        if path.suffix.lower() == ".snp":
            hits = sorted(path.parent.glob(path.stem + ".s*p"))
            return hits[0] if hits else None
        return path if path.is_file() else None
    except OSError:
        return None


def _newest_su_mtime(su: dict) -> float | None:
    """求解证据文件里最新的 mtime —— 用来算 `solution_age_seconds`（判断是否旧解）。"""
    newest: float | None = None
    for f in su.get("files") or []:
        try:
            m = Path(f).stat().st_mtime
        except OSError:
            continue
        newest = m if newest is None else max(newest, m)
    return newest


def _quit_aedt_after_solve() -> dict[str, Any]:
    """求解收尾：把本服务启动的 AEDT **程序**退掉，别在桌面留一个空窗口。

    安全闸门在 `quit_aedt()` 里：目标不是本服务启动的实例（用户手开）→ 回
    `CONFIRM_REQUIRED`，这里当成「保留不动」如实回报，绝不强退；多实例时同样拒绝。
    """
    from servers.ansys.project_manage import (                # 延迟导入：避免循环
        _aedt_modal_dialogs, close_aedt_dialogs, quit_aedt)
    try:
        modal_before = _aedt_modal_dialogs()                  # 退出前的弹框快照（诊断用）
    except Exception:                                         # noqa: BLE001
        modal_before = []
    # 先关掉挡路的进度弹框（`Show Queued Simulations`）：不关的话 QuitApplication 会被堵住，
    # 只能等满超时再强杀（实测每次白等 5.7s）。白名单只含进度类框，保存确认框不碰。
    try:
        dialogs_closed = close_aedt_dialogs()
    except Exception:                                       # noqa: BLE001
        dialogs_closed = []
    try:
        # 等待上限压到 5s：工程已 Save 过，AEDT 不退时让它按既有逻辑自动强杀，
        # 别让"收进程"这一步把任务结束时间拖长 10s。
        r = quit_aedt(timeout_seconds=5)
    except Exception as exc:                                # noqa: BLE001
        return {"attempted": True, "closed": False, "reason": f"quit_aedt 异常: {exc}",
                "dialogs_closed": dialogs_closed, "modal_dialogs_before": modal_before}
    # ⚠️ 两条成功路径返回体不一样：优雅退出带 status="quit"，auto-force 只有
    # success/method/message（没有 status）。所以判据用「success 且不是 not_running」。
    status = r.get("status")
    closed = bool(r.get("success")) and status != "not_running"
    info: dict[str, Any] = {"attempted": True, "closed": closed,
                            "status": status, "method": r.get("method"),
                            "auto_forced": r.get("auto_forced", False), "reason": "",
                            "dialogs_closed": dialogs_closed,
                            "modal_dialogs_before": modal_before}
    if not closed:
        info["reason"] = ("AEDT 不是本服务启动的实例（用户手开），保留不动"
                          if r.get("error_code") == "CONFIRM_REQUIRED"
                          else (r.get("message") or r.get("error_code") or "未退出"))
    if r.get("warnings"):
        info["warnings"] = r["warnings"]
    return info


def _run_hfss_analysis_task(
    project_path: str,
    project_name: str,
    design_name: str,
    setup_name: str,
    save_before_run: bool,
    log_token: str,
    close_aedt_when_done: bool = True,
) -> dict:
    """执行单个 HFSS 仿真：COM 附着→验证 setup→Analyze→校验结果，返回结果 dict。

    状态由 TaskRunner 管理（RUNNING/SUCCEEDED/FAILED）；本函数只返回结果字段，
    异常抛给 TaskRunner 记录为 FAILED。求解期间把 Message Manager 文本灌进
    _HFSS_MSG_BUFFERS[log_token]。
    """
    with com_session():
        _, desktop = _attach_aedt()
        project = desktop.SetActiveProject(project_name)
        design = project.SetActiveDesign(design_name)
        module = get_setup_module(design)
        setups = list(module.GetSetups())
        if setup_name not in setups:
            raise RuntimeError(f"Setup {setup_name} not found. Available: {setups}")

        # 日志采集：只收 Message Manager（AEDT GUI 消息窗口那份）。
        # 先清空消息、再起实时泵，避免把上一次求解的消息混进来。
        _hfss_msg_buffer(log_token)
        try:
            desktop.ClearMessages("", "", 3)          # 只留本次求解的消息
        except Exception:                              # noqa: BLE001
            pass
        pump = _HfssMessagePump(desktop, project_name, design_name, log_token).start()

        if save_before_run:
            project.Save()

        # ⚠️ 不要把这个局部变量叫 result_dir —— 会遮蔽模块级 result_dir() 函数，
        # 导致别处 `Path(result_dir())` 变成「引用未赋值的局部变量」而 UnboundLocalError。
        aedt_results_dir = str(Path(project_path).with_suffix(".aedtresults"))

        before_ts = time.time()
        try:
            design.Analyze(setup_name)
        finally:
            # 无论 Analyze 成败都收尾：停实时泵 + 整体再读一遍（不重复，按文本去重）
            pump.close()
            try:
                _hfss_msg_append(log_token, _collect_hfss_messages(
                    desktop, project_name, design_name))
            except Exception:                          # noqa: BLE001
                pass
            with _HFSS_MSG_LOCK:
                buf = _HFSS_MSG_BUFFERS.get(log_token)
                if buf is not None:
                    buf["closed"] = True

        # AEDT 的 Analyze 失败时通常不抛异常（错误只进 message manager），所以不能只看
        # 「Analyze 有没有抛」。成功判据 = 本次求解窗口内落了带 Success 1 的求解记录：
        # 扫描频点的 *_SU.txt 或自适应 pass 的 *.su（Fast/Interpolating 只落后者）。
        sweep_types = _setup_sweep_types(project_path, setup_name)
        mode = _evidence_mode(sweep_types)
        su = _hfss_su_evidence(aedt_results_dir, design_name, before_ts, include_su=True,
                               sweep_enabled=(bool(sweep_types)
                                              if sweep_types is not None else None))
        su["mode"] = mode
        su["sweep_types"] = sweep_types
        # 证据质量告警也带上：status 会原样透出 su_evidence，轮询侧能看到「旧解 / 混 setup 号 /
        # 没看到扫频解产物」，不必等失败文案。
        su["warnings"] = _evidence_warnings(su, setup_name, _newest_su_mtime(su))
        # 「未收敛」是数据可信度问题，不是失败：Fast/离散扫频照常落解、照常能导出，
        # 只是精度没到 MaxDeltaS。2020.2 实测只在 Message Manager 里写一句，不反映到
        # COM 返回码，所以这里从日志缓冲里补一条告警，别让 agent 以为数据是收敛解。
        nonconv = _hfss_nonconverged(log_token)
        if nonconv:
            su["warnings"].append(
                "AEDT 报「自适应迭代未收敛」（Adaptive Passes did not converge）："
                f"数据可用但精度未达 MaxDeltaS，判读/对比前先确认是否可接受（原文：{nonconv[0][:120]}）")
        result_verified = bool(su["found"])
        # 窗口内没有新记录不一定是失败：对已解且已保存的工程重跑，AEDT 会复用已有解、
        # 不重写 .su / *_SOL*.sd（实测 7LP_1 2020.2，19.8 s 只更新 .asol 与目录 mtime）。
        reused: dict = {"reused": False, "touched": []}
        unconfirmed: dict = {"unconfirmed": False}
        if not result_verified:
            reused = _solution_reused(aedt_results_dir, design_name, before_ts)
            result_verified = bool(reused.get("reused"))
            if reused.get("reused"):
                age = time.time() - (reused.get("newest_mtime") or time.time())
                su["warnings"].append(
                    f"本次求解复用了已有解：窗口内没有新的求解记录（{', '.join(reused['touched'])} "
                    f"在本窗口内更新），最新记录在 {age:.0f}s 前 —— 要强制重算请改设计/清解后重跑")
            elif reused.get("history_found"):
                # 既没新记录、也没看到结果目录/asol 更新，但历史上有有效解：无法判定这轮
                # 到底算没算（可能是 AEDT 静默复用，也可能求解没产出）。按 UNKNOWN 报，
                # 不判死 —— 假失败（把有效解说成失败）比「不确定」危害大得多。
                unconfirmed = {"unconfirmed": True,
                               "history_count": reused.get("history_count"),
                               "newest_mtime": reused.get("newest_mtime")}
                su["warnings"].append(
                    "本次既没有新的求解记录、也没看到结果目录或 .asol 更新，但历史上有有效解 "
                    "—— 无法确认这轮是否重新算过，按 UNKNOWN 处理；导出/判读前请核对 "
                    "solution_age_seconds")
        # *.su 只是自适应 pass 收敛（Fast/Interpolating 先跑自适应再扫频）。扫频 setup 若
        # 既没有 *_SU.txt 也没有 *_SOL*.sd，说明「扫频数据未被证实」——但这**不等于求解失败**
        # （Fast 是否落 *_SOL*.sd 尚未真机确认）。所以不判死、也不谎报成功：走
        # outcome_known=False → 查询侧标 UNKNOWN，并把疑点放进 warnings。
        # 扫频数据是否被证实：按 mode 派生，别默认 True —— 否则 adaptive_only 下顶层
        # sweep_confirmed=true 与 evidence_kind/observed 直接矛盾（回归报告 P3）。
        observed = su.get("observed", {})
        if mode == "adaptive_only":
            sweep_confirmed = False
        elif mode == "unknown":
            sweep_confirmed = None
        else:  # sweep
            sweep_confirmed = bool(observed.get("*_SU.txt", 0) > 0
                                   or su.get("sweep_solution", {}).get("found"))
        still_running = False
        try:
            still_running = desktop.AreThereSimulationsRunning(True)
        except Exception:
            pass

        # 求解结束就把 AEDT 进程收掉（不在桌面留空窗口），但要**确认没有别的活儿**：
        # ① 这个 AEDT 还开着别的工程 → 可能是用户的活儿，保留不动；
        # ② 调用方显式要求保留（close_aedt_when_done=False）→ 不动。
        # ⚠️ 不存在「队列里还有别的任务」这种情况：提交固定 require_idle=True，忙时直接拒绝，
        #    所以这里不需要判 active_count()。
        aedt_close: dict[str, Any] = {"attempted": False, "closed": False, "status": None,
                                      "method": None, "auto_forced": False, "reason": "",
                                      "dialogs_closed": [], "modal_dialogs_before": [],
                                      "project_closed_before_quit": None}
        projects: list[str] = [project_name]
        try:
            projects = [str(p) for p in (desktop.GetProjectList() or [])]
        except Exception:                                  # noqa: BLE001 —— 拿不到就按「只有自己」处理
            projects = [project_name]
        extra_projects = [p for p in projects
                          if _project_key(p) != _project_key(project_name)]

        if not close_aedt_when_done:
            aedt_close["reason"] = "调用方要求保留 AEDT（close_aedt_when_done=false）"
        elif extra_projects:
            aedt_close["reason"] = f"该 AEDT 还开着别的工程 {extra_projects}，保留不动"
        else:
            try:
                project.Save()                             # 结果落进工程文件，避免只剩 .aedtresults
            except Exception:                              # noqa: BLE001 —— 只读工程/COM 忙时不阻塞退出
                pass
            # 先关工程再退程序：AEDT 带着打开的工程会弹确认框、拖着不退（实测等满超时才被强杀）；
            # 关掉后 QuitApplication 通常 <2s 就干净退出，也不会再报「有工程未保存」的警告。
            # 走 close_hfss_project 的隔离子进程通道：CloseProject 卡住时有 30s 上限，不拖死 worker。
            closed_project = False
            try:
                from servers.ansys.project_manage import close_hfss_project
                closed_project = bool(close_hfss_project(
                    project_name=project_name, project_path=project_path,
                    save_before_close=False).get("success"))
            except Exception:                              # noqa: BLE001 —— 关不掉也让 quit 兜底
                closed_project = False
            # 用 merge 而不是整体替换：保证 aedt_close 的键集在任何分支都完整
            aedt_close = {**aedt_close, **_quit_aedt_after_solve()}
            aedt_close["project_closed_before_quit"] = closed_project

        # 本次求解是否成功的唯一判据 = 有没有 Success 1 证据（result_verified）。
        # still_running 是 AEDT 全局信号（别的工程/别的 setup 在跑也返回 True），对「本次
        # 结果已知」是错信号——Analyze 同步阻塞返回，本次 setup 必然已结束，不能据此把
        # 真实成功降级成 UNKNOWN。still_running 只作诊断字段透出。
        # 「扫频数据未证实」只对扫频 setup 构成 UNKNOWN 降级；单频(adaptive_only)求解
        # 成功就是成功——sweep_confirmed=False 已说明没有扫频数据，不该再影响成败（P3）。
        outcome_ok = result_verified and not unconfirmed.get("unconfirmed")
        if mode == "sweep" and not sweep_confirmed:
            outcome_ok = False
        if not result_verified and not unconfirmed.get("unconfirmed"):
            # 求解没产出可验证结果时不能标 SUCCEEDED（状态绿、数据空，下游导出全错）。
            # 抛给 TaskRunner 记 FAILED，把「为什么没验证过」写进 message 供排障。
            raise RuntimeError(
                f"HFSS 求解未产出可验证结果：result_verified={result_verified}, "
                f"still_running={still_running}, evidence_mode={mode}；"
                f"{su['directory']} 里没有本次求解窗口内的 {_EVIDENCE_HINT[mode]}"
                f"（实际有 {observed.get('*_SU.txt', 0)} 个 *_SU.txt、"
                f"{observed.get('*.su', 0)} 个 *.su）。su_evidence={su}, aedt_close={aedt_close}"
            )
        return {
            "result_directory": aedt_results_dir,
            "result_verified": result_verified,
            # 扫频数据是否被证实：sweep=True/False、adaptive_only=False、unknown=None
            "sweep_confirmed": sweep_confirmed,
            # 本次是否复用已有解（True 时 warnings 里会说明；导出时间看 solution_age）
            "solution_reused": reused,
            # 既没新记录也没看到目录更新、但历史有解 → 不判死，报「未确认」
            "solution_unconfirmed": unconfirmed,
            "outcome_known": outcome_ok,
            "task_success": True if outcome_ok else None,
            "still_running": still_running,
            "su_evidence": su,
            "aedt_process_closed": bool(aedt_close.get("closed")),
            "aedt_close": aedt_close,
        }


def _validate_setups(project_path: str, design_name: str) -> dict:
    """校验 HFSS 项目和 Setup 是否存在，返回 setup 列表。"""
    with com_session():
        try:
            _, desktop = _attach_aedt()
            project_name = Path(project_path).stem
            projects = list(desktop.GetProjectList())

            if not any(_project_key(p) == _project_key(project_name) for p in projects):
                return error_response("PROJECT_NOT_OPEN", f"工程 {project_name} 未打开",
                                      suggested={"tool": "open_hfss_project",
                                                 "arguments": {"project_path": project_path}},
                                      project_name=project_name, open_projects=projects)

            project = desktop.SetActiveProject(project_name)
            try:
                design = project.SetActiveDesign(design_name)
            except Exception:
                names = list(project.GetDesignNames()) if hasattr(project, "GetDesignNames") else []
                return error_response("DESIGN_NOT_FOUND", f"设计 {design_name} 未找到",
                                      requested_design=design_name, available_designs=names)

            try:
                module = get_setup_module(design)
                setups = list(module.GetSetups())
            except Exception:
                setups = []
            return {"success": True, "project_name": project_name,
                    "design_name": design_name, "setups": setups}
        except Exception as exc:
            return error_response("COM_ERROR", str(exc))


@mcp.tool()
def start_hfss_analysis_async(
    project_path: str,
    design_name: str,
    setup_name: str,
    save_before_run: bool = True,
    close_aedt_when_done: bool = True,
) -> dict[str, Any]:
    """异步启动 HFSS Setup 仿真，立即返回 task_id。

    用法："跑一下这个 HFSS 工程的 Setup1 仿真"、"对 HFSSDesign1 的 Setup1 求解"

    对 AEDT 中已打开工程的指定 design 下的 setup 发起 Analyze，后台单 worker 串行执行。
    返回 task_id 后用 get_hfss_analysis_status 轮询进度。design_name/setup_name 可先
    用 get_hfss_project_info 查活动设计，或先 open_hfss_project 打开工程。

    求解结束会**收掉 AEDT 进程**（别在桌面留空窗口），但只在没有别的活儿时：这个 AEDT 还
    开着别的工程、或传了 close_aedt_when_done=False，就留着不动；不是本服务启动的实例
    （用户手开的 AEDT）一律不动。是否真退了看结果里的 `aedt_process_closed` / `aedt_close`。

    Args:
        project_path: .aedt 项目文件绝对路径。
        design_name: HFSS 设计名（如 "HFSSDesign1"）。
        setup_name: 该设计下的 Analysis Setup 名（如 "Setup1"）。
        save_before_run: 求解前是否保存工程，默认 True。
        close_aedt_when_done: 求解结束后是否退出 AEDT 进程，默认 True。连续跑多个
            setup 时传 False 可以复用同一个 AEDT（省掉每次 ~27s 冷启动）。

    Returns:
        {"success": True, "task_id": "hfss-...", "status": "QUEUED"}；用 get_hfss_analysis_status(task_id) 查进度。
    """
    try:
        resolved = validate_file(project_path, (".aedt", ".aedtz"))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    if not aedt_is_running():
        return error_response("AEDT_NOT_RUNNING", "AEDT 未运行，请先用 open_hfss_project 打开工程",
                              suggested={"tool": "open_hfss_project",
                                         "arguments": {"project_path": resolved}})

    validation = _validate_setups(resolved, design_name)
    if not validation["success"]:
        return validation

    if setup_name not in validation["setups"]:
        return error_response("SETUP_NOT_FOUND", f"Setup {setup_name} 未找到",
                              requested_setup=setup_name, available_setups=validation["setups"])

    project_name = Path(resolved).stem

    # 日志令牌在 submit 前生成、作为实参传给任务函数，规避 task_id 回传竞态；
    # 同时写进 metadata，get_hfss_solve_logs 据此反查缓冲。
    # 末尾带随机后缀：同 project/design/setup 在同一秒内重提（秒级 time() 相同）时不会
    # 撞到上一次那个已 closed 的缓冲，避免两轮日志混在一起。
    log_token = re.sub(r"[^A-Za-z0-9_.-]", "_",
                       f"{project_name}_{design_name}_{setup_name}_"
                       f"{int(time.time())}_{uuid.uuid4().hex[:6]}")

    # AEDT 单实例：同一时间只能跑一个仿真，禁止排队。
    # require_idle=True 原子地「检查空闲 + 提交」，避免并发请求同时通过检查的 TOCTOU。
    task_id = hfss_runner.submit(
        _run_hfss_analysis_task,
        resolved, project_name, design_name, setup_name, save_before_run, log_token,
        close_aedt_when_done,
        metadata={
            "operation": "hfss_analysis",
            "project_path": resolved,
            "project_name": project_name,
            "design_name": design_name,
            "setup_name": setup_name,
            "log_token": log_token,
            "close_aedt_when_done": close_aedt_when_done,
        },
        require_idle=True,
    )
    if task_id is None:
        # 原子提交失败的两种原因必须分开报。判序有讲究：到上限时 pending 也必然 >0，
        # 若先判 pending 再判上限，TASK_LIMIT_REACHED 永远不可达。
        if hfss_runner.active_count() >= hfss_runner.max_tasks:
            return error_response(
                "TASK_LIMIT_REACHED",
                f"HFSS 任务数已达上限（{hfss_runner.max_tasks} 个未完成）",
                retryable=True,
                hint="等旧任务结束，或用 hfss_task_cancel 取消不需要的任务后再提交",
            )
        return error_response("ANALYSIS_BUSY", "当前已有 HFSS 仿真正在运行", retryable=True)

    return submitted_response(task_id, project_name=project_name, design_name=design_name,
                              setup_name=setup_name, message="HFSS 仿真任务已提交")


@mcp.tool()
def get_hfss_analysis_status(
    task_id: str,
    refresh_from_aedt: bool = False,
    wait_seconds: int = 0,
) -> dict[str, Any]:
    """查询 HFSS 异步仿真状态（默认只读本地，不访问 AEDT）。要实时刷新 AEDT 运行状态须传 refresh_from_aedt=True。

    Args:
        task_id: start_hfss_analysis_async 返回的 task_id。
        refresh_from_aedt: 是否实时访问 AEDT 刷新仿真运行状态，默认 False。
        wait_seconds: 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。
            短任务（已完成的仿真）可以一次拿到终态；长仿真仍应轮询。
    """
    bounded_wait(task_id, wait_seconds, hfss_runner.snapshot)
    snap = hfss_runner.snapshot(task_id)
    if snap is None:
        err = error_response("TASK_NOT_FOUND", "HFSS 仿真任务不存在、已过期或服务已重启")
        return {**err, "task_id": task_id, "status": "UNKNOWN",
                "task_success": None, "outcome_known": False}

    meta = snap.get("metadata", {})
    result_data = snap.get("result") or {}
    completed = snap.get("finished_at") is not None
    result: dict[str, Any] = {
        "success": True, "task_id": task_id, "status": snap["status"],
        "completed": completed,
        "task_success": result_data.get("task_success"),
        "outcome_known": result_data.get("outcome_known", False),
        "project_path": meta.get("project_path", ""),
        "project_name": meta.get("project_name", ""),
        "design_name": meta.get("design_name", ""),
        "setup_name": meta.get("setup_name", ""),
        "created_at": snap["created_at"],
        "started_at": snap["started_at"],
        "finished_at": snap["finished_at"],
        "result_directory": result_data.get("result_directory", ""),
        "result_verified": result_data.get("result_verified"),
        # 求解证据的质量：形态（扫频点记录 / 只有自适应 pass）、疑点告警（旧解、混 setup 号、
        # 没看到扫频解产物）。不在这里透出的话，轮询的 agent 只能从失败文案里猜。
        "su_evidence": result_data.get("su_evidence") or {},
        # 扫频数据是否被证实 / 本次是否复用已有解（明细在 su_evidence.warnings）
        "sweep_confirmed": result_data.get("sweep_confirmed"),
        "solution_reused": result_data.get("solution_reused") or {},
        "solution_unconfirmed": result_data.get("solution_unconfirmed") or {},
        "still_running": result_data.get("still_running"),
        # 求解结束后 AEDT 是否被收掉（没别的任务/工程时才退，见 start_hfss_analysis_async）
        "aedt_process_closed": result_data.get("aedt_process_closed"),
        "aedt_close": result_data.get("aedt_close") or {},
        "error": snap.get("error", ""),
    }

    # 兼容旧状态语义：FAILED 视为「明确失败」。SUCCEEDED 但 outcome_known=False 标 UNKNOWN
    # 这条对当前的 HFSS runner 已不可达（成功路径固定 outcome_known=True，见
    # `_run_hfss_analysis_task`），留着是防「将来某个 runner 拿不到终态」时把假成功报绿。
    if snap["status"] == "FAILED":
        result["outcome_known"] = True
        result["task_success"] = False
    elif snap["status"] == "SUCCEEDED" and not result.get("outcome_known"):
        result["status"] = "UNKNOWN"

    if snap["started_at"] is not None:
        end = snap["finished_at"] or time.time()
        result["elapsed_seconds"] = round(end - snap["started_at"], 1)

    if refresh_from_aedt:
        try:
            with com_session():
                _, desktop = _attach_aedt()
                result["aedt_refresh_succeeded"] = True
                result["aedt_simulations_running"] = desktop.AreThereSimulationsRunning(True)
        except Exception as exc:
            result["aedt_refresh_succeeded"] = False
            result["aedt_refresh_error"] = str(exc)

    return result


@mcp.tool()
def get_hfss_solve_logs(
    task_id: str,
    wait_seconds: int = 0,
    max_messages: int = 200,
) -> dict[str, Any]:
    """获取 HFSS 仿真任务的 Message Manager 日志。

    用法："看下这次 HFSS 求解跑到哪了"、"获取求解日志"

    只返回 AEDT **Message Manager 的原生文本**：求解期间每 0.8 s 收一轮（实时增量），
    Analyze 结束后再整体收一遍；4 个 level × 3 个 scope 会重复给同一批消息，只按
    「去时间戳/线程号」归一后去重，**不做任何内容筛选、不解读异常**。

    ⚠️ **本工具只给日志，不判断求解成败**：`status`/`completed` 是 TaskRunner 的任务状态，
    真正的结果判定看 `get_hfss_analysis_status`（`task_success` / `result_verified` /
    `outcome_known`）。日志里出现什么字样都不代表任务成功或失败。

    Args:
        task_id: start_hfss_analysis_async 返回的 task_id。
        wait_seconds: 阻塞等待上限（秒），默认 0 = 立即返回；clamp 到 [0, 120]。
            仅当任务仍在 RUNNING 且还没有任何消息时才等；一旦有内容、或任务结束就提前返回。
        max_messages: 返回最近多少条，默认 200；0 = 全部（`message_total` 是总数，
            截断时 `messages_truncated=true`）。

    Returns:
        {"success": true, "task_id": "hfss-xxx", "status": "SUCCEEDED", "completed": true,
         "messages": ["Project: ..., Design: ..., [info] Interpolating frequency sweep complete. ..."],
         "message_total": 8, "message_count": 8, "messages_truncated": false,
         "messages_dropped": 0, "warnings": []}
    """
    snap = hfss_runner.snapshot(task_id)
    if snap is None:
        return error_response("TASK_NOT_FOUND",
                              "HFSS 仿真任务不存在、已过期或服务已重启",
                              task_id=task_id)

    token = (snap.get("metadata") or {}).get("log_token", "")

    # 任务还在跑且还没有消息时，可选短等：有内容 / 任务结束就提前返回（否则 wait_seconds=120
    # 会在一个已经失败的求解上空转满 2 分钟，而这工具是只读工具、会占住调用方）。
    wait = max(0, min(int(wait_seconds or 0), 120))
    if wait > 0 and snap.get("finished_at") is None:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            with _HFSS_MSG_LOCK:
                buf = _HFSS_MSG_BUFFERS.get(token)
                have = bool(buf and (buf["messages"] or buf["closed"]))
            if have:
                break
            if (hfss_runner.snapshot(task_id) or {}).get("finished_at") is not None:
                break
            time.sleep(0.5)
        snap = hfss_runner.snapshot(task_id) or snap

    with _HFSS_MSG_LOCK:
        buf = _HFSS_MSG_BUFFERS.get(token)
        messages = list(buf["messages"]) if buf else []
        closed = bool((buf or {}).get("closed"))
        created = (buf or {}).get("created")
        marshal_ok = bool((buf or {}).get("marshal_ok", True))
        dropped = int((buf or {}).get("dropped", 0))

    finished = snap.get("finished_at") is not None

    # warnings 只说明「消息拿没拿到」，不评价求解结果
    warnings: list[str] = []
    if not token:
        warnings.append("该任务没有 log_token（不是本版本提交的 HFSS 任务），拿不到消息")
    elif buf is None and finished:
        warnings.append(f"消息缓冲已过期（{int(_HFSS_MSG_TTL)}s 无活动）或服务重启过，"
                        "消息已不可用")
    elif not marshal_ok:
        warnings.append("实时采集线程没能拿到 AEDT 的 COM 接口，只有 Analyze 结束后整体读到的那批消息")
    elif not messages and finished and (created and time.time() - created > 5):
        warnings.append("本次没有读到任何 Message Manager 消息（与求解结果无关，"
                        "结果请看 get_hfss_analysis_status）")

    # message_total = 采集到的总条数（含被环形上限丢掉的），不只是缓冲里还剩的
    message_total = len(messages) + dropped
    max_msg = max(0, int(max_messages or 0))
    if max_msg > 0 and len(messages) > max_msg:
        messages = messages[-max_msg:]
    truncated = len(messages) < message_total

    return {
        "success": True,
        "task_id": task_id,
        "status": snap["status"],
        "completed": finished,
        "messages": messages,
        "message_total": message_total,
        "message_count": len(messages),
        "messages_truncated": truncated,
        "messages_dropped": dropped,
        "warnings": warnings,
        "message": (f"共 {message_total} 条 Message Manager 消息（本次返回 {len(messages)} 条"
                    + (f"，缓冲已丢最早 {dropped} 条" if dropped else "")
                    + "，"
                    + ("已收尾" if closed else "采集中") + "）"),
    }


@mcp.tool()
def export_hfss_snp(
    project_path: str,
    design_name: str,
    setup_name: str,
    sweep_name: str = "Sweep",
    output_path: str = "",
    port_count: int = 0,
    overwrite: bool = False,
) -> dict[str, Any]:
    """导出 HFSS 已求解的 S 参数为 Touchstone 文件（.sNp）。前置：工程需已求解（先 start_hfss_analysis_async 求解出 Success 证据），否则返回 SOLVE_REQUIRED。

    用法："把 CPW_SL 的 S 参数导成 snp"、"导出 HFSSDesign1 的 Setup1 扫频结果"

    对 AEDT 中**已打开且已求解**的工程调用 Solutions.ExportNetworkData（做法同
    edi-server `apps/star/hfss/hfss_export.py`），在隔离子进程里执行 —— AEDT 卡死时
    不会拖住服务。端口数会先探测，文件名按端口数落成 .s<N>p。要重新求解请先调
    start_hfss_analysis_async。求解成功后本服务会自动收掉 AEDT，而本工具需要 AEDT 在跑
    —— 先 open_hfss_project 再调（否则回 `AEDT_NOT_RUNNING` + `suggested`）。

    导出前先扫 `<工程>.aedtresults/<设计>.results/` 里的求解记录（`*_SU.txt` 或 `*.su`
    带 `Success 1`）作证据；没有任何记录时直接返回 `SOLVE_REQUIRED`，不去白调
    ExportNetworkData（否则只会拿到 EXPORT_FAILED 或空/旧数据）。setup 没有扫频
    （只有自适应解）时同样提前拒掉。哪些扫频类型落哪种文件见 `_hfss_su_evidence`。

    Args:
        project_path: .aedt 项目文件绝对路径。
        design_name: HFSS 设计名（如 "HFSSDesign1"）。
        setup_name: Analysis Setup 名（如 "Setup1"）。
        sweep_name: 扫频名（如 "Sweep"）。必填：AEDT 2020 的自适应解
            （"Setup : LastAdaptive"）导出不稳定，传空会直接报错。
        output_path: 输出路径；留空则落到默认产物目录（<result_dir>/export_hfss_snp_<时间戳>.sNp，
            与 export_laspcem_snp / cst_export_snp 口径一致）。
        port_count: 端口数（决定 .sNp 后缀）；0 = 自动探测，探测失败按 2。
        overwrite: 显式给定的 output_path 已存在时是否允许覆盖，默认 False
            （返回 `OUTPUT_ALREADY_EXISTS`；之前是静默覆盖）。

    Returns:
        {"success": true, "snp_path": "...s2p", "size_bytes": 33101,
         "port_count": 2, "port_count_source": "content", "solution": "Setup1 : Sweep",
         "result_verified": true, "solution_mtime": 1795678493.3, "solution_age_seconds": 12}
        `solution_age_seconds` 很大 ⇒ 导出的是**旧解**（没有重新求解）。
    """
    # 操作级日志：让每次导出都留痕（此前失败/异常都不落日志，排障时只见
    # Processing request / Terminating session，看不到任何 export 操作记录）。
    logger.info("export_hfss_snp project_path=%s design=%s setup=%s sweep=%s",
                project_path, design_name, setup_name, sweep_name)
    from servers.ansys.project_manage import _call_com_child

    try:
        resolved = validate_file(project_path, (".aedt", ".aedtz"))
    except (FileNotFoundError, ValueError) as exc:
        return error_response("INVALID_PATH", str(exc))

    if not aedt_is_running():
        return error_response("AEDT_NOT_RUNNING", "AEDT 未运行，请先用 open_hfss_project 打开工程",
                              suggested={"tool": "open_hfss_project",
                                         "arguments": {"project_path": resolved}})

    project_name = Path(resolved).stem
    # 预检：没有 Success 1 证据就别白调 ExportNetworkData（它会失败或给出空/旧数据）
    su, su_err = _solved_evidence_or_error(resolved, design_name, setup_name)
    if su_err:
        return su_err
    if not output_path:
        # 默认落 MCP_RESULT_DIR（与 export_laspcem_snp / cst_export_snp 口径一致）
        output_path = default_result_path("export_hfss_snp", ".sNp")
    else:
        existing = _existing_snp(Path(output_path))
        if existing is not None and not overwrite:
            target = Path(output_path)
            return error_response(
                "OUTPUT_ALREADY_EXISTS",                 # 复用 servers.common.utils._DEFAULT_HINTS 已登记的码
                f"输出文件已存在：{existing}",
                hint="要覆盖请传 overwrite=True；或换一个 output_path"
                     "（不传 output_path 时默认落 MCP_RESULT_DIR，文件名自带时间戳、不会撞名）",
                existing_path=str(existing),
                suggested_path=str(target.with_name(
                    f"{target.stem}_{time.strftime('%H%M%S')}{target.suffix}")))

    ok, result, err = _call_com_child(
        "export_snp",
        (resolved, design_name, setup_name, sweep_name, output_path,
         str(max(0, int(port_count)))),
        180.0,
    )
    if not ok:
        return error_response("EXPORT_FAILED", err or "导出失败",
                              project_name=project_name, design_name=design_name,
                              setup_name=setup_name, sweep_name=sweep_name)

    result = dict(result or {})
    su_mtime = _newest_su_mtime(su)
    snp_path = result.get("snp_path", "")
    # 「已验证」要按证据强度给，不能无条件 True：见到扫频数据（扫频点记录 *_SU.txt 或
    # 扫频解产物 *_SOL*.sd）才算 True；只有自适应 pass 的 *.su 时回 None —— 那能证明
    # 「解完了」，不能证明「扫频点齐了」，让 warnings 把差别说清楚。
    sweep_points = int((su.get("observed") or {}).get("*_SU.txt", 0))
    sweep_solution = bool((su.get("sweep_solution") or {}).get("found"))
    resp = {
        "success": True,
        "project_name": project_name,
        "design_name": design_name,
        "snp_path": snp_path,
        "size_bytes": result.get("size", 0),
        "port_count": result.get("port_count", 0),
        "port_count_source": result.get("port_count_source", ""),
        "solution": result.get("solution", ""),
        "aedt_pid": result.get("pid"),
        # 求解证据：True = 见到扫频数据；None = 只有自适应 pass 记录（见 warnings）
        "result_verified": True if (sweep_points or sweep_solution) else None,
        "evidence_mode": su.get("mode"),
        "evidence_setup_numbers": su.get("setup_numbers") or [],
        "evidence_sweep_solution_found": sweep_solution,
        "solution_mtime": su_mtime,
        "solution_age_seconds": (round(time.time() - su_mtime, 1) if su_mtime else None),
        "message": f"已导出 {result.get('solution', '')} 的 S 参数: {snp_path}",
    }
    # 恒返回列表（与 get_hfss_solve_logs / eda.get_simulation_result 的警告字段口径一致）：
    # 有疑点才有内容，没有就是空列表，调用方不必判键是否存在。
    resp["warnings"] = su.get("warnings") or []
    if snp_path:
        resp["artifacts"] = [build_artifact("snp", snp_path, "export_hfss_snp")]
        resp.update(build_file_link(snp_path, "打开 S 参数文件"))
    return resp
