"""LASPCEM 工程管理、AEDT 工程转换、异步求解和结果导出。

处理 .sem 工程的打开、设置读取或导出时，从 `launcher` 入手；
已有.aedt 工程需要在 LASPCEM 求解时，先用 `import_aedt_as_sem` 转换。
新求解通过 `async_solve` 提交后按 task_id 查询。按需在提交时指定then_export 或 then_report，交给任务串接后处理。
处理已有求解结果时可直接调用同步导出和建报告工具。

config.py       可执行路径检测 + 进程状态
script_gen.py   脚本生成（导入 aedt / 求解 / 补保存 / 导出 S 参数 / 建报告）
setup_reader.py 从 .sem 提取变量/解名/setup 名/端口数 + 求解状态判断
launcher.py     启动 / 打开 / 导入 / 导出 / 建报告 工具 + 求解内部实现
async_solve.py  单次与批量异步求解、任务查询、取消、列表和孤儿进程清理
project_registry.py  工程占用登记，协调同一工程的求解和导出
"""
from __future__ import annotations

from servers.laspcem import async_solve  # noqa: F401 — 导入即注册异步工具
from servers.laspcem.async_solve import (
    laspcem_cleanup_orphans,
    laspcem_solve_query,
    laspcem_task_cancel,
    laspcem_task_list,
    run_laspcem_solve_async,
)
from servers.laspcem.launcher import (
    build_laspcem_report,
    close_laspcem_project,
    export_laspcem_snp,
    get_laspcem_setup,
    import_aedt_as_sem,
    launch_laspcem,
    open_laspcem_project,
)

__all__ = [
    "build_laspcem_report",
    "close_laspcem_project",
    "export_laspcem_snp",
    "get_laspcem_setup",
    "import_aedt_as_sem",
    "laspcem_cleanup_orphans",
    "laspcem_solve_query",
    "laspcem_task_cancel",
    "laspcem_task_list",
    "launch_laspcem",
    "open_laspcem_project",
    "run_laspcem_solve_async",
]
