#!/usr/bin/env python
"""提交前体检（OPT-6）：三件最小门禁，≈5 秒，不起服务、不碰 EDI/CST/AEDT。

1) 文档目录、工具清单与注册表一致性测试 —— 拦「目录链接/工具清单/注册表漂移」
   （改了 docstring 首行或加删工具后忘记重跑 `scripts/gen_tool_index.py` 就在这里变红）
2) 注册表工具数 vs `docs/TOOL_INDEX.md` / `README.md` 里声明的数字 —— 拦「文档写了 101 实际 112」
3) `ruff check --select F821`（未定义名，真 bug 类）—— 优先 `python -m ruff`，其次 `uvx ruff`，
   都没有就 SKIP（不当失败）

⚠️ 只选 F821 不选 F,E9：后者现在有 39 条 F401/F541 噪音，先清干净再上闸，
   别为了过闸去动 20+ 个文件的 import 结构（见 docs/审查报告.md OPT-6/OPT-7）。

用法（仓库根，任何时候）：
    python scripts/precommit_check.py
    exit 0 = 全绿；非 0 = 有红项（按输出修）
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAILS: list[str] = []


def _env() -> dict[str, str]:
    """剥掉 PYTHONPATH：Hermes/编辑器注入的路径会劫持 .venv 的 import（已知坑）。"""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    return env


def _run(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=str(ROOT), env=_env(), capture_output=True, text=True)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def check_pytest() -> None:
    print("[1/3] pytest 文档目录 + 索引 + 注册表一致性 …", end=" ", flush=True)
    rc, out = _run([sys.executable, "-m", "pytest", "tests/test_doc_navigation.py", "tests/test_tool_index.py",
                    "tests/test_tool_registry.py", "-q"])
    tail = [ln for ln in out.strip().splitlines() if ln.strip()][-1:] or [""]
    if rc == 0:
        print(f"OK  ({tail[0]})")
    else:
        print("FAIL")
        print("      " + "\n      ".join(out.strip().splitlines()[-12:]))
        print("      工具清单变更时运行 `uv run python scripts/gen_tool_index.py`")
        print("      HTTP 工具参数变更时运行 `uv run python scripts/gen_http_tool_params.py`")
        print("      文档标题或章节变更时运行 `uv run python scripts/doc_navigation.py`")
        FAILS.append("pytest 索引/注册表")


def check_tool_count() -> None:
    print("[2/3] 工具数口径一致性 …", end=" ", flush=True)
    code = (
        f"import os,sys;sys.path.insert(0,{str(ROOT)!r});"
        "os.environ['MCP_HIDE_INTERNAL_TOOLS']='0';"
        "from servers import mcp;from servers.common.utils import registered_tools;"
        "import servers.tooling.registry_server;"
        "print('TOOL_COUNT=%d' % len(registered_tools(mcp)))"
    )
    rc, out = _run([sys.executable, "-c", code])
    if rc != 0:
        print("FAIL（注册表导入失败）")
        print("      " + out.strip().splitlines()[-1])
        FAILS.append("工具数（导入失败）")
        return
    # 注册表导入时会打一行启动自检（schema 注入条数等），必须按标记取数
    m = re.search(r"TOOL_COUNT=(\d+)", out)
    if not m:
        print("FAIL（没取到工具数）")
        print("      " + out.strip().splitlines()[-3:])
        FAILS.append("工具数（解析失败）")
        return
    actual = int(m.group(1))

    declared: list[tuple[str, int]] = []
    index = ROOT / "docs" / "TOOL_INDEX.md"
    if index.is_file():
        m = re.search(r"共\s*(\d+)\s*个工具", index.read_text(encoding="utf-8"))
        if m:
            declared.append(("docs/TOOL_INDEX.md", int(m.group(1))))
    readme = ROOT / "README.md"
    if readme.is_file():
        m = re.search(r"全部\s*(\d+)\s*个工具", readme.read_text(encoding="utf-8"))
        if m:
            declared.append(("README.md", int(m.group(1))))

    bad = [(f, n) for f, n in declared if n != actual]
    if bad:
        print(f"FAIL（注册表 {actual}，文档另有 {bad}）")
        print("      修法：`python scripts/gen_tool_index.py`，并同步 README 里的工具数")
        FAILS.append(f"工具数（实际 {actual}）")
    else:
        print(f"OK  ({actual} 个工具，文档一致)")


def check_ruff_f821() -> None:
    print("[3/3] ruff F821（未定义名）…", end=" ", flush=True)
    for cmd in ([sys.executable, "-m", "ruff"], ["uvx", "ruff"]):
        rc, out = _run(cmd + ["--version"])
        if rc != 0:
            continue
        rc, out = _run(cmd + ["check", "--select", "F821", "."])
        if rc == 0:
            print(f"OK  ({' '.join(cmd[1:]) or cmd[0]})")
        else:
            print("FAIL")
            print("      " + "\n      ".join(out.strip().splitlines()[-10:]))
            FAILS.append("ruff F821")
        return
    print("SKIP（本机既没有 `python -m ruff` 也没有 `uvx`）")


def main() -> int:
    print(f"仓库：{ROOT}\n")
    check_pytest()
    check_tool_count()
    check_ruff_f821()
    print()
    if FAILS:
        print("[FAIL] 有红项：" + "、".join(FAILS))
        return 1
    print("[PASS] 全绿（索引一致 / 工具数一致 / 无未定义名）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
