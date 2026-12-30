"""文档与产物访问工具 — HTTP 临时链接 + 系统默认程序打开。

open_document         — 打开本地文档：link 模式生成 HTTP 链接（无状态、不过期），local 模式系统默认程序打开
fetch_artifact        — 把任意产物文件（.snp/.raw/图/报告）注册成可下载 URL（远程取产物）
"""

from __future__ import annotations

import hashlib
import mimetypes
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse

from servers import mcp
from servers.multimodal_vision.token_registry import TokenStore
from servers.common.utils import is_network_path, error_response
from servers.multimodal_vision.validators import validate_local_file

load_dotenv()

# 支持的文档格式（link 和 local 两种模式共用）
_ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx",
    ".ppt", ".pptx", ".txt", ".csv", ".rtf",
}
_doc_store = TokenStore(route="/documents")

# 仅 disposition 覆盖（业务语义）；MIME 交给 mimetypes 推断，覆盖全部 _ALLOWED_EXTENSIONS。
# 显式补 openxml 三类：mimetypes 在部分平台不识别，会误落 octet-stream。
for _ext, _mime in {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}.items():
    mimetypes.add_type(_mime, _ext)

_DISPOSITION: dict[str, str] = {".pdf": "inline", ".docx": "attachment"}


def _mime_and_disposition(ext: str) -> tuple[str, str]:
    """返回 (mime, disposition)：mime 由 mimetypes 推断，disposition 仅当调用方未显式指定时按覆盖表兜底。"""
    mime, _ = mimetypes.guess_type("f" + ext)
    return mime or "application/octet-stream", _DISPOSITION.get(ext, "attachment")


# ═══════════════════════════════════════════════════════════
# 校验（共用）
# ═══════════════════════════════════════════════════════════

def _validate_path(file_path: str, allowed: set[str]) -> Path:
    """校验文档路径（绝对、拒绝网络路径、存在、扩展名白名单）。"""
    raw = Path(file_path).expanduser()
    if not raw.is_absolute():
        raise ValueError("file_path 必须是绝对路径")
    return validate_local_file(raw.resolve(), allowed, "文件")


# ═══════════════════════════════════════════════════════════
# Token 管理
# ═══════════════════════════════════════════════════════════



def _register_any_file_url(file_path: str, disposition: str = "inline") -> str:
    """不校验扩展名地把本地文件注册成 token 链接，返回 URL（永久有效）。调用方负责确认文件存在。"""
    _, url = _doc_store.register(file_path, disposition=disposition)
    return url


# ═══════════════════════════════════════════════════════════
# open_document — 打开本地文档（link / local 两种模式）
# ═══════════════════════════════════════════════════════════

@mcp.tool()
def open_document(
    file_path: str,
    mode: str = "link",
    disposition: str | None = None,
) -> dict[str, Any]:
    """打开本地文档：link 模式生成 HTTP 链接，local 模式用系统默认程序打开。

    用法："帮我打开这个 PDF"、"用 Word 打开这个报告"

    link 模式只生成链接、不自动打开浏览器；local 模式用 os.startfile 系统打开。
    仅当用户明确要求时才调用，生成报告后不得自动打开。

    Args:
        file_path: 本地文档绝对路径（支持 10 种格式）。
        mode: "link"（生成 HTTP 链接，默认）或 "local"（系统默认程序打开）。
        disposition: 可选，inline（预览）或 attachment（下载）；不传按扩展名默认（.pdf→inline，其余→attachment）。

    Returns:
        link 模式：{"success": True, "file_name": "报告.docx", "mime_type": "...",
                    "url": "http://...", "display_mode": "inline/attachment",
                    "markdown_link": "[报告.docx](http://...)"}
        local 模式：{"success": True, "status": "OPEN_REQUESTED", "file_path": "C:/...",
                     "file_type": ".docx", "message": "..."}
    """
    try:
        path = _validate_path(file_path, _ALLOWED_EXTENSIONS)
    except PermissionError as e:
        return error_response("INVALID_PATH", str(e))
    except FileNotFoundError as e:
        return error_response("FILE_NOT_FOUND", str(e))
    except ValueError as e:
        return error_response("UNSUPPORTED_FORMAT", str(e))

    if mode not in ("link", "local"):
        mode = "link"

    # local 模式：系统默认程序打开
    if mode == "local":
        try:
            os.startfile(str(path))
        except OSError as exc:
            return error_response("DEFAULT_APPLICATION_UNAVAILABLE",
                              f"系统没有可用于打开该文件的默认程序: {exc}")
        return {
            "success": True,
            "status": "OPEN_REQUESTED",
            "file_path": str(path),
            "file_type": path.suffix.lower(),
            "message": "已请求使用系统默认程序打开文件",
        }

    # link 模式：生成永久 HTTP 链接（token 不过期）
    if disposition not in ("inline", "attachment"):
        disposition = None  # 未显式指定 → 按扩展名默认（.pdf→inline，其余→attachment）

    ext = path.suffix.lower()
    mime, default_disp = _mime_and_disposition(ext)
    _, url = _doc_store.register(str(path), disposition=disposition)

    return {
        "success": True,
        "file_name": path.name,
        "mime_type": mime,
        "url": url,
        "display_mode": disposition or default_disp,
        "markdown_link": f"[{path.name}]({url})",
    }


def _sha256_file(path: Path) -> str:
    """分块计算文件 sha256。不用 hashlib.file_digest（3.11+ API），
    手写分块循环以兼容 3.10，也避免大文件被 read_bytes 全量读进内存。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@mcp.tool()
def fetch_artifact(file_path: str) -> dict[str, Any]:
    """把本机产物文件注册成可下载 URL（仿真结果 / SNP / RAW / 图 / 报告 / 任意文件）。

    用法："把仿真结果 xxx.snp 下载给我"

    与 open_document 不同：不校验扩展名，只要文件存在就能取。远程场景下主机用
    返回的 url 直接下载；sha256 供下载后校验字节一致。链接永久有效（不过期）。

    Args:
        file_path: 产物文件绝对路径（任意扩展名）。

    Returns:
        {"success": True, "url": "...", "file_name": "...",
         "size_bytes": N, "sha256": "..."}
    """
    if is_network_path(file_path):
        return error_response("INVALID_PATH", "不支持网络路径（UNC/URL），请用本机文件")
    p = Path(file_path).expanduser().resolve()
    if not p.is_file():
        return error_response("FILE_NOT_FOUND", f"文件不存在: {p}")
    _, url = _doc_store.register(str(p), disposition="attachment")
    return {
        "success": True,
        "url": url,
        "file_name": p.name,
        "size_bytes": p.stat().st_size,
        "sha256": _sha256_file(p),
    }


# ═══════════════════════════════════════════════════════════
# HTTP 路由
# ═══════════════════════════════════════════════════════════

async def serve_document(request: Request) -> FileResponse | JSONResponse:
    """GET /documents/{token} — 根据 Token 返回文档文件（无状态、不过期）。"""
    token = request.path_params.get("token", "")
    entry = _doc_store.lookup(token)
    if entry is None:
        return JSONResponse({"error": "not found or expired"}, status_code=404)

    path = Path(entry["path"])
    if not path.is_file():
        return JSONResponse({"error": "file gone"}, status_code=404)

    ext = path.suffix.lower()
    mime, default_disp = _mime_and_disposition(ext)
    # query 参数是用户可控的，必须白名单，否则会把任意字符串/CRLF 塞进 Content-Disposition 头
    disp = request.query_params.get("disposition")
    if disp not in ("inline", "attachment"):
        disp = default_disp

    return FileResponse(
        path,
        media_type=mime,
        filename=path.name,
        content_disposition_type=disp,
        headers={
            "Cache-Control": "private, max-age=600",
            "X-Content-Type-Options": "nosniff",
        },
    )
