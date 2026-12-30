"""多模态视觉工具包 — 图片显示、视觉分析、文档访问。

客户端只需显示本地图片时用 `show_image`，
需要由视觉模型解读图片时用 `analyze_image`。
需要预览文档用 `open_document`，
远程下载已有产物用 `fetch_artifact`。
新建文件的导出逻辑仍由生成该产物的业务包负责。

image_display.py  图片显示
    show_image           读取本地图片返回 MCP ImageContent（不调模型）
    register_image_url   生成临时 HTTP Token（供 Chat 前端渲染）
vision_analyzer.py  视觉分析
    analyze_image        调用视觉模型分析图片内容（会上传第三方）
document.py  文档访问
    open_document        打开本地文档（link 链接 / local 系统打开）
    register_document_url 注册文档 Token 返回预览链接
    fetch_artifact       把任意产物文件注册成可下载 URL（远程取产物）
validators.py  共享校验（路径/扩展名/Pillow）
token_registry.py  供图片和文档路由复用的临时文件令牌存储
"""

from servers.multimodal_vision.image_display import show_image, register_image_url, serve_image
from servers.multimodal_vision.vision_analyzer import analyze_image
from servers.multimodal_vision.document import open_document, serve_document, fetch_artifact

__all__ = [
    "show_image", "analyze_image",
    "open_document", "fetch_artifact",
    "register_image_url", "serve_image", "serve_document",
]
