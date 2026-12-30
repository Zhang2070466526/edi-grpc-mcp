#!/usr/bin/env python
"""Win7 部署补丁：修 mcp<=1.12.4 在「PEP 563 + Py3.10」项目上的两个问题。

补丁 1（工具注册崩溃）：servers.tooling.registry_server 导入即崩
        TypeError: issubclass() arg 1 must be a class
    根因在 mcp/server/fastmcp/tools/base.py 的 Tool.from_function：
        for param_name, param in sig.parameters.items():
            if get_origin(param.annotation) is not None: continue
            if issubclass(param.annotation, Context):    # ← 字符串注解送进 issubclass
                context_kwarg = param_name
    本仓库 49/59 个模块带 `from __future__ import annotations`，注解全是字符串：
    get_origin("某个类型") 返回 None → 落到 issubclass("某个类型", Context) → TypeError。
    mcp 1.14.1 才换成 find_context_parameter()，但 1.13.0 起 pydantic 下限抬到 >=2.11，
    而 pydantic 2.11 = pydantic-core>=2.33 = Rust 1.8x 编译（Win7 红线），
    所以 Win7 线上只能用 <=1.12.4，必须打这个补丁。

补丁 2（失败信封序列化）：工具返回 CallToolResult 时，lowlevel 报
        Output validation error: outputSchema defined but no structured output returned
    根因在 mcp/server/lowlevel/server.py 的 call_tool 输出归一化：1.12.4 只认
    tuple/dict/iterable，没有「CallToolResult 直接返回」的早退分支；而 pydantic 模型
    本身可迭代 → 返回 CallToolResult 会掉进 __iter__ 分支 → structuredContent=None
    → 触发上面那句报错。上游 mcp>=1.16 才加了 `if isinstance(results, CallToolResult):
    return ServerResult(results)` 早退。补丁 2 把这条早退补回去，让失败信封
    （isError=True + structuredContent）在 1.12.4 上也能正确透传。

用法：
    python scripts/win7/patch_mcp_win7.py             # 打补丁（幂等）
    python scripts/win7/patch_mcp_win7.py --check     # 只检查，未打补丁返回 1
    python scripts/win7/patch_mcp_win7.py --file X.py # 对指定文件操作（仅补丁 1 自测）
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

# ── 补丁 1：base.py Context bug ────────────────────────────────
OLD = """        if context_kwarg is None:
            sig = inspect.signature(fn)
            for param_name, param in sig.parameters.items():
                if get_origin(param.annotation) is not None:
                    continue
                if issubclass(param.annotation, Context):
                    context_kwarg = param_name
                    break
"""

NEW = '''        if context_kwarg is None:
            sig = inspect.signature(fn)
            # ── Win7 补丁（上游 mcp>=1.14 find_context_parameter 的等价实现）──
            # 旧逻辑把 get_origin() 为 None 的注解直接喂给 issubclass()，遇到字符串
            # 注解（PEP 563）就抛 TypeError: issubclass() arg 1 must be a class。
            # 这里先用 get_type_hints 解析，再递归识别 Context（含 Context | None）。
            try:
                hints = get_type_hints(fn)
            except Exception:
                hints = {}

            def _is_context(annotation: Any) -> bool:
                # get_origin 必须先判：Py3.9/3.10 的 isinstance(list[str], type) 为 True，
                # 直接送进 issubclass 会被 ABCMeta 判为「不是类」而抛 TypeError。
                if get_origin(annotation) is not None:
                    return any(_is_context(arg) for arg in get_args(annotation))
                try:
                    return isinstance(annotation, type) and issubclass(annotation, Context)
                except TypeError:
                    return False

            for param_name, param in sig.parameters.items():
                if _is_context(hints.get(param_name, param.annotation)):
                    context_kwarg = param_name
                    break
'''

IMPORT_OLD = "from typing import TYPE_CHECKING, Any, get_origin\n"
IMPORT_NEW = "from typing import TYPE_CHECKING, Any, get_args, get_origin, get_type_hints\n"
MARKER = "def _is_context("

# ── 补丁 2：lowlevel/server.py CallToolResult 早退 ─────────────
LOWLEVEL_MARKER = "Win7 补丁：CallToolResult 早退"

LOWLEVEL_OLD = """                    # output normalization
                    unstructured_content: UnstructuredContent
                    maybe_structured_content: StructuredContent | None
                    if isinstance(results, tuple) and len(results) == 2:
"""

LOWLEVEL_NEW = """                    # output normalization
                    # ── Win7 补丁：CallToolResult 早退（上游 mcp>=1.16 行为）──
                    # 1.12.4 只认 tuple/dict/iterable，且 pydantic 模型可迭代，
                    # 返回 CallToolResult 会掉进 __iter__ 分支 → structuredContent=None
                    # → 「outputSchema defined but no structured output returned」。
                    if isinstance(results, types.CallToolResult):
                        return types.ServerResult(results)
                    unstructured_content: UnstructuredContent
                    maybe_structured_content: StructuredContent | None
                    if isinstance(results, tuple) and len(results) == 2:
"""


def _mcp_root() -> Path:
    spec = importlib.util.find_spec("mcp")
    if spec is None or not spec.origin:
        sys.exit("错误：当前解释器里找不到 mcp，请在目标 venv 里运行本脚本。")
    return Path(spec.origin).parent


def base_target_file() -> Path:
    path = _mcp_root() / "server" / "fastmcp" / "tools" / "base.py"
    if not path.exists():
        sys.exit("错误：找不到 %s（mcp 版本结构不符）" % path)
    return path


def lowlevel_target_file() -> Path:
    path = _mcp_root() / "server" / "lowlevel" / "server.py"
    if not path.exists():
        sys.exit("错误：找不到 %s（mcp 版本结构不符）" % path)
    return path


def _patch_base(path: Path, check_only: bool) -> int:
    """返回 0=已打/本次打好，1=未打（仅 check_only 时）"""
    text = path.read_text(encoding="utf-8")
    if MARKER in text:
        print("[已打补丁] %s" % path)
        return 0
    if check_only:
        print("[未打补丁] %s —— 服务端会以 TypeError: issubclass() arg 1 must be a class 启动失败" % path)
        return 1
    if OLD not in text:
        sys.exit("错误：%s 里找不到待替换的旧代码块（mcp 版本可能不是 <=1.12.4，或已被其它补丁改过）。" % path)
    if IMPORT_OLD not in text:
        sys.exit("错误：%s 缺少预期的 typing import 行，拒绝改动。" % path)
    path.write_text(text.replace(IMPORT_OLD, IMPORT_NEW).replace(OLD, NEW), encoding="utf-8")
    print("[已打补丁] %s" % path)
    return 0


def _patch_lowlevel(path: Path, check_only: bool) -> int:
    """返回 0=已打/本次打好，1=未打（仅 check_only 时）"""
    text = path.read_text(encoding="utf-8")
    if LOWLEVEL_MARKER in text:
        print("[已打补丁] %s" % path)
        return 0
    if check_only:
        print("[未打补丁] %s —— 失败信封会被 outputSchema 校验拦下（no structured output returned）" % path)
        return 1
    if LOWLEVEL_OLD not in text:
        sys.exit("错误：%s 里找不到待替换的旧代码块（mcp 版本可能不是 <=1.12.4，或已被其它补丁改过）。" % path)
    path.write_text(text.replace(LOWLEVEL_OLD, LOWLEVEL_NEW, 1), encoding="utf-8")
    print("[已打补丁] %s" % path)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="给 mcp<=1.12.4 打 Win7 补丁（工具注册 + 失败信封）")
    ap.add_argument("--check", action="store_true", help="只检查是否已打补丁")
    ap.add_argument("--file", help="直接指定 base.py 路径（补丁 1 自测用，默认从已安装的 mcp 里找）")
    args = ap.parse_args()

    rc = 0
    # 补丁 1：base.py（--file 可覆盖）
    base_path = Path(args.file) if args.file else base_target_file()
    if not base_path.exists():
        sys.exit("错误：文件不存在 %s" % base_path)
    rc |= _patch_base(base_path, args.check)

    # 补丁 2：lowlevel/server.py（总是自动定位）
    rc |= _patch_lowlevel(lowlevel_target_file(), args.check)

    if args.check and rc:
        print("存在未打补丁的文件（见上）。")
    return rc


if __name__ == "__main__":
    sys.exit(main())
