"""求解结束收 AEDT 进程：只在「没别的活儿」且「本服务启动的实例」时才退。"""
import contextlib
import os
import time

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

    # 求解产物证据：**不替换 _hfss_su_evidence**，让 Analyze 真往磁盘落一份自适应
    # pass 记录（`*.su` 带 Success 1），走真实证据判定路径。之前这里把证据函数整体
    # 替成 found=True，等于这些用例对证据逻辑零覆盖。
    def fake_analyze(_self, _s):
        d = tmp_path / "p.aedtresults" / "D.results"
        d.mkdir(parents=True, exist_ok=True)
        (d / "DV1_S1_SD1_V0.su").write_text(
            "VersionID HFSS2019\nSuccess 1\nNumTets 48560\n", encoding="utf-8")
        return True

    monkeypatch.setattr(_Design, "Analyze", fake_analyze)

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


def _write_project(path, sweep_type="Fast", design="D", setup="Setup1"):
    """造一个最小 .aedt（缩进/键名与真机一致），只用来让 _setup_sweep_types 读类型。"""
    path.write_text(
        "$begin 'AnsoftProject'\r\n\t$begin 'HFSSModel'\r\n\t\tName='%s'\r\n"
        "\t\t$begin 'AnalysisSetup'\r\n\t\t\t$begin 'SolveSetups'\r\n"
        "\t\t\t\t$begin '%s'\r\n\t\t\t\t\tSetupType='HfssDriven'\r\n"
        "\t\t\t\t\t$begin 'Sweeps'\r\n\t\t\t\t\t\t$begin 'Sweep'\r\n"
        "\t\t\t\t\t\t\tType='%s'\r\n\t\t\t\t\t\t$end 'Sweep'\r\n"
        "\t\t\t\t\t$end 'Sweeps'\r\n\t\t\t\t$end '%s'\r\n"
        "\t\t\t$end 'SolveSetups'\r\n\t\t$end 'AnalysisSetup'\r\n"
        "\t$end 'HFSSModel'\r\n$end 'AnsoftProject'\r\n" % (design, setup, sweep_type, setup),
        encoding="utf-8")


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


def test_no_mtime_fallback_when_evidence_missing(env, monkeypatch, tmp_path):
    """mode==unknown 且没有 Success 1 证据时，不再退回目录 mtime 弱信号判成功。
    目录里残留记录（这里放一份 Success 0 的 *.su）也不能救回 ——
    否则一次真实失败会被判 SUCCEEDED。"""
    calls, run = env
    parent = tmp_path / "p.aedtresults"
    design = parent / "D.results"
    design.mkdir(parents=True)
    (design / "DV1_S1_SD1_V0.su").write_text("VersionID HFSS2019\nSuccess 0\n",
                                             encoding="utf-8")

    def fake_analyze(self, _s):
        return True

    monkeypatch.setattr(_Design, "Analyze", fake_analyze)
    with pytest.raises(RuntimeError):
        run(projects=("p",), active=1)


def test_evidence_quality_surfaces_in_status(env, monkeypatch):
    """轮询侧要能看到证据质量（形态 + 告警），不能只能从失败文案里猜。"""
    snap = {"status": "SUCCEEDED", "completed": True, "task_id": "t",
            "created_at": 1.0, "started_at": 1.0, "finished_at": 2.0,
            "metadata": {}, "error": None,
            "result": {"task_success": True, "outcome_known": True, "result_verified": True,
                       "still_running": False,
                       "su_evidence": {"found": True, "mode": "sweep",
                                       "observed": {"*_SU.txt": 8, "*.su": 3},
                                       "warnings": ["求解记录是 3.0 天前的"]}}}
    monkeypatch.setattr(ra.hfss_runner, "snapshot", lambda _t: snap)
    out = ra.get_hfss_analysis_status("t")
    assert out["su_evidence"]["mode"] == "sweep"
    assert out["su_evidence"]["warnings"]
    assert out["still_running"] is False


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


def test_sweep_without_sweep_data_is_unknown_not_failed(env, tmp_path):
    """扫频 setup 只落了自适应 pass（无 *_SU.txt、无 *_SOL*.sd）：不能判 FAILED
    （会重演「真解成功判失败」），也不能谎报成功 —— 任务成功但结局未确认。"""
    calls, run = env
    _write_project(tmp_path / "p.aedt", "Fast")
    out = run(projects=("p",), active=1)
    assert out["result_verified"] is True
    assert out["sweep_confirmed"] is False
    assert out["outcome_known"] is False and out["task_success"] is None


def test_sweep_with_point_records_is_confirmed(env, monkeypatch, tmp_path):
    """见到扫频点记录（*_SU.txt）才算扫频确认。"""
    calls, run = env
    _write_project(tmp_path / "p.aedt", "Discrete")

    def analyze_both(self, _s):
        d = tmp_path / "p.aedtresults" / "D.results"
        d.mkdir(parents=True, exist_ok=True)
        (d / "DV1_S1_SD1_V0.su").write_text("Success 1\n", encoding="utf-8")
        (d / "DV1_S1_V1_F1_SU.txt").write_text("Success 1\n", encoding="utf-8")
        return True

    monkeypatch.setattr(_Design, "Analyze", analyze_both)
    out = run(projects=("p",), active=1)
    assert out["sweep_confirmed"] is True and out["outcome_known"] is True


def test_project_list_with_suffix_is_not_treated_as_other_project(env):
    """GetProjectList 回 `p.aedt`（带后缀）时，不能把「自己」当成「还开着别的工程」。"""
    calls, run = env
    out = run(projects=("p.aedt",), active=1)
    assert calls == ["close_project", "quit"], out["aedt_close"]


def test_nonconverged_message_becomes_warning(env, monkeypatch, tmp_path):
    """AEDT 只在 Message Manager 写「未收敛」，不反映到 COM 返回码 —— 要转成 warning，
    但不能因此判失败（Fast/离散扫频的数据仍可用）。真机 7LP_1 实测原文："
    Adaptive Passes did not converge based on specified criteria"。"""
    calls, run = env
    monkeypatch.setattr(ra, "_collect_hfss_messages",
                        lambda *a, **k: ["[warning] Adaptive Passes did not converge "
                                         "based on specified criteria. (2:40:41 下午 12月 08, 2026)"])
    out = run(projects=("p",), active=1)
    assert out["result_verified"] is True and out["task_success"] is True
    assert any("未收敛" in w for w in out["su_evidence"]["warnings"]), out["su_evidence"]["warnings"]


def test_reused_solution_is_not_failed(env, monkeypatch, tmp_path):
    """重跑已解工程：AEDT 复用旧解、不写新记录（真机 7LP_1 实测 19.8 s 只更新 .asol/
    目录 mtime），不能判 FAILED，要标「复用已有解」并给出记录年龄。"""
    calls, run = env
    d = tmp_path / "p.aedtresults" / "D.results"
    d.mkdir(parents=True)
    old = d / "DV1_S1_SD1_V0.su"
    old.write_text("VersionID HFSS2019\nSuccess 1\n", encoding="utf-8")
    past = time.time() - 3600
    os.utime(old, (past, past))

    def analyze_touch(self, _s):
        os.utime(d, None)          # 只更新目录 mtime，不写新记录（模拟复用）
        return True

    monkeypatch.setattr(_Design, "Analyze", analyze_touch)
    out = run(projects=("p",), active=1)
    assert out["result_verified"] is True and out["task_success"] is True
    assert out["solution_reused"]["reused"] is True
    assert any("复用了已有解" in w for w in out["su_evidence"]["warnings"]), out["su_evidence"]["warnings"]


def test_unconfirmed_when_history_exists_but_nothing_written(env, monkeypatch, tmp_path):
    """既没新记录、也没碰目录/.asol，但历史有有效解 → 不判 FAILED，报 UNKNOWN（未确认）。
    假失败（把有效解说成失败）比「不确定」危害大 —— 这是 7LP_1 之后的第二次加固。"""
    calls, run = env
    d = tmp_path / "p.aedtresults" / "D.results"
    d.mkdir(parents=True)
    old = d / "DV1_S1_SD1_V0.su"
    old.write_text("VersionID HFSS2019\nSuccess 1\n", encoding="utf-8")
    past = time.time() - 3600
    os.utime(old, (past, past))
    os.utime(d, (past, past))        # 目录也是旧的：本轮确实什么都没碰

    monkeypatch.setattr(_Design, "Analyze", lambda self, _s: True)   # 什么都不写、也不碰 mtime
    out = run(projects=("p",), active=1)
    assert out["result_verified"] is False
    assert out["solution_unconfirmed"]["unconfirmed"] is True
    assert out["task_success"] is None and out["outcome_known"] is False
    assert any("UNKNOWN" in w for w in out["su_evidence"]["warnings"])


@pytest.mark.parametrize("line", [
    "Adaptive Passes did not converge based on specified criteria.",
    "Simulation NOT CONVERGED",
    "Solution did not meet the convergence criteria",
    "Solution did not meet specified criterion",
    "Reached the maximum number of passes",
    "Maximum number of passes exceeded",
    "convergence criteria not met",
    "自适应迭代 未收敛",
    "收敛判据未满足",
])
def test_nonconverge_phrase_variants(line):
    assert ra._NONCONVERGE_RE.search(line), line


@pytest.mark.parametrize("line", [
    "Adaptive Passes converged successfully.",
    "Normal completion of simulation on server: Local Machine.",
    "Sweep complete. Converged.",
])
def test_nonconverge_phrase_no_false_positive(line):
    assert ra._NONCONVERGE_RE.search(line) is None, line


def test_adaptive_only_solve_succeeds_with_sweep_confirmed_false(env, tmp_path):
    """单频（无扫频）求解成功 = SUCCEEDED；但 sweep_confirmed 必须是 False（P3 矛盾）。"""
    calls, run = env
    (tmp_path / "p.aedt").write_text(
        "$begin 'AnsoftProject'\r\n\t$begin 'HFSSModel'\r\n\t\tName='D'\r\n"
        "\t\t$begin 'AnalysisSetup'\r\n\t\t\t$begin 'SolveSetups'\r\n"
        "\t\t\t\t$begin 'Setup1'\r\n\t\t\t\t\tSetupType='HfssDriven'\r\n"
        "\t\t\t\t$end 'Setup1'\r\n\t\t\t$end 'SolveSetups'\r\n"
        "\t\t$end 'AnalysisSetup'\r\n\t$end 'HFSSModel'\r\n$end 'AnsoftProject'\r\n",
        encoding="utf-8")
    out = run(projects=("p",), active=1)
    assert out["task_success"] is True and out["outcome_known"] is True
    assert out["sweep_confirmed"] is False
