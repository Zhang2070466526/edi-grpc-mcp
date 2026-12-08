r"""EDI gRPC MCP 一键启动 — 统一入口。

═══════════════════════════════════════════════════════════
  工具注册见：servers/registry_server.py
  工具定义见：servers/eda/*.py

  启动方式：
    uv run python start_servers.py                          # streamable-http（默认，仅本机）
    uv run python start_servers.py --transport stdio         # Claude Code
    uv run python start_servers.py --port 9000               # 自定义端口
    uv run python start_servers.py --host 0.0.0.0            # 接受局域网/远程访问

  客户端连接：
    Claude Code   .mcp.json 自动管理，/mcp 重载
    OpenClaw      http://127.0.0.1:50026/mcp

  健康检查：
    /health       进程是否存在 + gRPC 状态
    /ready        服务是否已初始化完成（启动中返回 503）；带 build{git_sha, code_mtime}
                  用来判定「线上跑的是哪版代码」—— tools_hash 只覆盖工具名，不含实现
═══════════════════════════════════════════════════════════
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import uvicorn
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

# load_dotenv 必须在 import servers 之前：否则 servers/__init__.py 的
# get_settings() 会先执行并被 lru_cache 缓存，frozen 下 env_file 路径不存在、
# 环境变量尚未加载，导致读到空配置。
if getattr(sys, "frozen", False):
    load_dotenv(Path(sys.executable).parent / ".env")
else:
    load_dotenv()

from servers.settings import get_settings

# -- 配置（从统一配置读取）--
_cfg = get_settings()
DEFAULT_TRANSPORT = _cfg.mcp_transport
DEFAULT_PORT = _cfg.mcp_port
DEFAULT_BIND_HOST = _cfg.mcp_bind_host

# ── 启动时配置校验 ──
try:
    _cfg_issues = _cfg.validate()
except ValueError as exc:
    print(f"错误：{exc}")
    sys.exit(1)
if _cfg_issues:
    print("WARNING: 配置存在问题 —")
    for issue in _cfg_issues:
        print(f"  - {issue}")
    print()

from servers import mcp, __version__ as _server_ver
from servers.eda.config import EDA_GRPC_SERVER as _grpc_cfg_addr
from servers.utils import (
    build_transport_security,
    host_without_port,
    is_loopback_host,
    local_host_names,
    mcp_log_dir,
    registered_tools,
    set_request_base_url,
    set_server_address,
    tcp_port_open,
)
from servers.process_guard import ProcessProbeMiddleware, ProcessWhitelistMiddleware
from servers.protocol_compat import ProtocolCompatMiddleware
import servers.registry_server  # noqa: F401 — 副作用 import：触发全部工具注册

# ── 运行时状态 ──
_server_ready = threading.Event()
_server_stopping = threading.Event()
_log = logging.getLogger("edi_mcp")

# 实际生效的监听地址与 Host 允许列表（供 /ready 自述、远程排障）
_runtime_bind_host = "127.0.0.1"
_runtime_allowed_hosts: list[str] = []


class RequestBaseURLMiddleware(BaseHTTPMiddleware):
    """把当前请求的 scheme://Host 记入上下文，供产物/文档链接按客户端视角生成。

    只接受允许列表内的 Host（防止伪造 Host 污染产物链接）；不在列表内则不设置，
    调用方回退到启动时确定的地址。
    """

    def __init__(self, app, allowed_bases: set[str]) -> None:
        super().__init__(app)
        self._allowed = allowed_bases

    async def dispatch(self, request: Request, call_next):
        host = request.headers.get("host", "")
        # 长度上限防御；host_without_port 兼容 [::1]:50026 形式
        if host and len(host) <= 255 and host_without_port(host).lower() in self._allowed:
            scheme = request.url.scheme or "http"
            set_request_base_url(f"{scheme}://{host}")
        return await call_next(request)


def is_server_ready() -> bool:
    return _server_ready.is_set()


def _lifecycle_log(event: str, **extra) -> None:
    parts = [f"{k}={v}" for k, v in extra.items()]
    _log.info("%s %s", event, " ".join(parts))


# 由 Windows 服务托管的进程不是「异常退出残留」：本机实测 cstd.exe 挂在 CST License
# Manager 的 lmgrd 之下，CSTDCMainController / CSTDCSolverServer 直接挂在 services.exe 之下；
# 旧的只按名字前缀匹配整个 CST 家族 ⇒ 每次启动都刷一条假 WARNING，真残留反而被淹。
# ⚠️ 只认「直接父进程」：COM 激活的进程（本服务 win32com.Dispatch 起 AEDT/CST 就是这条路）
# 父链是 svchost ← services.exe，按「祖先链里有 services.exe」判定会把 ansysedt.exe -Embedding
# 孤壳这类真残留（project_manage 记过真机 PID 37316 锁死 AEDT 通道）一起静音。
_SERVICE_HOST_NAMES = frozenset({"services.exe", "lmgrd.exe"})

#: 名字撞 cst 前缀、但**不是** CST Studio 求解器/GUI 家族的进程（会误报成残留）。
#: 实测：cst-studio-mcp.exe 是 50028 那个兄弟 MCP 服务（用户手动起/停），跟 CST Studio 无关。
_NON_TARGET_CST_PREFIXES = ("cst-studio-mcp",)


def _is_service_hosted(proc) -> bool:
    """直接父进程是 services.exe / lmgrd.exe ⇒ Windows 服务托管，不算残留。"""
    try:
        parent = proc.parent()
        return parent is not None and (parent.name() or "").lower() in _SERVICE_HOST_NAMES
    except Exception:
        return False  # 权限不足 / 进程已消失：保守地按「可能残留」处理


def _startup_self_check() -> None:
    """启动自检：扫可能残留的软件进程并打 WARN，提示内存态任务已随重启丢失。

    只报告不动作——不杀进程、不动锁，避免误伤正在进行的求解。
    """
    try:
        import psutil
        orphans = []
        for proc in psutil.process_iter(["name", "pid"]):
            name = (proc.info.get("name") or "").lower()
            # 实测本机常驻的 CST 进程名有 cstd.exe / CSTDCMainController_AMD64.exe /
            # CSTDCSolverServer_AMD64.exe，旧的精确匹配只认 "cst design environment_amd64.exe"
            # ⇒ 三个 CST 常驻却零 WARN（2026-10-21 复核）。改前缀匹配覆盖整个 CST 家族。
            # 服务托管的（CST DC 后台服务、许可 lmgrd/cstd）不算残留
            if (name == "ansysedt.exe" or name.startswith("cst")) and not _is_service_hosted(proc) \
                    and not name.startswith(_NON_TARGET_CST_PREFIXES):
                orphans.append(f"{name}(pid={proc.info['pid']})")
        if orphans:
            _log.warning("启动自检：发现可能残留的软件进程 %s（占着软件与锁，可能是上次异常退出遗留）",
                         ", ".join(orphans))
    except Exception:
        pass
    _log.info("启动自检：服务重启会丢失内存态任务状态，上次若有任务被中断请查日志")

    # drawtool.exe 带 requireAdministrator 清单：服务未提权时 Windows 不弹 UAC、直接拒绝启动
    # （WinError 740），draw_chart 会 100% 返回 EXE_NEEDS_ELEVATION（2026-12-02 真机实测）。
    # 启动就 WARN，免得等 agent 调用失败才发现根因。只报告，不改启动方式。
    try:
        if sys.platform == "win32":
            import ctypes

            from servers.simulation_tool.config import DRAWTOOL_PATH
            if Path(DRAWTOOL_PATH).is_file() and not ctypes.windll.shell32.IsUserAnAdmin():
                _log.warning(
                    "启动自检：当前进程不是管理员，而 %s 清单要求提权 → draw_chart 会全部返回 "
                    "EXE_NEEDS_ELEVATION；需以管理员身份重启服务",
                    Path(DRAWTOOL_PATH).name)
    except Exception:  # noqa: BLE001 — 自检绝不能挡住启动
        pass


# ── 优雅关闭 ──
def _install_shutdown_handlers() -> None:
    def _handle_shutdown(signum, frame):
        if _server_stopping.is_set():
            return  # 已经在关闭
        _server_stopping.set()
        _lifecycle_log("MCP_STOPPING")
        # 退出前收掉 RUNNING 的 LASPCEM 任务：TaskRunner 的 worker 是非 daemon 线程，
        # 不收就会一直等求解跑完（最长 timeout_seconds）；强杀则留孤儿 mpiexec/phofem，
        # 而重启后内存任务表已丢、cancel 拿不到 task_id。
        try:
            from servers.laspcem.async_solve import kill_running_tasks
            handled = kill_running_tasks("服务停止")
            if handled:
                _lifecycle_log(f"LASPCEM_TASKS_STOPPED count={handled}")
        except Exception as exc:  # noqa: BLE001 — 关闭路径绝不能抛
            _lifecycle_log(f"LASPCEM_TASKS_STOP_FAILED {exc}")
        sys.exit(0)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _handle_shutdown)
        except (ValueError, OSError):
            pass  # 非主线程或平台不支持


def _setup_logging() -> None:
    """按大小轮转的文件日志（写入 `utils.mcp_log_dir()`）+ 带时间戳的控制台日志。"""
    from datetime import datetime as _dt
    log_dir = mcp_log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = f"edi_mcp_{_dt.now().strftime('%Y%m')}.log"

    _fmt = logging.Formatter("[%(asctime)s] %(levelname)s %(message)s",
                             datefmt="%Y-%m-%d %H:%M:%S")

    file_handler = RotatingFileHandler(
        log_dir / log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(_fmt)

    root = logging.getLogger()
    root.addHandler(file_handler)
    # 控制台 handler：让 SDK 等根 logger 的输出（如 "Terminating session"）也带时间戳。
    # frozen 无控制台时 sys.stderr 可能为 None，跳过以免写空报错。
    if getattr(sys, "stderr", None) is not None:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(_fmt)
        root.addHandler(console_handler)
    root.setLevel(logging.INFO)
    _lifecycle_log("MCP_STARTING", version=_server_ver)


# ── /ready 路由处理函数 ──
async def ready_check(request):
    from starlette.responses import JSONResponse
    from servers.eda.config import EDA_GRPC_SERVER as _grpc
    from servers.utils import SERVER_STARTED_AT

    if not is_server_ready():
        return JSONResponse({
            "status": "starting",
            "message": "MCP 服务正在初始化，请稍后重试",
        }, status_code=503)

    tools = [t.name for t in registered_tools(mcp)]
    tools_hash = hashlib.md5(",".join(sorted(tools)).encode("utf-8")).hexdigest()[:8]
    try:
        host, port_str = _grpc.rsplit(":", 1)
        s = socket.socket()
        s.settimeout(0.15)
        grpc_ok = s.connect_ex((host, int(port_str))) == 0
        s.close()
    except Exception:
        grpc_ok = False

    return JSONResponse({
        "status": "ready",
        "transport": _cfg.mcp_transport,
        "stateless": _cfg.mcp_stateless_http,
        "version": _server_ver,
        "grpc": "online" if grpc_ok else "offline",
        "tool_count": len(tools),
        "tools_hash": tools_hash,
        "started_at": SERVER_STARTED_AT,
        # 排查「线上跑的是哪版代码」用：tools_hash 只哈希工具名（改实现/改 docstring 它不变），
        # 这里给出 git 短 sha + servers/ 下最新 .py 的 mtime，一眼对得上文件时间戳。
        "build": _BUILD_INFO,
        # 远程排障用：实际监听地址 + 生效的 Host 允许条目数
        # （非环回地址访问报 421 时，先看这里是否只有 3 条 SDK 默认环回模式）
        "bind_host": _runtime_bind_host,
        "allowed_hosts": len(_runtime_allowed_hosts),
    })


def _git_short_sha() -> str:
    """当前提交短 sha；非 git 环境（打包/拷贝部署）返回空串，不影响启动。"""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(__file__).resolve().parent),
            capture_output=True, text=True, timeout=3, check=False, errors="replace",
            # 同 _find_port_pid：GUI 子系统下别让 git 闪黑窗
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
        )
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:
        return ""


def _code_mtime() -> str:
    """`servers/` 与入口文件里最新的 `.py` mtime。

    `/ready` 原有的 `tools_hash` 只覆盖**工具名**：改实现、改 docstring、改预检逻辑它都不变，
    所以「线上跑的是哪一版」过去只能靠进程启动时间去比文件时间戳（今天已因此误判过一次）。
    这里直接给出代码最新改动时间，和 `started_at` 一起看就能判定是否加载了新代码。
    """
    latest = 0.0
    root = Path(__file__).resolve().parent
    candidates = [root / "start_servers.py", *root.glob("servers/**/*.py")]
    for path in candidates:
        try:
            latest = max(latest, path.stat().st_mtime)
        except OSError:
            continue
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(latest)) if latest else ""


_BUILD_INFO = {"git_sha": _git_short_sha(), "code_mtime": _code_mtime()}


def _find_port_pid(port: int) -> int | None:
    """查找监听指定端口的进程 PID，找不到返回 None。

    psutil 在 Windows 非管理员下常拿不到「别的进程」连接的 pid（返回 None），
    此时回退 netstat -ano 解析 PID（netstat 不受该权限限制）。
    """
    # 1) psutil 优先（快）；pid=None 的跳过，交给 netstat 兜底
    try:
        import psutil
        for conn in psutil.net_connections(kind="inet"):
            if (conn.status == psutil.CONN_LISTEN
                    and conn.laddr and conn.laddr.port == port
                    and conn.pid is not None):
                return conn.pid
    except (psutil.AccessDenied, OSError):
        pass
    # 2) netstat 兜底（Windows）
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["netstat", "-ano", "-p", "TCP"],
                capture_output=True, text=True, timeout=10, check=False, errors="replace",
                # 打包成 GUI 子系统（console=False）后没有控制台：控制台子进程（netstat）
                # 会由 Windows 新建一个控制台窗口 ⇒ 启动时闪一下黑窗。
                # CREATE_NO_WINDOW 让它无窗口执行（输出仍走管道）。
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0,
            ).stdout
            for line in out.splitlines():
                parts = line.split()
                # 形如: TCP  0.0.0.0:50026  0.0.0.0:0  LISTENING  36432
                if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3] == "LISTENING":
                    try:
                        return int(parts[4])
                    except ValueError:
                        continue
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def _kill_port_process(port: int) -> bool:
    """结束监听指定端口的进程，成功返回 True（端口空闲也视为成功）。"""
    pid = _find_port_pid(port)
    if pid is None:
        return True
    try:
        import psutil
        proc = psutil.Process(pid)
        name = proc.name()
        print(f"端口 {port} 被 {name} (PID {pid}) 占用，正在结束...")
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        return True
    except psutil.NoSuchProcess:
        return True  # 进程已退出
    except (psutil.AccessDenied, OSError) as exc:
        print(f"结束占用进程失败: {exc}")
        return False


def _run_http_server(port: int, host: str = "127.0.0.1") -> None:
    """Streamable HTTP 模式入口。host 默认 127.0.0.1（仅本机），0.0.0.0 = 接受远程。"""
    global _runtime_bind_host, _runtime_allowed_hosts

    _install_shutdown_handlers()

    # 冻结模式无控制台时，重定向 stdout/stderr 避免 uvicorn 日志报错。
    # 这两个句柄由进程生命周期持有、不关（关掉等于让日志写入失败），故不套 with。
    if getattr(sys, "frozen", False) and sys.stdout is None:
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115 — 进程级重定向，故意不关
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115 — 同上

    _runtime_bind_host = host
    remote_mode = not is_loopback_host(host)

    # 端口占用检查：被占用时自动结束占用进程，释放后继续启动。
    # 按端口查监听进程（不限于 127.0.0.1）：绑 0.0.0.0 时也要能发现只监听某张网卡的占用者。
    occupied = _find_port_pid(port) is not None or tcp_port_open("127.0.0.1", port)

    if occupied:
        print(f"端口 {port} 已被占用，尝试自动结束占用进程后重启...")
        if not _kill_port_process(port):
            print(f"无法结束占用端口 {port} 的进程，请手动处理。")
            sys.exit(1)
        # 等待端口释放（进程退出后端口可能短暂处于 TIME_WAIT）
        deadline = time.monotonic() + 5
        while True:
            if not tcp_port_open("127.0.0.1", port):
                break
            if time.monotonic() >= deadline:
                print(f"端口 {port} 未能释放，请手动处理。")
                sys.exit(1)
            time.sleep(0.5)
        print(f"端口 {port} 已释放，继续启动。")

    if sys.platform == "win32" and sys.version_info < (3, 14):
        asyncio.set_event_loop_policy(
            asyncio.WindowsSelectorEventLoopPolicy()
        )

    tools = [t.name for t in registered_tools(mcp)]

    # 检测 50055 状态
    _grpc_host, _grpc_port = _grpc_cfg_addr.rsplit(":", 1)
    _test = socket.socket()
    _test.settimeout(1)
    _grpc_ok = _test.connect_ex((_grpc_host, int(_grpc_port))) == 0
    _test.close()

    # 注册 /ready 路由
    mcp.custom_route("/ready", methods=["GET"])(ready_check)

    # ── Host 允许列表 ──
    # SDK 只在 FastMCP 构造时 host ∈ 环回 才自动填 allowed_hosts（见 fastmcp/server.py），
    # 之后改 settings.host 不会重算 → 非环回访问被 421 Invalid Host header 拒绝。
    # 因此远程模式必须显式重建，且必须在 streamable_http_app() 之前（构建 app 时读该设置）。
    extra_hosts = [h.strip() for h in (_cfg.mcp_extra_allowed_hosts or "").split(",") if h.strip()]
    if remote_mode or extra_hosts:
        mcp.settings.transport_security = build_transport_security(extra_hosts)
    allowed_bases = {h.lower() for h in local_host_names()} | {h.lower() for h in extra_hosts}

    mcp.settings.host = host
    mcp.settings.port = port
    set_server_address(host, port)
    _runtime_allowed_hosts = list(
        getattr(mcp.settings.transport_security, "allowed_hosts", None) or []
    )

    # 标记就绪
    _server_ready.set()
    _lifecycle_log("MCP_READY", tools=len(tools),
                   grpc="online" if _grpc_ok else "offline")
    _lifecycle_log("MCP_BIND", host=host, port=port,
                   allowed_hosts=len(_runtime_allowed_hosts))
    _startup_self_check()

    _print_host = host if host not in ("0.0.0.0", "::") else "127.0.0.1"
    print("=" * 50)
    print(f"  EDI gRPC MCP v{_server_ver}  (streamable-http, stateless)")
    print(f"  Started: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  UI:    http://{_print_host}:{port}/ui")
    print(f"  MCP:   http://{_print_host}:{port}/mcp")
    print(f"  Ready: http://{_print_host}:{port}/ready")
    print(f"  Tools: {len(tools)} loaded")
    print(f"  gRPC:  {_grpc_cfg_addr} [{'ONLINE' if _grpc_ok else 'OFFLINE'}]")
    print()
    print("  ★ 找工具 / 查参数：先调 describe_tool（别猜，照它的 example 填）")
    if remote_mode:
        print(f"  Bind:  {host}:{port}  <- 接受局域网/远程访问")
        for _ip in [h for h in local_host_names()
                    if h not in ("127.0.0.1", "localhost", "[::1]", "::1")][:4]:
            print(f"  LAN:   http://{_ip}:{port}/mcp")
        print(f"  Hosts: {len(_runtime_allowed_hosts)} allowed pattern(s) "
              f"(DNS-rebinding protection ON)")
    print("  Close window to stop")
    print("=" * 50)

    # 构建 Starlette app（访问控制仅由进程白名单 MCP_ALLOWED_PROCESSES 负责）
    starlette_app = mcp.streamable_http_app()

    # 协议兼容补丁：GET /mcp → 快速 405、未知 JSON-RPC 方法 → -32601。
    # 必须最先 add（= 最内层），让进程白名单/探针仍在它外面先拦一道。
    starlette_app.add_middleware(ProtocolCompatMiddleware)

    # 请求上下文中间件：产物链接按请求 Host 推导（放在白名单/探针内层）
    starlette_app.add_middleware(RequestBaseURLMiddleware, allowed_bases=allowed_bases)

    # 进程白名单守卫（阶段 1：探针只打印来源进程；阶段 2：配了 MCP_ALLOWED_PROCESSES 才拦截）
    # 远程模式（--host 非环回）下白名单必然失效：远程客户端反查不到来源进程，若仍启用
    # 会把所有远程请求拦成 403 PROCESS_UNKNOWN → 强制忽略 MCP_ALLOWED_PROCESSES。
    if _cfg.mcp_allowed_processes and not remote_mode:
        allowed = {p.strip() for p in _cfg.mcp_allowed_processes.split(",") if p.strip()}
        starlette_app.add_middleware(ProcessWhitelistMiddleware, server_port=port, allowed=allowed)
        _lifecycle_log("GUARD", mode="whitelist", patterns=len(allowed))
    elif _cfg.mcp_probe_enabled: # 只打印来源进程，不拦截
        starlette_app.add_middleware(ProcessProbeMiddleware, server_port=port)
        _lifecycle_log("GUARD", mode="probe")
    else: #  完全关闭白名单进程限制
        _lifecycle_log("GUARD", mode="off")
    if remote_mode and _cfg.mcp_allowed_processes:
        _lifecycle_log("GUARD", mode="whitelist_ignored_remote")

    # 给 uvicorn 控制台日志（访问日志 "INFO: ..."）加时间戳
    import copy as _copy
    _log_cfg = _copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    _log_cfg["formatters"]["default"]["fmt"] = "[%(asctime)s] %(levelprefix)s %(message)s"
    _log_cfg["formatters"]["default"]["datefmt"] = "%Y-%m-%d %H:%M:%S"
    _log_cfg["formatters"]["access"]["fmt"] = '[%(asctime)s] %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s'
    _log_cfg["formatters"]["access"]["datefmt"] = "%Y-%m-%d %H:%M:%S"
    try:
        uvicorn.run(starlette_app, host=host, port=port, log_level="info", log_config=_log_cfg)
    except OSError as exc:
        # 端口被占用 / 权限不足（WinError 10048/10013）：double-click exe 时窗口一闪就关，
        # 用户看不到 uvicorn 的原始报错，这里给一句人话，别让「服务已在运行」变成「闪退」。
        msg = str(exc)
        if exc.errno in (10048, 10013) or "in use" in msg.lower() or "address" in msg.lower():
            print(f"\n[启动失败] 端口 {port} 已被占用（可能服务已经在运行）。")
            print(f"  先关掉占用 {port} 的进程，或用 --port 换一个端口。\n")
            _lifecycle_log("MCP_BIND_FAILED", port=port, errno=exc.errno)
            sys.exit(1)
        raise

    # 正常退出
    _lifecycle_log("MCP_STOPPED")


def main() -> None:
    """CLI 入口 — 解析参数并启动 MCP 服务。"""
    parser = argparse.ArgumentParser(description="启动所有 MCP 服务")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=DEFAULT_TRANSPORT,
        help=f"通信方式（默认: {DEFAULT_TRANSPORT}）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"HTTP 服务端口（默认: {DEFAULT_PORT}）",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_BIND_HOST,
        help=f"监听地址（默认: {DEFAULT_BIND_HOST}；0.0.0.0 = 接受局域网/远程访问）",
    )
    args = parser.parse_args()

    # 校验 --port 范围
    if args.port < 1 or args.port > 65535:
        print(f"错误：端口号无效（{args.port}），必须在 1-65535 之间。")
        sys.exit(1)

    # 校验 --host：IP 或主机名，不接受协议前缀/路径/端口
    bind_host = args.host.strip()
    if not bind_host or "://" in bind_host or any(c in bind_host for c in ("/", "\\", " ")):
        print(f"错误：监听地址无效（{args.host}），应为 IP 或主机名，不带协议/端口/路径。")
        sys.exit(1)

    if args.transport == "streamable-http":
        _setup_logging()
        _run_http_server(args.port, bind_host)
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
