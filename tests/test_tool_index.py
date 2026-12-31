"""S3: 工具清单必须与注册表一致（漂移则 FAIL，提示重跑 scripts/gen_tool_index.py）。"""
import json
import re
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from servers import mcp  # noqa: E402
from servers.common.utils import registered_tools  # noqa: E402
import servers.tooling.registry_server  # noqa: E402, F401 — 触发注册
import gen_tool_index  # noqa: E402 — 复用渲染器，避免两处漂移
import gen_http_tool_params  # noqa: E402


def test_tool_index_in_sync():
    tools = gen_tool_index.index_tools()
    path = Path(__file__).parent.parent / "docs" / "TOOL_INDEX.md"
    assert path.exists(), f"{path} 不存在，运行 scripts/gen_tool_index.py"
    actual = path.read_text(encoding="utf-8")
    expected = gen_tool_index.render_tool_index(tools)
    assert actual == expected, "工具清单漂移，运行 scripts/gen_tool_index.py"


def test_filtered_tool_index_in_sync():
    tools = gen_tool_index.index_tools()
    path = Path(__file__).parent.parent / "docs" / "TOOL_INDEX_FILTERED.md"
    assert path.exists(), f"{path} 不存在，运行 scripts/gen_tool_index.py"
    actual = path.read_text(encoding="utf-8")
    expected = gen_tool_index.render_mode_index(tools)
    assert actual == expected, "过滤工具清单漂移，运行 scripts/gen_tool_index.py"


def test_http_tool_parameter_tables_in_sync():
    document = gen_http_tool_params.OUTPUT.read_text(encoding="utf-8")
    tools = registered_tools(mcp)
    assert document == gen_http_tool_params.render_document(document, tools), (
        "工具参数表漂移，运行 uv run python scripts/gen_http_tool_params.py"
    )
    for tool in tools:
        arguments = gen_http_tool_params.EXAMPLES[tool.name]
        errors = list(Draft202012Validator(tool.parameters).iter_errors(arguments))
        assert not errors, (tool.name, [error.message for error in errors])


def test_tool_index_links_have_targets():
    docs = Path(__file__).resolve().parents[1] / "docs"
    implementation = (docs / "IMPLEMENTATION.md").read_text(encoding="utf-8")
    headings = re.findall(r"^#{2,6} (.+)$", implementation, re.MULTILINE)
    parameter_headings = gen_http_tool_params.HEADING.findall(
        (docs / "TOOLS_API.md").read_text(encoding="utf-8")
    )
    index = (docs / "TOOL_INDEX.md").read_text(encoding="utf-8")
    links = dict(re.findall(
        r"^\d+\. \[`([a-z_0-9]+)`\]\(TOOLS_API\.md#\1\).*"
        r"\[实现原理\]\(IMPLEMENTATION\.md#([^)]*)\)",
        index, re.MULTILINE,
    ))
    tools = gen_tool_index.index_tools()
    assert [int(value) for value in re.findall(r"^(\d+)\. ", index, re.MULTILINE)] == list(range(1, len(tools) + 1))
    assert links.keys() == {name for name, _, _ in tools}
    for name, _, module in tools:
        assert parameter_headings.count(name) == 1, name
        section = gen_tool_index.implementation_section(name, module)
        assert headings.count(section) == 1, (name, section)
        assert links[name] == gen_tool_index._implementation_anchor(section)
        assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", links[name]), (name, links[name])


def test_postman_examples_match_documented_requests():
    collection = json.loads(gen_http_tool_params.COLLECTION.read_text(encoding="utf-8"))
    tools = registered_tools(mcp)
    assert collection == gen_http_tool_params.render_postman_collection(collection, tools)
    groups = {folder["name"]: folder for folder in collection["item"][2:-1]}
    assert "其他" not in groups
    assert "建模" in {domain["name"] for domain in groups["EDI · gRPC"]["item"]}

    def requests(items):
        for item in items:
            if "item" in item:
                yield from requests(item["item"])
            else:
                yield item

    examples = {}
    for item in requests(collection["item"][2:-1]):
        request = item["request"]
        assert request["method"] == "POST" and request["url"] == "{{baseUrl}}/mcp"
        body = json.loads(request["body"]["raw"])
        name = body["params"]["name"]
        assert body["method"] == "tools/call" and name not in examples
        examples[name] = body
    document = gen_http_tool_params.OUTPUT.read_text(encoding="utf-8")
    blocks = re.findall(re.escape(gen_http_tool_params.START) + r"(.*?)"
                        + re.escape(gen_http_tool_params.END), document, re.DOTALL)
    documented = [json.loads(re.search(r"```json\n(.*?)\n```", block, re.DOTALL)[1])
                  for block in blocks]
    assert examples == {body["params"]["name"]: body for body in documented}
    assert len(examples) == len(tools)


def test_business_notes_keep_schema_constraints_and_nested_fields():
    schema = {
        "required": ["chains"],
        "properties": {"chains": {
            "type": "array", "minItems": 1, "description": "链路配置",
            "items": {"type": "object", "required": ["endpoint"],
                      "properties": {"endpoint": {"type": "string", "minLength": 1}}},
        }},
    }
    rows = list(gen_http_tool_params.field_rows(schema, notes={
        "chains": "必须覆盖全部链路", "chains[].endpoint": "使用服务端返回的实例名",
    }))
    assert rows[0][1:4] == ("`object[]`", "是", "—")
    assert "链路配置" in rows[0][-1] and "必须覆盖全部链路" in rows[0][-1]
    assert "最少元素数 `1`" in rows[0][-1]
    assert rows[1][0] == "`chains[].endpoint`" and rows[1][2] == "是"
    assert "最短长度 `1`" in rows[1][-1] and "服务端返回的实例名" in rows[1][-1]


def test_unknown_business_note_fields_are_rejected(monkeypatch):
    monkeypatch.setattr(gen_http_tool_params, "PARAMETER_NOTES", {
        "list_epp_projects": {"removed_parameter": "过期说明"},
    })
    with pytest.raises(ValueError, match="removed_parameter"):
        gen_http_tool_params.render_document("", registered_tools(mcp))


def test_compact_api_preserves_open_object_examples_and_returns():
    document = gen_http_tool_params.OUTPUT.read_text(encoding="utf-8")
    manual = gen_http_tool_params.BLOCK.sub("", document)
    # A second type/default table would reintroduce a conflicting source of truth.
    assert not re.search(r"^\| 参数 \| 类型 \| 必填", manual, re.MULTILINE)
    assert not re.search(r"```python\n(?:from servers\.[^\n]+\n\s*)?"
                         r"[a-z_0-9]+\([\s\S]*?\) -> dict\n```", manual)
    tools = {tool.name: tool for tool in registered_tools(mcp)}
    mixer = gen_http_tool_params.render_tool_params(tools["run_mixer_simulation"])
    modeling = gen_http_tool_params.render_tool_params(tools["modeling_run"])
    assert '"phase_shifter_controls"' in mixer and '"snr_min_db"' in mixer
    assert '"Datas"' in modeling and '"num-process"' in modeling
    assert "Args:" not in mixer + modeling and "Returns:" not in mixer + modeling
    assert '"gain_points"' in manual and '"condition_count"' in manual


def test_tool_index_descriptions_escape_markdown_and_html():
    tools = [("export_laspcem_snp", "示例 .s<S>p、f1~f2 和 A&B", "servers.laspcem.launcher")]
    for render in (gen_tool_index.render_tool_index, gen_tool_index.render_mode_index):
        rendered = render(tools)
        assert ".s&lt;S&gt;p、f1&#126;f2 和 A&amp;B" in rendered
        assert "<S>" not in rendered
