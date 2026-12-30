from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

import servers.tooling.registry_server  # noqa: F401 — 注册过滤后的工具
from servers.chat import routes


def _client():
    return TestClient(Starlette(routes=[
        Route("/tools/grouped", routes.tool_browser_api),
        Route("/tools/detail", routes.tool_browser_detail),
    ]))


def _tools(response):
    return {tool["name"]: tool for group in response.json()["groups"]
            for domain in group["domains"] for tool in domain["tools"]}


def test_compact_tool_catalog_and_lazy_detail():
    with _client() as client:
        legacy = client.get("/tools/grouped")
        compact = client.get("/tools/grouped?include_usage=false")
        assert legacy.status_code == compact.status_code == 200
        old_tools, new_tools = _tools(legacy), _tools(compact)
        assert len(new_tools) == compact.json()["total"] and new_tools.keys() == old_tools.keys()
        assert all("usage" not in tool for tool in new_tools.values())
        assert len(compact.content) < len(legacy.content) // 3
        name = "get_mixer_simulation_status"
        assert new_tools[name]["label"] == "查询混频任务"
        assert new_tools[name]["readonly"] is True
        detail = client.get("/tools/detail", params={"name": name})
        assert detail.json() == {"name": name, "usage": old_tools[name]["usage"]}
        assert "detail:" in detail.json()["usage"]
        assert client.get("/tools/detail").status_code == 400


def test_detail_uses_visible_registry(monkeypatch):
    monkeypatch.setattr(routes, "registered_tools", lambda _: [])
    with _client() as client:
        response = client.get("/tools/detail", params={"name": "run_laspcem_solve_batch_async"})
    assert response.status_code == 404
