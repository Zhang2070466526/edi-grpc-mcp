"""CST 模型级只读工具 —— 体检（info）与解包（open）。

两件事都交给 CST 自带解释器的独立进程执行（见 cst_worker.py），并通过 cst_runner
串行执行，避免与求解/导出会话并发。都是同步调用（阻塞到完成），秒级返回。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from servers import mcp
from servers.cst.cst_api import (
    cst_busy_response,
    cst_cancel_active,
    cst_runner,
    non_ascii_model_path_response,
    run_cst_job,
)
from servers.tasks.task_runner import QueueBusyError
from servers.common.utils import error_response, require_file


class CstModelOps:
    """CST 模型级操作 —— 体检与解包，均为同步串行作业。"""

    def info(self, model_path: str) -> dict[str, Any]:
        """投递 info 体检作业，返回模型状态。"""
        return run_cst_job("info", model_path=os.path.abspath(str(model_path)))

    def open_project(self, model_path: str) -> dict[str, Any]:
        """投递 open 作业，解包归档模型。"""
        return run_cst_job("open", model_path=os.path.abspath(str(model_path)))


_model_ops = CstModelOps()


@mcp.tool()
def cst_get_model_info(model_path: str) -> dict[str, Any]:
    """只读查看 CST 模型状态：是否已解、是否解包、端口数、远场监视器有无。

    用法："这个 CST 模型里有什么"、"它有没有远场结果"、"有没有配 farfield 监视器"

    不解算、不开 GUI 会话，秒级返回。适合在求解/导出前先确认模型状态，避免盲跑。

    CST 正忙（有求解/导出任务在跑或排队）时立即返回 CST_BUSY，**不排队**（排队只会
    等到客户端超时）；此时可先用 cst_task_list 看队列。

    注意：归档（未解包）的 .cst 读不了结果树，会返回 unpacked=false 并带原因原文，
    可先用 cst_open_project 解包。monitors 是从**结果树**推断的（判据：Farfield 分支
    / Gain* 模式表 / 效率表）；结果树里看不到远场信号时 monitors 为空并在 notes 说明。

    Args:
        model_path: .cst 模型文件绝对路径。

    Returns:
        {"success": True, "solved": bool, "unpacked": bool, "ports": int,
         "freq_range": [min, max] | None, "monitors": ["Farfield"], "result_items": [...],
         "notes": "..."}

    路径含中文等非 ASCII 字符时直接返回 NON_ASCII_PATH（CST 库按 ANSI 路径查文件，
    过去这里会静默返回空结果树 + success=True，与 open/solve 的失败口径相反）。
    """
    resolved, err = require_file(model_path, (".cst",))
    if err:
        return err
    err = non_ascii_model_path_response(resolved, "模型体检")
    if err:
        return err
    try:
        info = cst_runner.run_sync(
            _model_ops.info, resolved,
            metadata={"op": "info", "model_path": resolved},
            timeout=120, require_idle=True, kill=cst_cancel_active,
        )
    except QueueBusyError:
        return cst_busy_response("模型体检")
    except Exception as exc:
        return error_response("CST_INFO_FAILED", str(exc))
    return {"success": True, **info}


_SCAN_ENTRY_FIELDS = ("model_path", "solved", "unpacked", "ports",
                      "freq_range", "monitors", "result_items", "notes")


def _scan_entry(path: str, name: str, info: dict | None = None,
                error: str | None = None) -> dict[str, Any]:
    """扫描结果里的单个模型条目：成功/失败**字段完全相同**，消费方不用先判 error 再看 solved。

    失败项（NON_ASCII_PATH / 读失败）error 有值、其余诊断字段为 None —— 早期版本失败项只回
    {path, name, error}，调用方每次都要 `if "error" in m` 才能取 solved，结构不一致。
    """
    data = info or {}
    entry: dict[str, Any] = {"path": path, "name": name,
                             "model_path": data.get("model_path") or path}
    for key in _SCAN_ENTRY_FIELDS:
        if key != "model_path":
            entry[key] = data.get(key)
    entry["error"] = error
    return entry


@mcp.tool()
def cst_scan_folder(folder_path: str, timeout_seconds: int = 120) -> dict[str, Any]:
    """批量体检 .cst 模型（传目录扫全部，或传单个文件只扫那一个；只读、不解算、不开会话），一次返回求解/端口/监视器状态。

    用法："这个目录里哪些模型有远场结果"、"扫描这些 CST 模型都什么状态"

    传目录则扫目录**顶层** .cst（不递归）；也可直接传**单个 .cst 文件路径**，只扫那一个。
    逐个模型串行跑 info 体检（CST 单会话，秒级/个）。归档（未解包）模型也能扫
    （返回 unpacked=false）；含中文等非 ASCII 路径的模型会标 NON_ASCII_PATH 并跳过。
    CST 正忙时整体返回 CST_BUSY。

    Args:
        folder_path: 要扫描的目录绝对路径，或单个 .cst 文件绝对路径。
        timeout_seconds: 单模型体检超时（秒），默认 120。

    Returns:
        {"success": True, "total": N, "solved_count": n, "farfield_count": n,
         "unpacked_count": n, "models": [...], "message": "扫描 N 个模型：…"}

        models 每一项字段固定（成功/失败同一套，消费方不必先判 error 再看 solved）：
        {"path", "name", "model_path", "solved", "unpacked", "ports",
         "freq_range", "monitors", "result_items", "notes", "error"}
        失败项（如 NON_ASCII_PATH / 读失败）error 有值、其余诊断字段为 null。

        unpacked_count 是**已解包**的个数（早期版本这里统计的是未解包数，与字段名相反）。
    """
    target = Path(folder_path).expanduser()
    if target.is_file():
        # 传的是单个 .cst 文件：只扫这一个
        if target.suffix.lower() != ".cst":
            return error_response("INVALID_PATH", f"不是 .cst 文件: {folder_path}")
        cst_files = [target]
    elif target.is_dir():
        cst_files = sorted(target.glob("*.cst"))
    else:
        return error_response("INVALID_PATH", f"路径不存在: {folder_path}")

    if not cst_files:
        return {"success": True, "total": 0, "solved_count": 0, "farfield_count": 0,
                "unpacked_count": 0, "models": [], "message": "目录下没有 .cst 文件"}

    models: list[dict[str, Any]] = []
    solved_count = farfield_count = unpacked_count = 0
    for p in cst_files:
        path = str(p)
        if non_ascii_model_path_response(path, "模型体检"):
            models.append(_scan_entry(path, p.name, error="NON_ASCII_PATH"))
            continue
        try:
            info = cst_runner.run_sync(
                _model_ops.info, path,
                metadata={"op": "info", "model_path": path},
                timeout=timeout_seconds, require_idle=True, kill=cst_cancel_active,
            )
        except QueueBusyError:
            return cst_busy_response("目录扫描")
        except Exception as exc:
            models.append(_scan_entry(path, p.name, error=str(exc)))
            continue
        models.append(_scan_entry(path, p.name, info=info))
        if info.get("solved"):
            solved_count += 1
        if info.get("monitors"):
            farfield_count += 1
        if info.get("unpacked"):
            unpacked_count += 1

    skipped = [m for m in models if m.get("error")]
    message = "扫描 %d 个模型：已解包 %d、已求解 %d、带远场 %d" % (
        len(cst_files), unpacked_count, solved_count, farfield_count)
    if skipped:
        message += "；%d 个跳过（%s）" % (
            len(skipped), "、".join(sorted({m["error"] for m in skipped})))

    return {
        "success": True,
        "total": len(cst_files),
        "solved_count": solved_count,
        "farfield_count": farfield_count,
        "unpacked_count": unpacked_count,
        "models": models,
        "message": message,
    }


@mcp.tool()
def cst_open_project(model_path: str) -> dict[str, Any]:
    """打开并保存 CST 模型（= 解包归档文件），不求解。归档 .cst 求解/导出前必先解包。

    用法："把这个归档模型解包"

    归档的 .cst 必须先开一次 CST 才能解包变成可读，否则只能靠求解顺带解包。
    本工具只 open + save，秒级，不跑求解。

    ⚠️ 会改文件系统：.cst 若是**可写的归档文件**，CST 会**原地解包** —— 在同目录生成
    同名工程目录（Model/Result/…）并改写 .cst 本体，同时留下 `<名字>.bak1` 备份目录。
    只读文件才复制到 MCP_RESULT_DIR/cst_solve 后再解包（原件不动）。想保住原件就先自己复制一份。

    CST 正忙（有求解/导出任务在跑或排队）时立即返回 CST_BUSY，不排队。

    Args:
        model_path: .cst 模型文件绝对路径（归档文件也行）。

    Returns:
        {"success": True, "model_path": "...", "unpacked": True, "message": "..."}

    路径含中文等非 ASCII 字符时直接返回 NON_ASCII_PATH（CST 库按 ANSI 路径查文件，
    会报 "The given project path does not exist"）。
    """
    resolved, err = require_file(model_path, (".cst",))
    if err:
        return err
    err = non_ascii_model_path_response(resolved, "模型解包")
    if err:
        return err
    try:
        result = cst_runner.run_sync(
            _model_ops.open_project, resolved,
            metadata={"op": "open", "model_path": resolved},
            timeout=300, require_idle=True, kill=cst_cancel_active,
        )
    except QueueBusyError:
        return cst_busy_response("模型解包")
    except Exception as exc:
        return error_response("CST_OPEN_FAILED", str(exc))
    return {"success": True, **result, "message": "模型已打开并保存（解包完成）"}


@mcp.tool()
def cst_list_results(model_path: str) -> dict[str, Any]:
    """列出 CST 模型结果树里的全部条目（S 参数 / 远场等）与监视器。

    用法："这个模型有哪些结果"、"有没有远场结果"

    只读，不解算、不开 GUI 会话，秒级返回。与 cst_get_model_info 共用读取层，
    但只回结果清单（不含 solved/ports/freq_range 等体检字段）。

    CST 正忙（有求解/导出任务在跑或排队）时立即返回 CST_BUSY，不排队。

    注意：归档（未解包）的 .cst 读不了结果树，会返回空清单并带原因原文，
    可先用 cst_open_project 解包。

    Args:
        model_path: .cst 模型文件绝对路径。

    Returns:
        {"success": True, "result_items": [...], "monitors": ["Farfield"], "notes": "..."}

    路径含中文等非 ASCII 字符时直接返回 NON_ASCII_PATH（原因是 CST 库按 ANSI 路径查文件）。
    """
    resolved, err = require_file(model_path, (".cst",))
    if err:
        return err
    err = non_ascii_model_path_response(resolved, "结果清单读取")
    if err:
        return err
    try:
        info = cst_runner.run_sync(
            _model_ops.info, resolved,
            metadata={"op": "info", "model_path": resolved},
            timeout=120, require_idle=True, kill=cst_cancel_active,
        )
    except QueueBusyError:
        return cst_busy_response("结果清单读取")
    except Exception as exc:
        return error_response("CST_INFO_FAILED", str(exc))
    return {
        "success": True,
        "result_items": info["result_items"],
        "monitors": info["monitors"],
        "notes": info.get("notes", ""),
    }
