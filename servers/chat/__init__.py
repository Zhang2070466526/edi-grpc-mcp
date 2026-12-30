"""聊天与工具浏览的 Web 界面。

调整会话、模型多轮调用或敏感工具的用户确认流程时，使用 `service.py`。
调整页面、上传或聊天 HTTP 接口时，从 `routes.py` 和对应的 HTML 文件入手。
`routes.py` 也提供 `/health` 处理函数，公共就绪状态检查从 `common.http_status` 复用。

聊天通过已注册工具执行业务。新增 EDA 功能放到对应业务包，工具的可见性、
确认元数据和分类由 `servers.tooling` 维护。
"""
