import asyncio
import json
from types import SimpleNamespace

import servers.tooling.registry_server  # noqa: F401
from servers.chat import service


def _call(name, args, number):
    return {"id": f"call_{number}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def _provider(monkeypatch, *messages):
    pending = iter(messages)
    requests = []

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, *, json, headers):
            requests.append({"tools": {item["function"]["name"] for item in json["tools"]},
                             "messages": list(json["messages"])})
            message = next(pending)
            return SimpleNamespace(status_code=200, json=lambda: {"choices": [{"message": message}]})

    monkeypatch.setattr(service.httpx, "AsyncClient", Client)
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(
        llm_api_key="mock", llm_base_url="http://example.invalid", llm_model="mock"))
    return requests


def test_clear_intent_offers_compact_catalog_and_ambiguous_message_keeps_full():
    assert service._select_chat_tools("先做混频预检，然后提交混频仿真") >= {
        "describe_tool", "preflight_mixer_simulation", "start_mixer_simulation_async",
    }
    assert "hfss_task_list" not in service._select_chat_tools("对这份文件做 S 参数验收")
    assert service._select_chat_tools("帮我处理一下这个") is None


def test_tool_discovery_expands_catalog_in_next_request(monkeypatch):
    requests = _provider(
        monkeypatch,
        {"tool_calls": [_call("describe_tool", {"name": "check_snp_spec"}, 1)]},
        {"tool_calls": [_call("check_snp_spec", {"path": "D:/a.s2p", "rules": []}, 2)]},
        {"content": "已完成测试。"},
    )
    monkeypatch.setitem(service.CHAT_TOOL_MAP, "check_snp_spec", lambda **_: {"success": True})
    response = asyncio.run(service.ChatService().chat("", "请用 describe_tool 查一下工具用法"))
    assert response.success
    assert requests[0]["tools"] == {"describe_tool"}
    assert requests[1]["tools"] == {"describe_tool", "check_snp_spec"}
    assert response.activities[-1]["tool"] == "check_snp_spec"


def test_never_executes_tool_until_its_schema_was_offered(monkeypatch):
    calls = []
    monkeypatch.setitem(service.CHAT_TOOL_MAP, "get_service_status", lambda: calls.append(1) or {"success": True})
    requests = _provider(
        monkeypatch,
        {"tool_calls": [_call("get_service_status", {}, 1)]},
        {"tool_calls": [_call("get_service_status", {}, 2)]},
        {"content": "状态已检查。"},
    )
    response = asyncio.run(service.ChatService().chat("", "异步混频"))
    assert response.success and calls == [1]
    assert "get_service_status" not in requests[0]["tools"]
    assert "get_service_status" in requests[1]["tools"]
    assert "TOOL_NOT_OFFERED" in requests[1]["messages"][-1]["content"]


def test_ambiguous_chat_request_preserves_full_catalog(monkeypatch):
    requests = _provider(monkeypatch, {"content": "请告诉我你想处理什么。"})
    response = asyncio.run(service.ChatService().chat("", "帮我处理一下这个"))
    assert response.success
    assert requests[0]["tools"] == {entry["function"]["name"] for entry in service.CHAT_TOOLS_SCHEMA}


def test_expanded_destructive_tool_still_requires_confirmation(monkeypatch):
    calls = []
    monkeypatch.setitem(service.CHAT_TOOL_MAP, "clear_schematic", lambda **_: calls.append(1))
    args = {"project_path": "D:/test/fixture.epp"}
    requests = _provider(
        monkeypatch,
        {"tool_calls": [_call("clear_schematic", args, 1)]},
        {"tool_calls": [_call("clear_schematic", args, 2)]},
    )
    chat = service.ChatService()
    reply = asyncio.run(chat.chat("", "异步混频"))
    assert "clear_schematic" in requests[1]["tools"]
    assert not calls and "确认操作" in reply.reply
    assert chat._sessions[reply.session_id].pending_action.tool_name == "clear_schematic"
