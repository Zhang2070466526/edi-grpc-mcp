"""MCP 协议适配、通用参数错误处理和本机访问控制。

`mcp_arg_guard` 由工具注册入口加载，将缺参、未知字段和类型校验失败转为统一的工具错误响应。
`protocol_compat` 和 `process_guard`由 `start_servers.py` 接到 HTTP 应用，分别处理协议兼容和本机来源进程检查。

多个工具共同遇到的 MCP 请求解析或错误表示问题适合在这里处理。
工程路径、求解器状态等业务校验应留在工具实现中。对外参数模型和
工具发现页使用的 schema 在 `servers.tooling` 维护。
"""
