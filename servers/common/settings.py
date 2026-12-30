"""统一配置加载 — 基于 pydantic-settings 的 BaseSettings，集中管理所有环境变量。

所有模块通过 get_settings() 获取配置，不直接读 os.getenv。
配置一经加载不可变（frozen），类型自动转换（str/int/bool），
字段范围用 Field 声明并校验；业务级格式校验见 validate()。

使用方式：
    from servers.common.settings import get_settings
    s = get_settings()
    print(s.eda_grpc_server)

注意：字段名（小写下划线）会按大小写不敏感匹配环境变量（如 eda_grpc_server ↔ EDA_GRPC_SERVER）。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# .env 固定为项目根目录（servers/ 的上一级），避免依赖当前工作目录。
# frozen（打包）模式下 .env 在 exe 同级，由 start_servers.py 的 load_dotenv 提前加载到环境变量；
# 此处 env_file 指向不存在的路径会被 BaseSettings 静默忽略，仍能读到已加载的环境变量。
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

_logger = logging.getLogger("settings")


class Settings(BaseSettings):
    """MCP 服务全部配置，frozen 单例。

    字段按类别分组：服务器、路径、LLM、视觉、报告、工作区。
    路径类字段空字符串 = 未设置 = 自动检测（自动检测逻辑由各模块自行实现）。
    """

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        frozen=True,
        extra="ignore",
    )

    # ── 服务器 ──
    eda_grpc_server: str = "127.0.0.1:50055"
    mcp_port: int = Field(default=50026, ge=1, le=65535)
    mcp_transport: str = "streamable-http"
    mcp_stateless_http: bool = True
    # 进程白名单：只放行精确匹配这些条目的进程访问 /mcp（逗号分隔，可填 exe 路径或命令行关键词）；留空禁用。
    # 默认写死 hermes_cli.main + edi-agent-service.exe；要关闭或放行其它进程用环境变量覆盖/置空。
    mcp_allowed_processes: str = "hermes_cli.main,edi-agent-service.exe"
    # 隐藏工具开关：
    #   0 = 全量暴露（默认）；
    #   1 = 下架内部工具（registry_server._INTERNAL_TOOLS 黑名单，依赖 EDI）；
    #   2 = 只保留「内部工具 + 无依赖计算工具」（白名单），其余（ANSYS/CST/LASPCEM/图片/文档等）全下架；
    #   3 = 下架软 IP（design_chip）+ LASPCEM 电磁仿真工具。
    # 下架对智能体彻底不可见（列表/describe/按名调用都感知不到），代码保留、可逆。
    mcp_hide_internal_tools: int = 0

    # ── 远程访问（默认值即现状：仅本机、行为与旧版完全一致）──
    # 监听地址：127.0.0.1 = 仅本机（默认）；0.0.0.0 = 接受局域网/远程访问
    mcp_bind_host: str = "127.0.0.1"
    # 额外允许的 Host 头（逗号分隔），用于自动枚举不到的名字（反代域名等）；留空 = 不追加
    mcp_extra_allowed_hosts: str = ""
    # 进程探针中间件：无白名单时打印 /mcp 来源进程（唯一审计线索），False = 关闭
    mcp_probe_enabled: bool = True

    # ── 路径（环境变量覆盖优先，空字符串 = 未设置 = 自动检测）──
    edi_path: str = ""
    turbocharts_path: str = ""
    aedt_path: str = ""
    laspcem_path: str = ""
    # 空字符串 = 自动检测：打包态从 exe 目录往上找 EDI 安装根再拼 logs / simulation_tool
    edi_log_dir: str = ""
    # 独立仿真工具目录（Report_Exporter / TR_Simulator / Mixer_Simulator / drawtool 固定目录）
    simulation_tool_dir: str = ""
    # 默认产物目录：工具生成产物（截图/图表/报告/CSV）时，调用方没传输出路径就落到这里。
    # 空字符串 = 默认系统临时目录下 mcp_result/（%TEMP%/mcp_result）；可用 MCP_RESULT_DIR 环境变量覆盖。
    mcp_result_dir: str = ""
    # 异步仿真历史数据库，可按部署实例覆盖。默认保存在服务账户的 LOCALAPPDATA 下。
    mcp_task_history_path: str = ""

    # ── LLM / Chat ──
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""

    # ── 视觉分析 ──
    vision_api_key: str = ""
    vision_base_url: str = ""
    vision_model: str = ""
    vision_timeout: int = Field(default=45, ge=5, le=120)
    vision_max_mb: int = Field(default=10, ge=1, le=100)

    def validate(self) -> list[str]:
        """业务级格式校验，返回问题列表。致命格式错误（EDA_GRPC_SERVER 缺 :）直接 raise ValueError，其余仅打印警告。"""
        issues: list[str] = []
        # ── gRPC 地址格式（host:port）──
        if ":" not in self.eda_grpc_server:
            raise ValueError(f"EDA_GRPC_SERVER 格式无效（需要 host:port）: {self.eda_grpc_server}")
        host, port_str = self.eda_grpc_server.rsplit(":", 1)
        try:
            port = int(port_str)
            if port < 1 or port > 65535:
                issues.append(f"EDA_GRPC_SERVER 端口越界: {port}")
        except ValueError:
            issues.append(f"EDA_GRPC_SERVER 端口不是整数: {port_str}")
        # ── 传输方式 ──
        if self.mcp_transport not in ("stdio", "streamable-http"):
            issues.append(f"MCP_TRANSPORT 不支持（streamable-http / stdio）: {self.mcp_transport}")
        # ── 监听地址格式（IP 或主机名，不带协议/端口/路径）──
        _bind = self.mcp_bind_host.strip()
        if not _bind:
            issues.append("MCP_BIND_HOST 不能为空")
        elif _bind not in ("::",) and "://" in _bind:
            issues.append(f"MCP_BIND_HOST 不应带协议前缀: {_bind}")
        elif any(c in _bind for c in ("/", "\\")):
            issues.append(f"MCP_BIND_HOST 不应带路径: {_bind}")
        return issues


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """返回全局唯一配置单例（lru_cache 缓存）。"""
    return Settings()
