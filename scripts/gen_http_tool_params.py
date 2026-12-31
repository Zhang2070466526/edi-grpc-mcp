"""Generate the HTTP tool parameter reference from the registered MCP schemas."""

import json
import re
from inspect import cleandoc
from copy import deepcopy
from pathlib import Path

from doc_navigation import with_document_toc
from gen_tool_index import mcp, registered_tools
from http_tool_examples import ARGUMENT_EXAMPLES, EXAMPLE_NOTES
from http_tool_notes import PARAMETER_NOTES
from servers.tooling.describe_tool import _EXAMPLES as DESCRIBE_EXAMPLES
from servers.tooling.tool_classify import GROUP_ORDER, classify_tool


OUTPUT = Path(__file__).resolve().parents[1] / "docs" / "TOOLS_API.md"
COLLECTION = OUTPUT.with_name("EDI_MCP.postman_collection.json")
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


def merge_description(description, note):
    """Keep schema descriptions and curated business constraints in one cell."""
    def normalize(value):
        return re.sub(r"[\s`。；，：、（）()]+", "", value)

    if not note or normalize(note) in normalize(description):
        return description
    if not description or normalize(description) in normalize(note):
        return note
    return description + "；" + note


def field_rows(schema, prefix="", notes=None):
    notes = notes or {}
    required = set(schema.get("required", []))
    for name, spec in schema.get("properties", {}).items():
        path = f"{prefix}{name}"
        description = merge_description(spec.get("description", ""), notes.get(path, ""))
        detail = "；".join(filter(None, (description, constraints(spec))))
        default = f"`{json_value(spec['default'])}`" if "default" in spec else "—"
        yield (f"`{path}`", f"`{schema_type(spec)}`", "是" if name in required else "否", default, detail or "—")
        for branch in spec.get("anyOf") or spec.get("oneOf") or (spec,):
            yield from field_rows(branch, f"{path}.", notes)
            items = branch.get("items")
            if isinstance(items, dict):
                yield from field_rows(items, f"{path}[].", notes)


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


def supplemental_doc(tool):
    # These chapters already explain their open objects, workflow and return fields.
    if tool.name in {
        "run_schematic_layout", "export_laspcem_snp", "replace_port_component",
        "preflight_mixer_simulation", "start_mixer_simulation_async",
    }:
        return ""
    doc = cleandoc(tool.fn.__doc__ or "")
    if tool.name in {"modeling_run", "run_mixer_simulation", "update_components_from_schematic"}:
        # Args are represented by the schema table. Keep business prose and examples.
        doc = re.sub(r"(?ms)^Args:\n.*?(?=^(?:Returns:|示例[^\n]*[:：])|\Z)", "", doc)
        if tool.name != "update_components_from_schematic":
            # Return semantics are maintained in the chapter's handwritten contract.
            doc = re.sub(r"(?ms)^Returns:\n.*?(?=^示例[^\n]*[:：]|\Z)", "", doc)
        doc = doc.partition("\n")[2].strip()
    return doc


def render_tool_params(tool):
    lines = [START, "<details>", "<summary>HTTP 参数表与请求示例</summary>", ""]
    rows = list(field_rows(tool.parameters, notes=PARAMETER_NOTES.get(tool.name)))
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
        doc = supplemental_doc(tool)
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
    for name, notes in PARAMETER_NOTES.items():
        if name not in tools_by_name:
            raise ValueError(f"Unknown tool in HTTP parameter notes: {name}")
        fields = {row[0].strip("`") for row in field_rows(tools_by_name[name].parameters)}
        unknown_fields = sorted(notes.keys() - fields)
        if unknown_fields:
            raise ValueError(f"Unknown fields in HTTP parameter notes for {name}: {unknown_fields}")
    document = BLOCK.sub("", document)
    headings = HEADING.findall(document)
    missing = sorted(name for name in tools_by_name if headings.count(name) != 1)
    if missing:
        raise ValueError(f"TOOLS_API.md must have exactly one heading per registered tool: {missing}")

    def insert(match):
        tool = tools_by_name.get(match[1])
        return match[0] + "\n\n" + render_tool_params(tool) if tool else match[0]

    return with_document_toc(HEADING.sub(insert, document), max_depth=2)


def render_postman_collection(collection, tools):
    """Build functional folders from the same curated arguments as TOOLS_API.md."""
    collection = deepcopy(collection)
    collection["info"]["description"] = (
        f"包含全部 {len(tools)} 个 MCP 工具及与 TOOLS_API.md 一致的请求示例。"
        "先设置 baseUrl，执行初始化与初始化通知，再按功能选择请求。"
        "路径、实例名、UUID 和 task_id 应替换为服务机上的实际值。"
        "包含修改工程、启动求解及终止任务的工具，请在测试环境逐条执行。"
        "更新命令为 uv run python scripts/gen_http_tool_params.py。"
    )
    folders = {}
    for tool in sorted(tools, key=lambda item: item.name):
        group, domain = classify_tool(tool.fn.__module__)
        if tool.fn.__module__ == "servers.eda.modeling":
            group, domain = "EDI · gRPC", "建模"
        description = [
            tool.description.strip(),
            "参数与 TOOLS_API.md 同名工具章节一致。路径和实例名需按实际工程填写。",
        ]
        if getattr(tool.annotations, "destructiveHint", False):
            description.append("此工具可能修改或关闭工程、终止任务或清理进程，请先核对目标。")
        if "task_id" in EXAMPLES[tool.name]:
            description.append("task_id 使用对应异步工具返回的任务 ID。")
        if tool.name in EXAMPLE_NOTES:
            description.append(EXAMPLE_NOTES[tool.name])
        body = {
            "jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": tool.name, "arguments": EXAMPLES[tool.name]},
        }
        item = {
            "name": tool.name,
            "request": {
                "method": "POST", "url": "{{baseUrl}}/mcp",
                "header": [
                    {"key": "Content-Type", "value": "application/json"},
                    {"key": "Accept", "value": "application/json, text/event-stream"},
                ],
                "description": "\n\n".join(description),
                "body": {
                    "mode": "raw", "raw": json.dumps(body, ensure_ascii=False, indent=2),
                    "options": {"raw": {"language": "json"}},
                },
            },
        }
        folders.setdefault(group, {}).setdefault(domain, []).append(item)
    # Keep service checks and protocol handshake, replacing the old tool samples.
    collection["item"] = collection["item"][:2]
    for group in [*GROUP_ORDER, "其他"]:
        if group in folders:
            collection["item"].append({
                "name": group,
                "item": [{"name": domain, "item": items}
                         for domain, items in folders[group].items()],
            })
    negative_body = {
        "jsonrpc": "2.0", "id": 11, "method": "tools/call",
        "params": {"name": "check_tool_readiness", "arguments": {}},
    }
    collection["item"].append({
        "name": "参数错误验证",
        "item": [{
            "name": "负例：缺少 tool_name",
            "request": {
                "method": "POST", "url": "{{baseUrl}}/mcp",
                "header": [
                    {"key": "Content-Type", "value": "application/json"},
                    {"key": "Accept", "value": "application/json, text/event-stream"},
                ],
                "body": {
                    "mode": "raw", "raw": json.dumps(negative_body, ensure_ascii=False, indent=2),
                    "options": {"raw": {"language": "json"}},
                },
            },
        }],
    })
    return collection


if __name__ == "__main__":
    tools = registered_tools(mcp)
    newline = "\r\n" if b"\r\n" in OUTPUT.read_bytes() else "\n"
    document = render_document(OUTPUT.read_text(encoding="utf-8"), tools)
    OUTPUT.write_text(document, encoding="utf-8", newline=newline)
    print(f"wrote {OUTPUT}")
    collection = json.loads(COLLECTION.read_text(encoding="utf-8"))
    collection = render_postman_collection(collection, tools)
    COLLECTION.write_text(json.dumps(collection, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {COLLECTION} ({len(tools)} tools)")
