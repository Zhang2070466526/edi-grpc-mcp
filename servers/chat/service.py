r"""聊天服务 — 会话管理、LLM 多轮调用、工具闭环、参数校验。

职责：
  - 会话创建/查询/清理（内存，2 小时 TTL，100 上限）
  - 构建带动态上下文的 system prompt
  - LLM 调用 → 工具执行 → 结果交回模型 → 最多 5 轮循环
  - 工具参数自动补齐（当前工程/task_id/"第一个"）
  - 重复调用保护、空参数拒绝

单例模式：ChatService.instance() 获取全局实例。
"""

from __future__ import annotations

import asyncio
import json as _json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_logger = logging.getLogger("chat_service")

import httpx
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# 工具函数：模块 import 触发 @mcp.tool 注册；个别函数直接调用（绕过 MCP 装饰器开销）
# ---------------------------------------------------------------------------
import servers.eda.project_manage  # noqa: E402
import servers.eda.simulation_components  # noqa: E402
from servers.eda.simulation import get_simulation_async_status  # noqa: E402
import servers.eda.design_export  # noqa: E402
import servers.eda.model_replace  # noqa: E402
import servers.eda.edi_launcher  # noqa: E402
import servers.turbocharts.compare_results  # noqa: E402
import servers.turbocharts.convert_raw  # noqa: E402, F401
from servers.multimodal_vision import register_image_url  # noqa: E402
from servers.settings import get_settings  # noqa: E402
from servers.metrics import record_tool_call  # noqa: E402

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------
_MAX_ROUNDS = 5          # 最多工具调用轮数
_MAX_MESSAGES = 30       # 每个会话最多保留消息数
_MAX_SESSIONS = 100      # 全局会话数上限
_SESSION_TTL = 7200      # 会话有效期 2 小时（秒）
_PRUNE_INTERVAL = 300    # 清理间隔 5 分钟
_MAX_MESSAGE_CHARS = 20_000   # 单条消息最大字符数
_MAX_SESSION_ID_CHARS = 128   # session_id 最大长度
_MAX_TOOL_CALLS_PER_ROUND = 8 # 单轮最多工具调用数
_MAX_TOOL_RESULT_CHARS = 100_000  # 工具返回最大字符数
_PENDING_ACTION_TTL = 300      # 待确认操作有效期 5 分钟

# 破坏性工具：Chat 层需用户确认后才执行（仅工具名匹配，参数条件在下方单独处理）
_DESTRUCTIVE_CHAT_TOOLS = {
    "delete_component_from_schematic",
    "delete_wire",
    "replace_schematic_components_from_csv",
    "replace_port_component",
    "load_schematic_from_file",   # 整体替换原理图，无条件确认
    "run_schematic_layout",       # 器件重排布 + 重布线并保存，覆盖现有布局
    "clear_schematic",               # 清空原理图，无条件确认
    "close_edi_project",
}

# 破坏性工具的必填参数（除 project_path，其已有自动补齐逻辑）。缺参拦截，避免生成 doomed 确认。
_DESTRUCTIVE_REQUIRED_ARGS = {
    "delete_wire": ("first_instance_name", "first_pin_index", "second_instance_name", "second_pin_index"),
    "delete_component_from_schematic": ("instance_name",),
    "replace_schematic_components_from_csv": ("input_csv_path",),
    "replace_port_component": ("target_instance_name", "replacement_component_type"),
    "load_schematic_from_file": ("schematic_path",),
    "run_schematic_layout": ("chains",),
}

# ---------------------------------------------------------------------------
# Chat 工具注册表 — 从 MCP 元数据自动生成，不手工维护第二套列表
# 排除：同步阻塞、ANSYS COM 依赖、需本地网表文件
# ---------------------------------------------------------------------------
_CHAT_EXCLUDED_TOOLS = {
    "simulate_netlist",          # 需要本地网表文件
    "open_hfss_project",         # ANSYS COM 依赖
    "close_hfss_project",
    "quit_aedt",
    "launch_aedt",
    "get_hfss_project_info",
    "start_hfss_analysis_async",
    "get_hfss_analysis_status",
    "get_hfss_solve_logs",       # 只能按 task_id 查，Chat 里提交不了 HFSS 任务、拿不到 id
    # 直接调 TR_Simulator.exe 跑 ADS 链路仿真：同步阻塞，不适合 Chat
    "run_tr_simulation",
}

# 需要增强描述的工具（补充使用注意事项）
_CHAT_TOOL_DESCRIPTIONS: dict[str, str] = {
    "turbocharts_convert": (
        "ADS RAW 转曲线图和 CSV。linename=<前缀>_<变量名>（dBm_S[2,1]），"
        "多条用 & 分隔禁用逗号；变量名大小写要与 RAW 一致。"
        "HB 多曲线/VSWR 多曲线会自动拆分 CSV。导出后看 curve_labels 与 warnings"
    ),
    "show_image": "读取本地图片，返回 MCP ImageContent（不要自行生成 MEDIA）",
    "analyze_image": (
        "调用视觉模型分析图片内容（会上传到第三方）。"
        "仅用户明确要求分析时调用，显示用 show_image。"
        "prompt 参数尽量具体，如'详细描述图中的曲线数据、文字标注、数值范围'"
    ),
    "open_document": (
        "打开本地文档：link 模式生成临时 HTTP 链接，local 模式系统默认程序打开。"
        "仅用户明确要求时调用，生成报告后不得自动打开"
    ),
    "delete_component_from_schematic": (
        "按实例名删除任意原理图器件及其连接线；删除直接由 EDI 执行"
    ),
    "set_component_active_state": (
        "确定性设置器件状态为 NORMAL、DISABLED 或 SHORTED，不是状态切换"
    ),
    "update_components_from_schematic": (
        "按实例名更新器件参数。SP/HB/XDB 支持校验，其他类型参数原样发送"
    ),
    "replace_port_component": (
        "替换端口器件类型（TermG-P_nToneG），服务端保留位置和连线"
    ),
    "get_simulation_component_schema": (
        "查询仿真控件支持的参数、类型和单位；配置控件前优先调用"
    ),
}


def _auto_build_chat_tools() -> tuple[dict[str, Any], list[dict]]:
    """从 MCP 工具注册表自动生成 Chat 工具映射和 OpenAI function-calling schema。

    FastMCP 的 t.parameters 已经是标准 JSON Schema，直接用作 function parameters。
    """
    from servers import mcp as _mcp
    from servers.utils import registered_tools

    tool_map: dict[str, Any] = {}
    schema: list[dict] = []

    for t in registered_tools(_mcp):
        if t.name in _CHAT_EXCLUDED_TOOLS:
            continue

        tool_map[t.name] = t.fn

        desc = _CHAT_TOOL_DESCRIPTIONS.get(t.name, t.description or "")
        schema.append({
            "type": "function",
            "function": {
                "name": t.name,
                "description": desc,
                "parameters": t.parameters or {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        })

    return tool_map, schema


CHAT_TOOL_MAP, CHAT_TOOLS_SCHEMA = _auto_build_chat_tools()

# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class Activity:
    """一次工具调用的摘要。"""
    tool: str
    label: str
    status: str          # "success" | "error"
    duration_ms: float = 0
    summary: str = ""     # 简短描述
    result: Any = None
    error: str = ""


@dataclass
class PendingAction:
    """待确认的破坏性操作。"""
    action_id: str
    tool_name: str
    arguments: dict[str, Any]
    summary: str
    created_at: float = field(default_factory=time.time)
    expires_at: float = 0.0

    def __post_init__(self):
        """未显式指定 expires_at 时按 TTL 计算过期时间。"""
        if not self.expires_at:
            self.expires_at = self.created_at + _PENDING_ACTION_TTL


@dataclass
class ChatSession:
    """会话状态。"""
    session_id: str
    messages: list[dict] = field(default_factory=list)
    current_project_path: str | None = None
    current_project_name: str | None = None
    last_folder_path: str | None = None
    last_simulation_task_id: str | None = None
    updated_at: float = field(default_factory=time.time)
    pending_action: PendingAction | None = None
    chat_lock: Any = field(default_factory=lambda: asyncio.Lock())


@dataclass
class ChatResponse:
    """Chat 响应数据类，包含回复文本、工具执行摘要、上下文和媒体。"""
    success: bool
    session_id: str
    request_id: str
    reply: str
    activities: list[dict] = field(default_factory=list)
    context: dict = field(default_factory=dict)
    media: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        """序列化为 dict，供 JSON 响应返回。"""
        return {
            "success": self.success,
            "session_id": self.session_id,
            "request_id": self.request_id,
            "reply": self.reply,
            "activities": self.activities,
            "context": self.context,
            "media": self.media,
        }


# ---------------------------------------------------------------------------
# 系统提示词
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = (
    "你是本地 EDI 工程助手，请使用中文回答。\n\n"
    "规则：\n"
    "1. 不得虚构文件路径、工程名称、元件或仿真结果。\n"
    "2. 工具必填参数缺失时，先询问用户，不要使用空字符串或猜测的路径调用。\n"
    "3. 如果提供了当前工程，\"当前工程\"\"这个工程\"均指该路径。\n"
    "4. 执行仿真时优先调用 start_simulation_async。仿真日志通过 FetchEvent 长连接增量推送，"\
    "用户询问\"当前日志\"\"仿真输出\"\"失败原因\"时，使用最近一次 task_id 调用 "\
    "get_simulation_async_result 获取 ads_output 分析。不得调用 LOG_EVENT，不得为查询日志重新启动仿真。\n"
    "5. 工具执行成功后，用自然语言概括结果，不要直接输出原始 JSON。\n"
    "6. 工具失败时说明失败原因和下一步，不要反复使用相同参数调用。\n"
    "7. 用户说\"第一个\"\"第二个\"时，根据最近一次工程列表解析。\n"
    "8. 除非用户要求，不展示内部工具名称、参数和调用细节。\n"
    "9. analyze_image 返回的图片分析结果，用 Markdown 结构化输出："
    "表格展示列表数据，加粗标题，分节呈现，不直接粘贴原始内容。\n"
    "10. 有数据时优先用表格，有代码时用代码块，有步骤时用有序列表。\n"
    "11. 调用工具有默认值或会产生输出文件时，先告知用户将采用的默认值或输出位置，"
    "并询问是否需要调整。例如：\"我将把原理图截图保存到 C:/screenshots/circuit.png，需要改位置请告诉我。\""
)


def _system_with_context(session: ChatSession) -> str:
    """拼接系统提示词 + 当前会话上下文（工程/目录/仿真任务）。"""
    ctx_parts = []
    if session.current_project_path:
        ctx_parts.append(f"当前工程：{session.current_project_name or session.current_project_path}")
    else:
        ctx_parts.append("当前工程：未选择")
    if session.last_folder_path:
        ctx_parts.append(f"最近扫描目录：{session.last_folder_path}")
    if session.last_simulation_task_id:
        ctx_parts.append(f"最近仿真任务：{session.last_simulation_task_id}")
    ctx = "\n".join(ctx_parts)
    return f"{_SYSTEM_PROMPT}\n\n当前上下文：\n{ctx}"


# ---------------------------------------------------------------------------
# 错误码
# ---------------------------------------------------------------------------

ERROR_CODES = {
    "MISSING_REQUIRED_ARGUMENT": "缺少必填参数",
    "INVALID_PATH": "路径格式不正确",
    "FILE_NOT_FOUND": "文件不存在",
    "EDA_GRPC_OFFLINE": "EDA gRPC 服务未启动",
    "TOOL_TIMEOUT": "工具执行超时",
    "TOOL_EXECUTION_FAILED": "工具执行失败",
    "DUPLICATE_TOOL_CALL": "重复调用保护",
    "TOOL_LOOP_LIMIT": "超过最大工具调用轮数",
    "SIMULATION_ALREADY_RUNNING": "工程已有仿真正在运行",
    "LLM_REQUEST_FAILED": "模型接口请求失败",
    "NO_CURRENT_PROJECT": "当前没有选定工程",
    # 独立仿真工具（servers/simulation_tool）与报告导出新增码
    "INVALID_REPORT_JSON": "报告数据不是合法 JSON 对象",
    "INVALID_OUTPUT_DIR": "输出目录无效",
    "EXE_NOT_FOUND": "独立仿真工具的 exe 不存在",
    "REPORT_EXPORT_FAILED": "报告导出失败",
    "OUTPUT_FILE_BUSY": "输出目录已有同名文件，请换新目录",
    "NO_LINKS": "至少需要一条链路",
    "LINK_JSON_INVALID": "链路 JSON 不合法",
    "SIMULATION_EXECUTION_FAILED": "TR 仿真执行失败",
    # 微波阶数评估：目标环境 scipy 不可用（Win7 精简环境 / 打包包内 import 或 DLL 加载失败）
    "DEPENDENCY_MISSING": "缺少可选依赖（阶数评估需要 scipy；请确认部署包已收全该依赖）",
    # 高频通用码（补：此前只在 MCP 侧返回，chat 里会显示裸英文码）
    "INVALID_PARAMETERS": "参数不合法",
    "PATH_NOT_FOUND": "路径不存在",
    "PROJECT_NOT_FOUND": "工程不存在",
    "PROJECT_NOT_OPEN": "工程未打开",
    "NO_SOLUTION": "指标不可达（需放宽要求或增加阶数）",
    "CURVE_NOT_FOUND": "曲线不存在（先用 list_result_curves 查）",
    "TOOL_NOT_FOUND": '工具不存在（用 describe_tool("") 查名字）',
    "COMPONENT_NOT_FOUND": "器件/实例不存在（先用 list_schematic_components 查）",
    "UNKNOWN_INDICATOR": "指标名不存在（用 describe_tool 查合法指标名）",
}


def _tool_error(code: str, detail: str = "") -> dict:
    """构建工具调用错误响应。"""
    return {
        "success": False,
        "error": {
            "code": code,
            "message": ERROR_CODES.get(code, code),
            "detail": detail,
        },
    }


# ---------------------------------------------------------------------------
# ChatService 单例
# ---------------------------------------------------------------------------

class ChatService:
    """聊天服务 — 单例，管理会话和工具调用闭环。"""

    _instance: ChatService | None = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        """初始化会话字典、会话锁和清理时间戳。"""
        self._sessions: dict[str, ChatSession] = {}
        self._session_lock = threading.Lock()
        self._last_prune = time.time()

    @classmethod
    def instance(cls) -> ChatService:
        """返回全局单例（双重检查锁）。"""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    # ── 会话管理 ──

    def _get_or_create(self, session_id: str) -> ChatSession | None:
        """获取已有会话，或新建。返回 None 表示 session_id 失效（如重启后）。"""
        self._prune()
        sid = session_id.strip() if session_id else ""
        with self._session_lock:
            if sid and sid in self._sessions:
                s = self._sessions[sid]
                s.updated_at = time.time()
                return s
            if sid:
                # 客户端携带了旧 session_id 但服务端已不存在（重启/TTL）
                return None
            # 空 session_id → 新建
            new_id = uuid.uuid4().hex[:12]
            s = ChatSession(session_id=new_id)
            self._sessions[new_id] = s
            return s

    def _prune(self) -> None:
        """按 TTL 清理过期会话，超过上限时删最旧的。"""
        now = time.time()
        if now - self._last_prune < _PRUNE_INTERVAL:
            return
        self._last_prune = now
        with self._session_lock:
            expired = [
                sid for sid, s in self._sessions.items()
                if not s.chat_lock.locked() and now - s.updated_at > _SESSION_TTL
            ]
            for sid in expired:
                del self._sessions[sid]
            # 超过上限则删最旧的（跳过正在持锁处理的会话，避免误删活跃会话）
            if len(self._sessions) > _MAX_SESSIONS:
                idle = [sid for sid, s in self._sessions.items()
                        if not s.chat_lock.locked()]
                idle.sort(key=lambda sid: self._sessions[sid].updated_at)
                excess = len(self._sessions) - _MAX_SESSIONS
                for sid in idle[:excess]:
                    del self._sessions[sid]

    # ── 主入口 ──

    async def chat(self, session_id: str, message: str) -> ChatResponse:
        """主入口：输入校验 → 会话锁串行 → 处理确认/正常消息。"""
        request_id = uuid.uuid4().hex[:12]

        # ── 输入校验 ──
        if len(session_id) > _MAX_SESSION_ID_CHARS:
            return ChatResponse(success=False, session_id="", request_id=request_id,
                                reply="session_id 过长。")
        if len(message) > _MAX_MESSAGE_CHARS:
            return ChatResponse(success=False, session_id=session_id,
                                request_id=request_id,
                                reply=f"消息过长（最大 {_MAX_MESSAGE_CHARS} 字符）。")

        session = self._get_or_create(session_id)
        if session is None:
            # 旧 session 失效（重启/过期），自动创建新会话，对用户透明
            _logger.info("MCP_SESSION_NOT_FOUND session=%s — auto-creating new", session_id[:12])
            session = self._get_or_create("")
            session_id = session.session_id  # 更新为新 session_id

        # ── 会话锁：同 session 串行（先锁，再处理确认/正常消息）──
        try:
            await asyncio.wait_for(session.chat_lock.acquire(), timeout=10)
        except asyncio.TimeoutError:
            return ChatResponse(success=False, session_id=session.session_id,
                                request_id=request_id,
                                reply="当前会话正在处理上一条请求，请稍后重试。")

        try:
            # 确认处理：在锁内原子取走 pending
            if session.pending_action:
                pending = session.pending_action
                msg_lower = _norm_confirmation(message)
                if self._is_confirmation(msg_lower, pending):
                    session.pending_action = None  # 原子取走
                    return await self._execute_pending(session, pending, request_id)
                if _is_cancel(msg_lower):
                    session.pending_action = None
                    return ChatResponse(success=True, session_id=session.session_id,
                                        request_id=request_id, reply="已取消操作。")
                # 消息不匹配 — 再次提示
                return ChatResponse(success=True, session_id=session.session_id,
                                    request_id=request_id,
                                    reply=_confirmation_text(pending))
            return await self._chat_locked(
                session, message, request_id,
            )
        finally:
            session.chat_lock.release()

    async def _chat_locked(
        self, session: ChatSession, message: str, request_id: str,
    ) -> ChatResponse:
        """已持会话锁：执行多轮 LLM 工具调用闭环（最多 _MAX_ROUNDS 轮）。"""
        activities: list[Activity] = []
        called_fingerprints: set[str] = set()
        media: list[dict] = []
        t_start = time.time()

        _logger.info("request=%s session=%s chat started msg_len=%d",
                      request_id, session.session_id[:12], len(message))

        # 构建 messages
        system_content = _system_with_context(session)
        if not session.messages or session.messages[0].get("role") != "system":
            session.messages.insert(0, {"role": "system", "content": system_content})
        else:
            session.messages[0]["content"] = system_content
        session.messages.append({"role": "user", "content": message})

        llm_cfg = get_settings()
        api_key = llm_cfg.llm_api_key
        base_url = llm_cfg.llm_base_url
        model = llm_cfg.llm_model

        if not all([api_key, base_url, model]):
            return ChatResponse(
                success=False, session_id=session.session_id,
                request_id=request_id,
                reply="Chat 不可用。请在 .env 中配置 LLM_API_KEY / LLM_BASE_URL / LLM_MODEL。",
            )

        try:
            async with httpx.AsyncClient(timeout=120) as client:
                for _round in range(_MAX_ROUNDS):
                    resp = await client.post(
                        f"{base_url}/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model,
                            "max_tokens": 2048,
                            "messages": session.messages,
                            "tools": CHAT_TOOLS_SCHEMA,
                        },
                    )

                    if resp.status_code != 200:
                        _logger.error("request=%s llm_status=%d body=%s",
                                      request_id, resp.status_code, resp.text[:500])
                        return ChatResponse(
                            success=False, session_id=session.session_id,
                            request_id=request_id,
                            reply=f"LLM 调用失败: {resp.status_code}: {resp.text[:200]}",
                        )

                    data = resp.json()
                    choice = (data.get("choices") or [{}])[0]
                    msg = choice.get("message", {})
                    assistant_text = msg.get("content", "")
                    tool_calls = msg.get("tool_calls", [])

                    # 无 tool_calls → 最终回复
                    if not tool_calls:
                        session.messages.append({
                            "role": "assistant",
                            "content": assistant_text or "操作已完成。",
                        })
                        self._trim_messages(session)
                        _logger.info("request=%s chat finished rounds=%d total_duration=%dms",
                                     request_id, _round + 1,
                                     round((time.time() - t_start) * 1000))
                        return ChatResponse(
                            success=True, session_id=session.session_id,
                            request_id=request_id,
                            reply=assistant_text or "操作已完成。",
                            media=media, activities=[a.__dict__ for a in activities],
                            context=self._build_context(session),
                        )

                    # 单轮工具数上限
                    if len(tool_calls) > _MAX_TOOL_CALLS_PER_ROUND:
                        return ChatResponse(
                            success=False, session_id=session.session_id,
                            request_id=request_id,
                            reply=f"模型一次请求了过多操作（{len(tool_calls)} 个），已停止。",
                        )

                    # 破坏性工具检查：必须是本轮唯一调用
                    destructive = []
                    for tc in tool_calls:
                        fn = tc.get("function", {})
                        name = fn.get("name", "")
                        args = _safe_json(fn.get("arguments", "{}"))
                        if name in _DESTRUCTIVE_CHAT_TOOLS:
                            destructive.append(tc)
                    if destructive:
                        if len(tool_calls) > 1:
                            return ChatResponse(
                                success=False, session_id=session.session_id,
                                request_id=request_id,
                                reply="破坏性操作不能与其他操作同时执行，请单独请求。",
                            )
                        tc = destructive[0]
                        fn = tc.get("function", {})
                        tool_name = fn.get("name", "")
                        tool_args = _safe_json(fn.get("arguments", "{}"))
                        is_valid, validation_result = self._validate(tool_name, tool_args, session)
                        if not is_valid:
                            return ChatResponse(success=False, session_id=session.session_id,
                                                request_id=request_id,
                                                reply=f"参数校验失败: {validation_result.get('error', {}).get('detail', '')}",
                                                context=self._build_context(session))
                        # 清空原理图：Chat 层补 confirm_clear=True，不信任模型传入
                        if tool_name == "clear_schematic":
                            validation_result["confirm_clear"] = True
                        pending = _create_pending(tool_name, validation_result)
                        session.pending_action = pending
                        return ChatResponse(
                            success=True, session_id=session.session_id,
                            request_id=request_id,
                            reply=_confirmation_text(pending),
                            context=self._build_context(session),
                        )

                    # 有 tool_calls → 写入历史并执行
                    session.messages.append({
                        "role": "assistant",
                        "content": assistant_text or "",
                        "tool_calls": tool_calls,
                    })

                    for tc in tool_calls:
                        fn = tc.get("function", {})
                        tool_name = fn.get("name", "")
                        tool_args = _safe_json(fn.get("arguments", "{}"))

                        is_valid, validation_result = self._validate(
                            tool_name, tool_args, session
                        )
                        act = Activity(
                            tool=tool_name,
                            label=_tool_label(tool_name),
                            status="success" if is_valid else "error",
                        )
                        t0 = time.time()

                        if not is_valid:
                            act.error = validation_result.get("error", {}).get("detail", "")
                            act.status = "error"
                            act.result = validation_result
                            tool_result = validation_result
                        else:
                            # 重复调用保护 — 仅限本轮，下一条用户消息重置
                            if _is_duplicate_tool_call(called_fingerprints, tool_name, validation_result):
                                act.status = "error"
                                act.error = "本轮对话中相同参数重复调用"
                                tool_result = _tool_error("DUPLICATE_TOOL_CALL")
                            else:
                                try:
                                    func = CHAT_TOOL_MAP[tool_name]
                                    result = await asyncio.to_thread(func, **validation_result)
                                    # 将 TextContent 列表转为纯文本，避免 JSON 序列化报错
                                    if isinstance(result, list):
                                        act.result = "\n".join(r.text for r in result if hasattr(r, "text"))
                                    else:
                                        act.result = result
                                    if isinstance(result, dict) and not result.get("success", True):
                                        act.status = "error"
                                        act.error = result.get("message", "")
                                    self._update_context(session, tool_name, validation_result, result)
                                    tool_result = result
                                except Exception as exc:
                                    act.status = "error"
                                    act.error = str(exc)
                                    tool_result = _tool_error("TOOL_EXECUTION_FAILED", str(exc))

                        act.duration_ms = round((time.time() - t0) * 1000)
                        act.summary = _result_summary(act)

                        # 记录运行时指标（次数/失败/耗时，供 /metrics 端点）
                        record_tool_call(tool_name, act.status == "success", act.duration_ms)

                        # 结构化日志：tool/request_id/duration/success + 脱敏 args（路径只记 basename）
                        _logger.info("request=%s tool=%s duration_ms=%d success=%s args=%s",
                                     request_id, tool_name, act.duration_ms, act.status == "success",
                                     _safe_args(validation_result))

                        # show_image：用原始 image_path 注册 HTTP URL 供前端渲染
                        if tool_name == "show_image" and act.status == "success":
                            img_path = validation_result.get("image_path", "")
                            if img_path:
                                try:
                                    image_url = register_image_url(img_path)
                                except (OSError, ValueError):
                                    image_url = ""  # 注册失败不阻断对话，只少一张预览
                                if image_url:
                                    media.append({"type": "image", "url": image_url, "name": Path(img_path).name})

                        activities.append(act)

                        # 工具结果交回模型（截断过长内容）
                        serialized = _serialize_result(tool_result)
                        session.messages.append({
                            "role": "tool",
                            "tool_call_id": tc.get("id", ""),
                            "name": tool_name,
                            "content": serialized,
                        })

                # 超过最大轮数
                _logger.warning("request=%s tool loop limit reached rounds=%d",
                                request_id, _MAX_ROUNDS)
                return ChatResponse(
                    success=False, session_id=session.session_id,
                    request_id=request_id,
                    reply=f"工具调用轮数超过上限（{_MAX_ROUNDS} 轮），请简化你的问题或补充必要信息。",
                    media=media, activities=[a.__dict__ for a in activities],
                    context=self._build_context(session),
                )

        except httpx.RequestError as exc:
            _logger.error("request=%s llm_request_failed error=%s", request_id, exc)
            return ChatResponse(
                success=False, session_id=session.session_id,
                request_id=request_id,
                reply=f"模型接口连接失败: {exc}",
            )
        except Exception:
            _logger.exception("request=%s chat internal error", request_id)
            return ChatResponse(
                success=False, session_id=session.session_id,
                request_id=request_id,
                reply="聊天服务内部错误，请重试。",
                media=media, activities=[a.__dict__ for a in activities],
            )

    # ── 工具校验 ──

    def _validate(self, tool_name: str, args: dict, session: ChatSession) -> tuple[bool, dict]:
        """校验工具参数，必要时自动补齐。返回 (is_valid, args_or_error_dict)。"""
        func = CHAT_TOOL_MAP.get(tool_name)
        if func is None:
            return False, _tool_error("TOOL_EXECUTION_FAILED", f"未知工具: {tool_name}")

        # 通用：空字符串拒绝
        for key, val in args.items():
            if isinstance(val, str) and val.strip() == "":
                if key in ("project_path", "folder_path", "netlist_path",
                           "raw_path", "img_path", "csv_path", "image_path",
                           "component_uuid", "instance_name", "curve"):
                    return False, _tool_error("MISSING_REQUIRED_ARGUMENT",
                                              f"{key} 不能为空，请提供正确的 {key}")

        # 自动补齐 project_path（仅对需要工程路径的工具）
        _PROJECT_PATH_TOOLS = {
            "open_edi_project", "close_edi_project",
            "get_project_summary", "analyze_variables",
            "capture_schematic", "export_project_netlist",
            "start_simulation_async",
            "list_schematic_components", "get_schematic_component_info",
            "update_components_from_schematic",
            "delete_component_from_schematic", "set_component_active_state",
            "replace_schematic_components_from_csv",
            "replace_port_component", "attach_out_component",
            "load_schematic_from_file",
        }
        if tool_name in _PROJECT_PATH_TOOLS:
            if not args.get("project_path"):
                if session.current_project_path:
                    args = dict(args, project_path=session.current_project_path)
                else:
                    return False, _tool_error("NO_CURRENT_PROJECT",
                                              "当前没有选定工程，请先提供工程路径或让我扫描目录")

        # 自动补齐仿真 task_id
        if tool_name in ("get_simulation_async_status", "get_simulation_async_result"):
            if not args.get("task_id"):
                if session.last_simulation_task_id:
                    args = dict(args, task_id=session.last_simulation_task_id)
                else:
                    return False, _tool_error("MISSING_REQUIRED_ARGUMENT",
                                              "没有可查询的仿真任务，请先执行 start_simulation_async")

        # 破坏性工具必填参数校验（除 project_path）：缺参拦截，避免生成 doomed 确认
        required = _DESTRUCTIVE_REQUIRED_ARGS.get(tool_name)
        if required:
            for req in required:
                val = args.get(req)
                if val is None or (isinstance(val, str) and not val.strip()):
                    return False, _tool_error("MISSING_REQUIRED_ARGUMENT",
                                              f"{tool_name} 缺少必填参数 {req}")

        return True, args

    # ── 上下文更新 ──

    def _update_context(self, session: ChatSession, tool_name: str, args: dict, result: Any) -> None:
        """工具执行成功后更新会话上下文。"""
        if not isinstance(result, dict) or not result.get("success"):
            return

        if tool_name == "list_epp_projects":
            session.last_folder_path = args.get("folder_path")

        elif tool_name == "open_edi_project":
            session.current_project_path = args.get("project_path")
            session.current_project_name = (
                Path(args["project_path"]).stem if args.get("project_path") else None
            )

        elif tool_name == "close_edi_project":
            session.current_project_path = None
            session.current_project_name = None

        elif tool_name == "start_simulation_async":
            task_id = result.get("task_id")
            if task_id:
                session.last_simulation_task_id = task_id

    # ── 上下文导出 ──

    # ── 破坏性工具确认（ChatService 方法）──

    def _is_confirmation(self, text: str, pending: PendingAction) -> bool:
        """判断用户输入是否为确认（肯定词或「确认 action_id」）。"""
        norm = _norm_confirmation(text)
        return norm in _CONFIRM_WORDS or norm == f"确认 {pending.action_id}"

    async def _execute_pending(
        self, session: ChatSession, pending: PendingAction, request_id: str,
    ) -> ChatResponse:
        """执行已确认的破坏性操作（过期则拒绝）。"""
        if time.time() > pending.expires_at:
            return ChatResponse(success=False, session_id=session.session_id,
                                request_id=request_id, reply="操作已过期，请重新发起。")
        func = CHAT_TOOL_MAP.get(pending.tool_name)
        if func is None:
            return ChatResponse(success=False, session_id=session.session_id,
                                request_id=request_id,
                                reply=f"未知工具: {pending.tool_name}")
        try:
            result = await asyncio.to_thread(func, **pending.arguments)
        except Exception as exc:
            return ChatResponse(success=False, session_id=session.session_id,
                                request_id=request_id, reply=f"执行失败: {exc}")

        # 判断工具实际是否成功
        tool_success = isinstance(result, dict) and bool(result.get("success"))
        result_text = _json.dumps(result, ensure_ascii=False)
        if len(result_text) > 2000:
            result_text = result_text[:2000] + "\n...[truncated]"
        reply = f"操作已完成。\n\n```json\n{result_text}\n```" if tool_success \
            else f"操作执行失败。\n\n```json\n{result_text}\n```"

        # 更新上下文 + 记录活动
        self._update_context(session, pending.tool_name, pending.arguments, result)

        return ChatResponse(
            success=tool_success, session_id=session.session_id,
            request_id=request_id, reply=reply,
            context=self._build_context(session),
        )

    def _build_context(self, session: ChatSession) -> dict:
        """构建响应中的上下文（当前工程/仿真状态/日志尾部）。"""
        sim_status = None
        sim_ads_output = ""
        sim_log_complete = False
        if session.last_simulation_task_id:
            try:
                status_result = get_simulation_async_status(session.last_simulation_task_id, log_mode="tail")
                sim_status = status_result.get("status")
                sim_ads_output = status_result.get("ads_output", "")
                sim_log_complete = status_result.get("log_complete", False)
            except Exception:
                pass
        return {
            "current_project_name": session.current_project_name,
            "simulation_task_id": session.last_simulation_task_id,
            "simulation_status": sim_status,
            "simulation_ads_output_tail": sim_ads_output,
            "simulation_log_complete": sim_log_complete,
        }

    # ── 消息裁剪 ──

    def _trim_messages(self, session: ChatSession) -> None:
        """按完整轮次裁剪，不从 tool_calls 中间切断。"""
        messages = session.messages
        if len(messages) <= _MAX_MESSAGES:
            return

        system_msgs = [m for m in messages if m.get("role") == "system"]
        conversation = [m for m in messages if m.get("role") != "system"]

        # 从截断点向前查找最近的 user 消息边界
        start = max(0, len(conversation) - _MAX_MESSAGES)
        while start > 0 and conversation[start].get("role") != "user":
            start -= 1

        session.messages = system_msgs + conversation[start:]


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------

def _is_duplicate_tool_call(
    called: set[str],
    tool_name: str,
    arguments: dict[str, Any],
) -> bool:
    """检查本轮是否已用相同参数调用过该工具。"""
    fingerprint = (
        f"{tool_name}:"
        f"{_json.dumps(arguments, sort_keys=True, ensure_ascii=False)}"
    )
    if fingerprint in called:
        return True
    called.add(fingerprint)
    return False


def _safe_json(raw: str) -> dict:
    """安全解析 JSON，解析失败返回空 dict。"""
    try:
        val = _json.loads(raw)
        return val if isinstance(val, dict) else {}
    except (_json.JSONDecodeError, TypeError):
        return {}


_TOOL_LABELS: dict[str, str] = {
    "list_epp_projects": "扫描工程",
    "open_edi_project": "打开工程",
    "close_edi_project": "关闭工程",
    "analyze_variables": "分析变量",
    "create_project": "创建工程",
    "batch_query_component_rf_params": "批量查型号",
    "list_schematic_components": "实时器件列表",
    "get_schematic_component_info": "查器件详情",
    "get_project_summary": "工程概览",
    "start_simulation_async": "启动异步仿真",
    "get_simulation_async_status": "查询仿真状态",
    "get_simulation_async_result": "获取仿真结果",
    "simulate_netlist": "仿真网表",
    "export_project_netlist": "导出网表",
    "capture_schematic": "截图原理图",
    "export_schematic_components_to_csv": "导出器件CSV",
    "get_signal_chain": "信号链追踪",
    "replace_schematic_components_from_csv": "批量替换模型",
    "get_model_category_params": "模型分类",
    "search_public_models": "搜公共模型",
    "search_personal_models": "搜个人模型",
    "add_performance_component": "放性能器件",
    "design_schematic_topology": "拓扑设计",
    "design_chip": "软IP设计",
    "update_components_from_schematic": "更新仿真器件",
    "delete_component_from_schematic": "删除器件",
    "set_component_active_state": "设置器件状态",
    "get_simulation_component_schema": "控件参数",
    "attach_out_component": "挂载Out器件",
    "replace_port_component": "替换端口",
    "load_schematic_from_file": "替换原理图",
    "list_ideal_components": "理想器件",
    "add_ideal_component": "加理想器件",
    "clear_schematic": "清空原理图",
    "add_wire": "连线",
    "delete_wire": "删除连线",
    "update_schematic_components_transform": "批量变换",
    "get_schematic_layout_endpoints": "布局端点",
    "run_schematic_layout": "优化布局",
    "create_workspace": "创建工作区",
    "switch_workspace": "切换工作区",
    "get_current_workspace_path": "当前工作区",
    "get_current_workspace_summary": "工作区概要",
    "launch_edi": "启动EDI",
    "get_service_status": "服务状态",
    "get_service_logs": "服务日志",
    "list_eda_tasks": "仿真任务列表",
    "list_result_curves": "RAW曲线列表",
    "turbocharts_convert": "RAW转曲线图",
    "compare_simulation_results": "对比仿真结果",
    "draw_chart": "绘图",
    "fetch_artifact": "取产物",
    "show_image": "显示图片",
    "analyze_image": "分析图片",
    "open_document": "打开文档",
    "run_tr_simulation": "TR链路仿真",
    "run_mixer_simulation": "混频仿真",
    "start_mixer_simulation_async": "提交混频仿真",
    "get_mixer_simulation_status": "查询混频任务",
    "cancel_mixer_simulation": "取消排队的混频任务",
    "preflight_mixer_simulation": "混频仿真预检",
    "find_netlist_paths": "网表寻路",
    "export_simulation_report": "导出报告",
    "open_hfss_project": "打开HFSS",
    "close_hfss_project": "关闭HFSS",
    "quit_aedt": "退出AEDT",
    "launch_aedt": "启动AEDT",
    "get_hfss_project_info": "HFSS信息",
    "start_hfss_analysis_async": "HFSS异步仿真",
    "get_hfss_analysis_status": "HFSS仿真状态",
    "export_hfss_snp": "HFSS导出S参数",
    "hfss_task_list": "HFSS任务列表",
    "hfss_task_cancel": "HFSS取消任务",
    "launch_laspcem": "启动LASPCEM",
    "open_laspcem_project": "打开LASPCEM",
    "close_laspcem_project": "关闭LASPCEM",
    "export_laspcem_snp": "导出S参数",
    "build_laspcem_report": "建报告",
    "import_aedt_as_sem": "导入AEDT",
    "get_laspcem_setup": "求解设置",
    "run_laspcem_solve_async": "LASPCEM求解",
    "laspcem_solve_query": "求解查询",
    "laspcem_task_cancel": "取消任务",
    "laspcem_task_list": "任务列表",
    "laspcem_cleanup_orphans": "清理残留",
    "run_laspcem_solve_batch_async": "LASPCEM批量求解",
    "modeling_capabilities": "建模能力",
    "modeling_get": "建模属性",
    "modeling_get_input_spec": "建模数据要求",
    "modeling_run": "提交建模",
    "modeling_status": "建模进度",
    "modeling_list_tasks": "建模任务",
    "modeling_cancel": "取消建模",
    "cst_solve_async": "CST求解",
    "cst_solve_query": "CST求解查询",
    "cst_export_snp": "CST导出S参数",
    "cst_export_farfield": "CST导出远场方向图",
    "cst_export_farfield_query": "CST导出远场查询",
    "cst_get_model_info": "CST模型信息",
    "cst_open_project": "打开CST",
    "cst_list_results": "CST结果列表",
    "cst_plot_farfield": "CST远场图",
    "cst_task_list": "CST任务列表",
    "cst_task_cancel": "CST取消任务",
    "cst_scan_folder": "CST批量体检",
    "calculate_cascade": "级联计算",
    "calculate_transline": "传输线计算",
    "design_wilkinson": "功分器设计",
    "filter_order_lowpass": "低通阶数",
    "filter_order_highpass": "高通阶数",
    "filter_order_bandstop": "带阻阶数",
    "filter_order_bandpass": "带通阶数",
    "wilkinson_marchand_order": "功分器阶数",
    "analyze_mixer_spur": "混频杂散",
    "calculate_rf_dynamic_range": "动态范围",
    "compare_snp": "S参数对比",
    "check_snp_spec": "S参数规格验收",
    "list_simulation_history": "跨引擎仿真历史",
    "check_tool_readiness": "查询工具运行条件",
    "design_matching_network": "匹配网络",
    "get_components_static_params": "器件固有参数",
    "describe_tool": "查工具",
}


def _safe_args(args: dict) -> dict:
    """脱敏 args：路径值只保留 basename（不暴露完整路径中的用户名）。"""
    return {
        k: (Path(v).name if isinstance(v, str) and ("\\" in v or "/" in v) else v)
        for k, v in args.items()
    }


def _tool_label(name: str) -> str:
    """返回工具的中文显示标签。"""
    return _TOOL_LABELS.get(name, name)


# ── 破坏性工具确认（ChatService 方法）──

_CONFIRM_WORDS: set[str] = {"确认", "是", "yes", "ok", "执行", "继续", "confirm", "好的", "可以", "行"}
_CANCEL_WORDS: set[str] = {"取消", "不要执行", "no", "cancel"}


def _norm_confirmation(text: str) -> str:
    """归一化确认输入（去空格、小写），用于匹配确认/取消词。"""
    return " ".join(text.strip().lower().split())


def _create_pending(tool_name: str, args: dict) -> PendingAction:
    """为破坏性操作生成待确认对象（含 action_id 和操作摘要）。"""
    summary = {
        "delete_component_from_schematic":
            f"从工程中删除器件 {args.get('instance_name', '?')} 及其连接线",
        "replace_schematic_components_from_csv":
            f"使用 {args.get('csv_path', '?')} 批量替换工程模型",
        "close_edi_project":
            f"关闭工程 {args.get('project_path', '?')} 并保存修改",
        "replace_port_component":
            f"替换端口器件 {args.get('target_instance_name', '?')} 为 {args.get('replacement_component_type', '?')}",
        "load_schematic_from_file":
            f"用 {args.get('schematic_path', '?')} 整体替换当前原理图",
    }.get(tool_name, f"执行 {tool_name}")
    return PendingAction(
        action_id=uuid.uuid4().hex[:8],
        tool_name=tool_name,
        arguments=args,
        summary=summary,
    )


def _confirmation_text(pending: PendingAction) -> str:
    """生成破坏性操作的确认提示文案。"""
    target = {
        "delete_component_from_schematic": f"{pending.summary}。此操作无法由 MCP 自动恢复。",
        "replace_schematic_components_from_csv": f"{pending.summary}。此操作将修改工程中的模型。",
        "close_edi_project": f"{pending.summary}。保存后无法撤销。",
        "replace_port_component": f"{pending.summary}。此操作将替换器件并重新连线。",
        "load_schematic_from_file": f"{pending.summary}。当前原理图将被整体替换，原内容丢失。",
    }.get(pending.tool_name, pending.summary)
    return (
        f"⚠️ **确认操作**\n\n{target}\n\n"
        f"回复 **确认** 继续，或回复 **取消** 放弃。"
    )


def _is_cancel(text: str) -> bool:
    """检查用户输入是否为取消操作。"""
    return _norm_confirmation(text) in _CANCEL_WORDS


def _serialize_result(result: Any) -> str:
    """序列化工具结果为字符串，超过限制截断。"""
    if isinstance(result, list):
        text_parts = []
        for item in result:
            if hasattr(item, "text"):
                text_parts.append(item.text)
        serialized = "\n".join(text_parts) if text_parts else _json.dumps(result, ensure_ascii=False)
    else:
        serialized = _json.dumps(result, ensure_ascii=False)
    if len(serialized) > _MAX_TOOL_RESULT_CHARS:
        serialized = serialized[:_MAX_TOOL_RESULT_CHARS] + "\n...[tool result truncated]"
    return serialized


def _result_summary(act: Activity) -> str:
    """根据 Activity 生成简洁结果摘要。"""
    if act.status == "error":
        return act.error or "执行失败"
    r = act.result
    if isinstance(r, dict):
        if r.get("success"):
            # 列表类工具只有「顶层复数键 + total」，`count` 已删除
            if "projects" in r:
                return f"找到 {r.get('total', len(r['projects']))} 个工程"
            if "components" in r:
                return f"共 {r.get('total', len(r['components']))} 个元件"
            if "tasks" in r:
                return f"{r.get('total', len(r['tasks']))} 个任务"
            if "count" in r:
                return f"找到 {r['count']} 个工程"
            if "total" in r:
                return f"共 {r['total']} 个元件"
            if "task_id" in r:
                return f"任务: {r['task_id']}"
            return "OK"
        return r.get("message", "执行失败")[:80]
    return "OK"
