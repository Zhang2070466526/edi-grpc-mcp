"""HTTP 诊断端点共用的就绪状态与 EDI 连通性检查。"""

import asyncio

from starlette.requests import Request
from starlette.responses import JSONResponse


def starting_response(request: Request) -> JSONResponse | None:
    if getattr(request.app.state, "mcp_ready", False):
        return None
    return JSONResponse({
        "status": "starting",
        "mcp_ready": False,
        "message": "MCP 服务正在初始化，请稍后重试",
    }, status_code=503)


async def check_tcp(endpoint: str) -> bool:
    """检查 TCP 端口是否连通，最多等待 150 ms 建连。"""
    try:
        host, port_text = endpoint.rsplit(":", 1)
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host.strip("[]"), int(port_text)),
            timeout=0.15,
        )
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, ValueError, asyncio.TimeoutError):
        return False
