"""通过 AEDT COM 接入 ANSYS HFSS，管理工程、求解与结果导出。

处理 .aedt 工程或需要查询 AEDT 会话时，从 `project_manage` 入手；
提交 Setup 求解、查看日志或导出 Touchstone 时，使用 `run_analysis`。
异步调用提交一次后按 task_id 查询，列表和取消使用本包的 `tasks`。
Python 内部调用可从 `servers.ansys` 导入下列公开工具。

aedt_procs.py        AEDT 进程、版本与 ProgID 识别
config.py            进程检测 / COM 附着（多 ProgID 回退）/ 锁文件管理
com_child.py         隔离子进程：单次 COM 操作（超时可 kill，卡死不拖服务）
project_manage.py    AEDT 工程管理（5 工具）
    open_hfss_project     启动 AEDT 并打开 .aedt 项目
    close_hfss_project    关闭 AEDT 项目
    launch_aedt           启动 AEDT
    quit_aedt             退出 AEDT 程序（force=True+confirm=True 才硬杀）
    get_hfss_project_info 查询项目列表和活动设计
run_analysis.py      异步仿真 + 导出 + 求解日志（4 工具）
    start_hfss_analysis_async 异步启动 HFSS Setup 仿真
    get_hfss_analysis_status  查询 HFSS 仿真状态
    get_hfss_solve_logs       读取求解过程日志（文件日志 + Message Manager）
    export_hfss_snp           导出已求解的 S 参数为 Touchstone
tasks.py             任务管理（2 工具）
    hfss_task_list           列出当前所有 HFSS 异步任务
    hfss_task_cancel         取消一个 HFSS 异步任务（尽力终止运行中的求解）
"""

from servers.ansys.project_manage import (
    open_hfss_project, close_hfss_project, launch_aedt, quit_aedt, get_hfss_project_info,
)
from servers.ansys.run_analysis import (
    start_hfss_analysis_async, get_hfss_analysis_status, get_hfss_solve_logs, export_hfss_snp,
)
from servers.ansys.tasks import hfss_task_list, hfss_task_cancel

__all__ = [
    "open_hfss_project", "close_hfss_project", "launch_aedt", "quit_aedt", "get_hfss_project_info",
    "start_hfss_analysis_async", "get_hfss_analysis_status", "get_hfss_solve_logs",
    "export_hfss_snp",
    "hfss_task_list", "hfss_task_cancel",
]
