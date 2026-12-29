"""测试 gRPC 通信层 — parse、emit、返回结构。"""



class TestParsePayloadJson:
    def test_valid_json(self):
        from servers.eda.grpc_client import _parse_payload_json
        d, err = _parse_payload_json('{"ads_output":"log line"}')
        assert err is None
        assert d == {"ads_output": "log line"}

    def test_empty_string(self):
        from servers.eda.grpc_client import _parse_payload_json
        d, err = _parse_payload_json("")
        assert err is None
        assert d == {}

    def test_invalid_json(self):
        from servers.eda.grpc_client import _parse_payload_json
        d, err = _parse_payload_json("not json")
        assert err is not None
        assert d == {}  # 失败时返回空 dict，不泄漏原始 payload

    def test_array_not_dict(self):
        from servers.eda.grpc_client import _parse_payload_json
        d, err = _parse_payload_json("[1,2,3]")
        assert err is not None

    def test_none(self):
        from servers.eda.grpc_client import _parse_payload_json
        d, err = _parse_payload_json("null")
        assert err is not None


class TestEmitEvent:
    def test_none_callback(self):
        from servers.eda.grpc_client import _emit_event
        _emit_event(None, {})

    def test_callback_called(self):
        from servers.eda.grpc_client import _emit_event
        received = []
        _emit_event(lambda u: received.append(u), {"key": "val"})
        assert len(received) == 1
        assert received[0]["key"] == "val"

    def test_callback_exception_not_raised(self):
        from servers.eda.grpc_client import _emit_event
        def bad(_):
            raise RuntimeError("boom")
        _emit_event(bad, {})  # 不应抛异常


# ═══════════════════════════════════════════════════════════
# gRPC stub mock tests
# ═══════════════════════════════════════════════════════════

from unittest.mock import patch, MagicMock
from proto import ecserver_pb2


class TestGrpcStubBehavior:
    def test_fetch_event_fails_returns_grpc_unavailable(self):
        from servers.eda.grpc_client import call_grpc
        import grpc
        with patch("servers.eda.grpc_client.grpc.insecure_channel") as mock_ch:
            mock_ch.return_value.__enter__.return_value = MagicMock()
            with patch("servers.eda.grpc_client.ecserver_pb2_grpc.ExternalCallStub") as mock_stub:
                stub = MagicMock()
                # Use grpc.RpcError — plain Exception propagates (by design)
                error = grpc.RpcError()
                error.code = lambda: grpc.StatusCode.UNAVAILABLE
                error.details = lambda: "connection refused"
                stub.FetchEvent.side_effect = error
                mock_stub.return_value = stub
                r = call_grpc(ecserver_pb2.OPEN_PROJECT,
                              {"project_path": "C:/test.epp"}, timeout_seconds=5)
                assert r["success"] is False
                assert r["status"] == "GRPC_UNAVAILABLE"

    def test_stream_disconnected_results(self):
        from servers.eda.grpc_client import _terminal_result
        r = _terminal_result(False, "STREAM_DISCONNECTED",
                             "stream ended", "u1", "t1", "OPEN_PROJECT",
                             "C:/test.epp", "", "", False, {})
        assert r["status"] == "STREAM_DISCONNECTED"
        assert r["log_complete"] is False
        assert r["success"] is False

    def test_timeout_results(self):
        from servers.eda.grpc_client import _terminal_result
        r = _terminal_result(False, "TIMEOUT", "timeout", "u1", "t1",
                             "SIMULATE_PROJECT", "C:/test.epp", "C:/result.raw",
                             "partial log", False, {})
        assert r["status"] == "TIMEOUT"
        assert r["ads_output"] == "partial log"
        assert r["log_complete"] is False
        assert r["outcome_known"] is False and r["retryable"] is False
        assert r["next_actions"] == [
            {"tool": "get_service_status", "arguments": {}},
            {"tool": "get_service_logs", "arguments": {"source": "mcp", "keyword": "t1"}},
        ]

    def test_protocol_mismatch_results(self):
        from servers.eda.grpc_client import _terminal_result
        r = _terminal_result(False, "PROTOCOL_MISMATCH",
                             "payload parse error", "u1", "t1",
                             "CREATE_SIMULATION_COMPONENT", "C:/test.epp",
                             "", "", True, {})
        assert r["status"] == "PROTOCOL_MISMATCH"
        assert r["success"] is False

    def test_rejected_is_not_reported_as_run_and_failed(self):
        """REJECTED = 任务压根没跑：task_success 必须是 None，不能是 False。

        旧实现传 outcome_known=True，`task_success = success if outcome_known else None`
        于是变成 False —— 把「被拒」伪装成「跑了并失败」，会让 agent 误判成求解失败重跑。
        """
        from servers.eda.grpc_client import _terminal_result
        r = _terminal_result(False, "REJECTED", "queue full", "u1", "t1",
                             "RUN_SIMULATION", outcome_known=False)
        assert r["outcome_known"] is False
        assert r["task_success"] is None
        assert r["success"] is False and r["hint"] == "rejected"

    def test_hint_field_from_status(self):
        from servers.eda.grpc_client import _terminal_result
        expected = {
            "SUCCEEDED": "ok",
            "FAILED": "task_failed",
            "TIMEOUT": "outcome_unknown",
            "STREAM_DISCONNECTED": "outcome_unknown",
            "GRPC_UNAVAILABLE": "service_unavailable",
            "QUEUE_TIMEOUT": "busy",
            "REJECTED": "rejected",
            "PROTOCOL_MISMATCH": "protocol_error",
            "PAYLOAD_TOO_LARGE": "too_large",
        }
        for status, hint in expected.items():
            r = _terminal_result(status == "SUCCEEDED", status, "m", "u1", "t1", "OPEN_PROJECT")
            assert r["hint"] == hint, status

    def test_queue_timeout_can_retry_unsent_request(self):
        from servers.eda.grpc_client import _terminal_result

        result = _terminal_result(False, "QUEUE_TIMEOUT", "busy", "u1", "t1", "OPEN_PROJECT")
        assert result["retryable"] is True
        assert result["next_actions"] == [{"tool": "get_service_status", "arguments": {}}]

    def test_success_message_is_task_completed_not_simulation(self):
        from servers.eda.grpc_client import _terminal_result
        for ttype in ("OPEN_PROJECT", "CREATE_SIMULATION_COMPONENT",
                       "GENERATE_SCHEMATIC_FROM_NETLIST"):
            r = _terminal_result(True, "SUCCEEDED", "task completed",
                                 "u1", "t1", ttype, "", "", "", True, {})
            assert "simulation" not in r["message"].lower()


class TestChannelCache:
    """channel 复用语义（2026-11-18 移除 per-call 健康探测后锁住）。"""

    def test_channel_is_reused_and_not_probed_per_call(self, monkeypatch):
        """同一 target 只建一个 channel；且不得再出现 per-call 的 channel_ready_future 探测。

        探测在 EDI 离线时每次白等 2s；实测 gRPC 自身会在服务恢复后 0.19s 重连，
        不需要外部探测+重建。本用例若红，说明有人把探测加回来了。
        """
        import grpc

        from servers.eda import grpc_client as gc

        created = []

        class FakeChannel:
            def close(self):
                pass

        def fake_insecure(target, options=None):
            created.append(target)
            return FakeChannel()

        def no_probe(*args, **kwargs):
            raise AssertionError("per-call channel_ready_future 探测不应再出现")

        monkeypatch.setattr(grpc, "insecure_channel", fake_insecure)
        monkeypatch.setattr(grpc, "channel_ready_future", no_probe)
        monkeypatch.setattr(gc, "_channel_cache", {})

        chans = [gc._get_channel("127.0.0.1:1") for _ in range(3)]
        assert chans[0] is chans[1] is chans[2]
        assert created == ["127.0.0.1:1"]

    def test_get_cached_channel_does_not_create(self, monkeypatch):
        """get_cached_channel 是只读诊断接口：没建过就返回 None，不能顺手建一个。"""
        from servers.eda import grpc_client as gc

        monkeypatch.setattr(gc, "_channel_cache", {})
        assert gc.get_cached_channel("127.0.0.1:1") is None


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v", "-p", "no:cacheprovider"])
