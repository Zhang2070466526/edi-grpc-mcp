"""工具领域分类表 —— 供 describe_tool 分组视图 / chat 工具浏览器共用。

把「模块前缀 → (一级分组, 二级领域)」的映射集中放这里，避免两处各维护一份
（describe_tool 空 name 分组、chat /tools/grouped 都要按同一套口径分）。
"""

from __future__ import annotations

#: 模块前缀 → (一级分组, 二级领域)；匹配不到回「其他」
TOOL_CLASSIFY: list[tuple[str, str, str]] = [
    # ── EDI · gRPC 通信（直接 call_grpc）──
    ("servers.eda.project_manage", "EDI · gRPC", "工程管理"),
    ("servers.eda.simulation", "EDI · gRPC", "仿真"),
    ("servers.eda.simulation_components", "EDI · gRPC", "仿真器件"),
    ("servers.eda.design_export", "EDI · gRPC", "导出与分析"),
    ("servers.eda.signal_chain", "EDI · gRPC", "信号链"),
    ("servers.eda.model_replace", "EDI · gRPC", "模型替换"),
    ("servers.eda.model_library", "EDI · gRPC", "模型库"),
    ("servers.eda.soft_ip", "EDI · gRPC", "软 IP"),
    ("servers.eda.edi_launcher", "EDI · gRPC", "启动/诊断"),
    ("servers.tasks.task_history", "自描述", "任务与运行条件"),
    ("servers.tooling.tool_readiness", "自描述", "任务与运行条件"),
    ("servers.eda.workspace_ops", "EDI · gRPC", "工作区"),
    ("servers.eda.schematic_ops", "EDI · gRPC", "原理图扩展"),
    # ── 独立仿真 exe（subprocess，非直接 gRPC）──
    ("servers.simulation_tool", "独立仿真工具", "仿真/报告"),
    # ── 其它引擎 ──
    ("servers.ansys", "ANSYS HFSS", "ANSYS HFSS"),
    ("servers.cst", "CST", "CST"),
    ("servers.laspcem", "LASPCEM", "LASPCEM"),
    # ── 本地纯计算 ──
    ("servers.microwave", "本地纯计算", "微波计算"),
    ("servers.rf_analysis", "本地纯计算", "射频链路"),
    # ── 图表/图片/文档 ──
    ("servers.turbocharts", "图表/图片/文档", "图表"),
    ("servers.multimodal_vision", "图表/图片/文档", "图片/文档"),
    # ── 自描述 ──
    ("servers.tooling.describe_tool", "自描述", "工具查询"),
]

#: 一级分组的展示顺序
GROUP_ORDER: list[str] = [
    "EDI · gRPC", "独立仿真工具", "ANSYS HFSS", "CST", "LASPCEM",
    "本地纯计算", "图表/图片/文档", "自描述",
]


def classify_tool(module: str) -> tuple[str, str]:
    """返回 (一级分组, 二级领域)；匹配不到回「其他」。"""
    for prefix, group, domain in TOOL_CLASSIFY:
        if module == prefix or module.startswith(prefix + "."):
            return group, domain
    return "其他", "其他"
