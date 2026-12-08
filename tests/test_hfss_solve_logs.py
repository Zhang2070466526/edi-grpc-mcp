"""HFSS 求解日志（Message Manager）：去重 / TTL / 实时泵降级 / 分页 / 不判成败。"""
import contextlib
import time
from unittest import mock

import servers.ansys.run_analysis as ra
from servers.ansys.run_analysis import (
    _collect_hfss_messages,
    _hfss_msg_append,
    _hfss_msg_buffer,
    _hfss_msg_prune_locked,
    _normalize_hfss_msg,
)


class _FakeDesktop:
    def __init__(self, mapping):
        self._mapping = mapping
        self.calls = []

    def GetMessages(self, project, design, level):
        self.calls.append((project, design, level))
        return self._mapping.get((project, design, level), [])


def test_normalize_strips_timestamp_and_thread_id():
    a = "10:23:45 [123] Error: port 1 not converged"
    b = "11:59:01 [456] Error: port 1 not converged"
    assert _normalize_hfss_msg(a) == _normalize_hfss_msg(b)


def test_collect_dedups_and_handles_str():
    """只去重、不做内容筛选：AEDT 自己的原始提示一律原样返回。"""
    desktop = _FakeDesktop({
        ("", "", 0): "solving adaptive pass",          # level 0 返回 str
        ("P", "HFSSDesign1", 2): [
            "Error: mesh failed",
            "Error: mesh failed",                 # 同一批 scope/level 内的重复，应去重
            "Solution data is not available",      # 原生返回，不再过滤
        ],
    })
    out = _collect_hfss_messages(desktop, "P", "HFSSDesign1")
    assert "solving adaptive pass" in out
    assert out.count("Error: mesh failed") == 1
    assert "Solution data is not available" in out, out


def test_normalize_collapses_design_scope_variant():
    """同一句话会以 `Design: X` 和 `Design: X (DrivenModal)` 各出现一次（真机 4 条变 8 条）。"""
    a = "Project: P, Design: D, [info] sweep complete. Converged. (4:26:38 下午  12月 04, 2026)"
    b = ("Project: P, Design: D (DrivenModal), [info] sweep complete. Converged. "
         "(4:26:38 下午  12月 04, 2026)")
    assert _normalize_hfss_msg(a) == _normalize_hfss_msg(b)


def test_msg_append_dedupes_scope_variants():
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
    try:
        a = "Project: P, Design: D, [info] sweep complete."
        b = "Project: P, Design: D (DrivenModal), [info] sweep complete."
        assert _hfss_msg_append("s", [a]) == 1
        assert _hfss_msg_append("s", [b]) == 0
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


def test_collect_swallows_com_error():
    class _Boom:
        def GetMessages(self, *a):
            raise RuntimeError("COM gone")

    assert _collect_hfss_messages(_Boom(), "P", "D") == []


# ── 缓冲：跨轮去重 + TTL 按最后活动 ────────────────────────────────────

def test_msg_append_dedupes_across_rounds():
    """实时泵每 0.8s 读一轮，同一批消息会反复出现 ⇒ 跨轮也必须去重。"""
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
    try:
        assert _hfss_msg_append("t", ["[info] sweep started"]) == 1
        assert _hfss_msg_append("t", ["10:00:00 [7] [info] sweep started"]) == 0   # 只差时间戳/线程号
        assert _hfss_msg_append("t", ["[info] sweep started", "[info] converged"]) == 1
        with ra._HFSS_MSG_LOCK:
            msgs = list(ra._HFSS_MSG_BUFFERS["t"]["messages"])
        assert len(msgs) == 2, msgs
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


def test_msg_buffer_prunes_expired_by_last_activity():
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
    try:
        now = time.time()
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS["dead"] = {"messages": ["x"], "seen": set(), "closed": True,
                                            "marshal_ok": True,
                                            "created": now - ra._HFSS_MSG_TTL - 10,
                                            "last": now - ra._HFSS_MSG_TTL - 10}
            ra._HFSS_MSG_BUFFERS["long"] = {"messages": ["y"], "seen": set(), "closed": True,
                                            "marshal_ok": True,
                                            "created": now - ra._HFSS_MSG_TTL - 60,
                                            "last": now - 1}
            ra._hfss_msg_prune_locked(now)
            assert "dead" not in ra._HFSS_MSG_BUFFERS
            assert "long" in ra._HFSS_MSG_BUFFERS          # 创建早但刚有活动 ⇒ 留
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


def test_pump_degrades_when_marshal_unavailable():
    """拿不到 COM 接口时不抛、不阻塞求解，只把 marshal_ok 记成 False。"""
    class _NoOle:
        pass

    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
    try:
        pump = ra._HfssMessagePump(_NoOle(), "P", "D", "nomarshal").start()
        pump.close()
        with ra._HFSS_MSG_LOCK:
            buf = ra._HFSS_MSG_BUFFERS["nomarshal"]
            assert buf["marshal_ok"] is False
            assert buf["messages"] == []
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


def test_messages_ring_buffer_caps_and_reports_dropped():
    """病态求解能刷出成千上万条消息：缓冲按 _HFSS_MSG_MAX 环形丢最旧，并如实回报丢了多少。"""
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
    try:
        cap = ra._HFSS_MSG_MAX
        added = ra._hfss_msg_append("cap", [f"m{i}" for i in range(cap + 50)])
        with ra._HFSS_MSG_LOCK:
            buf = ra._HFSS_MSG_BUFFERS["cap"]
            got = (added, len(buf["messages"]), buf["messages"][0], buf["dropped"])
        assert got == (cap + 50, cap, "m50", 50), got

        # message_total 必须是「采集到的总数」（含丢掉的），不能只报缓冲里剩的
        class _S:
            def snapshot(self, _t):
                return {"status": "SUCCEEDED", "finished_at": 1.0,
                        "metadata": {"log_token": "cap"}}

        with mock.patch.object(ra, "hfss_runner", _S()):
            out = ra.get_hfss_solve_logs("t", max_messages=5)
        assert out["message_total"] == cap + 50, out["message_total"]
        assert out["message_count"] == 5 and out["messages_truncated"] is True
        assert out["messages_dropped"] == 50
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


# ── get_hfss_solve_logs：提前返回 / 分页 / 诊断字段 ────────────────────

class _SnapRunner:
    def __init__(self, finished_after=None, token="tok"):
        self._t0 = time.monotonic()
        self._finished_after = finished_after
        self._token = token

    def snapshot(self, task_id):
        done = (self._finished_after is not None
                and (self._finished_after <= 0
                     or time.monotonic() - self._t0 > self._finished_after))
        return {"status": "FAILED" if done else "RUNNING",
                "finished_at": (self._t0 + self._finished_after) if done else None,
                "metadata": {"log_token": self._token}}


def test_wait_returns_early_when_task_finishes(monkeypatch):
    """任务中途结束且没有任何消息时，不能把 wait_seconds 空转满。"""
    monkeypatch.setattr(ra, "hfss_runner", _SnapRunner(finished_after=0.3, token="no-such"))
    t0 = time.monotonic()
    out = ra.get_hfss_solve_logs("x", wait_seconds=3)
    assert time.monotonic() - t0 < 2.0
    assert out["status"] == "FAILED" and out["completed"] is True


def test_messages_paginated(monkeypatch):
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
        now = time.time()
        ra._HFSS_MSG_BUFFERS["m"] = {"messages": [f"msg{i}" for i in range(300)],
                                     "seen": set(), "closed": True, "marshal_ok": True,
                                     "created": now, "last": now}
    try:
        monkeypatch.setattr(ra, "hfss_runner", _SnapRunner(finished_after=0, token="m"))
        out = ra.get_hfss_solve_logs("x", max_messages=10)
        assert out["messages"] == [f"msg{i}" for i in range(290, 300)]
        assert (out["message_total"], out["message_count"], out["messages_truncated"]) == (300, 10, True)

        everything = ra.get_hfss_solve_logs("x", max_messages=0)
        assert len(everything["messages"]) == 300 and everything["messages_truncated"] is False
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


def test_empty_messages_carry_warning(monkeypatch):
    """没有消息 ≠ 求解失败：warnings 只说明消息没拿到，不评价结果。"""
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
        now = time.time()
        ra._HFSS_MSG_BUFFERS["empty"] = {"messages": [], "seen": set(), "closed": True,
                                         "marshal_ok": True,
                                         "created": now - 10, "last": now - 10}
    try:
        monkeypatch.setattr(ra, "hfss_runner", _SnapRunner(finished_after=0, token="empty"))
        out = ra.get_hfss_solve_logs("x")
        assert out["success"] is True
        assert out["warnings"], out
        assert any("与求解结果无关" in w for w in out["warnings"]), out["warnings"]
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


def test_tool_reports_marshal_warning(monkeypatch):
    with ra._HFSS_MSG_LOCK:
        ra._HFSS_MSG_BUFFERS.clear()
        now = time.time()
        ra._HFSS_MSG_BUFFERS["w"] = {"messages": ["m"], "seen": set(), "closed": True,
                                     "marshal_ok": False, "created": now, "last": now}
    try:
        monkeypatch.setattr(ra, "hfss_runner", _SnapRunner(finished_after=0, token="w"))
        out = ra.get_hfss_solve_logs("x")
        assert any("COM 接口" in w for w in out["warnings"]), out["warnings"]
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.clear()


# ── 回归：任务函数里不能有名为 result_dir 的局部变量 ────────────────────

def test_run_task_does_not_shadow_module_result_dir(monkeypatch, tmp_path):
    """曾因 `result_dir = str(...)` 遮蔽模块级 result_dir()，导致每次 HFSS 求解必然
    UnboundLocalError（任务全 FAILED）。这里用假 COM 走完整条路径守住它。"""
    class _SetupModule:
        def GetSetups(self):
            return ["Setup1"]

    class _Design:
        def Analyze(self, setup):
            # 真往磁盘落一份自适应 pass 记录，走真实证据判定（不替换 _hfss_su_evidence）
            d = tmp_path / "p.aedtresults" / "HFSSDesign1.results"
            d.mkdir(parents=True, exist_ok=True)
            (d / "DV1_S1_SD1_V0.su").write_text(
                "VersionID HFSS2019\nSuccess 1\nNumTets 48560\n", encoding="utf-8")
            return True

    class _Project:
        def SetActiveDesign(self, name):
            return _Design()

        def Save(self):
            return True

    class _Desktop:
        def SetActiveProject(self, name):
            return _Project()

        def ClearMessages(self, *args):
            return True

        def GetMessages(self, *args):
            return ["[info] Interpolating frequency sweep complete. Converged."]

        def AreThereSimulationsRunning(self, refresh):
            return False

    monkeypatch.setattr(ra, "com_session", lambda: contextlib.nullcontext())
    monkeypatch.setattr(ra, "_attach_aedt", lambda: (None, _Desktop()))
    monkeypatch.setattr(ra, "get_setup_module", lambda design: _SetupModule())
    # 绝不碰真 AEDT：关工程/收进程两步都替换成空实现
    import servers.ansys.project_manage as pm
    monkeypatch.setattr(pm, "close_hfss_project", lambda **k: {"success": True})
    monkeypatch.setattr(ra, "_quit_aedt_after_solve",
                        lambda **kw: {"attempted": True, "closed": False, "reason": "test"})
    try:
        out = ra._run_hfss_analysis_task(
            str(tmp_path / "p.aedt"), "p", "HFSSDesign1", "Setup1", False, "tok-shadow")
        assert out["result_directory"].endswith("p.aedtresults")
        # 真的走了证据判定（磁盘上有 Analyze 落的 *.su），不是被替身函数一句话放行
        assert out["result_verified"] is True and out["su_evidence"]["count"] >= 1
        with ra._HFSS_MSG_LOCK:
            msgs = list(ra._HFSS_MSG_BUFFERS["tok-shadow"]["messages"])
        assert any("sweep complete" in m for m in msgs), msgs
    finally:
        with ra._HFSS_MSG_LOCK:
            ra._HFSS_MSG_BUFFERS.pop("tok-shadow", None)
