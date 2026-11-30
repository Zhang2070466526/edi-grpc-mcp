"""测试 health 端点逻辑。"""
import asyncio
from pathlib import Path



def test_tcp_check_unavailable():
    """模拟检查不可达端口应返回 False。"""
    from servers.chat.routes import _check_tcp

    result = asyncio.run(_check_tcp("127.0.0.1:19999"))
    assert result is False, f"expected False for unavailable port, got {result}"


def test_tcp_check_format():
    """测试端口解析异常处理。"""
    from servers.chat.routes import _check_tcp

    result = asyncio.run(_check_tcp("invalid"))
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


if __name__ == "__main__":
    test_tcp_check_unavailable()
    test_tcp_check_format()
    print("test_health.py: all passed")
