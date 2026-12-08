"""HFSS 求解证据判定：*_SU.txt / *.su 的 Success 1 + mtime 过滤 + 扫频类型 + 导出预检。"""
import os
import time

import servers.ansys.project_manage as pm
import servers.ansys.run_analysis as ra
from servers.ansys.run_analysis import (
    _evidence_mode,
    _hfss_su_evidence,
    _setup_sweep_types,
    _solved_evidence_or_error,
)

DESIGN = "HFSSDesign1"
SETUP = "Setup1"


def _mk(tmp_path, design=DESIGN):
    d = tmp_path / "P.aedtresults" / f"{design}.results"
    d.mkdir(parents=True)
    return d


def _bump_mtime(p, delta=5.0):
    """把 mtime 往后推，模拟「文件被保存过」（缓存键含路径 + mtime + 大小）。"""
    t = time.time() + delta
    os.utime(p, (t, t))


def _aedt(tmp_path, sweeps=("Fast",), design=DESIGN, setup=SETUP, enabled=True):
    """按 .aedt 真实文本结构造一个最小工程（缩进与真机一致）。"""
    sw = ""
    if sweeps:
        blocks = "".join(
            f"\t\t\t\t\t\t$begin 'Sweep{i}'\r\n"
            f"\t\t\t\t\t\t\tID={i}\r\n"
            f"\t\t\t\t\t\t\tRangeType='LinearStep'\r\n"
            + (f"\t\t\t\t\t\t\tType='{t}'\r\n" if t else "")
            + ("\t\t\t\t\t\t\tIsEnabled=false\r\n" if not enabled else "")
            + f"\t\t\t\t\t\t$end 'Sweep{i}'\r\n"
            for i, t in enumerate(sweeps))
        sw = f"\t\t\t\t\t$begin 'Sweeps'\r\n{blocks}\t\t\t\t\t$end 'Sweeps'\r\n"
    text = (
        f"$begin 'AnsoftProject'\r\n"
        f"\t$begin 'HFSSModel'\r\n"
        f"\t\tName='{design}'\r\n"
        f"\t\t$begin 'AnalysisSetup'\r\n"
        f"\t\t\t$begin 'SolveSetups'\r\n"
        f"\t\t\t\t$begin '{setup}'\r\n"
        f"\t\t\t\t\tID=3\r\n"
        f"\t\t\t\t\tSetupType='HfssDriven'\r\n"
        f"{sw}"
        f"\t\t\t\t$end '{setup}'\r\n"
        f"\t\t\t$end 'SolveSetups'\r\n"
        f"\t\t$end 'AnalysisSetup'\r\n"
        f"\t$end 'HFSSModel'\r\n"
        f"$end 'AnsoftProject'\r\n"
    )
    p = tmp_path / "P.aedt"
    p.write_text(text, encoding="utf-8")
    return p


# ── 证据扫描 ────────────────────────────────────────────────

def test_su_evidence_found_without_time_filter(tmp_path):
    d = _mk(tmp_path)
    (d / "DV1_S61_V1_F1_SU.txt").write_text("Success 1\nNumTets 100\n", encoding="utf-8")
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)
    assert su["found"] is True and su["count"] == 1
    assert su["files"][0].endswith("DV1_S61_V1_F1_SU.txt")
    assert su["observed"] == {"*_SU.txt": 1, "*.su": 0}


def test_su_evidence_filters_stale_files_by_mtime(tmp_path):
    """上一次求解留下的旧记录不能当本次成功证据。"""
    d = _mk(tmp_path)
    old = d / "DV1_S61_V1_F1_SU.txt"
    old.write_text("Success 1\n", encoding="utf-8")
    past = time.time() - 3600
    os.utime(old, (past, past))
    new = d / "DV1_S61_V2_F2_SU.txt"
    new.write_text("Success 1\n", encoding="utf-8")

    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN, since_ts=time.time() - 60)
    assert su["count"] == 1 and su["files"][0].endswith("V2_F2_SU.txt")

    su_all = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)
    assert su_all["count"] == 2


def test_adaptive_pass_su_files_count_by_default(tmp_path):
    """Fast / Interpolating 扫频只落自适应 pass 的 *.su —— 默认必须算成功记录。"""
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("VersionID HFSS2019\nSuccess 1\nNumTets 48560\n",
                                            encoding="utf-8")
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)
    assert su["found"] is True and su["count"] == 1
    assert su["observed"] == {"*_SU.txt": 0, "*.su": 1}


def test_su_files_can_be_excluded(tmp_path):
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN, include_su=False)
    assert su["found"] is False and su["count"] == 0
    assert su["observed"]["*.su"] == 1        # 排障要看得到目录里其实有


def test_su_evidence_rejects_non_success(tmp_path):
    d = _mk(tmp_path)
    (d / "DV1_S61_V1_F1_SU.txt").write_text("Success 0\nNumTets 100\n", encoding="utf-8")
    assert _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)["found"] is False


def test_su_evidence_missing_directory(tmp_path):
    su = _hfss_su_evidence(str(tmp_path / "absent"), DESIGN)
    assert su["found"] is False and su["count"] == 0
    assert su["observed"] == {"*_SU.txt": 0, "*.su": 0}


# ── 扫频类型 ────────────────────────────────────────────────

def test_sweep_types_fast(tmp_path):
    assert _setup_sweep_types(str(_aedt(tmp_path, sweeps=("Fast",))), SETUP) == ["fast"]


def test_sweep_types_discrete_and_absent_type(tmp_path):
    p = _aedt(tmp_path, sweeps=("Discrete", None))
    assert _setup_sweep_types(str(p), SETUP) == ["discrete", "auto"]


def test_sweep_types_no_sweep(tmp_path):
    assert _setup_sweep_types(str(_aedt(tmp_path, sweeps=())), SETUP) == []


def test_sweep_types_unknown_setup(tmp_path):
    assert _setup_sweep_types(str(_aedt(tmp_path)), "NoSuchSetup") is None


def test_sweep_types_ambiguous_across_designs(tmp_path):
    """两个设计里有同名 setup → 说不清就返回 None（上层按保守口径处理）。"""
    p = _aedt(tmp_path)
    two = p.read_text(encoding="utf-8")
    p.write_text(two + two, encoding="utf-8")
    assert _setup_sweep_types(str(p), SETUP) is None


def test_sweep_types_cache_invalidates_on_file_change(tmp_path):
    """`_setup_sweep_types` 记忆化：同一文件重复调用命中缓存，文件一改必须重新解析。"""
    p = _aedt(tmp_path, sweeps=("Fast",))
    assert _setup_sweep_types(str(p), SETUP) == ["fast"]
    # 改内容并把 mtime 往前推，模拟「工程被保存」
    text = p.read_text(encoding="utf-8").replace("Type='Fast'", "Type='Discrete'")
    p.write_text(text, encoding="utf-8")
    _bump_mtime(p)
    assert _setup_sweep_types(str(p), SETUP) == ["discrete"]


def test_evidence_mode_mapping():
    assert _evidence_mode(None) == "unknown"
    assert _evidence_mode([]) == "adaptive_only"
    assert _evidence_mode(["fast"]) == "sweep"


# ── 导出预检 ────────────────────────────────────────────────

def test_precheck_blocks_export_without_any_evidence(tmp_path):
    p = _aedt(tmp_path, sweeps=("Fast",))
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert su is None
    assert err["success"] is False and err["error_code"] == "SOLVE_REQUIRED"
    assert err["details"]["evidence_mode"] == "sweep"


def test_precheck_passes_for_fast_sweep_with_adaptive_records(tmp_path):
    """软 IP 模板的 Fast 扫频：没有 *_SU.txt，只有 *.su —— 不能判 SOLVE_REQUIRED。"""
    p = _aedt(tmp_path, sweeps=("Fast",))
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert err is None and su["found"] is True and su["mode"] == "sweep"


def test_precheck_passes_with_sweep_point_records(tmp_path):
    p = _aedt(tmp_path, sweeps=("Discrete",))
    d = _mk(tmp_path)
    (d / "DV1_S1605_V2037_F2174_SU.txt").write_text("Success 1\n", encoding="utf-8")
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert err is None and su["found"] is True


def test_precheck_rejects_setup_without_sweep(tmp_path):
    """单频 setup 的 *.su 全 Success 1，也没有扫频数据可导 —— 必须提前拒。"""
    p = _aedt(tmp_path, sweeps=())
    d = _mk(tmp_path)
    (d / "DV1_S1_SD1_V0.su").write_text("Success 1\n", encoding="utf-8")
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert su is None and err["error_code"] == "NO_SWEEP_DATA"
    assert err["details"]["evidence_mode"] == "adaptive_only"
    assert "没有扫频" in err["message"]


# ── 扫频解产物 / 证据质量告警（不阻断）──────────────────────

def test_evidence_detects_sweep_solution_artifacts(tmp_path):
    """Fast/Interpolating 的扫频解是 `*_SOL*_M0_*.sd`；
    `_M<idx>`（idx≥1）是自适应 pass 解，不算（见 test_sweep_solution_excludes_pass_records）。"""
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    (d / "DV1_SOL64_M0_V160.sd").mkdir()
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)
    assert su["sweep_solution"]["found"] is True and su["sweep_solution"]["count"] == 1


def test_precheck_warns_when_only_adaptive_records_and_no_sweep_solution(tmp_path):
    p = _aedt(tmp_path, sweeps=("Fast",))
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert err is None
    assert any("没看到扫频解产物" in w for w in su["warnings"])


def test_precheck_no_warning_once_sweep_solution_present(tmp_path):
    p = _aedt(tmp_path, sweeps=("Fast",))
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    (d / "DV1_SOL64_M0_V160.sd").mkdir()
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert err is None and su["warnings"] == []


def test_precheck_warns_on_stale_evidence(tmp_path):
    """证据是 3 天前的 = 旧解：不阻断导出，但必须告警。"""
    p = _aedt(tmp_path, sweeps=("Discrete",))
    d = _mk(tmp_path)
    f = d / "DV1_S1605_V2037_F2174_SU.txt"
    f.write_text("Success 1\n", encoding="utf-8")
    past = time.time() - 3 * 86400
    os.utime(f, (past, past))
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert err is None
    assert any("天前" in w for w in su["warnings"])
    assert su["age_seconds"] is not None and su["age_seconds"] > 2 * 86400


def test_precheck_warns_on_mixed_setup_numbers(tmp_path):
    """一个结果目录混着多个 setup 号的记录（真机 CPW_SL：S63/S65/S66）→ 告警归属不明。"""
    p = _aedt(tmp_path, sweeps=("Discrete",))
    d = _mk(tmp_path)
    (d / "DV1_S63_SD1_V0.su").write_text("Success 1\n", encoding="utf-8")
    (d / "DV1_S66_V160_F229_SU.txt").write_text("Success 1\n", encoding="utf-8")
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert err is None
    assert su["setup_numbers"] == ["63", "66"]
    assert any("多个 setup 号" in w for w in su["warnings"])


# ── 导出响应：result_verified 要按证据强度给 ────────────────

def _stub_export(monkeypatch, tmp_path):
    """把 AEDT 与 COM 子进程全部替掉，只留导出响应组装这段真跑。"""
    snp = tmp_path / "out.s2p"
    snp.write_text("! touchstone\n1 0 0\n", encoding="utf-8")
    monkeypatch.setattr(ra, "aedt_is_running", lambda: True)
    monkeypatch.setattr(ra, "default_result_path", lambda *a, **k: str(snp))
    # ⚠️ export_hfss_snp 内部是函数级 import，必须打在 project_manage 上
    monkeypatch.setattr(pm, "_call_com_child", lambda *a, **k: (True, {
        "snp_path": str(snp), "size": snp.stat().st_size, "port_count": 2,
        "port_count_source": "content", "solution": "Setup1 : Sweep", "pid": 1}, None))
    return snp


def test_export_result_verified_true_with_sweep_point_records(tmp_path, monkeypatch):
    p = _aedt(tmp_path, sweeps=("Discrete",))
    d = _mk(tmp_path)
    (d / "DV1_S1605_V2037_F2174_SU.txt").write_text("Success 1\n", encoding="utf-8")
    _stub_export(monkeypatch, tmp_path)
    out = ra.export_hfss_snp(str(p), DESIGN, SETUP)
    assert out["success"] is True and out["result_verified"] is True
    assert out["evidence_sweep_solution_found"] is False
    assert out["warnings"] == []


def test_export_result_verified_none_with_only_adaptive_records(tmp_path, monkeypatch):
    """只有自适应 pass 的 *.su、也没有扫频解产物 → 不能报「已验证」（之前硬编码 True）。"""
    p = _aedt(tmp_path, sweeps=("Fast",))
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    _stub_export(monkeypatch, tmp_path)
    out = ra.export_hfss_snp(str(p), DESIGN, SETUP)
    assert out["success"] is True
    assert out["result_verified"] is None
    assert any("扫频" in w for w in out["warnings"]), out["warnings"]


def test_export_result_verified_true_when_sweep_solution_present(tmp_path, monkeypatch):
    """Fast 扫频没 *_SU.txt 但有扫频解产物（*_SOL*.sd）→ 扫频数据确实在，可以算已验证。"""
    p = _aedt(tmp_path, sweeps=("Fast",))
    d = _mk(tmp_path)
    (d / "DV1_S86_SD1_V5304.su").write_text("Success 1\n", encoding="utf-8")
    (d / "DV1_S86_SOL87_M0_V5304.sd").write_text("x", encoding="utf-8")
    _stub_export(monkeypatch, tmp_path)
    out = ra.export_hfss_snp(str(p), DESIGN, SETUP)
    assert out["result_verified"] is True and out["evidence_sweep_solution_found"] is True


# ── 回归（BPF5_SINGLE）：禁用的 sweep / pass 解误判 ──────────────

def test_disabled_sweep_is_not_counted(tmp_path):
    """Sweep 块存在但 IsEnabled=false → 不算「有扫频」（报告 P1 第 1 点）。"""
    p = _aedt(tmp_path, sweeps=("Fast",), enabled=False)
    assert _setup_sweep_types(str(p), SETUP) == []
    assert _evidence_mode([]) == "adaptive_only"


def test_enabled_sweep_still_counted(tmp_path):
    assert _setup_sweep_types(str(_aedt(tmp_path, sweeps=("Fast",))), SETUP) == ["fast"]


def test_sweep_solution_excludes_pass_records(tmp_path):
    """`_M<idx>`（idx≥1）是自适应 pass 解，不是扫频解（报告 P1 第 2 点）。"""
    d = _mk(tmp_path)
    for i in (1, 2, 3):
        (d / f"DV1_SOL87_M{i}_V1.sd").write_text("x", encoding="utf-8")
    (d / "DV1_SOL88_M0_V1.sd").write_text("x", encoding="utf-8")
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)
    assert su["sweep_solution"]["count"] == 1, su["sweep_solution"]
    assert su["sweep_solution"]["found"] is True


def test_sweep_solution_ignored_when_scan_disabled(tmp_path):
    """已知「没有启用的 sweep」时不做文件名猜测：pass 解一个都不算扫频解。"""
    d = _mk(tmp_path)
    for i in (1, 2):
        (d / f"DV1_SOL87_M{i}_V1.sd").write_text("x", encoding="utf-8")
    (d / "DV1_SOL88_M0_V1.sd").write_text("x", encoding="utf-8")
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN, sweep_enabled=False)
    assert su["sweep_solution"]["found"] is False
    assert su["sweep_solution"]["reason"] == "setup 没有启用的 sweep"


def test_evidence_kind_and_window_flag(tmp_path):
    """found 是「本次窗口内有没有记录」，evidence_kind 才是证据形态。"""
    d = _mk(tmp_path)
    (d / "DV1_S_SD1_V0.su").write_text("Success 1\n", encoding="utf-8")
    su = _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)
    assert su["evidence_kind"] == "pass_su" and su["in_window"] is False

    (d / "DV1_S_V1_F1_SU.txt").write_text("Success 1\n", encoding="utf-8")
    assert _hfss_su_evidence(str(tmp_path / "P.aedtresults"), DESIGN)["evidence_kind"] == "su_txt"

    empty = tmp_path / "Q.aedtresults" / "HFSSDesign1.results"
    empty.mkdir(parents=True)
    assert _hfss_su_evidence(str(tmp_path / "Q.aedtresults"), DESIGN)["evidence_kind"] == "none"


def test_precheck_rejects_disabled_sweep_as_no_sweep_data(tmp_path):
    """整条链路：sweep 被禁用 → NO_SWEEP_DATA（不是 NO 扫频解的假阳性通过）。"""
    p = _aedt(tmp_path, sweeps=("Fast",), enabled=False)
    d = _mk(tmp_path)
    (d / "DV1_S_SD1_V0.su").write_text("Success 1\n", encoding="utf-8")
    (d / "DV1_SOL88_M0_V1.sd").write_text("x", encoding="utf-8")
    su, err = _solved_evidence_or_error(str(p), DESIGN, SETUP)
    assert su is None and err["error_code"] == "NO_SWEEP_DATA"
