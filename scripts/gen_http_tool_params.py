"""Generate the HTTP tool parameter reference from the registered MCP schemas."""

import json
import re
from pathlib import Path

from gen_tool_index import mcp, registered_tools
from http_tool_examples import ARGUMENT_EXAMPLES, EXAMPLE_NOTES
from servers.tooling.describe_tool import _EXAMPLES as DESCRIBE_EXAMPLES


OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "TOOLS_API.md"
EXAMPLES = DESCRIBE_EXAMPLES | ARGUMENT_EXAMPLES
HEADING = re.compile(r"^### `([a-z][a-z_0-9]*)`[ \t]*$", re.MULTILINE)
START = "<!-- BEGIN GENERATED HTTP PARAMETERS -->"
END = "<!-- END GENERATED HTTP PARAMETERS -->"
BLOCK = re.compile(rf"\n\n{re.escape(START)}\n.*?\n{re.escape(END)}", re.DOTALL)


def json_value(value):
    return json.dumps(value, ensure_ascii=False)


def cell(value):
    return str(value).replace("|", r"\|").replace("\n", "<br>")


def schema_type(spec):
    alternatives = spec.get("anyOf") or spec.get("oneOf")
    if alternatives:
        return " / ".join(dict.fromkeys(schema_type(branch) for branch in alternatives))
    if "$ref" in spec:
        return spec["$ref"].rsplit("/", 1)[-1]
    kind = spec.get("type", "any")
    if kind == "array":
        if "prefixItems" in spec:
            return "[" + ", ".join(map(schema_type, spec["prefixItems"])) + "]"
        return schema_type(spec.get("items", {})) + "[]"
    if kind == "object" and isinstance(spec.get("additionalProperties"), dict) and spec["additionalProperties"]:
        return "object<string, " + schema_type(spec["additionalProperties"]) + ">"
    if isinstance(kind, list):
        return " / ".join(kind)
    return kind


def constraints(spec):
    values = []
    if "enum" in spec:
        values.append("可选 " + "、".join(f"`{json_value(value)}`" for value in spec["enum"]))
    if "const" in spec:
        values.append(f"固定为 `{json_value(spec['const'])}`")
    labels = {
        "minimum": "≥", "exclusiveMinimum": ">", "maximum": "≤", "exclusiveMaximum": "<",
        "minItems": "最少元素数", "maxItems": "最多元素数",
        "minLength": "最短长度", "maxLength": "最长长度", "pattern": "模式", "format": "格式",
    }
    values.extend(f"{label} `{spec[key]}`" for key, label in labels.items() if key in spec)
    for branch in spec.get("anyOf") or spec.get("oneOf") or ():
        detail = constraints(branch)
        if detail:
            values.append(f"`{schema_type(branch)}` 分支 {detail}")
    return "；".join(values)


def field_rows(schema, prefix=""):
    required = set(schema.get("required", []))
    for name, spec in schema.get("properties", {}).items():
        path = f"{prefix}{name}"
        detail = "；".join(filter(None, (spec.get("description"), constraints(spec))))
        default = f"`{json_value(spec['default'])}`" if "default" in spec else "—"
        yield (f"`{path}`", f"`{schema_type(spec)}`", "是" if name in required else "否", default, detail or "—")
        for branch in spec.get("anyOf") or spec.get("oneOf") or (spec,):
            yield from field_rows(branch, f"{path}.")
            items = branch.get("items")
            if isinstance(items, dict):
                yield from field_rows(items, f"{path}[].")


def has_open_structure(spec):
    """Flag dictionaries and arrays whose public schema omits field layout."""
    if spec.get("type") == "object" and not spec.get("properties"):
        return True
    if spec.get("type") == "array" and not spec.get("items") and not spec.get("prefixItems"):
        return True
    children = [*spec.get("properties", {}).values(), *(spec.get("anyOf") or spec.get("oneOf") or ())]
    if spec.get("items"):
        children.append(spec["items"])
    return any(has_open_structure(child) for child in children if isinstance(child, dict))


def render_tool_params(tool):
    lines = [START, "<details>", "<summary>HTTP 参数表与请求示例</summary>", ""]
    rows = list(field_rows(tool.parameters))
    if rows:
        lines.extend([
            "| 参数 | JSON 类型 | 必填 | 默认值 | 说明及约束 |",
            "|---|---|---|---|---|",
        ])
        lines.extend("| " + " | ".join(map(cell, row)) + " |" for row in rows)
        lines.append("")
    else:
        lines.extend(['无工具参数，发送 `"arguments": {}` 即可。', ""])
    arguments = EXAMPLES[tool.name]
    body = {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": tool.name, "arguments": arguments}}
    lines.extend(["**请求体示例**", ""])
    if getattr(tool.annotations, "destructiveHint", False):
        lines.extend(["> 此工具可能修改或关闭工程、终止任务或清理进程。请先核对目标和测试环境。", ""])
    if "task_id" in arguments:
        lines.extend(["> `task_id` 取自对应的异步提交接口，示例中的值需替换。", ""])
    if tool.name in EXAMPLE_NOTES:
        lines.extend([f"> {EXAMPLE_NOTES[tool.name]}", ""])
    lines.extend(["```json", json.dumps(body, ensure_ascii=False, indent=2), "```", ""])
    if any(has_open_structure(spec) for spec in tool.parameters.get("properties", {}).values()):
        doc = (tool.fn.__doc__ or "").strip()
        if doc:
            lines.extend(["**补充说明**（含公开 schema 未展开的业务字段）", "",
                          "````text", doc, "````", ""])
    lines.extend(["</details>", END])
    return "\n".join(lines)


def render_document(document, tools):
    tools_by_name = {tool.name: tool for tool in tools}
    missing_examples = sorted(tools_by_name.keys() - EXAMPLES.keys())
    unknown_examples = sorted(EXAMPLES.keys() - tools_by_name.keys())
    if missing_examples or unknown_examples:
        raise ValueError(f"HTTP request examples out of sync: missing={missing_examples}, unknown={unknown_examples}")
    document = BLOCK.sub("", document)
    headings = HEADING.findall(document)
    missing = sorted(name for name in tools_by_name if headings.count(name) != 1)
    if missing:
        raise ValueError(f"TOOLS_API.md must have exactly one heading per registered tool: {missing}")

    def insert(match):
        tool = tools_by_name.get(match[1])
        return match[0] + "\n\n" + render_tool_params(tool) if tool else match[0]

    return HEADING.sub(insert, document)


if __name__ == "__main__":
    newline = "\r\n" if b"\r\n" in OUTPUT.read_bytes() else "\n"
    document = render_document(OUTPUT.read_text(encoding="utf-8"), registered_tools(mcp))
    OUTPUT.write_text(document, encoding="utf-8", newline=newline)
    print(f"wrote {OUTPUT}")
