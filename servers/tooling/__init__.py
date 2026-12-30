"""MCP 工具注册、分类、发现、参数说明及运行条件查询。

`registry_server` 是服务注册入口，导入时加载业务工具、注入参数 schema、应用可见性策略并挂载 HTTP 路由。
新增业务工具时，在所属业务包用`@mcp.tool()` 定义，再核对注册入口能加载它。

工具可见性、确认要求和运行条件配置查 `tool_catalog`，工具浏览的分组查
`tool_classify`。公共参数模型放在 `param_models`，schema 注入逻辑在
`schema_descriptions`。查询当前工具的契约用 `describe_tool`，
排查它能否在当前环境运行用 `check_tool_readiness`。
"""
