"""EDA 建模（MODELING = 70）MCP 工具 —— 性能模型拟合 / 建模。

7 个工具（payload 里带 `action` 字段区分操作）：
    modeling_capabilities        发现可建器件类型 / 模型类型（可只取某一总类）
    modeling_get                 查器件型号的模型属性信息（默认符号 / 参数结构）
    modeling_get_input_spec      查建模所需数据结构（要哪些数据文件）
    modeling_run                 建模（异步，返回 task_id）
    modeling_status              查建模进度 / 结果（本地任务查不到时回落问 EDI）
    modeling_list_tasks          列出本地建模任务
    modeling_cancel              取消建模任务

传输：复用 servers.eda.grpc_client.call_grpc（FetchEvent + PerformAction + 回显校验）。
run 是长任务（默认 3600s、上限 86400s），走后台线程 ThreadPoolExecutor(1) + 任务注册表，
与 simulation.py 的异步仿真同一套模式。

三条真机核对过的约定（EDI 2020 现场构建）：
* 中间/终态事件的 status 字符串是 ``ResultStatus.Name()`` 的取值
  （``RESULT_STATUS_RUNNING`` / ``RESULT_STATUS_SUCCESS`` / ``RESULT_STATUS_FAILED``），
  不是裸 ``RUNNING`` —— 用裸串判断永远不会命中，任务会卡在 ACCEPTED、started_at 为 None。
* job 登记按 ``client_uuid`` 隔离：``status`` / ``cancel`` 都必须带**发起 run 的那个
  client_uuid**。实测换新 uuid 去 cancel 会静默失效（任务照常跑完），换新 uuid 查 status
  也一律 ``modeling job not found``（运行中/已完成都一样）；用原 uuid 查则运行中能拿到
  ``state="running"``、完成后能拿到完整终态。因为 uuid 只在本进程内存里，提交时会把它和
  task_id 一起落盘（见 ``_job_index_path``），服务重启后 ``modeling_status`` 才能接回 job。
* 同一个 client_uuid 只允许**一个** FetchEvent 消费流。run 的流开着时再为 cancel 建第二个
  流，那个流收不到任何事件，会卡满超时并误报失败（取消其实已经生效）——所以 cancel 只发
  PerformAction，结果由 run 的终态事件（``FAILED / "modeling cancelled"``）带回本地任务表。
* 防抖（幂等）：同一个 run 请求（同器件 + 同数据 + 同库同名 + 同参数）在「排队/运行/已成功」
  状态下复用原 task_id，返回 ``deduplicated: true``，不会往 EDI 提第二次 —— 客户端超时重发、
  agent 连点两下都只得到一个任务和一个模型；已 FAILED / CANCELLED 的允许重新提交（那是重试）。
  ``modeling_cancel`` 重复调用也只下发一次：已 CANCELLED 直接回同一终态，取消在途不重发。
* 成功判据 = 终态事件 SUCCESS **且** payload ``state == "success"``。终态 payload 里还有
  ``progress``、``log``（``#progress`` / ``#fitness`` 行）、``error``（拟合误差）、
  ``model_json``，失败/取消时这些字段就是唯一排错线索，必须回给调用方。
"""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import grpc

from proto import ecserver_pb2, ecserver_pb2_grpc
from servers.eda.config import EDA_GRPC_SERVER
from servers.eda.grpc_client import call_grpc
from servers.common.utils import (bounded_wait, build_file_link, error_response,
                           require_nonempty, submitted_response)
from servers import mcp

_logger = logging.getLogger("eda.modeling")

# EDI 事件的真实 status 字符串（ResultStatus.Name 的取值，别写裸 "RUNNING"）
_STATUS_ACCEPTED = "ACCEPTED"
_STATUS_RUNNING = ecserver_pb2.ResultStatus.Name(ecserver_pb2.RESULT_STATUS_RUNNING)

# 任务状态集合（list_modeling_tasks 的过滤白名单）
_VALID_TASK_STATUSES = frozenset({
    "QUEUED", "QUEUE_TIMEOUT", "ACCEPTED", "RUNNING", "SUCCEEDED", "FAILED",
    "CANCELLED", "TIMEOUT", "STREAM_DISCONNECTED", "REJECTED", "PROTOCOL_MISMATCH",
    "GRPC_UNAVAILABLE",
})

# 模型名规则（服务端同样校验：字母开头，只含字母/数字/下划线）
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

# 日志累积上限：超过 256KB 丢最老的块（拟合日志是 #progress 行，量很小，这里只兜底）
_LOG_MAX_CHARS = 256 * 1024
_LOG_TAIL_LINES = 40

# -- 异步建模任务注册表 --
_modeling_tasks: dict[str, dict] = {}
_modeling_lock = threading.Lock()

# 落盘索引的专用锁：_modeling_lock 管内存任务表，这个锁管文件读-改-写。分开是为了
# 不让文件 IO 拖慢内存操作；并发 modeling_run 若不加锁会出现"读到的都是旧表、后写的
# 覆盖先写的"，实测自然并发 300 次丢 298 次条目。
_index_lock = threading.Lock()

# 单工作线程执行器 —— 建模任务串行（EDI 侧 create_model.exe 也是串行跑拟合）
_MODELING_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="modeling")
atexit.register(_MODELING_EXECUTOR.shutdown, wait=False)

# 任务保留 2 小时（与仿真一致）
_TASK_TTL = 7200

# 排队上限：建模单任务最长 24h，留 4 个排队已足够
_MAX_PENDING = 4

# 提交取消后等本地任务翻成 CANCELLED 的时长（run 的终态事件通常在 0.1-0.5s 内到）
_CANCEL_CONFIRM_SECONDS = 5.0

# 落盘 job 索引保留条数（每条只有 task_id/uuid/名字，几十字节）
_JOB_INDEX_MAX = 200

# EDI payload 的 state → 本服务的统一 status 词（同一任务在本地/回落两条路径上叫法一致）
_STATE_TO_STATUS = {"success": "SUCCEEDED", "ok": "SUCCEEDED", "failed": "FAILED",
                    "cancelled": "CANCELLED", "canceled": "CANCELLED",
                    "running": "RUNNING"}

# 防抖窗口：同请求在窗口内重复提交，视为同一个任务（复用原 task_id / 不重复下发取消）
_DEDUPE_WINDOW_SECONDS = 30.0

# 这些状态下任务还没结束，同请求一律复用（重复提交只会白跑一次拟合、还会撞模型名）
_IN_FLIGHT_STATUSES = frozenset({"QUEUED", "ACCEPTED", "RUNNING"})

# 参与防抖指纹的 run 字段（顺序无关，键排序后再哈希）
_FINGERPRINT_FIELDS = ("model_type", "library_path", "name", "version", "general_type",
                       "sub_type", "modeling_config", "symbol_uuid", "parameters",
                       "snp_networks")


# ---------------------------------------------------------------------------
# 小工具函数
# ---------------------------------------------------------------------------

def _prune_tasks_locked() -> None:
    """（需持 _modeling_lock）清理过期任务。"""
    now = time.time()
    expired = [
        tid for tid, t in _modeling_tasks.items()
        if t.get("finished_at") is not None and now - t["finished_at"] > _TASK_TTL
    ]
    for tid in expired:
        del _modeling_tasks[tid]


def _get_snapshot(task_id: str) -> dict[str, Any] | None:
    """获取任务快照（避免并发修改）。"""
    with _modeling_lock:
        task = _modeling_tasks.get(task_id)
        if task is None:
            return None
        snapshot = dict(task)
        result = task.get("result")
        snapshot["result"] = dict(result) if isinstance(result, dict) else result
        snapshot["log_chunks"] = list(task.get("log_chunks") or [])
        return snapshot


def _task_completed(task: dict[str, Any]) -> bool:
    """任务是否已进入终态。"""
    return task.get("finished_at") is not None


def _job_index_path() -> Path:
    """job 索引落盘位置（%LOCALAPPDATA%/edi-mcp/modeling_jobs.json，失败回落 TEMP）。

    为什么要落盘：EDI 的 status / cancel 都按 client_uuid 隔离（实测：换新 uuid 查同一个
    job 一律 "modeling job not found"，用原 uuid 查运行中/已完成都能拿到），而 client_uuid
    只存在本进程内存里。服务一重启，长任务的 uuid 就丢了，结果再也取不回来。所以提交时把
    task_id → client_uuid 写到磁盘，重启后还能接回 EDI 侧那个 job（EDI 会保留终态结果）。
    """
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or str(Path.home())
    return Path(base) / "edi-mcp" / "modeling_jobs.json"


def _load_job_index() -> dict[str, dict]:
    """读 job 索引；文件缺失/损坏时返回空表（绝不因此让状态查询失败）。"""
    try:
        data = json.loads(_job_index_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_job_index(index: dict[str, dict]) -> None:
    """原子写 job 索引；只保留最近 200 条，写失败只记日志（不影响任务本身）。"""
    try:
        path = _job_index_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if len(index) > _JOB_INDEX_MAX:
            keep = sorted(index.items(),
                          key=lambda kv: kv[1].get("created_at") or 0, reverse=True)[:_JOB_INDEX_MAX]
            index = dict(keep)
        # tmp 名带 pid + 线程 id：同进程内的写已经由 _index_lock 串行，这里再加一层是为了
        # 防"两个服务实例指向同一个 %LOCALAPPDATA%"时互相截断半份 JSON
        tmp = path.with_suffix(".json.%d.%d.tmp" % (os.getpid(), threading.get_ident()))
        try:
            tmp.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    except OSError:
        _logger.warning("modeling job 索引落盘失败（不影响任务本身）", exc_info=True)


def _remember_job(task_id: str, client_uuid: str, **extra: Any) -> None:
    """把 task_id → client_uuid 记进落盘索引（提交时调用）。

    "读文件 → 改 → 写回"必须在同一把锁里，否则两个并发 modeling_run 各自读到同一份旧表、
    各自写回，后写的那次会把先写的条目覆盖掉（重启后那个 job 就再也接不回来了）。
    """
    with _index_lock:
        index = _load_job_index()
        index[task_id] = {"client_uuid": client_uuid, "created_at": time.time(), **extra}
        _save_job_index(index)


def _run_fingerprint(payload: dict[str, Any]) -> str:
    """给一次 run 请求算指纹（同一器件 + 同一数据 + 同一库/名字 → 同一个任务）。

    只取建模语义相关的字段，且对 JSON 做键排序：调用方换个键顺序、多传一个默认空值
    都算同一个请求，这样客户端超时重发不会白跑一次拟合。
    """
    canon = {k: payload.get(k) for k in _FINGERPRINT_FIELDS}
    # default=str 兜底非 JSON 原生类型（万一 modeling_config 里混进别的类型），保证能序列化
    blob = json.dumps(canon, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _find_duplicate_locked(fingerprint: str) -> dict[str, Any] | None:
    """（需持 _modeling_lock）找同指纹且仍应复用的任务。

    两种命中：① 还在排队/运行 —— 无论多久都复用（再提一次只会白跑一次拟合，还会撞模型名）；
    ② 已成功但在防抖窗口（默认 30s）内 —— 挡住客户端超时重发、agent 连点；过了窗口再提
    就是「我确实要再跑一次」，按新任务处理。
    """
    now = time.time()
    for task in _modeling_tasks.values():
        if task.get("fingerprint") != fingerprint:
            continue
        status = task.get("status")
        if status in _IN_FLIGHT_STATUSES:
            return task
        if status == "SUCCEEDED" and (now - (task.get("created_at") or 0.0)) <= _DEDUPE_WINDOW_SECONDS:
            return task
    return None


def _log_tail(log_text: str, lines: int = _LOG_TAIL_LINES) -> str:
    """取日志尾部若干行（拟合失败时 ``#fitness`` 的最后几行就是排错关键）。"""
    if not isinstance(log_text, str) or not log_text:
        return ""
    parts = log_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    parts = [p for p in parts if p.strip()]
    return "\n".join(parts[-lines:])


def _append_log_locked(task: dict[str, Any], chunk: Any) -> None:
    """（需持 _modeling_lock）把日志块追加进任务，超上限时丢最老的块。"""
    if not isinstance(chunk, str) or not chunk:
        return
    chunks = task.setdefault("log_chunks", [])
    chunks.append(chunk)
    total = sum(len(c) for c in chunks)
    while total > _LOG_MAX_CHARS and len(chunks) > 1:
        total -= len(chunks.pop(0))


def _task_log(task: dict[str, Any]) -> str:
    """任务已累积的日志全文。"""
    return "".join(task.get("log_chunks") or [])


# ---------------------------------------------------------------------------
# capabilities 的字符串解析
# ---------------------------------------------------------------------------

def _parse_general_types(raw: Any) -> dict[str, str]:
    """``"3:数控衰减器;29:放大器(低噪声放大器);"`` → ``{"3": "数控衰减器", ...}``。"""
    parsed: dict[str, str] = {}
    if not isinstance(raw, str):
        return parsed
    for item in raw.split(";"):
        item = item.strip()
        if ":" in item:
            key, value = item.split(":", 1)
            if key.strip():
                parsed[key.strip()] = value.strip()
    return parsed


def _parse_sub_types(raw: Any) -> dict[str, dict[str, Any]]:
    """``"62:低噪声放大器:29;"`` → ``{"62": {"name": "低噪声放大器", "general_type": 29}}``。

    第三个字段是所属总类 ID；解析失败（字段缺失/非数字）时该项跳过，不抛错。
    """
    parsed: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, str):
        return parsed
    for item in raw.split(";"):
        parts = [p.strip() for p in item.split(":")]
        if len(parts) < 2 or not parts[0]:
            continue
        entry: dict[str, Any] = {"name": parts[1]}
        if len(parts) >= 3 and parts[2]:
            try:
                entry["general_type"] = int(parts[2])
            except ValueError:
                pass
        parsed[parts[0]] = entry
    return parsed


# ---------------------------------------------------------------------------
# 事件回调 / 后台执行
# ---------------------------------------------------------------------------

def _handle_modeling_event(task_id: str, update: dict[str, Any]) -> None:
    """gRPC 事件回调：把状态 / 进度 / 日志写入任务注册表。"""
    with _modeling_lock:
        task = _modeling_tasks.get(task_id)
        if task is None:          # 任务已被清理/过期，事件作废
            return
        status = update.get("status") or ""   # 全名，如 RESULT_STATUS_RUNNING（别用裸 RUNNING）
        if update.get("message"):
            task["message"] = update["message"]
        # 状态机：只允许 QUEUED→ACCEPTED→RUNNING 单向推进；ACCEPTED 仅在仍处 QUEUED 时生效
        if status == _STATUS_ACCEPTED and task["status"] == "QUEUED":
            task["status"] = "ACCEPTED"
        elif status == _STATUS_RUNNING:
            task["status"] = "RUNNING"
            if task["started_at"] is None:   # started_at 只记第一次，后续 RUNNING 不覆盖
                task["started_at"] = time.time()

        # 中间事件带 progress 百分比 / log 增量 / state，逐项回填任务表
        details = update.get("details")
        if isinstance(details, dict):
            progress = details.get("progress")
            if isinstance(progress, (int, float)) and not isinstance(progress, bool):  # bool 是 int 子类，单独排除
                task["progress"] = int(progress)
            _append_log_locked(task, details.get("log"))
            if details.get("state"):
                task["state"] = details["state"]


def _run_modeling_task(task_id: str, client_uuid: str, payload: dict[str, Any],
                       timeout_seconds: int) -> None:
    """后台线程执行体：调用 call_grpc 跑建模，把最终结果写回任务注册表。"""
    try:
        # 阻塞等终态：run 的 FetchEvent 流一直开着直到 SUCCESS/FAILED（最长 timeout_seconds）
        result = call_grpc(
            ecserver_pb2.MODELING,
            payload,
            timeout_seconds,
            max_timeout_seconds=86400,
            task_id=task_id,
            client_uuid=client_uuid,
            on_event=lambda update: _handle_modeling_event(task_id, update),
        )
        # 解包终态：details 是 EDI 终态 payload（state/progress/log/error/component_*）
        details = result.get("details")
        details = details if isinstance(details, dict) else {}
        status = result.get("status") or "FAILED"
        message = result.get("message") or ""
        success = bool(result.get("success"))
        state = str(details.get("state") or "").strip().lower()

        # 成功判据：终态 SUCCESS 且 state=success（规范要求，不能只看事件状态）
        if success and state not in ("success", "ok"):
            success = False
            status = "FAILED"
            message = f"EDI 报告 state={state}：{message or '建模未成功'}"
        # 取消：run 侧会收到 FAILED + "modeling cancelled"（以 state 为主信号，
        # message 只在完全匹配时兜底，避免把 "fitting cancelled by user" 之外的说法误判）
        cancelled = state in ("cancelled", "canceled") or \
                    message.strip().lower().startswith("modeling cancelled")
        if not success and cancelled:
            status = "CANCELLED"

        # 终态写回注册表（锁内一次性落齐 status/result/finished_at，避免被读到中间态）
        with _modeling_lock:
            task = _modeling_tasks.get(task_id)
            if task is None:
                return
            task["status"] = status
            task["message"] = message
            task["success"] = success
            task["result"] = result
            task["error"] = None if success else message
            task["finished_at"] = time.time()
            progress = details.get("progress")
            if isinstance(progress, (int, float)) and not isinstance(progress, bool):
                task["progress"] = int(progress)
            if isinstance(details.get("log"), str) and details["log"]:
                # 终态日志是完整版，直接替换累积块，避免重复
                task["log_chunks"] = [details["log"]]
            if details.get("state"):
                task["state"] = details["state"]
        _logger.info("task=%s status=%s state=%s", task_id[:12], status, state or "-")
    except Exception as exc:  # noqa: BLE001 — 后台线程兜底，避免异常吞掉任务状态
        _logger.exception("task=%s mcp_exception", task_id[:12])
        with _modeling_lock:
            task = _modeling_tasks.get(task_id)
            if task is None:
                return
            task["status"] = "FAILED"
            task["message"] = str(exc)
            task["success"] = False
            task["error"] = str(exc)
            task["finished_at"] = time.time()
            task["result"] = {
                "success": False, "completed": True, "outcome_known": False,
                "task_success": None, "failure_source": "mcp",
                "task_id": task_id, "client_uuid": client_uuid,
                "status": "FAILED", "message": str(exc),
            }


# ---------------------------------------------------------------------------
# 取消（独立 channel，绕过全局串行锁）
# ---------------------------------------------------------------------------

def _cancel_via_grpc(client_uuid: str, job_id: str, timeout: float = 15.0) -> dict[str, Any]:
    """用 run 的 client_uuid 发 ``action=cancel``，返回 ``{ok, code?, message}``。

    两条实测约束：
    * 不走 call_grpc —— run 在后台持着 _EDA_LOCK，走 call_grpc 的 cancel 会排到 run 结束
      之后才发出，等于失去取消意义；
    * 只发 PerformAction，**不建第二个 FetchEvent** —— 同一个 client_uuid 只允许一个消费流，
      run 的流正开着，第二个流收不到事件，实测会卡满 30s 再报
      ``DEADLINE_EXCEEDED / Stream removed``（而取消其实已经生效）。取消结果由 run 的终态
      事件 ``FAILED / "modeling cancelled"`` 带回本地任务表，modeling_cancel 再短轮询确认。
    """
    channel = grpc.insecure_channel(EDA_GRPC_SERVER)
    stub = ecserver_pb2_grpc.ExternalCallStub(channel)
    try:
        response = stub.PerformAction(
            ecserver_pb2.Request(
                client_uuid=client_uuid,
                task_id=str(uuid.uuid4()),
                type=ecserver_pb2.MODELING,
                payload_json=json.dumps({"action": "cancel", "job_id": job_id},
                                        ensure_ascii=False),
            ),
            timeout=timeout,
        )
        if response.code != 0:
            return {"ok": False, "code": "REJECTED",
                    "message": response.message or "取消提交被 EDI 拒绝"}
        return {"ok": True, "message": response.message or "cancel accepted"}
    except grpc.RpcError as exc:
        return {"ok": False, "code": "GRPC_UNAVAILABLE",
                "message": f"{exc.code().name if exc.code() else 'UNKNOWN'}: {exc.details() or exc}"}
    finally:
        channel.close()


# ---------------------------------------------------------------------------
# MCP 工具
# ---------------------------------------------------------------------------

@mcp.tool()
def modeling_capabilities(include_parameter_schema: bool = False,
                          general_type: int | None = None) -> dict[str, Any]:
    """查询建模能力范围。返回：器件总类与子类、支持的模型类型（fitting / parametric）、各器件类型的参数 schema。

    用法："建模支持哪些器件类型"、"LNA 这类器件有哪些子类"

    建模第一步。默认**不返回** parameter_schema（原始返回 171KB，其中 schema 占 67KB，会
    把上下文塞满）；要某一类的参数结构时传 ``general_type`` + ``include_parameter_schema=True``。
    ``sub_type_map`` 给出每个子类所属总类，选 sub_type 用它，别只凭名称猜。

    Args:
        include_parameter_schema: 是否返回 parameter_schema（按总类名的属性/单位表），默认 False。
        general_type: 只看某个总类（如 29）；只影响 sub_type_map/schema 的裁剪，不影响都返回的 actions。

    Returns:
        {"success": True, "details": {"actions": [...], "model_types": ["fitting", "parametric"],
         "general_type_map": {"29": "放大器(低噪声放大器)", ...},
         "sub_type_map": {"62": {"name": "低噪声放大器", "general_type": 29}, ...},
         "sub_types_by_general": {"29": ["62", "124"]}, "category_count": 30}}
    """
    result = call_grpc(ecserver_pb2.MODELING, {"action": "capabilities"}, 60)
    details = result.get("details") if isinstance(result, dict) else None
    if not isinstance(details, dict):
        return result

    general_map = _parse_general_types(details.get("general_types"))
    sub_map = _parse_sub_types(details.get("sub_types"))
    details["general_type_map"] = general_map
    details["sub_type_map"] = sub_map

    if general_type is not None:
        try:
            wanted = int(general_type)
        except (TypeError, ValueError):
            return error_response("INVALID_PARAMETERS", "general_type 必须是整数总类 ID")
        sub_map = {k: v for k, v in sub_map.items() if v.get("general_type") == wanted}
        details["sub_type_map"] = sub_map
        details["general_type_map"] = {str(wanted): general_map.get(str(wanted), "")}
    # 反向索引 {总类 ID: [子类 ID...]}：agent 按总类挑子类时不用扫全表
    details["sub_types_by_general"] = {}
    for sid, info in sub_map.items():
        gt = info.get("general_type")
        if gt is None:
            continue
        details["sub_types_by_general"].setdefault(str(gt), []).append(sid)

    # category_count 必须在裁掉 schema 之前算：用的是全量 schema 的键数
    schema = details.get("parameter_schema")
    details["category_count"] = len(schema) if isinstance(schema, dict) else 0
    if not include_parameter_schema:
        details.pop("parameter_schema", None)
        details["parameter_schema_omitted"] = True
        details["parameter_schema_hint"] = (
            "要参数结构请再调一次 modeling_capabilities("
            "include_parameter_schema=True, general_type=<总类 ID>)；属性值填法用 modeling_get")
    elif general_type is not None and isinstance(schema, dict):
        name = general_map.get(str(int(general_type)), "")
        details["parameter_schema"] = {name: schema[name]} if name in schema else {}
    return result


@mcp.tool()
def modeling_get(general_type: int, sub_type: int, model_type: str = "fitting") -> dict[str, Any]:
    """查器件型号的建模属性信息：默认符号 UUID、参数结构（每项带名称/单位/可选单位/当前值）。

    用法："LNA（29/62）建模有哪些属性要填"、"这个型号的默认符号是啥"

    建模第二步（可选）：拿到 default_symbol_uuid 和 parameters 结构，供 modeling_run 填
    symbol_uuid / parameters。省略 symbol_uuid 时 EDI 会回落到 default_symbol_uuid。

    Args:
        general_type: 器件总类 ID（来自 modeling_capabilities，如 29=放大器）。
        sub_type: 器件子类 ID（如 62=低噪声放大器）。
        model_type: fitting 或 parametric，默认 fitting。

    Returns:
        {"success": True, "details": {"default_symbol_uuid": "...", "general_name": "...",
         "parameters": {"min_freq": {"Name": "最小工作频率", "Unit": "GHz", "Value": ""}, ...}}}
    """
    if model_type not in ("fitting", "parametric"):
        return error_response("INVALID_PARAMETERS", "model_type 必须是 fitting 或 parametric")
    return call_grpc(
        ecserver_pb2.MODELING,
        {"action": "get", "model_type": model_type,
         "general_type": general_type, "sub_type": sub_type},
        60,
    )


@mcp.tool()
def modeling_get_input_spec(general_type: int, sub_type: int) -> dict[str, Any]:
    """查建模需要哪些数据文件及约束：available_data 列出每个数据项（键/格式/是否必填/模板）。

    用法："建这个型号要准备哪些测量文件"、"S-Param 用 s2p 还是 csv"

    建模第三步：拿到 available_data（如 S-Param→.sNp、P1dB→.csv、NF→.csv）后，
    按 json_path 填 modeling_run 的 modeling_config.Datas[]。

    Args:
        general_type: 器件总类 ID。
        sub_type: 器件子类 ID。

    Returns:
        {"success": True, "details": {"available_data": [{"key": "S-Param", "file_format": "snp",
         "required_by_api": true, "json_path": "modeling_config.Datas[].S-Param", ...}],
         "constraints": [...], "engine_fields": {...}}}
    """
    return call_grpc(
        ecserver_pb2.MODELING,
        {"action": "input_spec", "general_type": general_type, "sub_type": sub_type},
        60,
    )


@mcp.tool()
def modeling_run(
        model_type: str,
        library_path: str,
        name: str,
        version: str,
        general_type: int,
        sub_type: int,
        modeling_config: dict[str, Any] | None = None,
        symbol_uuid: str = "",
        parameters: dict[str, Any] | None = None,
        snp_networks: list[dict[str, Any]] | None = None,
        timeout_seconds: int = 3600,
        project_name: str = "",
) -> dict[str, Any]:
    """提交建模任务（异步），立即返回 task_id，用 modeling_status 查进度、modeling_cancel 取消。

    用法："把这些测量数据拟合成 LNA 模型"、"建模，超时 1 小时"

    防抖（30s 窗口）：同一请求（model_type/library_path/name/version/general_type/sub_type/
    modeling_config/symbol_uuid/parameters/snp_networks 全一致）在「排队/运行中」时一律复用原
    task_id；「已成功」的只在提交后 30s 内复用（挡超时重发与连点），超过 30s 再提按新任务处理。
    命中防抖时返回 deduplicated=true，不会跑第二次拟合。已 FAILED / CANCELLED 的允许重新提交。

    建模第四步：把 modeling_get 拿到的 symbol_uuid/parameters、modeling_get_input_spec 要求的
    modeling_config（Type/Algorithm/Datas[]，Datas 每项带 S-Param/P1dB/NF 等文件绝对路径）填进来。
    成功后 modeling_status 返回 component_path / component_uuid / model_json 和拟合误差 `fitness_error`。

    Args:
        model_type: fitting（拟合，必须给 modeling_config）或 parametric；按 modeling_get 的结果填。
        library_path: 目标模型库的绝对目录（必须已存在，如 .../libraries/local/Example.V.1.0.lib）。
        name: 模型名（字母开头，只含字母/数字/下划线；不能与库中同名同版本重复）。
        version: 版本号，如 "1.0.0"。
        general_type: 器件总类 ID。
        sub_type: 器件子类 ID（必须属于该总类）。
        modeling_config: 拟合配置，形如 {"Type": "nonlinear", "Algorithm": {"name": "IAPEO",
            "pop-size": 5, "max-iter": 10, "num-process": 1}, "Datas": [{"ID": "product0",
            "productName": "批次1", "S-Param": ["C:/.../x.s2p"], "P1dB": ["C:/.../x.csv"],
            "NF": ["C:/.../x.csv"], "Temp": [25], "Bits": [], "Power": []}]}。
            fitting 必填；参数化/理想件可省略。
        symbol_uuid: 图标 UUID，省略时 EDI 用 default_symbol_uuid。
        parameters: 模型属性值，形如 {"min_freq": {"Value": "1", "Unit": "GHz"}, ...}。
        snp_networks: 仅参数化支持的可选 SNP 子网络列表。
        timeout_seconds: 建模最长秒数（1-86400），默认 3600。
        project_name: 可选的工程名（可以为空）。

    Returns:
        {"success": True, "task_id": "abc123...", "status": "QUEUED", "hint": "poll",
         "deduplicated": False}
        命中防抖时：{"success": True, "deduplicated": True, "task_id": "<原 task_id>",
                    "status": "RUNNING", "hint": "poll"}

    示例（官方案例数据，1 批次 3 温度 LNA 拟合）：

        modeling_run(
            model_type="fitting",
            library_path="D:/EDI/data/EDI-Workspace/data/libraries/local/Example.V.1.0.lib",
            name="LNA_Fit_1", version="1.0.0", general_type=29, sub_type=62,
            parameters={"min_freq": {"Value": "0.5", "Unit": "GHz"},
                        "max_freq": {"Value": "18", "Unit": "GHz"}},
            modeling_config={
                "Type": "nonlinear",
                "Algorithm": {"name": "IAPEO", "pop-size": 5, "max-iter": 10, "num-process": 1},
                "Datas": [{"ID": "ID01", "productName": "批次1",
                           "S-Param": ["D:/.../ID01_Temp25.s2p"],
                           "P1dB": ["D:/.../ID01_Temp25_P1dB.csv"],
                           "NF": ["D:/.../ID01_Temp25_NF.csv"],
                           "Temp": [25], "Bits": [], "Power": []}]})
    """
    # ── 入参校验：全部在提交前拦截，避免把非法请求丢进后台线程后才失败 ──
    if model_type not in ("fitting", "parametric"):
        return error_response("INVALID_PARAMETERS", "model_type 必须是 fitting 或 parametric")
    if timeout_seconds < 1 or timeout_seconds > 86400:
        return error_response("INVALID_PARAMETERS", "timeout_seconds 必须在 1-86400 之间")
    if model_type == "fitting" and (not isinstance(modeling_config, dict) or not modeling_config):
        return error_response("INVALID_PARAMETERS", "fitting 必须提供非空 modeling_config")
    if modeling_config is not None and not isinstance(modeling_config, dict):
        return error_response("INVALID_PARAMETERS", "modeling_config 必须是 JSON 对象")
    name, err = require_nonempty(name, label="name")
    if err:
        return err
    if not _NAME_RE.match(name):
        return error_response("INVALID_PARAMETERS",
                              "name 必须字母开头，只含字母/数字/下划线（如 LNA_Fit_1）")
    library_path, err = require_nonempty(library_path, label="library_path")
    if err:
        return err
    # isinstance(value, bool) 单独排除：Python 里 bool 是 int 子类，True 会通过 isinstance(int)
    for label, value in (("general_type", general_type), ("sub_type", sub_type)):
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            return error_response("INVALID_PARAMETERS", f"{label} 必须是正整数 ID")

    # task_id 是 EDI 侧 job_id，client_uuid 是 job 登记隔离键；都是随机 UUID
    task_id = str(uuid.uuid4())
    client_uuid = str(uuid.uuid4())

    payload: dict[str, Any] = {
        "action": "run",
        "model_type": model_type,
        "library_path": library_path,
        "name": name,
        "version": version,
        "general_type": general_type,
        "sub_type": sub_type,
        "timeout_seconds": timeout_seconds,
    }
    # 可选字段只有非空才进 payload：不把显式空值/空对象传给 EDI（服务端按缺省处理，传空可能被拒）
    if project_name:
        payload["project_name"] = project_name
    if modeling_config:
        payload["modeling_config"] = modeling_config
    if symbol_uuid:
        payload["symbol_uuid"] = symbol_uuid
    if parameters:
        payload["parameters"] = parameters
    if snp_networks:
        payload["snp_networks"] = snp_networks

    # 防抖：同一器件 + 同一数据 + 同一库/名字 = 同一个任务。在跑或已成功时直接复用，
    # 不再往 EDI 提第二次（客户端超时重发、agent 连点两下都只会得到一个任务 / 一个模型）。
    fingerprint = _run_fingerprint(payload)

    with _modeling_lock:
        _prune_tasks_locked()
        duplicate = _find_duplicate_locked(fingerprint)
        if duplicate is not None:
            _logger.info("task=%s dedupe hit %s status=%s", task_id[:12],
                         duplicate["task_id"][:12], duplicate.get("status"))
            return _dedupe_response(duplicate)
        pending = sum(1 for t in _modeling_tasks.values()
                      if t.get("status") in ("QUEUED", "ACCEPTED", "RUNNING"))
        if pending >= _MAX_PENDING:
            return error_response(
                "MODELING_QUEUE_FULL",
                f"当前已有 {pending} 个建模任务在进行或排队，请稍后重试",
                retryable=True,
            )
        _modeling_tasks[task_id] = {
            "task_id": task_id,
            "client_uuid": client_uuid,
            "operation": "modeling_run",
            "fingerprint": fingerprint,
            "name": name,
            "library_path": library_path,
            "model_type": model_type,
            "general_type": general_type,
            "sub_type": sub_type,
            "status": "QUEUED",
            "message": "等待执行",
            "success": None,
            "progress": 0,
            "state": "",
            "log_chunks": [],
            "result": None,
            "error": None,
            "created_at": time.time(),
            "started_at": None,
            "finished_at": None,
        }

    _remember_job(task_id, client_uuid, name=name, library_path=library_path,
                  general_type=general_type, sub_type=sub_type)

    _MODELING_EXECUTOR.submit(
        _run_modeling_task, task_id, client_uuid, payload, timeout_seconds)
    _logger.info("task=%s status=QUEUED name=%s type=%d/%d", task_id[:12], name, general_type, sub_type)
    return submitted_response(task_id, client_uuid=client_uuid, message="建模任务已创建",
                              deduplicated=False)


def _dedupe_response(task: dict[str, Any]) -> dict[str, Any]:
    """同请求命中已有任务时的返回体（不新建任务、不重复提交）。"""
    status = str(task.get("status") or "")
    running = status in _IN_FLIGHT_STATUSES
    created = task.get("created_at") or 0.0
    age = max(0.0, time.time() - created)
    return {
        "success": True,
        "deduplicated": True,
        "task_id": task["task_id"],
        "client_uuid": task.get("client_uuid", ""),
        "status": status,
        "message": (f"已存在同一建模请求（{status}，{age:.0f}s 前提交），未重复提交；复用该 task_id"
                    if running else
                    f"同一建模请求 {age:.0f}s 前已完成（{status}），未重复提交"
                    f"（防抖窗口 {_DEDUPE_WINDOW_SECONDS:.0f}s）；结果用 modeling_status 取"),
        "hint": "poll" if running else "ok",
        "dedupe_window_seconds": _DEDUPE_WINDOW_SECONDS,
        "original_created_at": created,
    }


def _status_body(task: dict[str, Any]) -> dict[str, Any]:
    """把本地任务快照整形为 modeling_status 的返回体（进度/日志/产物/链接）。"""
    completed = _task_completed(task)
    result = task.get("result") if isinstance(task.get("result"), dict) else {}
    details = result.get("details") if isinstance(result.get("details"), dict) else {}

    # success 语义：运行中恒 True（乐观，与 simulation 的异步查询一致）；终态取 task.success
    resp: dict[str, Any] = {
        "success": bool(task.get("success")) if completed else True,
        "completed": completed,
        "task_id": task["task_id"],
        "status": task["status"],
        "message": task.get("message", ""),
        "name": task.get("name", ""),
        "model_type": task.get("model_type", ""),
        "progress": task.get("progress"),
        "created_at": task.get("created_at"),
        "started_at": task.get("started_at"),
        "finished_at": task.get("finished_at"),
        "source": "local",
    }
    # 日志：终态用 details 里的完整版（run 侧已替换累积块），运行中用累积块的拼接
    log_text = details.get("log") if isinstance(details.get("log"), str) else _task_log(task)
    resp["log_tail"] = _log_tail(log_text)
    if task.get("state"):
        resp["state"] = task["state"]

    # 终态才带产物（component_*/model_json）与拟合误差、文件链接；运行中这些字段不存在
    if completed and details:
        for key in ("component_path", "component_uuid", "model_json"):
            if details.get(key):
                resp[key] = details[key]
        if details.get("state"):
            resp["state"] = details["state"]
        error = details.get("error")
        if isinstance(error, (int, float)) and not isinstance(error, bool):
            resp["fitness_error"] = error
        resp["links"] = {}
        for key in ("component_path", "model_json"):
            path = resp.get(key)
            if not path:
                continue
            link = build_file_link(path, label=path.rsplit("/", 1)[-1] or key)
            resp["links"][key] = {"path": path, "markdown_link": link["markdown_link"],
                                  "file_uri": link["file_uri"]}
        if resp["status"] == "CANCELLED":
            resp["hint"] = "cancelled"
        elif resp["status"] == "FAILED":
            resp["hint"] = "task_failed"
    return resp


def _remote_status(task_id: str, client_uuid: str, wait_seconds: int) -> dict[str, Any]:
    """用落盘索引里的 client_uuid 去 EDI 查 ``action=status``（服务重启后接回 job）。

    必须带原 uuid：实测换新 uuid 查同一个 job，无论它还在跑还是已完成，EDI 一律回
    ``modeling job not found``。
    """
    # status 是短查询：至少给 5s（避免太激进），最多 15s（再久就该回 MODELING_BUSY）
    timeout = int(min(max(5, wait_seconds or 0), 15))
    result = call_grpc(
        ecserver_pb2.MODELING, {"action": "status", "job_id": task_id},
        timeout, max_timeout_seconds=15, client_uuid=client_uuid,
    )
    details = result.get("details") if isinstance(result.get("details"), dict) else {}
    if not result.get("success"):
        if result.get("status") == "QUEUE_TIMEOUT":
            return error_response(
                "MODELING_BUSY",
                "EDA 执行槽被其它任务占着，暂时查不了 EDI 侧的 job 状态",
                task_id=task_id, retryable=True)
        return error_response(
            "TASK_NOT_FOUND",
            "本地无此建模任务，EDI 也查不到该 job_id（可能已结束被清理、或 id 有误）",
            task_id=task_id, edi_status=result.get("status"),
            edi_message=result.get("message"),
        )
    state = str(details.get("state") or "").strip().lower()
    # EDI 的 state 是 success / running / failed / cancelled，本地任务用 SUCCEEDED/FAILED/...，
    # 这里统一成同一套 status 词，避免同一个任务在两条路径上给出不同状态名
    status_text = _STATE_TO_STATUS.get(state, state.upper() or "UNKNOWN")
    completed = status_text in ("SUCCEEDED", "FAILED", "CANCELLED")
    if status_text == "SUCCEEDED":
        hint = "ok"
    elif completed:
        hint = "task_failed" if status_text == "FAILED" else "cancelled"
    else:
        hint = "poll"
    resp: dict[str, Any] = {
        "success": status_text in ("SUCCEEDED", "RUNNING", "UNKNOWN"),
        "completed": completed,
        "task_id": task_id,
        "status": status_text,
        "message": result.get("message", ""),
        "source": "edi",
        "hint": hint,
        "state": details.get("state", ""),
        "progress": details.get("progress"),
        "log_tail": _log_tail(details.get("log") if isinstance(details.get("log"), str) else ""),
    }
    for key in ("component_path", "component_uuid", "model_json"):
        if details.get(key):
            resp[key] = details[key]
    error = details.get("error")
    if isinstance(error, (int, float)) and not isinstance(error, bool):
        resp["fitness_error"] = error
    return resp


@mcp.tool()
def modeling_status(task_id: str, wait_seconds: int = 0) -> dict[str, Any]:
    """查建模进度和结果。运行中返回 progress/log_tail，完成后返回 component_path / component_uuid / model_json / fitness_error。

    用法："建模跑到哪了"、"建模成功了吗"、"上一小时的拟合误差是多少"

    进度来自 EDI 中间事件（``progress`` 百分比 + ``#progress`` / ``#fitness`` 日志），
    拟合默认能跑 1 小时，进度卡住不动就是可疑。本地任务表在内存里、服务重启即丢；丢了会用
    落盘索引里的 client_uuid 去 EDI 接回（``source: "edi+disk"``，能拿到运行中进度或已完成
    的最终结果）——索引里也没有的 task_id 直接 ``TASK_NOT_FOUND``，不会拿新 uuid 白问一趟。

    Args:
        task_id: modeling_run 返回的 task_id（也是 EDI 侧的 job_id）。
        wait_seconds: 阻塞等待上限（秒），默认 0 = 立即返回；clamp 到 [0, 120]。

    Returns:
        {"success": true, "completed": false, "status": "RUNNING", "progress": 35,
         "log_tail": "#progress 35.0\\n#fitness 0.12", ...}
        {"success": true, "completed": true, "status": "SUCCEEDED",
         "component_uuid": "...", "component_path": "...", "model_json": "...",
         "fitness_error": 0.119376, "state": "success",
         "links": {"model_json": {"path": "...", "markdown_link": "[...](...)"}}}
        {"success": false, "completed": true, "status": "FAILED", "message": "...", "log_tail": "..."}
    """
    task_id, err = require_nonempty(task_id, label="task_id")
    if err:
        return err
    # 可选阻塞等待：wait_seconds>0 时短轮询本地任务表直到终态/超时（内部 clamp 到 [0,120]）
    bounded_wait(task_id, wait_seconds, _get_snapshot,
                 is_done=lambda s: s is None or _task_completed(s))
    task = _get_snapshot(task_id)
    if task is None:   # 本地内存没有 → 可能服务重启过，落盘索引里找 client_uuid 去 EDI 接回
        entry = _load_job_index().get(task_id)
        client_uuid = (entry or {}).get("client_uuid")
        if not client_uuid:
            return error_response(
                "TASK_NOT_FOUND",
                "建模任务不存在（本地任务表在内存里，重启即丢；落盘索引里也没有这个 task_id）",
                task_id=task_id)
        result = _remote_status(task_id, client_uuid, wait_seconds)
        if isinstance(result, dict) and result.get("success") and "source" in result:
            result["source"] = "edi+disk"
            result["recovered_from"] = "job_index"
        return result
    return _status_body(task)


@mcp.tool()
def modeling_list_tasks(status: str = "") -> dict[str, Any]:
    """列出当前进程内的建模任务。可按状态过滤；返回状态、进度、模型名。注意：任务列表仅存于内存，服务重启即清空。

    用法："现在有几个建模任务在跑"、"列出失败的建模任务"

    Args:
        status: 按状态过滤，为空返回全部。可选 QUEUED / ACCEPTED / RUNNING / SUCCEEDED /
               FAILED / CANCELLED / TIMEOUT / REJECTED 等。

    Returns:
        {"success": True, "total": 1, "tasks": [{"task_id": "...", "status": "RUNNING",
         "progress": 35, "name": "LNA_Fit_1", "general_type": 29, "sub_type": 62, ...}]}
    """
    status_filter = (status or "").strip().upper()
    if status_filter and status_filter not in _VALID_TASK_STATUSES:
        return error_response("INVALID_STATUS", f"无效状态: {status}，可选: {sorted(_VALID_TASK_STATUSES)}")
    with _modeling_lock:
        _prune_tasks_locked()
        tasks = []
        for task in _modeling_tasks.values():
            st = task.get("status", "UNKNOWN")
            if status_filter and st.upper() != status_filter:
                continue
            tasks.append({
                "task_id": task["task_id"],
                "status": st,
                "progress": task.get("progress"),
                "name": task.get("name", ""),
                "model_type": task.get("model_type", ""),
                "general_type": task.get("general_type"),
                "sub_type": task.get("sub_type"),
                "library_path": task.get("library_path", ""),
                "message": task.get("message", ""),
                "created_at": task.get("created_at"),
                "started_at": task.get("started_at"),
                "finished_at": task.get("finished_at"),
                "error": task.get("error"),
            })
    tasks.sort(key=lambda t: t.get("created_at") or 0, reverse=True)
    return {"success": True, "total": len(tasks), "tasks": tasks}


@mcp.tool()
def modeling_cancel(task_id: str) -> dict[str, Any]:
    """取消一个建模任务。需使用发起 modeling_run 时的 client_uuid 发起请求。

    用法："把刚才那个建模停掉"

    三条约定：① EDI 的 job 登记按 client_uuid 隔离，用新 uuid 发 cancel 会被判
    ``modeling job not found`` 且任务照跑，所以这里复用任务记录里的 client_uuid；
    ② 取消本身走独立 channel，绕过全局串行锁（否则 run 持锁期间 cancel 排不进去）；
    ③ 重复取消是幂等的：任务已 CANCELLED 直接回同一终态（deduplicated=true）；取消请求刚
    下发（30s 窗口内、终态未回）不重复下发，超过 30s 仍在跑才允许再发一次；只有对
    「已成功/已失败」的任务取消才回 TASK_ALREADY_FINISHED。
    取消成功后 run 侧会收到 FAILED + "modeling cancelled"，本地状态转为 CANCELLED。

    Args:
        task_id: modeling_run 返回的 task_id（即 EDI 侧的 job_id）。

    Returns:
        {"success": True, "completed": True, "status": "CANCELLED", "message": "已取消（EDI 侧 modeling cancelled）"}
        或 {"success": True, "completed": False, "status": "CANCEL_REQUESTED", "hint": "poll"}
        （已提交但 5s 内还没收到终态，用 modeling_status 继续跟）
    """
    task_id, err = require_nonempty(task_id, label="task_id")
    if err:
        return err

    # 判断 + 占位必须在同一个锁里完成：否则两个并发 cancel 都会看到"还没发过"、各发一次
    # （实测 100% 会发两次）；占位又必须放在发送**之前**，发送失败再回滚——否则一次网络
    # 失败之后 30s 内的重试都会被误判成"已在途"，把可恢复错误变成不可恢复。
    with _modeling_lock:
        task = _modeling_tasks.get(task_id)
        if task is None:
            return error_response(
                "TASK_NOT_FOUND",
                "建模任务不存在、已过期或服务已重启（取消需要本地任务记录里的 client_uuid）",
                task_id=task_id)
        client_uuid = task.get("client_uuid", "")
        current_status = str(task.get("status") or "")
        # 防抖 ①：已经取消了 —— 重复取消直接返回同一个终态，不再下发
        if current_status == "CANCELLED":
            return {
                "success": True,
                "completed": True,
                "deduplicated": True,
                "task_id": task_id,
                "status": "CANCELLED",
                "message": "任务已是 CANCELLED（重复取消，未重复下发）",
                "hint": "done",
            }
        if _task_completed(task):
            return error_response(
                "TASK_ALREADY_FINISHED",
                f"任务已结束（{current_status}），取消未生效；结果用 modeling_status 取",
                task_id=task_id, status=current_status)
        # 防抖 ②：取消刚下发过、终态还没回来 —— 窗口内不再发第二次
        requested_at = task.get("cancel_requested_at")
        if requested_at and (time.time() - requested_at) <= _DEDUPE_WINDOW_SECONDS:
            return {
                "success": True,
                "completed": False,
                "deduplicated": True,
                "task_id": task_id,
                "status": "CANCEL_REQUESTED",
                "message": (f"取消请求 {(time.time() - requested_at):.0f}s 前已下发"
                            f"（防抖窗口 {_DEDUPE_WINDOW_SECONDS:.0f}s 内，未重复下发）；"
                            f"终态以 modeling_status 为准"),
                "hint": "poll",
                "dedupe_window_seconds": _DEDUPE_WINDOW_SECONDS,
            }
        previous_requested_at = requested_at
        task["cancel_requested_at"] = time.time()  # 占位：这次取消由我下发

    # 真正发取消（独立 channel、绕过 _EDA_LOCK，否则 run 持锁期间 cancel 排不进去）
    outcome = _cancel_via_grpc(client_uuid, task_id)
    if not outcome.get("ok"):   # EDI 拒绝/不可达：回滚占位，让 30s 窗口内的重试还能再发
        with _modeling_lock:
            current = _modeling_tasks.get(task_id)
            if current is not None:
                current["cancel_requested_at"] = previous_requested_at  # 回滚占位，允许重试
        return error_response(
            "MODELING_CANCEL_FAILED",
            f"取消失败：{outcome.get('message', '未知原因')}",
            task_id=task_id, edi_code=outcome.get("code"))

    # 取消结果由 run 的终态事件带回（同一 client_uuid 只有一个 FetchEvent 消费流），
    # 这里短轮询本地任务表把"已取消 / 取消晚了一步"直接说清楚，别让调用方对着 poll 猜。
    deadline = time.monotonic() + _CANCEL_CONFIRM_SECONDS
    while time.monotonic() < deadline:
        snapshot = _get_snapshot(task_id)
        if snapshot is None:
            break
        if snapshot.get("status") == "CANCELLED":
            return {
                "success": True,
                "completed": True,
                "deduplicated": False,  # 这次是真下发；统一每个返回路径都带该键
                "task_id": task_id,
                "status": "CANCELLED",
                "message": "已取消（EDI 侧 modeling cancelled）",
                "hint": "done",
            }
        if _task_completed(snapshot):
            return error_response(
                "MODELING_CANCEL_TOO_LATE",
                f"取消提交时任务已结束（{snapshot.get('status')}），取消未生效",
                task_id=task_id, status=snapshot.get("status"))
        time.sleep(0.2)
    return {
        "success": True,
        "completed": False,
        "deduplicated": False,
        "task_id": task_id,
        "status": "CANCEL_REQUESTED",
        "message": f"取消已提交（EDI：{outcome.get('message', 'accepted')}），{_CANCEL_CONFIRM_SECONDS:.0f}s 内未见终态",
        "hint": "poll",
        "note": "取消结果由 run 的终态事件带回，用 modeling_status 继续跟",
    }
