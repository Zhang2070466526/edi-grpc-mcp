"""独立仿真、网表寻路、报告和 XY 绘图程序的 MCP 包装。

混频项目先用 `preflight_mixer_simulation` 做只读预检，长时间运行时用`start_mixer_simulation_async` 提交，再按 task_id 查询。
同步混频入口、项目校验与产物处理在 `mixer_simulation`，
异步编排在 `mixer_tasks`。按网表跑 TR 用 `tr_simulation`，只查路径用 `netlist_pathfinder`。
从仿真结果生成报告用 `report_export`，把已有 XY 数据画成曲线图用 `xy_chart`。

接入新的独立程序时，复用 `config` 中的目录配置和进程执行逻辑，
在对应包装模块按该程序的契约处理输入、输出和产物。
直接调用 EDI gRPC 的仿真入口放在 `servers.eda`。
"""

from servers.simulation_tool.report_export import export_simulation_report
from servers.simulation_tool.tr_simulation import run_tr_simulation
from servers.simulation_tool.mixer_simulation import preflight_mixer_simulation, run_mixer_simulation
from servers.simulation_tool.mixer_tasks import (
    cancel_mixer_simulation,
    get_mixer_simulation_status,
    start_mixer_simulation_async,
)
from servers.simulation_tool.xy_chart import draw_chart
from servers.simulation_tool.netlist_pathfinder import find_netlist_paths

__all__ = ["export_simulation_report", "run_tr_simulation", "run_mixer_simulation",
           "preflight_mixer_simulation", "start_mixer_simulation_async",
           "get_mixer_simulation_status", "cancel_mixer_simulation",
           "draw_chart", "find_netlist_paths"]
