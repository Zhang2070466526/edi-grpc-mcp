"""工具 schema 参数描述注入 — 把 docstring 的 Args: 段同步到 MCP inputSchema。

FastMCP（mcp SDK）默认不解析 docstring，导致 tools/list 的 inputSchema.properties
只有 title+type 而无 description，标准 MCP 客户端（Claude Code 等）无法读懂参数。

这里在工具全部注册完成后，解析每个工具的 Args: 段，把描述注入到
``tool.parameters["properties"][name]["description"]``，让 docstring 成为参数的
单一事实源——改 docstring 即自动同步到 schema，无需在函数签名里重复 Annotated[Field]。
"""

from __future__ import annotations

import logging
import re

from servers.common.utils import registered_tools

# 参数行：缩进 + 参数名 + ":" + 描述（参数名是合法 Python 标识符，描述可含任意内容含冒号）
_ARG_LINE_RE = re.compile(r"^\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$")

_logger = logging.getLogger("schema_descriptions")


def parse_args_descriptions(doc: str | None) -> dict[str, str]:
    """解析 docstring 的 Args: 段，返回 {参数名: 描述}。

    支持 Google 风格 Args: 段，含多行续写（缩进的无冒号行拼到上一条描述）。
    无 Args: 段返回空字典。
    """
    if not doc:
        return {}
    lines = doc.splitlines()

    args_idx = next((i for i, ln in enumerate(lines) if ln.strip() == "Args:"), None)
    if args_idx is None:
        return {}

    descs: dict[str, str] = {}
    current: str | None = None
    for ln in lines[args_idx + 1:]:
        m = _ARG_LINE_RE.match(ln)
        if m:
            current = m.group(1)
            descs[current] = m.group(2).strip()
            continue
        if not ln.strip():
            # 空行：Args 段内部的分隔或结尾，继续探测
            continue
        if ln[0] in (" ", "\t") and current:
            # 缩进的续写行，拼到上一条描述
            descs[current] += " " + ln.strip()
            continue
        # 顶格的非空行：Args 段已结束
        break
    return descs


def inject_tool_descriptions(mcp) -> tuple[int, int]:
    """遍历已注册工具，把 Args: 描述注入 inputSchema。返回 (注入数, 仍缺失的参数数)。

    只补「还没有 description」的字段（若已用 Annotated[Field] 显式提供则跳过），
    不覆盖已有值。工具注册表经 servers.common.utils.registered_tools 访问（隔离私有属性依赖）。
    """
    injected = 0
    missing = 0

    tools = registered_tools(mcp)
    if not tools:
        return 0, 0

    for tool in tools:
        fn = getattr(tool, "fn", None)
        descs = parse_args_descriptions(getattr(fn, "__doc__", None))

        parameters = getattr(tool, "parameters", None)
        if not isinstance(parameters, dict):
            continue
        properties = parameters.get("properties", {})
        if not isinstance(properties, dict):
            continue

        for name, desc in descs.items():
            field = properties.get(name)
            if not isinstance(field, dict):
                continue
            if field.get("description"):
                continue  # 已有显式 description，不覆盖
            field["description"] = desc
            injected += 1

        missing += sum(
            1 for f in properties.values()
            if isinstance(f, dict) and not f.get("description")
        )

    _logger.info("tool schema descriptions injected=%d missing=%d", injected, missing)
    return injected, missing


def trim_tool_descriptions(mcp) -> int:
    """把每个工具的 description 从全文 docstring 截成第一段摘要。

    FastMCP 默认把 ``fn.__doc__`` 整段塞进 tools/list 的 description（含 用法/Args/Returns），
    导致 LLM 工具选择上下文膨胀、语义搜索噪声大。这里只保留**第一段**（空行分隔），
    全文仍留在 ``tool.fn.__doc__`` 供人类查看，不丢失信息。

    ⚠️ 多行第一段要 ``dedent``：docstring 里的缩进会原样带进 description，
    在 tools/list 里显示成参差不齐的缩进块（`close_hfss_project`）。
    """
    trimmed = 0
    tools = registered_tools(mcp)
    for tool in tools:
        fn = getattr(tool, "fn", None)
        doc = getattr(fn, "__doc__", "") or ""
        if not doc.strip():
            continue
        # 逐行 strip 再拼：docstring 首行（紧跟 `"""` 那行）没有缩进，`textwrap.dedent`的公共前缀会算成空、对后续行无效，于是 description 里带着参差缩进。
        first = "\n".join(line.strip()
                          for line in doc.replace("\r\n", "\n").split("\n\n", 1)[0].split("\n")
                          if line.strip())
        if first and first != tool.description:
            tool.description = first
            trimmed += 1
    _logger.info("tool descriptions trimmed=%d", trimmed)
    return trimmed


# ── $ref 内联 ────────────────────────────────────────────────────────────────
# FastMCP 用 pydantic 生成 schema，嵌套模型（如 run_tr_simulation 的 links 元素）会变成
# {"items": {"$ref": "#/$defs/TrLink"}} + 顶层 $defs。这是合法 JSON Schema，但多数客户端/
# 模型不会去跟 $ref：只看到 links 是「数组」，不知道元素里能写什么 ⇒ 又开始猜参数。
# 这里把本地 $defs 就地展开，让每个工具的 inputSchema 自包含。

_MAX_REF_DEPTH = 40      # 嵌套模型 + Optional 包装会让层数变深


def _collect_defs(node, out: dict, depth: int = 0) -> None:
    """递归收集任意层级的 `$defs`（pydantic 有时把 $defs 塞进 anyOf 分支，不是根级）。"""
    if depth > 12:
        return
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$defs" and isinstance(value, dict):
                out.update(value)
            else:
                _collect_defs(value, out, depth + 1)
    elif isinstance(node, list):
        for value in node:
            _collect_defs(value, out, depth + 1)


def _strip_defs(node, depth: int = 0):
    """展开完就把残留的 `$defs` 摘掉（否则 schema 体积翻倍且没有引用）。"""
    if depth > 12:
        return node
    if isinstance(node, dict):
        return {k: _strip_defs(v, depth + 1) for k, v in node.items() if k != "$defs"}
    if isinstance(node, list):
        return [_strip_defs(v, depth + 1) for v in node]
    return node


def inline_local_refs(schema: dict, *, max_depth: int = _MAX_REF_DEPTH) -> dict:
    """把 ``#/$defs/X`` 形式的本地引用就地展开，返回自包含的 schema（不改原对象）。"""
    if not isinstance(schema, dict):
        return schema
    defs: dict = {}
    _collect_defs(schema, defs)

    def resolve(node, depth: int = 0):
        """就地展开 #/$defs 引用，返回自包含节点。"""
        if depth > max_depth:
            return node
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                target = defs.get(ref.split("/")[-1])
                if isinstance(target, dict):
                    merged = resolve(target, depth + 1)
                    if isinstance(merged, dict):
                        merged = dict(merged)
                        # 引用处的兄弟键（description/title 等）覆盖定义里的同名字段
                        merged.update({k: v for k, v in node.items() if k != "$ref"})
                    return merged
            return {k: resolve(v, depth + 1) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(v, depth + 1) for v in node]
        return node

    out = resolve(schema)
    if isinstance(out, dict):
        out = _strip_defs(out)
    return out


def _has_ref(node, depth: int = 0) -> bool:
    """schema 里是否还有本地 `$ref`（含被 pydantic 塞进 anyOf 分支的那种）。"""
    if depth > 12:
        return False
    if isinstance(node, dict):
        if isinstance(node.get("$ref"), str) and node["$ref"].startswith("#/$defs/"):
            return True
        return any(_has_ref(v, depth + 1) for v in node.values())
    if isinstance(node, list):
        return any(_has_ref(v, depth + 1) for v in node)
    return False


def _model_param_map() -> dict[str, dict[str, type]]:
    """哪些工具的哪个参数是 pydantic 模型（FastMCP 生成的 $ref 缺 $defs，得自己补）。

    实测：装饰器链 + `from __future__ import annotations` 下，FastMCP 对
    `project: MixerProject` 只生成了 `{"items": {"$ref": "#/$defs/MixerLink"}}` 却**没带
    `$defs`**（悬空引用），参数退化成自由 object。这里直接拿模型自己的 JSON Schema 覆盖。

    本表只留混频仿真入口（模型在 `simulation_tool/mixer_models.py`，附带完整
    字段表常量）；其余工具参数模型集中在 `servers/tooling/param_models.py`，由
    `_extra_param_schemas()` 提供（含 `list[Model]` / `dict[str, Model]` 两种包装）。
    """
    mapping: dict[str, dict[str, type]] = {}
    try:
        from servers.simulation_tool.mixer_models import MixerProject
    except Exception:                                   # noqa: BLE001 —— 可选模块，缺了不影响启动
        return mapping
    for name in ("run_mixer_simulation", "start_mixer_simulation_async", "preflight_mixer_simulation"):
        mapping[name] = {"project": MixerProject}
    return mapping


def _extra_param_schemas(tool_name: str) -> dict[str, dict]:
    """`servers/tooling/param_models.py` 声明的参数 schema（对象 / 数组元素 / 字典值 / 手工片段）。"""
    try:
        from servers.tooling.param_models import (
            ARRAY_PARAMS,
            DICT_PARAMS,
            OBJECT_PARAMS,
            RAW_SCHEMAS,
            param_schema,
        )
    except Exception as exc:                            # noqa: BLE001 —— 缺了只是少一层文档
        _logger.warning("param_models unavailable: %s", exc)
        return {}
    names = (
        set(OBJECT_PARAMS.get(tool_name, {}))
        | set(ARRAY_PARAMS.get(tool_name, {}))
        | set(DICT_PARAMS.get(tool_name, {}))
        | {p for (t, p) in RAW_SCHEMAS if t == tool_name}
    )
    out: dict[str, dict] = {}
    for pname in names:
        schema = param_schema(tool_name, pname)
        if isinstance(schema, dict) and schema:
            out[pname] = schema
    return out


def inject_model_param_schemas(mcp) -> int:
    """把 pydantic 模型参数的 schema 显式写进 inputSchema（并就地展开 $ref）。"""
    from_mixer = _model_param_map()
    changed = 0
    for tool in registered_tools(mcp):
        name = getattr(tool, "name", "")
        specs = _extra_param_schemas(name)
        for pname, model in from_mixer.get(name, {}).items():
            try:
                specs[pname] = model.model_json_schema()
            except Exception as exc:                    # noqa: BLE001
                _logger.warning("model schema failed for %s.%s: %s", name, pname, exc)
        if not specs:
            continue
        params = getattr(tool, "parameters", None)
        if not isinstance(params, dict):
            continue
        props = params.setdefault("properties", {})
        for pname, schema in specs.items():
            if pname not in props:
                # 表里写错名字时不造幽灵参数（FastMCP 的签名才是参数的唯一来源）
                _logger.warning("param_models: %s 没有参数 %s，跳过 schema 注入", name, pname)
                continue
            schema.pop("title", None)
            old = props.get(pname) if isinstance(props.get(pname), dict) else {}
            if old.get("description"):
                schema.setdefault("description", old["description"])   # 保留工具作者写的说明
            props[pname] = schema
            # 必填关系保持 FastMCP 的判定（不动 params["required"]）
        try:
            tool.parameters = inline_local_refs(params)
            changed += 1
        except Exception as exc:                        # noqa: BLE001
            _logger.warning("inline model schema failed for %s: %s", name, exc)
    _logger.info("tool model schemas injected=%d", changed)
    return changed



def inline_tool_schemas(mcp) -> int:
    """把所有工具 inputSchema 里嵌套模型的 $ref 展开。返回改动过的工具数。"""
    changed = 0
    for tool in registered_tools(mcp):
        params = getattr(tool, "parameters", None)
        if not isinstance(params, dict) or not _has_ref(params):
            continue
        try:
            tool.parameters = inline_local_refs(params)
            changed += 1
        except Exception as exc:  # noqa: BLE001 — schema 后处理失败不该拖垮服务
            _logger.warning("inline schema refs failed for %s: %s", getattr(tool, "name", "?"), exc)
    _logger.info("tool schemas inlined=%d", changed)
    return changed
