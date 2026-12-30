"""多处共用的服务配置、响应函数、调用指标和 HTTP 状态检查。

需要读取运行配置时，从 `settings` 导入 `get_settings`。
`utils` 提供文件校验、统一错误响应、产物路径和运行地址等通用函数，可按需导入 `require_file`、`error_response` 或 `build_artifact`。
`metrics` 提供调用计数、失败数和耗时统计。
`http_status` 提供/health` 与 `/ready` 共用的启动状态和 TCP 连通性检查。

多个业务包需要一致的服务行为时复用这一层。只有某个引擎或工具需要的规则
应放在对应业务包。任务生命周期放在 `servers.tasks`，工具注册放在 `servers.tooling`。
调用方直接从具体模块导入所需函数。
"""
