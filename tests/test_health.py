"""测试 health 端点逻辑。"""
import asyncio

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from servers.common.http_status import check_tcp


def test_tcp_check_unavailable():
    """模拟检查不可达端口应返回 False。"""
    result = asyncio.run(check_tcp("127.0.0.1:19999"))
    assert result is False, f"expected False for unavailable port, got {result}"


def test_tcp_check_format():
    """测试端口解析异常处理。"""
    result = asyncio.run(check_tcp("invalid"))
    assert result is False


def test_service_status_has_success_field(monkeypatch):
    """get_service_status 必须遵守统一信封：成功响应里要有 success（通道断开也算调用成功）。"""
    from servers.eda import edi_launcher

    monkeypatch.setattr(edi_launcher, "get_cached_channel", lambda target: None)
    monkeypatch.setattr(edi_launcher, "is_queue_busy", lambda: False)
    r = edi_launcher.get_service_status()
    assert r["success"] is True
    assert r["channel_state"] in ("ready", "unhealthy", "unknown")
    assert set(r) >= {"grpc_target", "channel_state", "channel_cached",
                      "queue_locked", "max_receive_mb"}


@pytest.mark.parametrize("edi_online", [True, False])
def test_diagnostic_routes_share_mcp_readiness(monkeypatch, edi_online):
    import start_servers
    from servers.chat import routes

    calls = []

    async def probe(endpoint):
        calls.append(endpoint)
        return edi_online

    monkeypatch.setattr(start_servers, "check_tcp", probe)
    monkeypatch.setattr(routes, "check_tcp", probe)
    app = Starlette(routes=[
        Route("/ready", start_servers.ready_check), Route("/health", routes.health_check),
    ])
    with TestClient(app) as client:
        initializing = [client.get(endpoint) for endpoint in ("/ready", "/health")]
        assert all(response.status_code == 503 for response in initializing)
        assert initializing[0].json() == initializing[1].json()
        assert initializing[0].json()["mcp_ready"] is False
        assert calls == []

        app.state.mcp_ready = True
        ready = client.get("/ready")
        health = client.get("/health")

    assert ready.status_code == health.status_code == 200
    assert ready.json()["mcp_ready"] is health.json()["mcp_ready"] is True
    assert ready.json()["status"] == "ready"
    assert ready.json()["grpc"] == ("online" if edi_online else "offline")
    assert health.json()["status"] == ("ok" if edi_online else "degraded")
    assert health.json()["eda_grpc_ready"] is edi_online
    assert ready.json()["tools_hash"] == health.json()["tools_hash"]
    assert ready.json()["tool_count"] == health.json()["tool_count"]
    assert calls == [routes.EDA_GRPC_SERVER] * 2


def test_health_checks_mixer_exe(monkeypatch, tmp_path):
    from servers.chat import routes

    async def offline(endpoint):
        return False

    monkeypatch.setattr(routes, "check_tcp", offline)
    for setting in ("REPORT_EXPORTER_PATH", "TR_SIMULATOR_PATH"):
        path = tmp_path / setting
        path.touch()
        monkeypatch.setattr(routes, setting, str(path))
    mixer = tmp_path / "mixer_simulation.exe"
    monkeypatch.setattr(routes, "MIXER_SIMULATION_PATH", str(mixer))
    app = Starlette(routes=[Route("/health", routes.health_check)])
    app.state.mcp_ready = True

    with TestClient(app) as client:
        missing = client.get("/health").json()
        assert missing["mixer_simulation_ready"] is missing["simulation_tool_ready"] is False
        mixer.touch()
        installed = client.get("/health").json()
        assert installed["mixer_simulation_ready"] is installed["simulation_tool_ready"] is True


if __name__ == "__main__":
    test_tcp_check_unavailable()
    test_tcp_check_format()
    print("test_health.py: all passed")
