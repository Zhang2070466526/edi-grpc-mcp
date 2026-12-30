"""CST 结果导出工具 —— 导出 S 参数（无会话）与远场方向图（需会话，自动判断求解）。

两件事都交给 CST 自带解释器的独立进程执行（CST 官方 cst 库只支持 Python 3.6~3.9，
本服务跑 3.12 → 同进程 import 必失败，详见 servers/cst/cst_worker.py 头部说明）。
本模块只负责：参数校验 → 投递作业 → 把结果包成统一信封。
"""

from __future__ import annotations

import os
from typing import Any

from servers import mcp
from servers.cst.cst_api import (
    cst_busy_response,
    cst_cancel_active,
    cst_runner,
    classify_cst_error,
    non_ascii_model_path_response,
    query_task,
    run_cst_job,
)
from servers.tasks.task_runner import QueueBusyError
from servers.common.utils import (
    bounded_wait,
    build_artifact,
    build_file_link,
    error_response,
    prune_empty_default_dirs,
    queue_full_response,
    require_file,
    result_subdir,
    submitted_response,
)


# 远场导出的超时看门狗：导出本身 438ms 级，自动求解也就几分钟（实测小模型 164–197 s）。
# 若沿用全局 2h，真卡死会把单会话堵到 2h。这里给 15 分钟上限，作为
# 「已求解但结果树里没有远场结果」前置拦截之外的兜底。
_FARFIELD_JOB_TIMEOUT_SECONDS = 900


def _probe_model_state(model_path: str) -> dict[str, Any] | None:
    """无会话探测模型状态（solved / monitors）；探测失败返回 None，不阻断导出。"""
    try:
        return cst_runner.run_sync(
            run_cst_job, "info", timeout=120, model_path=model_path,
            metadata={"op": "info", "model_path": model_path},
            require_idle=True, kill=cst_cancel_active,
        )
    except Exception:  # noqa: BLE001 — 前置探测只是优化，失败就退回原路径
        return None


class CstResultExporter:
    """CST 结果导出器 —— S 参数（无会话）与远场方向图（需会话，自动判断求解）。"""

    def export_snp(self, model_path: str, output_dir: str, port_count: int | None,
                   ref_z: float = 50.0) -> str:
        """读取求解后的 .cst，导出 S 参数为 Touchstone .sNp，返回文件路径。"""
        return run_cst_job(
            "export_snp",
            model_path=os.path.abspath(str(model_path)),
            output_dir=output_dir,
            port_count=port_count,
            ref_z=ref_z,
        )

    def export_farfield(self, model_path: str, output_dir: str) -> list[str]:
        """导出远场方向图，自动判断是否已求解，返回 txt 路径列表。

        流程：无会话检测结果树 → 无远场结果则先 run_solver + save → execute_vba 导出。
        """
        return run_cst_job(
            "export_farfield",
            model_path=os.path.abspath(str(model_path)),
            output_dir=output_dir,
            timeout=_FARFIELD_JOB_TIMEOUT_SECONDS,
        )


_result_exporter = CstResultExporter()


def snp_meta(path: str) -> dict:
    """从导出的 sNp 读元信息：格式 / 端口数 / 点数 / 频段 / 频率单位。

    Touchstone 的格式关键字在 `#` 行（如 `# GHz S MA R 50.0`）：RI=实部/虚部、
    MA=幅度/角度、DB=dB/角度。CST 默认导 MA —— 消费方按 RI 解读会把 |S11|=0.98、
    ∠=-78.7° 当实部/虚部算成「S11=37.92 dB」这种荒谬值，所以这些字段必须回给调用方。
    解析失败只返回 None 字段，不影响导出本身。
    """
    meta = {
        "snp_format": None,
        "snp_ports": None,
        "snp_points": None,
        "snp_freq_range": None,
        "snp_freq_unit": None,
    }
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return meta
    columns = 0
    freqs = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("!"):
            continue
        if stripped.startswith("#"):
            tokens = stripped[1:].split()
            upper = [t.upper() for t in tokens]
            if tokens:
                meta["snp_freq_unit"] = tokens[0]
            for fmt in ("RI", "MA", "DB"):
                if fmt in upper:
                    meta["snp_format"] = fmt
                    break
            continue
        parts = stripped.split()
        if not columns:
            columns = len(parts)
        try:
            freqs.append(float(parts[0]))
        except ValueError:
            continue
    meta["snp_points"] = len(freqs) or None
    if columns >= 3:
        # 每个 S(i,j) 占 2 列，N 端口共 N² 个 ⇒ 列数 = 1 + 2·N²
        ports = round(((columns - 1) / 2) ** 0.5)
        meta["snp_ports"] = ports if ports >= 1 and 1 + 2 * ports * ports == columns else None
    if freqs:
        meta["snp_freq_range"] = [min(freqs), max(freqs)]
    return meta


@mcp.tool()
@prune_empty_default_dirs
def cst_export_snp(
    model_path: str,
    output_dir: str = "",
    port_count: int | None = None,
    ref_z: float = 50.0,
) -> dict[str, Any]:
    """同步导出 CST 的 S 参数为 .sNp（阻塞等完成后返回文件路径）。

    用法："把这个 CST 模型的 S 参数导出来"

    直接读取求解后的结果文件，不需要打开会话。导出后可通过文件路径
    查看或进一步处理。

    注意：归档（未解包）的 .cst 读不了结果树，需先用 cst_open_project 解包。

    本工具走同步串行队列：CST 正忙（有求解/导出在跑或排队）时立即返回 CST_BUSY，不排队。
    三族导出口径已统一为同步（异步版 cst_export_snp_async 已移除）：求解还在跑就先等
    cst_solve_query 到求解完，再导出。

    Args:
        model_path: .cst 模型文件绝对路径（需已求解，存在 S 参数结果）。
        output_dir: 导出目录；空则落到默认产物目录（<result_dir>/cst_export_snp_<时间戳>/）。
        port_count: 端口数（None 则自动从结果推断）。
        ref_z: 端口参考阻抗 Ω，写入 Touchstone 文件头 R 行；模型端口非 50Ω 时传对应值，默认 50。

    Returns:
        {"success": True, "snp_path": "C:/.../xxx.s2p",
         "snp_format": "MA", "snp_ports": 2, "snp_points": 201,
         "snp_freq_range": [2.2, 2.7], "snp_freq_unit": "GHz",
         "artifacts": [...], "download_url": "...", "markdown_link": "...",
         "message": "S 参数已导出（MA 格式：幅度/角度，不是实部/虚部）"}

        snp_* 五个字段从导出的文件头/数据直接解析：snp_format 为 RI（实部/虚部）/
        MA（幅度/角度）/ DB（dB/角度）—— CST 默认导 MA，按 RI 解读会得出荒谬数值。

    产物与其余产物类工具口径一致：artifacts 里带一条 snp 条目，同时附
    build_file_link 的 file_uri / download_url / markdown_link（远程可直接下载）。

    结果树里的 S 参数不完整（多为只激励了部分端口）返回 S_MATRIX_INCOMPLETE；
    工程由更高版本 CST 创建时返回 CST_VERSION_MISMATCH —— 两者都不是导出功能故障。
    路径含中文等非 ASCII 字符时直接返回 NON_ASCII_PATH（CST 库按 ANSI 路径查文件）。
    """
    resolved, err = require_file(model_path, (".cst",))
    if err:
        return err
    err = non_ascii_model_path_response(resolved, "S 参数导出")
    if err:
        return err
    if not output_dir:
        output_dir = result_subdir("cst_export_snp")
    # 走 cst_runner 串行执行：与求解/远场导出的会话互斥，避免无会话读结果时
    # 与正在求解的会话并发（读到半写结果或 CST 单实例冲突）
    try:
        snp_path = cst_runner.run_sync(
            _result_exporter.export_snp, resolved, output_dir, port_count, ref_z,
            metadata={"op": "export_snp", "model_path": resolved}, timeout=900,
            require_idle=True, kill=cst_cancel_active,
        )
    except QueueBusyError:
        return cst_busy_response("S 参数导出")
    except Exception as exc:
        return error_response(classify_cst_error(str(exc)) or "CST_EXPORT_FAILED", str(exc))
    meta = snp_meta(snp_path)
    message = "S 参数已导出"
    if meta["snp_format"]:
        message += "（%s 格式%s）" % (
            meta["snp_format"],
            "：幅度/角度，不是实部/虚部" if meta["snp_format"] == "MA" else "",
        )
    return {
        "success": True,
        "snp_path": snp_path,
        **meta,
        "artifacts": [build_artifact("snp", snp_path, "cst_export_snp")],
        "message": message,
        **build_file_link(snp_path, "打开 S 参数文件"),
    }


@mcp.tool()
@prune_empty_default_dirs
def cst_export_farfield(model_path: str, output_dir: str = "") -> dict[str, Any]:
    """异步导出 CST 模型的远场方向图为 ASCII .txt（自动判断是否已求解）：立即返回 task_id，用 cst_export_farfield_query 查进度和结果。

    用法："把这个模型的远场方向图导出来"

    先无会话检测模型是否已求解：已有远场结果则直接导出；否则先 run_solver
    求解再导出。求解可能耗时数分钟，任务在后台串行执行，通过
    cst_export_farfield_query 查询进度和结果。

    注意：查询返回 farfield_txts=[] 表示模型里没有远场结果（多为未配 farfield
    监视器），不是导出失败；任务会带着 `solved_now` 一起回报，能区分「本次求解后仍导不出来」
    与「本次没求解、模型本来就没有」。归档模型需先用 cst_open_project 解包。

    Args:
        model_path: .cst 模型文件绝对路径（模型需配置 farfield 监视器）。
        output_dir: 导出目录；空则落到默认产物目录（<result_dir>/cst_export_farfield_<时间戳>/）。

    Returns:
        {"success": True, "task_id": "cst-a1b2...", "status": "QUEUED"}

    两条前置拦截：路径含中文 → NON_ASCII_PATH；模型**已求解但结果树里没有远场结果**
    （monitors 为空，通常意味着没配 farfield 监视器）→ NO_FARFIELD_MONITOR，不提交任务 ——
    否则会白跑一次 run_solver（实测 197 s 级）并在这段时间占满 CST 单会话。
    未求解的模型不受第二条限制（求解后可能产生远场结果）。

    未求解的模型仍会先求解再导出（这是本工具的设计语义）；如果求解完发现根本没有远场结果，
    `cst_export_farfield_query` 会回 `solved_now=True` + `need_farfield_monitor=True`，
    message 明确写「已先求解（N s）后发现不能导出远场方向图」（原因按「通常意味着…也可能是…」
    陈述，不做绝对判断），不再只给一个空列表。
    """
    resolved, err = require_file(model_path, (".cst",))
    if err:
        return err
    err = non_ascii_model_path_response(resolved, "远场导出")
    if err:
        return err
    state = _probe_model_state(resolved)
    if state and state.get("solved") and not state.get("monitors"):
        return error_response(
            "NO_FARFIELD_MONITOR",
            "模型已求解，但结果树里没有任何远场结果（monitors 为空）——通常意味着没配 farfield "
            "监视器（也可能是监视器未生效或结果未被收录），再跑一次 solver 也导不出来，故未提交任务",
            hint="先在 CST 里确认/补上 farfield 监视器并求解后再导出；"
                 "只想确认有无远场结果可用 cst_get_model_info / cst_list_results",
            model_path=resolved,
            result_items=(state.get("result_items") or [])[:8],
        )
    if not output_dir:
        output_dir = result_subdir("cst_export_farfield")
    task_id = cst_runner.submit(
        _result_exporter.export_farfield, resolved, output_dir,
        metadata={"op": "export_farfield", "model_path": resolved},
    )
    if task_id is None:
        return queue_full_response("CST_QUEUE_FULL", message="当前已有 CST 任务在进行，请稍后重试")
    return submitted_response(task_id, message="远场导出任务已提交")


@mcp.tool()
def cst_export_farfield_query(task_id: str, wait_seconds: int = 0) -> dict[str, Any]:
    """查询远场导出任务：返回进度，完成时附带 farfield_txts + artifacts 与可点链接。

    一次调用同时拿到进度和结果，无需先查 status 再取 result。

    完成且导出了文件时，返回里还有 artifacts（逐文件一条）与 build_file_link 的
    file_uri / download_url / markdown_link（远程可直接下载第一个 txt）。

    完成时会一并回 `solved_now` / `solve_seconds` / `note`：任务自己会「没有远场结果就先求解
    再导出」，所以空结果必须说清是「本次求解后仍导不出来」还是「本次没求解、模型本来就没有」。

    Args:
        task_id: cst_export_farfield 返回的 task_id。
        wait_seconds: 阻塞等待上限（秒），默认 0 = 立即返回；会被 clamp 到 [0, 120]。
            短任务（导出）可以一次拿到终态。
    """
    bounded_wait(task_id, wait_seconds, cst_runner.snapshot)
    result = query_task(
        task_id, cst_runner.snapshot(task_id),
        not_found_msg="CST 远场导出任务不存在、已过期或服务已重启",
        running_msg="导出进行中",
        success_key="farfield_txts",
        success_msg="远场方向图已导出",
        fail_code="CST_EXPORT_FARFIELD_FAILED",
        fail_msg="导出失败",
    )
    # 空列表不是「已导出」。solved_now 区分两种空：本次求解后仍没远场（归因没配监视器）
    # vs 本来就有远场、跳过求解但导出没产出新文件（归因导出本身，不是监视器）。
    txts = result.get("farfield_txts")
    if result.get("completed") and txts == []:
        if result.get("solved_now"):
            result["need_farfield_monitor"] = True
            result["message"] = (
                "已先求解（%s s）后发现不能导出远场方向图：求解结束后的结果树里仍没有远场结果。"
                "通常意味着模型没配 farfield 监视器，也可能是监视器未生效或结果未被结果树收录；"
                "建议先在 CST 里确认监视器配置并求解后再导出"
                % result.get("solve_seconds")
            )
        else:
            result["message"] = (
                "模型已有远场结果（本次未触发求解），但导出未产生新文件"
                "（可能导出静默失败或输出目录里已有同名文件），未导出任何文件"
            )
    elif result.get("completed") and txts and result.get("solved_now"):
        result["message"] = "已先求解（%s s）后导出远场方向图：%d 个文件" % (
            result.get("solve_seconds"), len(txts))
    if result.get("completed") and txts:
        # 产物与其余产物类工具口径一致：artifacts 逐文件列一条，再给第一个文件的可点链接
        # （build_file_link 附带 file_uri / download_url / markdown_link，远程可直接取）。
        result["artifacts"] = [
            build_artifact("farfield_txt", path, "cst_export_farfield") for path in txts
        ]
        result.update(build_file_link(txts[0], "打开远场方向图"))
    return result
