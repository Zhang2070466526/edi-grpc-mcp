"""LASPCEM 多设计导入 / 导出解名 / 任务状态 / 进度与阶段诊断的回归用例。

对应 2026-12-01 真机踩到的四类缺陷：
1. `import_aedt_as_sem` 只等第一个 `.sem` 就收工 ⇒ 多设计 aedt 只导出一个
2. `run_laspcem_solve_async(then_export=True)` 导出脚本写死 `FEM_Setup1`（求解用 `RF`）⇒ 导出必失败
3. `laspcem_task_list` 把 `SOLVE_NOT_SAVED` 的失败任务报成 SUCCEEDED
4. 扫频阶段没有进度、`SOLVE_NOT_SAVED` 不指出停在哪一阶段
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import servers.laspcem.launcher as L
from servers.laspcem import async_solve as A
from servers.laspcem.setup_reader import (
    detect_setup_names,
    detect_setup_names_from_aedt,
    read_sweep_info,
    record_id_setup,
)


# ── 1. 多设计导入 ─────────────────────────────────────────────────────────

def test_wait_for_new_sems_collects_all_designs(tmp_path):
    """按 design 陆续落地的多份 .sem 必须全部收到（旧实现取第一个就返回）。"""
    out = tmp_path / "out"
    out.mkdir()
    before = L._sem_snapshot(out)

    def _produce():
        for i, name in enumerate(("A-ATT0dB.sem", "A-ATT1dB.sem", "A-ATT2dB.sem")):
            time.sleep(0.05)
            (out / name).write_bytes(b"x" * (10 + i))

    th = threading.Thread(target=_produce)
    th.start()
    got = L._wait_for_new_sems(str(out), before, None, 5, poll=0.02, settle_seconds=0.2)
    th.join()

    assert len(got) == 3
    assert {Path(p).name for p in got} == {"A-ATT0dB.sem", "A-ATT1dB.sem", "A-ATT2dB.sem"}


def test_wait_for_new_sems_returns_empty_on_timeout(tmp_path):
    out = tmp_path / "empty"
    out.mkdir()
    assert L._wait_for_new_sems(str(out), {}, None, 0.2, poll=0.02) == []


def test_import_reports_all_sems_and_setup_from_aedt(tmp_path, monkeypatch):
    """`.sem` 里锚不到 setup 名（不叫 Setup*）时，回源 .aedt 的 SolveSetups 块名。"""
    aedt = tmp_path / "m.aedt"
    aedt.write_text(
        "$begin 'AnsoftProject'\n"
        "\t$begin 'SolveSetups'\n"
        "\t\t$begin 'RF'\n"
        "\t\t\tSetupType='HfssDriven'\n"
        "\t\t$end 'RF'\n"
        "\t$end 'SolveSetups'\n"
        "$end 'AnsoftProject'\n", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    sems = [out / "m-ATT0dB.sem", out / "m-ATT1dB.sem"]
    for s in sems:
        s.write_bytes(b"no setup token here")

    monkeypatch.setattr(L, "_resolve_exe", lambda p: ("x", None))
    monkeypatch.setattr(L, "_spawn_script", lambda e, s: (None, "t.py", None))
    monkeypatch.setattr(L, "_wait_for_new_sems", lambda d, b, p, t, **k: [str(s) for s in sems])
    monkeypatch.setattr(L, "is_solved", lambda p: False)

    r = L.import_aedt_as_sem(str(aedt), str(out))
    assert r["success"] is True
    assert r["sem_count"] == 2
    assert [Path(p).name for p in r["sem_paths"]] == ["m-ATT0dB.sem", "m-ATT1dB.sem"]
    assert r["setup_candidates"] == ["RF"]
    assert r["setup_name"] == "RF"


# ── 2. setup 名 / 扫频概况探测 ────────────────────────────────────────────

def test_detect_setup_names_from_aedt_reads_solvesetup_blocks(tmp_path):
    """setup 块里还嵌着 MeshLink/Sweeps 子块（真实 .aedt 就是这样），名字要认对。"""
    aedt = tmp_path / "x.aedt"
    aedt.write_text(
        "$begin 'Designs'\n"
        "\t$begin 'SolveSetups'\n"
        "\t\t$begin 'RF'\n"
        "\t\t\tID=0\n"
        "\t\t\tSetupType='HfssDriven'\n"
        "\t\t\t$begin 'MeshLink'\n"
        "\t\t\t\tType='None'\n"
        "\t\t\t$end 'MeshLink'\n"
        "\t\t\t$begin 'Sweeps'\n"
        "\t\t\t\t$begin 'Low'\n"
        "\t\t\t\t\tRangeCount=8\n"
        "\t\t\t\t$end 'Low'\n"
        "\t\t\t$end 'Sweeps'\n"
        "\t\t$end 'RF'\n"
        "\t$end 'SolveSetups'\n"
        "\t$begin 'NotASetup'\n"
        "\tVersion(1, 0)\n"
        "\t$end 'NotASetup'\n"
        "$end 'Designs'\n", encoding="utf-8")
    assert detect_setup_names_from_aedt(str(aedt)) == ["RF"]


def test_record_id_setup_fallback_and_no_setup_token(tmp_path):
    """setup 叫 RF 时 .sem 里没有 Setup* 字面量 ⇒ 用 1_Result/RecordID.log 兜底。"""
    sem = tmp_path / "CPW.sem"
    sem.write_bytes(b"nothing to anchor")
    base = tmp_path / "CPW"
    (base / "1_Result").mkdir(parents=True)
    (base / "1_Result" / "RecordID.log").write_text("RF:*:FEM:*:1", encoding="utf-8")

    assert record_id_setup(str(sem)) == "RF"
    assert detect_setup_names(str(sem)) == ["RF"]


def test_read_sweep_info_parses_design_net(tmp_path):
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"x")
    post = tmp_path / "P" / "1_Result" / "Design_POST"
    post.mkdir(parents=True)
    (post / "Design.net").write_text(
        " S         407           2           2\n"
        "   1.0\n"
        " 0.1E+01 0.2E-02 0.1E+01 0.3E-02\n"
        "   8000.0\n"
        " 0.1E+01 0.2E-02 0.1E+01 0.3E-02\n", encoding="utf-8")

    info = read_sweep_info(str(sem))
    assert info["sweep_total"] == 407
    assert info["sweep_done"] == 2
    assert info["sweep_first_mhz"] == 1.0
    # 只跑了 2/407 ⇒ freqs[-1] 只是「最后一个已完成点」，不能当上界
    assert info["sweep_last_completed_mhz"] == 8000.0
    assert info["sweep_end_mhz"] is None
    assert info["sweep_range_complete"] is False


def test_read_sweep_info_end_only_when_complete(tmp_path):
    """跑满（done == total）时才给上界。"""
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"x")
    post = tmp_path / "P" / "1_Result" / "Design_POST"
    post.mkdir(parents=True)
    (post / "Design.net").write_text(
        " S           2           2           2\n"
        "   1.0\n"
        " 0.1E+01 0.2E-02 0.1E+01 0.3E-02\n"
        "   30000.0\n"
        " 0.1E+01 0.2E-02 0.1E+01 0.3E-02\n", encoding="utf-8")

    info = read_sweep_info(str(sem))
    assert info["sweep_done"] == 2 and info["sweep_total"] == 2
    assert info["sweep_end_mhz"] == 30000.0
    assert info["sweep_range_complete"] is True


def test_solve_progress_reports_sweep_percent(tmp_path):
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"x")
    res = tmp_path / "P" / "1_Result"
    (res / "Design_POST").mkdir(parents=True)
    (res / "Design_POST" / "Design.net").write_text(
        " S           4           2           2\n   1.0\n   2.0\n", encoding="utf-8")
    (res / "Prog.log").write_text("Iter6: FEM solver finished\n", encoding="utf-8")

    p = L.solve_progress(str(sem))
    assert p["sweep_total"] == 4
    assert p["sweep_done"] == 2
    assert p["sweep_percent"] == 50.0


# ── 3. SOLVE_NOT_SAVED 阶段定位 ───────────────────────────────────────────

def test_solve_stage_counts_adaptive_rounds(tmp_path):
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"x")
    adapt = tmp_path / "P" / "1_Result" / "Design_ADAPT"
    adapt.mkdir(parents=True)
    (adapt / "adapt_2D.log").write_text(
        "[Goal#1>Iter#1> | a\n[Goal#1>Iter#8> | b [Converged]\n", encoding="utf-8")
    (adapt / "adapt.log").write_text(
        "[Goal#1>Iter#1> | a\n[Goal#1>Iter#7> | b\n", encoding="utf-8")
    (tmp_path / "P" / "1_Result" / "Design_POST").mkdir(parents=True)

    st = L._solve_stage(str(sem))
    assert st["adapt_2d_iterations"] == 8
    assert st["adapt_3d_iterations"] == 7
    assert st["post_dir_files"] == 0


# ── 4. 导出解名：运行时核对 + 无解快速失败 ────────────────────────────────

def test_export_script_asks_laspcem_for_real_solution_names():
    from servers.laspcem.script_gen import build_export_snp_script

    s = build_export_snp_script(r"C:\p\P.sem", r"C:\p\P.sNp", setup_name="RF")
    assert "report.GetAllSolution()" in s
    assert "_want = 'FEM_RF'" in s
    assert "'Solution Name': _pick" in s
    assert "NO_SOLUTION" in s


def test_read_export_solutions_parses_log(tmp_path):
    log = tmp_path / "e.log"
    log.write_text(
        "BEGIN open\nOK open\nsolutions=['FEM_RF']\n"
        "SOLUTION_FALLBACK want='FEM_Setup1' picked='FEM_RF'\n"
        "BEGIN export-snp\nOK export-snp\n", encoding="utf-8")
    got = L._read_export_solutions(str(log))
    assert got["solutions"] == ["FEM_RF"]
    assert got["picked"] == "FEM_RF"
    assert got["no_solution"] is False


def test_export_fails_fast_when_no_solution(tmp_path, monkeypatch):
    """脚本回报 NO_SOLUTION ⇒ 立刻 EXPORT_NO_SOLUTION，不再等满 timeout。"""
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"SolutionId FEM_1")
    log = tmp_path / "e.log"

    class _P:
        returncode = 0

        def poll(self):
            return 0

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    def _spawn(exe, script):
        log.write_text("BEGIN open\nOK open\nsolutions=[]\nNO_SOLUTION\n", encoding="utf-8")
        return _P(), "s.py", None

    monkeypatch.setattr(L, "_resolve_exe", lambda p: ("x", None))
    monkeypatch.setattr(L, "default_log_path", lambda tag: str(log))
    monkeypatch.setattr(L, "_spawn_script", _spawn)

    t0 = time.time()
    r = L.export_laspcem_snp(str(sem), timeout_seconds=60)
    assert time.time() - t0 < 10
    assert r["success"] is False
    assert r["error_code"] == "EXPORT_NO_SOLUTION"


def test_wait_for_artifact_waits_until_rows_written(tmp_path):
    """产物先写表头、后灌数据行：不能在表头那一刻收手（否则 _snp_data_rows=0 → 假 EXPORT_EMPTY）。"""
    out = tmp_path / "x.sNp"
    target = tmp_path / "x.s2p"

    def _write():
        target.write_text("# GHz S RI\n", encoding="utf-8")
        time.sleep(0.3)
        target.write_text("# GHz S RI\n1.0 0.1 0.0 0.9 0.0 0.9 0.0 0.1 0.0\n",
                          encoding="utf-8")

    th = threading.Thread(target=_write)
    th.start()
    got = L._wait_for_artifact(str(out), None, 10, before_sig=None, poll=0.05, settle=0.4)
    th.join()

    assert got
    assert L._snp_data_rows(got) > 0


# ── 4b. 早退判定 / 自动重试 / 失败回滚 / 导入收尾窗口 ─────────────────────

def test_classify_and_early_exit():
    """停在自适应阶段 + 没有任何扫频产物 + 只跑几十秒 = 早退（可重试）。"""
    st = {"adapt_2d_iterations": 6, "adapt_3d_iterations": 3, "post_dir_files": 0}
    where = L._classify_solve_stage(st, "mpiexec … phofem Design ADAPTIVE-MESH")
    assert where == "adaptive_3d"
    assert L._is_early_exit(where, st) is True
    # 扫频阶段跑完（有产物）就不是早退
    st2 = {"adapt_2d_iterations": 8, "adapt_3d_iterations": 6, "post_dir_files": 8}
    assert L._classify_solve_stage(st2, "phofem Design FREQ-SWEEP") == "freq_sweep"
    assert L._is_early_exit("freq_sweep", st2) is False


def test_classify_stage_with_real_port_adaptive_cmdline():
    """真机日志原样：`... phofem Design ADAPTIVE-MESH-2D` 应判成端口(2D)自适应。"""
    real = ("mpiexec -n 2 -genv OMP_NUM_THREADS 2 D:/LASPCEM_2026/bin/../solver/fem/phofem "
            "Design ADAPTIVE-MESH-2D")
    st = {"adapt_2d_iterations": 6, "adapt_3d_iterations": 0, "post_dir_files": 0}
    assert L._classify_solve_stage(st, real) == "port_adaptive_2d"
    assert L._is_early_exit("port_adaptive_2d", st) is True
    # 慢模型自适应 >120 s 被掐（零产物）同样要算早退：不再用时长当门槛
    assert L._is_early_exit("adaptive_3d", {**st, "adapt_3d_iterations": 6}) is True


def test_solve_chain_retries_once_on_early_exit(monkeypatch):
    """早退时自动重跑一次，每次失败都留在 attempts_history 里。"""
    calls = {"n": 0}

    def _solve(*a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"success": False, "error_code": "SOLVER_EXITED_EARLY",
                    "early_exit": True, "stage": "adaptive_3d", "solver_seconds": 36.5,
                    "adapt_3d_iterations": 3, "post_dir_files": 0,
                    "last_solver_cmdline": "phofem Design ADAPTIVE-MESH"}
        return {"success": True, "setup_name": "RF", "saw_solver": True, "solver_seconds": 1629.4}

    monkeypatch.setattr(A, "run_laspcem_solve", _solve)
    out = A._run_solve_chain("C:/p/P.sem", setup_name="RF")

    assert out["success"] is True
    assert out["solve_attempts"] == 2
    hist = out["solve_result"]["attempts_history"]
    assert len(hist) == 1
    first = hist[0]
    assert first["attempt"] == 1
    assert first["error_code"] == "SOLVER_EXITED_EARLY"
    assert first["stage"] == "adaptive_3d"                   # 提层前这里是 None
    assert first["adapt_3d_iterations"] == 3                 # 同上
    assert first["post_dir_files"] == 0
    assert "ADAPTIVE-MESH" in first["last_solver_cmdline"]
    assert calls["n"] == 2


def test_classify_stage_with_laspcem_background_mesh_cmdline():
    """真机第二种形态：`laspcem /background …/Design_MESH.py`（无 ADAPTIVE-MESH 字样）。"""
    real = ("mpiexec -n 4 D:/LASPCEM_2026/bin/laspcem /background "
            "C:/x/Rect_ATT3/1_Result/Rect_ATT3/1_Result_cur/../../Design_MESH.py")
    st = {"adapt_2d_iterations": 0, "adapt_3d_iterations": 0, "post_dir_files": 0}
    assert L._classify_solve_stage(st, real) == "mesh_build"
    assert L._is_early_exit("mesh_build", st) is True          # 轮数全 0 也要算早退
    # 有扫频产物就不算
    assert L._is_early_exit("mesh_build", {**st, "post_dir_files": 3}) is False


def test_early_exit_covers_unknown_stage(tmp_path, monkeypatch):
    """阶段认不出（轮数全 0、cmdline 无特征）但日志没确认结束时，也要判早退。"""
    st = {"adapt_2d_iterations": 0, "adapt_3d_iterations": 0, "post_dir_files": 0}
    assert L._is_early_exit("unknown", st, None) is True          # 日志都没有/读不到
    assert L._is_early_exit("unknown", st, False) is True
    assert L._is_early_exit("unknown", st, True) is False         # 日志说正常结束了，不重试
    assert L._is_early_exit("unknown", {**st, "post_dir_files": 2}, None) is False


def test_solve_chain_retries_up_to_configured_attempts(monkeypatch):
    """连续早退两次、第三次成功（ATT1dB 实测序列）：默认 retry_attempts=2 要跑到第 3 次。"""
    calls = {"n": 0}

    def _solve(*a, **k):
        calls["n"] += 1
        if calls["n"] < 3:
            return {"success": False, "error_code": "SOLVER_EXITED_EARLY",
                    "stage": "port_adaptive_2d", "solver_seconds": 12.2,
                    "post_dir_files": 0, "adapt_2d_iterations": 7,
                    "last_solver_cmdline": "phofem Design ADAPTIVE-MESH-2D"}
        return {"success": True, "setup_name": "RF", "saw_solver": True}

    monkeypatch.setattr(A, "run_laspcem_solve", _solve)
    out = A._run_solve_chain("C:/p/P.sem", setup_name="RF")

    assert out["success"] is True
    assert out["solve_attempts"] == 3
    assert [h["attempt"] for h in out["solve_result"]["attempts_history"]] == [1, 2]
    assert calls["n"] == 3


def test_solve_chain_stops_at_configured_attempts(monkeypatch):
    """retry_attempts=1 ⇒ 最多 2 次就收手，别无限重试。"""
    calls = {"n": 0}

    def _solve(*a, **k):
        calls["n"] += 1
        return {"success": False, "error_code": "SOLVER_EXITED_EARLY", "post_dir_files": 0}

    monkeypatch.setattr(A, "run_laspcem_solve", _solve)
    out = A._run_solve_chain("C:/p/P.sem", setup_name="RF", retry_attempts=1)
    assert out["success"] is False
    assert calls["n"] == 2 and out["solve_attempts"] == 2


def test_solve_stage_ignores_stale_design_post(tmp_path):
    """已求解工程再跑：老 Design_POST 不能算成本次产物，否则早退判不出来。"""
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"x")
    post = tmp_path / "P" / "1_Result" / "Design_POST"
    post.mkdir(parents=True)
    (post / "Design.net").write_text(" S 2 2 2\n   1.0\n 1 0 1 0\n", encoding="utf-8")
    (post / "Design.port").write_text("old", encoding="utf-8")

    before = L._design_post_snapshot(str(sem))
    assert len(before) == 2

    st = L._solve_stage(str(sem), post_before=before)
    assert st["post_dir_files"] == 0            # 本次没有任何新产物
    assert st["post_dir_files_total"] == 2      # 老文件仍在（诊断用）
    assert L._is_early_exit("adaptive_3d", st) is True

    # 没有快照的老口径（get_laspcem_setup 用）保持"数全部"
    st_all = L._solve_stage(str(sem))
    assert st_all["post_dir_files"] == 2


def test_text_has_failure_markers():
    assert L._text_has_failure("Traceback (most recent call last):") is True
    assert L._text_has_failure("OK import") is False
    assert L._text_has_failure("Import AEDT file failed") is False          # 基础判据不认这条
    assert L._text_has_failure("Import AEDT file failed",
                              extra=("Import AEDT file failed",)) is True


def test_solve_chain_always_sets_attempts_keys(monkeypatch):
    """没重试过也要有 attempts / attempts_history（空列表），别让消费方判空。"""
    def _solve(*a, **k):
        return {"success": True, "solved": True}

    monkeypatch.setattr(A, "run_laspcem_solve", _solve)
    out = A._run_solve_chain("C:/p/P.sem", state={"steps": [{"name": "solve", "status": "PENDING"}]})
    assert out["solve_attempts"] == 1
    assert out["solve_result"]["attempts"] == 1
    assert out["solve_result"]["attempts_history"] == []


def test_task_list_always_has_retryable(monkeypatch):
    """task_list 的成功任务也带 retryable（None）—— 固定字段，扫表不用判空。"""
    ok = {"task_id": "t-ok", "status": "SUCCEEDED",
          "metadata": {"sem_path": "C:/p/P.sem", "operation": "solve", "steps": ["solve"]},
          "created_at": 1.0, "started_at": 1.0, "finished_at": 2.0, "error": None,
          "result": {"success": True, "steps": [{"name": "solve", "status": "SUCCEEDED"}]}}
    monkeypatch.setattr(A._runner, "list", lambda: [ok])
    monkeypatch.setattr(A, "_reap_stale", lambda: 0)
    r = A.laspcem_task_list()
    assert r["tasks"][0]["retryable"] is None
    assert r["tasks"][0]["error_code"] is None and r["tasks"][0]["message"] is None


def test_solve_chain_tolerates_null_retry_attempts(monkeypatch):
    """retry_attempts 传 None 不该抛 TypeError（schema 是 integer，但防御下）。"""
    def _solve(*a, **k):
        return {"success": False, "error_code": "SOLVER_EXITED_EARLY", "post_dir_files": 0}

    monkeypatch.setattr(A, "run_laspcem_solve", _solve)
    steps = [{"name": "solve", "status": "PENDING"}]
    out = A._run_solve_chain("C:/p/P.sem", state={"steps": steps}, retry_attempts=None)
    assert out["success"] is False
    assert out["solve_attempts"] == 1


def test_solve_chain_no_retry_when_disabled(monkeypatch):
    monkeypatch.setattr(A, "run_laspcem_solve",
                        lambda *a, **k: {"success": False, "error_code": "SOLVER_EXITED_EARLY",
                                         "early_exit": True})
    out = A._run_solve_chain("C:/p/P.sem", setup_name="RF", retry_on_early_exit=False)
    assert out["success"] is False
    assert out["solve_attempts"] == 1


def _stub_solve(monkeypatch, sem, *, finished, post_files):
    """搭一个"跑完但无解"的求解环境，供 SOLVE_INCOMPLETE / 早退 两条路径复用。"""
    class _P:
        returncode = 0

        def poll(self):
            return 0

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    for name, fn in (
        ("validate_file", lambda p, ext: str(sem)),
        ("_resolve_exe", lambda p: ("x", None)),
        ("_check_explicit_setup", lambda p, s: None),
        ("_resolve_setup_name", lambda p, s: "RF"),
        ("_project_in_use", lambda p: []),
        ("_clear_stale_lock", lambda p: None),
        ("is_solved", lambda p: False),
        ("detect_solution_names", lambda p: ["FEM_1"]),
        ("_spawn_script", lambda e, s: (_P(), "s.py", None)),
        ("_solver_processes", lambda: []),
        ("_solve_log_verdict", lambda p: (finished, "log")),
        ("_wait_for_solve", lambda *a, **k: {"saw_solver": True, "timed_out": False,
                                            "stalled": False, "solver_seconds": 30.0,
                                            "solver_processes": [], "cancelled": False}),
        ("_persist_solution", lambda path, exe, **k: {"saved": True, "is_solved": False}),
        ("_solve_stage", lambda p, **k: {"adapt_2d_iterations": 8, "adapt_3d_iterations": 3,
                                         "post_dir_files": post_files,
                                         "post_dir_files_total": post_files}),
    ):
        monkeypatch.setattr(L, name, fn)


def test_solve_incomplete_with_products_is_not_retryable(tmp_path, monkeypatch):
    """A 方案：跑完没收敛、但有扫频产物 ⇒ 保持 SOLVE_INCOMPLETE，不重试（重跑白等）。"""
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"ORIGINAL")
    _stub_solve(monkeypatch, sem, finished=False, post_files=5)

    r = L.run_laspcem_solve(str(sem), setup_name="RF")
    assert r["success"] is False
    assert r["error_code"] == "SOLVE_INCOMPLETE"
    assert r.get("retryable") is not True
    assert r["stage"] == "adaptive_3d" and r["post_dir_files"] == 5


def test_solve_incomplete_zero_products_becomes_early_exit(tmp_path, monkeypatch):
    """A 方案：日志半截 + 自适应阶段 + 零产物 ⇒ 按早退处理，可重试（原来的洞）。"""
    sem = tmp_path / "P.sem"
    sem.write_bytes(b"ORIGINAL")
    _stub_solve(monkeypatch, sem, finished=False, post_files=0)

    r = L.run_laspcem_solve(str(sem), setup_name="RF")
    assert r["success"] is False
    assert r["error_code"] == "SOLVER_EXITED_EARLY"
    assert r["retryable"] is True
    assert r["early_exit"] is True and r["post_dir_files"] == 0


def test_failed_solve_rolls_back_sem(tmp_path, monkeypatch):
    """补保存仍无解 ⇒ 把 .sem 回滚成求解前的字节，别让半成品写进原工程。"""
    sem = tmp_path / "P.sem"
    original = b"ORIGINAL-SEM-BYTES"
    sem.write_bytes(original)

    class _P:
        returncode = 0

        def poll(self):
            return 0

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(L, "validate_file", lambda p, ext: str(sem))
    monkeypatch.setattr(L, "_resolve_exe", lambda p: ("x", None))
    monkeypatch.setattr(L, "_check_explicit_setup", lambda p, s: None)
    monkeypatch.setattr(L, "_resolve_setup_name", lambda p, s: "RF")
    monkeypatch.setattr(L, "_project_in_use", lambda p: [])
    monkeypatch.setattr(L, "_clear_stale_lock", lambda p: None)
    monkeypatch.setattr(L, "is_solved", lambda p: False)
    monkeypatch.setattr(L, "detect_solution_names", lambda p: ["FEM_1"])
    monkeypatch.setattr(L, "_spawn_script", lambda e, s: (_P(), "s.py", None))
    monkeypatch.setattr(L, "_wait_for_solve",
                        lambda *a, **k: {"saw_solver": True, "timed_out": False, "stalled": False,
                                         "solver_seconds": 36.5, "solver_processes": [],
                                         "cancelled": False})
    monkeypatch.setattr(L, "_solve_log_verdict", lambda p: (True, "log"))
    monkeypatch.setattr(L, "_solver_processes", lambda: [])

    def _persist(path, exe, **k):
        Path(path).write_bytes(b"POLLUTED-BY-SAVEAS")   # 模拟 SaveAs 写进半成品
        return {"saved": True, "is_solved": False}

    monkeypatch.setattr(L, "_persist_solution", _persist)
    monkeypatch.setattr(L, "_solve_stage", lambda p, **k: {"adapt_2d_iterations": 6,
                                                          "adapt_3d_iterations": 3,
                                                          "post_dir_files": 0})

    r = L.run_laspcem_solve(str(sem), setup_name="RF")
    assert r["success"] is False
    assert r["error_code"] == "SOLVER_EXITED_EARLY"
    assert sem.read_bytes() == original                      # 已回滚
    assert r["persist"]["rolled_back"] is True
    # 诊断必须在**顶层**（改前这三项是 None/False；这是本次分层的回归锁）
    assert r["stage"] == "adaptive_3d"
    assert r["early_exit"] is True
    assert r["adapt_3d_iterations"] == 3
    assert "stage" not in (r.get("details") or {})            # 不许再往 details 里塞一份
    assert "persist" not in (r.get("details") or {})          # persist 只从 evidence 走


def test_wait_for_new_sems_waits_for_expected_count(tmp_path):
    """慢 design 落地间隔 > settle 时，必须凑够 expected 才收工（否则会被 _terminate 掐掉）。"""
    out = tmp_path
    a, b = out / "d1.sem", out / "d2.sem"

    def _write():
        a.write_bytes(b"a" * 10)
        time.sleep(1.2)                       # > settle_seconds
        b.write_bytes(b"b" * 10)

    th = threading.Thread(target=_write)
    th.start()
    got = L._wait_for_new_sems(str(out), {}, None, 20, poll=0.05,
                              settle_seconds=0.4, expected=2)
    th.join()
    assert sorted(Path(p).name for p in got) == ["d1.sem", "d2.sem"]


def test_wait_for_new_sems_returns_partial_on_timeout(tmp_path):
    """expected 凑不齐时不无限等：超时后返回已收到的部分，由调用方给 warning。"""
    (tmp_path / "only.sem").write_bytes(b"x" * 10)
    got = L._wait_for_new_sems(str(tmp_path), {}, None, 1.5, poll=0.05,
                              settle_seconds=0.4, expected=3)
    assert [Path(p).name for p in got] == ["only.sem"]


def test_resolve_setup_name_reports_source(tmp_path):
    """setup 名来源要可判：显式 / 探测到 / 兜底 Setup1（兜底最可疑，失败时给专用错误码）。"""
    sem = tmp_path / "P.sem"
    sem.write_text("nothing about setups here", encoding="utf-8")
    assert L._resolve_setup_name_ex(str(sem), "RF") == ("RF", "explicit")
    assert L._resolve_setup_name_ex(str(sem), "") == ("Setup1", "fallback_default")

    sem2 = tmp_path / "Q.sem"
    sem2.write_text("$begin 'Setup1(FEM)'\nSetupType=HfssDriven\n$end 'Setup1(FEM)'\n",
                    encoding="utf-8")
    name, src = L._resolve_setup_name_ex(str(sem2), "")
    assert src == "detected" and name.startswith("Setup1")


def test_import_expected_designs_overrides_scan(tmp_path, monkeypatch):
    """调用方给了 design 数就以它为准（不靠启发式），且不再误报少收。"""
    aedt = tmp_path / "three.aedt"
    aedt.write_text("DesignName='D1'\nDesignName='D2'\nDesignName='D3'\n", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    sems = [out / "three-D1.sem", out / "three-D2.sem"]

    def _wait(d, b, p, t, **k):
        for s in sems:
            s.write_bytes(b"x")
        return [str(s) for s in sems]

    monkeypatch.setattr(L, "_resolve_exe", lambda p: ("x", None))
    monkeypatch.setattr(L, "_spawn_script", lambda e, s: (None, "t.py", None))
    monkeypatch.setattr(L, "_wait_for_new_sems", _wait)
    monkeypatch.setattr(L, "is_solved", lambda p: False)

    r = L.import_aedt_as_sem(str(aedt), str(out), expected_designs=2)
    assert r["design_count_source"] == "caller"
    assert r["expected_designs"] == 2 and r["received_designs"] == 2
    assert "warning" not in r                       # 2/2 齐了，不该报警

    r2 = L.import_aedt_as_sem(str(aedt), str(out))  # 不传 ⇒ 扫出 3，少 1 ⇒ warning
    assert r2["design_count_source"] == "aedt_scan" and "warning" in r2


def test_import_warns_when_designs_missing(tmp_path, monkeypatch):
    """.aedt 有 3 个 design 只收到 2 个 .sem ⇒ 返回体必须带 warning + 数量字段。"""
    aedt = tmp_path / "three.aedt"
    aedt.write_text("DesignName='D1'\nDesignName='D2'\nDesignName='D3'\n", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    sems = [out / "three-D1.sem", out / "three-D2.sem"]

    def _wait(d, b, p, t, **k):
        for s in sems:
            s.write_bytes(b"x")
        return [str(s) for s in sems]

    monkeypatch.setattr(L, "_resolve_exe", lambda p: ("x", None))
    monkeypatch.setattr(L, "_spawn_script", lambda e, s: (None, "t.py", None))
    monkeypatch.setattr(L, "_wait_for_new_sems", _wait)
    monkeypatch.setattr(L, "is_solved", lambda p: False)

    r = L.import_aedt_as_sem(str(aedt), str(out))
    assert r["expected_designs"] == 3 and r["received_designs"] == 2
    assert "只收到 2 个" in (r.get("warning") or "")


def test_aedt_design_count_and_single_design_settle(tmp_path, monkeypatch):
    aedt = tmp_path / "one.aedt"
    aedt.write_text("DesignName='D1'\n…\nDesignName='D1'\n", encoding="utf-8")
    assert L._aedt_design_count(str(aedt)) == 1

    out = tmp_path / "out"
    out.mkdir()
    sem = out / "one-D1.sem"
    used = {}

    def _wait(d, b, p, t, **k):
        used["settle"] = k.get("settle_seconds")
        sem.write_bytes(b"x")
        return [str(sem)]

    monkeypatch.setattr(L, "_resolve_exe", lambda p: ("x", None))
    monkeypatch.setattr(L, "_spawn_script", lambda e, s: (None, "t.py", None))
    monkeypatch.setattr(L, "_wait_for_new_sems", _wait)
    monkeypatch.setattr(L, "is_solved", lambda p: False)

    L.import_aedt_as_sem(str(aedt), str(out), settle_seconds=8)
    assert used["settle"] == 2          # 单设计自适应到 2 s


# ── 5. task_list 不再把失败任务报成功 ────────────────────────────────────

def test_task_list_reports_failed_for_business_failure(monkeypatch):
    failing = {
        "task_id": "t-fail",
        "status": "SUCCEEDED",          # runner 只表示任务体正常返回
        "metadata": {"sem_path": "C:/p/P.sem", "operation": "solve", "steps": ["solve", "export"]},
        "created_at": 1.0, "started_at": 1.0, "finished_at": 2.0, "error": None,
        "result": {
            "success": False, "error_code": "SOLVE_NOT_SAVED", "message": "没保存",
            "steps": [{"name": "solve", "status": "FAILED"}, {"name": "export", "status": "SKIPPED"}],
        },
    }
    monkeypatch.setattr(A._runner, "list", lambda: [failing])
    monkeypatch.setattr(A, "_reap_stale", lambda: 0)
    A._phases.pop("t-fail", None)        # 模拟查询后内存 state 已被回收

    r = A.laspcem_task_list()
    item = r["tasks"][0]
    assert item["status"] == "FAILED"
    assert item["error_code"] == "SOLVE_NOT_SAVED"
    assert item["steps_detail"] == [{"name": "solve", "status": "FAILED"},
                                    {"name": "export", "status": "SKIPPED"}]


def test_solve_query_failure_exposes_attempts(monkeypatch):
    """失败体也要带 solve_attempts / retryable（实测漏过：只在成功分支透出）。"""
    snap = {
        "task_id": "t-early", "status": "SUCCEEDED",
        "metadata": {"sem_path": "C:/p/P.sem", "operation": "solve", "steps": ["solve", "export"]},
        "created_at": 1.0, "started_at": 1.0, "finished_at": 2.0, "error": None,
        "result": {
            "success": False, "error_code": "SOLVER_EXITED_EARLY", "message": "早退",
            "retryable": True, "solve_attempts": 2,
            "steps": [{"name": "solve", "status": "FAILED"}, {"name": "export", "status": "SKIPPED"}],
            "solve_result": {"success": False, "error_code": "SOLVER_EXITED_EARLY",
                             "attempts": 2,
                             "attempts_history": [{"attempt": 1, "stage": "adaptive_3d"}]},
        },
    }
    monkeypatch.setattr(A._runner, "snapshot", lambda tid: snap)
    A._phases.pop("t-early", None)

    r = A.laspcem_solve_query("t-early")
    assert r["status"] == "FAILED"
    assert r["solve_attempts"] == 2
    assert r["retryable"] is True
    assert r["solve_result"]["attempts_history"][0]["stage"] == "adaptive_3d"


# ── 6. then_export 用求解时的 setup ──────────────────────────────────────

def test_solve_chain_passes_resolved_setup_to_export(monkeypatch):
    calls = {}

    monkeypatch.setattr(A, "run_laspcem_solve",
                        lambda *a, **k: {"success": True, "setup_name": "RF",
                                         "saw_solver": True, "solver_seconds": 1.0})

    def _fake_export(sem_path, output_path="", setup_name="", **kw):
        calls["setup"] = setup_name
        return {"success": True}

    monkeypatch.setattr(A, "export_laspcem_snp", _fake_export)

    out = A._run_solve_chain("C:/p/P.sem", setup_name="", then_export=True)
    assert out["success"] is True
    assert calls["setup"] == "RF"        # 不是默认的 Setup1/FEM_Setup1
