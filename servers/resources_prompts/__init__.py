"""服务级 MCP Resources 与 Prompts。

需要让客户端读取可复用的资料或状态时，使用 `@mcp.resource()`。
服务概览、运行状态与工程目录放在 `resources_service.py`，仿真器件参数、
操作指南和错误码等参考资料放在 `resources_reference.py`。
随独立程序或图表引擎发布的说明资料留在对应业务包的 `resource.py`。

需要提供可在客户端选择的多步工作流时，使用 `@mcp.prompt()`。工程检查、
仿真分析、器件操作、报告诊断和 AEDT/LASPCEM 对比按主题放在各 `prompts_*.py`。
这些模板引用已有工具，具体操作由对应业务工具执行。

新增 Resource 或 Prompt 后，通过本包导入定义模块，使注册入口在启动时加载它。
客户端按 URI 读取 Resource，按名称获取 Prompt。
"""

from servers.resources_prompts.resources_service import (  # noqa: F401
    resource_service_overview,
    resource_service_status,
    resource_projects_directory,
)
from servers.resources_prompts.resources_reference import (  # noqa: F401
    resource_simulation_components,
    resource_operation_guide,
    resource_error_codes,
)
from servers.resources_prompts.prompts_project import (  # noqa: F401
    prompt_inspect_edi_project,
    prompt_analyze_signal_chain,
)
from servers.resources_prompts.prompts_simulation import (  # noqa: F401
    prompt_run_and_review_simulation,
)
from servers.resources_prompts.prompts_component import (  # noqa: F401
    prompt_configure_simulation_component,
    prompt_select_component,
)
from servers.resources_prompts.prompts_report import (  # noqa: F401
    prompt_create_simulation_report,
    prompt_troubleshoot_edi_error,
)
from servers.resources_prompts.prompts_laspcem import (  # noqa: F401
    prompt_run_aedt_laspcem_compare,
)
