r"""Web 路由 — /health, /chat, /ui, /tools/list, /。

职责：
  - 请求解析与格式校验
  - 委托 ChatService 处理聊天逻辑
  - /health 健康检查、/ui 静态页面、/tools/list 工具列表
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid as _uuid
from pathlib import Path

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse

from servers import mcp, __version__ as _ver
from servers.chat.service import ChatService
from servers.eda.config import EDA_GRPC_SERVER, TURBOCHARTS_PATH
from servers.common.http_status import check_tcp, starting_response
from servers.simulation_tool.config import MIXER_SIMULATION_PATH, REPORT_EXPORTER_PATH, TR_SIMULATOR_PATH
from servers.tooling.tool_catalog import tool_metadata
from servers.common.utils import prune_old_files, registered_tools, result_dir

import sys as _sys
if getattr(_sys, "frozen", False):
    _CLIENT_HTML_PATH = Path(_sys._MEIPASS) / "servers" / "chat" / "index.html"
    _TOOL_BROWSER_HTML_PATH = Path(_sys._MEIPASS) / "servers" / "chat" / "tool_browser.html"
else:
    _CLIENT_HTML_PATH = Path(__file__).resolve().parent / "index.html"
    _TOOL_BROWSER_HTML_PATH = Path(__file__).resolve().parent / "tool_browser.html"


# ── 静态页面 ──

async def ui_page(request: Request):
    """GET /ui — 返回 Chat 聊天界面（单页应用）。"""
    if _CLIENT_HTML_PATH.is_file():
        return HTMLResponse(_CLIENT_HTML_PATH.read_text(encoding="utf-8"))
    return HTMLResponse("<h2>chat_client.html not found</h2>", status_code=404)


# ── 工具列表 ──

async def tool_list(request: Request):
    """GET /tools/list — 返回已注册 MCP 工具名称和描述列表。"""
    tools = [{"name": t.name, "description": t.description or ""}
             for t in registered_tools(mcp)]
    return JSONResponse(tools)


# ── 工具浏览器（按领域分组可视化）──

#: 工具两级归类（模块前缀 → 一级「引擎/通信方式」、二级「领域/模块」）。
#: 一级把所有走 EDI gRPC 通信的工具收在一起；新增工具落在这些模块下自动归类，无需手维护。
from servers.tooling.tool_classify import (
    GROUP_ORDER as _GROUP_ORDER,
    classify_tool as _classify,
)


async def tool_browser_page(request: Request):
    """GET /tools — 工具浏览器页面（按领域分组，点击看用法）。"""
    if _TOOL_BROWSER_HTML_PATH.is_file():
        return HTMLResponse(_TOOL_BROWSER_HTML_PATH.read_text(encoding="utf-8"))
    return HTMLResponse("<h2>tool_browser.html not found</h2>", status_code=404)


async def tool_browser_api(request: Request):
    """GET /tools/grouped — 按引擎和领域分组，浏览器可以只请求目录。"""
    include_usage = request.query_params.get("include_usage", "true").lower()
    if include_usage not in {"true", "false"}:
        return JSONResponse({"error": "include_usage 必须为 true 或 false"}, status_code=400)
    tools = registered_tools(mcp)
    groups: dict[str, dict[str, list[dict]]] = {}
    for t in tools:
        fn = getattr(t, "fn", None)
        ann = getattr(t, "annotations", None)
        group, domain = _classify(getattr(fn, "__module__", "") or "")
        entry = {
            "name": t.name,
            "description": (t.description or "").strip(),
            "readonly": bool(getattr(ann, "readOnlyHint", False)),
            "destructive": bool(getattr(ann, "destructiveHint", False)),
        }
        if include_usage == "true":
            entry["usage"] = (getattr(fn, "__doc__", "") or "").strip()
        else:
            entry["label"] = tool_metadata(t.name).label or t.name
        groups.setdefault(group, {}).setdefault(domain, []).append(entry)

    def _order(group: str) -> int:
        """返回一级分组的展示顺序（未知分组排最后）。"""
        return _GROUP_ORDER.index(group) if group in _GROUP_ORDER else len(_GROUP_ORDER)

    result = [
        {
            "group": g,
            "domains": [
                {"domain": d, "tools": sorted(items, key=lambda x: x["name"])}
                for d, items in sorted(domains.items())
            ],
        }
        for g, domains in sorted(groups.items(), key=lambda kv: _order(kv[0]))
    ]
    return JSONResponse({"total": len(tools), "groups": result})


async def tool_browser_detail(request: Request):
    """GET /tools/detail — 获取当前可见工具的说明。"""
    name = request.query_params.get("name", "").strip()
    if not name:
        return JSONResponse({"error": "缺少工具名 name"}, status_code=400)
    tool = next((item for item in registered_tools(mcp) if item.name == name), None)
    if tool is None:
        return JSONResponse({"error": "工具不存在"}, status_code=404)
    return JSONResponse({"name": tool.name, "usage": (getattr(tool.fn, "__doc__", "") or "").strip()})


# ── 健康检查 ──

async def health_check(request: Request):
    """GET /health — 健康检查：gRPC + TurboCharts / 独立仿真 exe 状态 + 版本号。"""
    pending = starting_response(request)
    if pending is not None:
        return pending
    eda_ready = await check_tcp(EDA_GRPC_SERVER)
    turbocharts_ready = bool(TURBOCHARTS_PATH) and Path(TURBOCHARTS_PATH).is_file()
    mixer_ready = Path(MIXER_SIMULATION_PATH).is_file()
    simulation_tool_ready = mixer_ready and all(
        Path(p).is_file() for p in (REPORT_EXPORTER_PATH, TR_SIMULATOR_PATH)
    )
    tools = sorted(t.name for t in registered_tools(mcp))
    tools_hash = hashlib.md5(",".join(tools).encode("utf-8")).hexdigest()[:8]
    return JSONResponse({
        "status": "ok" if eda_ready else "degraded",
        "version": _ver,
        "mcp_ready": True,
        "eda_grpc_ready": eda_ready,
        "turbocharts_ready": turbocharts_ready,
        "mixer_simulation_ready": mixer_ready,
        "simulation_tool_ready": simulation_tool_ready,
        "eda_grpc_server": EDA_GRPC_SERVER,
        "tool_count": len(tools),
        "tools_hash": tools_hash,
    })


# ── 聊天 ──

async def chat_endpoint(request: Request):
    """POST /chat — 委托 ChatService 处理多轮工具调用闭环。

    请求: {"session_id": "...", "message": "..."}
    返回: {"success": bool, "reply": "...", "activities": [...], "context": {...}}
    """
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid JSON body"}, status_code=400)

    if not isinstance(body, dict):
        return JSONResponse({"error": "body must be an object"}, status_code=400)

    session_id = body.get("session_id", "")
    message = body.get("message", "")

    if not isinstance(session_id, str):
        return JSONResponse({"error": "session_id must be a string"}, status_code=400)
    if not isinstance(message, str):
        return JSONResponse({"error": "message must be a string"}, status_code=400)

    session_id = session_id.strip()
    message = message.strip()

    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)

    response = await ChatService.instance().chat(session_id, message)
    return JSONResponse(response.to_dict())


# ── 文件上传 ──
_MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MB 上传上限
#: 上传文件在 <result_dir>/uploads 里保留 7 天；写入新文件时顺手清更早的
_UPLOAD_TTL_SECONDS = 7 * 24 * 3600


async def upload_file(request: Request):
    """POST /upload — 上传文件到临时目录，返回本地路径供 Chat 工具使用。"""
    try:
        form = await request.form()
        uploaded = form.get("file")
        if uploaded is None:
            return JSONResponse({"error": "no file"}, status_code=400)

        name = uploaded.filename or "uploaded_file"
        suffix = Path(name).suffix or ".tmp"
        safe_name = f"{_uuid.uuid4().hex[:8]}_{Path(name).stem}{suffix}"

        dest_dir = Path(result_dir()) / "uploads"
        dest_dir.mkdir(parents=True, exist_ok=True)
        # 上传目录现在在 MCP_RESULT_DIR（不再是 %TEMP%），没有系统清理兜底 ⇒ 写入前按 TTL 收旧文件
        prune_old_files(dest_dir, "*", _UPLOAD_TTL_SECONDS)
        dest = dest_dir / safe_name

        # 限制上传大小，避免超大文件耗尽磁盘。
        # 写盘是阻塞 IO（UploadFile.file 是同步 spooled 文件），整段丢线程里跑：
        # 直接在 async 函数里 open/write 会卡住事件循环，100MB 上传期间所有请求都被堵。
        def _write_upload() -> tuple[bool, int]:
            too_large = False
            total = 0
            with open(dest, "wb") as f:
                while True:
                    chunk = uploaded.file.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _MAX_UPLOAD_BYTES:
                        too_large = True
                        break
                    f.write(chunk)
            return too_large, total

        too_large, _ = await asyncio.to_thread(_write_upload)
        if too_large:
            try:
                dest.unlink()
            except OSError:
                pass
            return JSONResponse({"error": "file too large"}, status_code=413)

        return JSONResponse({
            "success": True,
            "file_path": str(dest.resolve()),
            "file_name": name,
            "file_size": dest.stat().st_size,
        })
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)
