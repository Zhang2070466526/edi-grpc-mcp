"""求解结束收 AEDT 进程：只在「没别的活儿」且「本服务启动的实例」时才退。"""
import contextlib
import os

import pytest

import servers.ansys.run_analysis as ra


class _SetupModule:
    def GetSetups(self):
        return ["Setup1"]


class _Design:
    def Analyze(self, _s):
        return True


class _Project:
    def SetActiveDesign(self, _n):
        return _Design()

    def Save(self):
        return True


class _Desktop:
    def __init__(self, projects):
        self._projects = list(projects)

    def SetActiveProject(self, _n):
        return _Project()

    def GetProjectList(self):
        return list(self._projects)

    def ClearMessages(self, *a):
        return True

    def GetMessages(self, *a):
        return ["[info] sweep complete. Converged."]

    def AreThereSimulationsRunning(self, _r):
        return False


class _Runner:
    def __init__(self, active):
        self._active = active

    def active_count(self):
        return self._active


@pytest.fixture
def env(monkeypatch, tmp_path):
    """把 COM 全部替掉，并记录是否真的调了 quit / close。"""
    calls = []
    import servers.ansys.project_manage as pm

    def fake_quit(**kw):
        calls.append("quit")
        return {"attempted": True, "closed": True, "method": "com"}

    def fake_close(**kw):
        calls.append("close_project")
        return {"success": True, "project_closed": True}

    monkeypatch.setattr(ra, "com_session", lambda: contextlib.nullcontext())
    monkeypatch.setattr(ra, "get_setup_module", lambda _d: _SetupModule())
    monkeypatch.setattr(ra, "_quit_aedt_after_solve", fake_quit)
    monkeypatch.setattr(pm, "close_hfss_project", fake_close)
    monkeypatch.setattr(ra, "_collect_hfss_messages", lambda *a, **k: ["[info] done"])
    monkeypatch.setattr(ra, "_HfssMessagePump", _NoopPump)
    # 求解产物证据：本测试验的是「解完是否收 AEDT」，不关心磁盘 *.SU.txt，直接给已求解证据
    monkeypatch.setattr(ra, "_hfss_su_evidence",
                        lambda *a, **k: {"found": True, "files": ["x_SU.txt"],
                                         "count": 1, "directory": "dummy"})

    def run(projects=("p",), active=1, close=True):
        # ⚠️ 必须走 monkeypatch（自动还原）：直接 `ra.hfss_runner = ...` 会污染后续用例
        monkeypatch.setattr(ra, "_attach_aedt", lambda: (None, _Desktop(projects)))
        monkeypatch.setattr(ra, "hfss_runner", _Runner(active))
        return ra._run_hfss_analysis_task(
            os.path.join(str(tmp_path), "p.aedt"), "p", "D", "Setup1", False, "tok", close)

    return calls, run


class _NoopPump:
    def __init__(self, *a, **k):
        pass

    def start(self):
        return self

    def close(self, *a):
        pass


def test_quits_when_no_other_work(env):
    calls, run = env
    out = run(projects=("p",), active=1)
    # 顺序要紧：先关工程（否则 AEDT 弹确认框拖着不退），再退程序
    assert calls == ["close_project", "quit"], calls
    assert out["aedt_process_closed"] is True
    assert out["aedt_close"]["closed"] is True
    assert out["aedt_close"]["project_closed_before_quit"] is True


def test_still_quits_when_close_project_fails(env, monkeypatch):
    calls, run = env
    import servers.ansys.project_manage as pm
    monkeypatch.setattr(pm, "close_hfss_project", lambda **k: {"success": False})
    monkeypatch.setattr(ra, "_quit_aedt_after_solve", lambda **kw: (
        calls.append("quit") or {"attempted": True, "closed": True, "method": "com"}))
    out = run(projects=("p",), active=1)
    assert calls == ["quit"], calls                       # 关不掉也让 quit 兜底
    assert out["aedt_close"]["project_closed_before_quit"] is False
    assert out["aedt_process_closed"] is True


def test_aedt_close_fields_consistent_across_branches(env, monkeypatch):
    """不管「退了」「退失败」「没尝试」，aedt_close 的键集合必须完全一致（字段不能一半有一半没有）。"""
    calls, run = env
    needed = {"attempted", "closed", "status", "method", "auto_forced", "reason",
              "dialogs_closed", "modal_dialogs_before", "project_closed_before_quit"}
    seen = []
    for kwargs in ({}, {"close": False}, {"projects": ("p", "user_job")}):
        seen.append(set(run(**kwargs)["aedt_close"]))

    monkeypatch.setattr(ra, "_quit_aedt_after_solve", lambda **kw: (
        calls.append("quit") or {"attempted": True, "closed": False,
                                 "status": None, "method": None, "auto_forced": False,
                                 "reason": "用户手开"}))
    seen.append(set(run()["aedt_close"]))

    for keys in seen:
        assert needed <= keys, (sorted(needed - keys), sorted(keys))
    assert len({frozenset(k) for k in seen}) == 1, [sorted(k) for k in seen]


def test_keeps_aedt_when_other_project_open(env):
    calls, run = env
    out = run(projects=("p", "user_project"), active=1)
    assert calls == []
    assert "别的工程" in out["aedt_close"]["reason"], out["aedt_close"]
    assert "user_project" in out["aedt_close"]["reason"]


def test_keeps_aedt_when_caller_opted_out(env):
    calls, run = env
    out = run(projects=("p",), active=1, close=False)
    assert calls == []
    assert "close_aedt_when_done=false" in out["aedt_close"]["reason"]


def test_reports_refusal_for_unmanaged_instance(env, monkeypatch):
    calls, run = env
    monkeypatch.setattr(ra, "_quit_aedt_after_solve",
                        lambda: {"attempted": True, "closed": False,
                                 "reason": "AEDT 不是本服务启动的实例（用户手开），保留不动"})
    out = run(projects=("p",), active=1)
    assert out["aedt_process_closed"] is False
    assert "用户手开" in out["aedt_close"]["reason"]


def test_quit_helper_maps_auto_force_success(monkeypatch):
    """auto-force 路径的返回体没有 status（只有 success/method/message），
    不能因此报成 closed=False —— 真机就是这样把「已经杀掉」误报成没退。"""
    import servers.ansys.project_manage as pm
    monkeypatch.setattr(pm, "quit_aedt",
                        lambda **k: {"success": True, "method": "taskkill",
                                     "message": "已终止 AEDT 进程 PID [1]", "scope": "all"})
    info = ra._quit_aedt_after_solve()
    assert info["closed"] is True, info
    assert info["method"] == "taskkill"


def test_quit_helper_uses_short_timeout(monkeypatch):
    """收进程这一步最多等 5s，别把任务结束拖长 10s。"""
    import servers.ansys.project_manage as pm
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return {"success": True, "status": "quit", "method": "com"}

    monkeypatch.setattr(pm, "quit_aedt", fake)
    ra._quit_aedt_after_solve()
    assert seen.get("timeout_seconds") == 5, seen


def test_quit_helper_closes_blocking_dialog_first(monkeypatch):
    """退出前先关 `Show Queued Simulations` 这类挡路弹框（否则只能等超时强杀）。"""
    import servers.ansys.project_manage as pm
    order = []
    monkeypatch.setattr(pm, "close_aedt_dialogs",
                        lambda *a, **k: (order.append("dialogs") or ["Show Queued Simulations"]))
    monkeypatch.setattr(pm, "quit_aedt",
                        lambda **k: (order.append("quit") or
                                     {"success": True, "status": "quit", "method": "com"}))
    info = ra._quit_aedt_after_solve()
    assert order == ["dialogs", "quit"], order
    assert info["closed"] is True and info["dialogs_closed"] == ["Show Queued Simulations"]


def test_close_aedt_dialogs_whitelist_is_narrow():
    """白名单只含进度类弹框：保存确认框绝不能被自动点掉。"""
    import servers.ansys.project_manage as pm
    pats = tuple(p.lower() for p in pm._SAFE_TO_CLOSE_DIALOGS)
    assert any("queued simulations" in p for p in pats)
    assert not any("save" in p or "保存" in p for p in pats)


def test_result_fields_surface_in_status(env, monkeypatch):
    """get_hfss_analysis_status 要把 aedt_close 透出来，别让上层猜。"""
    snap = {"status": "SUCCEEDED", "completed": True, "task_id": "t",
            "created_at": 1.0, "started_at": 1.0, "finished_at": 2.0,
            "metadata": {}, "error": None,
            "result": {"task_success": True, "outcome_known": True,
                       "result_verified": True,
                       "aedt_process_closed": True,
                       "aedt_close": {"attempted": True, "closed": True, "method": "com"}}}
    monkeypatch.setattr(ra.hfss_runner, "snapshot", lambda _t: snap)
    out = ra.get_hfss_analysis_status("t")
    assert out["aedt_process_closed"] is True
    assert out["aedt_close"]["method"] == "com"
