"""AEDT 进程/版本识别 + com_child 失败分档 + 导出覆盖保护的回归测试。

覆盖 2026-11-26 的四处改动（现场机 star 的"查询全部 AEDT_NOT_RESPONDING"根因是
双版本 AEDT 下裸 ProgID 走 CurVer 连到了另一版本）：
  1. `aedt_procs.exe_version` 能从三种安装路径 + PE 文件版本推出 `YYYY.R`
  2. `progid_candidates` **只**给出确实在运行的版本（否则 Dispatch 会新建实例）
  3. `_com_reason/_com_error_code` 把子进程失败分成不同错误码
  4. `export_hfss_snp` 不再静默覆盖已存在的输出文件
"""

from __future__ import annotations


import pytest

from servers.ansys import aedt_procs as A
from servers.ansys import project_manage as PM
from servers.ansys import run_analysis as RA
from servers.ansys import com_child as CC


@pytest.mark.parametrize("path,expected", [
    (r"C:\Program Files\AnsysEM\AnsysEM20.2\Win64\ansysedt.exe", "2020.2"),
    (r"C:\Program Files\AnsysEM\v242\Win64\ansysedt.exe", "2024.2"),
    (r"C:\Program Files\AnsysEM\AnsysEM2024R2\Win64\ansysedt.exe", "2024.2"),
    (r"D:\Ansys 2024\AnsysEM\Win64\ansysedt.exe", ""),      # 路径里没版本 → 交给 PE 版本兜底
])
def test_exe_version_from_path(path, expected):
    assert A.exe_version(path) == expected


def test_progid_candidates_only_running_versions():
    """只把"确实在跑"的版本排进候选：否则 Dispatch 会新建一个 AEDT。"""
    infos = {
        100: {"cmdline": "ansysedt.exe", "exe": "", "version": "2020.2", "is_helper": False},
        200: {"cmdline": "ansysedt.exe -Embedding", "exe": "", "version": "", "is_helper": True},
    }
    assert A.progid_candidates(infos) == ["Ansoft.ElectronicsDesktop.2020.2"]
    assert A.progid_candidates({}) == []                     # 没实例 → 不给版本化条目


def test_version_report_flags_mismatch(monkeypatch):
    monkeypatch.setattr(A, "curver", lambda: ("Ansoft.ElectronicsDesktop.2024.2", "2024.2"))
    infos = {100: {"cmdline": "x", "exe": "", "version": "2020.2", "is_helper": False}}
    rep = A.version_report(infos)
    assert rep["version_mismatch"] is True
    assert rep["aedt_versions_running"] == ["2020.2"]
    assert rep["curver_version"] == "2024.2"


def test_version_report_no_mismatch_when_versions_match(monkeypatch):
    monkeypatch.setattr(A, "curver", lambda: ("Ansoft.ElectronicsDesktop.2020.2", "2020.2"))
    infos = {100: {"cmdline": "x", "exe": "", "version": "2020.2", "is_helper": False}}
    assert A.version_report(infos)["version_mismatch"] is False


@pytest.mark.parametrize("err,code", [
    ("[version_mismatch] 版本不一致", "AEDT_VERSION_MISMATCH"),
    ("[shell_only] 只剩空壳", "AEDT_SHELL_ONLY"),
    ("[not_running] AEDT 未运行", "AEDT_NOT_RUNNING"),
    ("[permission_mismatch] 权限不一致", "AEDT_PERMISSION_MISMATCH"),
    ("[attach_failed] 连不上", "AEDT_NOT_RESPONDING"),
    ("旧式无标记的错误", "AEDT_NOT_RESPONDING"),            # 向后兼容
])
def test_com_error_code_mapping(err, code):
    assert PM._com_error_code(err) == code
    assert PM._strip_reason(err) in ("版本不一致", "只剩空壳", "AEDT 未运行", "权限不一致", "连不上", err)


def test_existing_snp_matches_placeholder(tmp_path):
    """`.sNp` 占位要按 `.s*p` 通配判重（导出前不知道端口数）。"""
    (tmp_path / "P_D.s2p").write_text("x", encoding="utf-8")
    assert RA._existing_snp(tmp_path / "P_D.sNp") is not None
    assert RA._existing_snp(tmp_path / "Other.sNp") is None
    assert RA._existing_snp(tmp_path / "P_D.s2p") is not None


def test_export_refuses_to_overwrite_explicit_path(tmp_path, monkeypatch):
    """显式给已存在的 output_path、又没传 overwrite → OUTPUT_ALREADY_EXISTS（不再静默覆盖）。"""
    aedt = tmp_path / "Demo.aedt"
    aedt.write_text("x", encoding="utf-8")
    existing = tmp_path / "out.s2p"
    existing.write_text("OLD", encoding="utf-8")

    monkeypatch.setattr(RA, "aedt_is_running", lambda: True)
    monkeypatch.setattr(RA, "_solved_evidence_or_error",
                        lambda _p, _d, _s: ({"found": True, "files": [], "count": 1,
                                            "directory": str(tmp_path)}, None))

    res = RA.export_hfss_snp(str(aedt), "HFSSDesign1", "Setup1", "Sweep",
                             output_path=str(existing))
    assert res["success"] is False
    assert res["error_code"] == "OUTPUT_ALREADY_EXISTS"
    assert existing.read_text(encoding="utf-8") == "OLD"     # 原文件没被动
    # 额外字段统一挂在 details 下（error_response 的约定）
    assert res["details"]["existing_path"] == str(existing)
    assert res["details"]["suggested_path"].endswith(".s2p")


def test_export_overwrite_true_is_allowed(tmp_path, monkeypatch):
    """overwrite=True 时不拦（后续会真的去调 com_child，这里只验证不返回 OUTPUT_ALREADY_EXISTS）。"""
    aedt = tmp_path / "Demo.aedt"
    aedt.write_text("x", encoding="utf-8")
    existing = tmp_path / "out.s2p"
    existing.write_text("OLD", encoding="utf-8")

    monkeypatch.setattr(RA, "aedt_is_running", lambda: True)
    monkeypatch.setattr(RA, "_solved_evidence_or_error",
                        lambda _p, _d, _s: ({"found": True, "files": [], "count": 1,
                                            "directory": str(tmp_path)}, None))
    monkeypatch.setattr(PM, "_call_com_child",
                        lambda *a, **k: (False, None, "[attach_failed] 测试桩：不连 AEDT"))
    monkeypatch.setattr(RA, "_call_com_child", PM._call_com_child, raising=False)

    res = RA.export_hfss_snp(str(aedt), "HFSSDesign1", "Setup1", "Sweep",
                             output_path=str(existing), overwrite=True)
    assert res.get("error_code") != "OUTPUT_ALREADY_EXISTS"
    assert res["success"] is False                             # 撞到桩的 COM 失败


def test_export_surfaces_evidence_quality(tmp_path, monkeypatch):
    """导出成功要把证据形态/年龄/疑点回给 agent，不能只有一句 result_verified=true。

    （2026-12：证据可能是「扫频点记录」也可能是「只有自适应 pass」，还可能是旧解、
    或混着别的 setup 号的记录 —— 笼统判 true 会把弱证据说成强证据。）
    """
    aedt = tmp_path / "Demo.aedt"
    aedt.write_text("x", encoding="utf-8")
    out = tmp_path / "out.s2p"
    out.write_text("! touchstone\n", encoding="utf-8")

    monkeypatch.setattr(RA, "aedt_is_running", lambda: True)
    monkeypatch.setattr(RA, "_solved_evidence_or_error", lambda _p, _d, _s: ({
        "found": True, "files": [str(tmp_path / "DV1_S66_V160_F229_SU.txt")], "count": 1,
        "directory": str(tmp_path), "observed": {"*_SU.txt": 1, "*.su": 0},
        "sweep_solution": {"found": False, "count": 0, "newest_mtime": None},
        "mode": "sweep", "setup_numbers": ["63", "66"], "age_seconds": 3 * 86400,
        "warnings": ["求解记录是 3.0 天前的（工程之后又保存过），导出的是旧解；"],
    }, None))
    monkeypatch.setattr(PM, "_call_com_child", lambda *a, **k: (
        True, {"snp_path": str(out), "size": out.stat().st_size, "port_count": 2,
               "port_count_source": "content", "solution": "Setup1 : Sweep", "pid": 1}, ""))
    monkeypatch.setattr(RA, "_call_com_child", PM._call_com_child, raising=False)

    res = RA.export_hfss_snp(str(aedt), "HFSSDesign1", "Setup1", "Sweep",
                             output_path=str(out), overwrite=True)
    assert res["success"] is True
    assert res["evidence_mode"] == "sweep"
    assert res["evidence_setup_numbers"] == ["63", "66"]
    assert res["evidence_sweep_solution_found"] is False
    assert res["warnings"], "旧解/归属不明的疑点必须回给调用方"


def test_export_warnings_is_always_a_list(tmp_path, monkeypatch):
    """无告警时也要返回 `warnings: []`（与 get_hfss_solve_logs 等口径一致）。"""
    aedt = tmp_path / "Demo.aedt"
    aedt.write_text("x", encoding="utf-8")
    out = tmp_path / "out.s2p"
    out.write_text("! touchstone\n", encoding="utf-8")

    monkeypatch.setattr(RA, "aedt_is_running", lambda: True)
    monkeypatch.setattr(RA, "_solved_evidence_or_error", lambda _p, _d, _s: ({
        "found": True, "files": [str(tmp_path / "DV1_S66_V160_F229_SU.txt")], "count": 1,
        "directory": str(tmp_path), "observed": {"*_SU.txt": 1, "*.su": 0},
        "sweep_solution": {"found": True, "count": 1, "newest_mtime": None},
        "mode": "sweep", "setup_numbers": ["66"], "age_seconds": 12.0, "warnings": [],
    }, None))
    monkeypatch.setattr(PM, "_call_com_child", lambda *a, **k: (
        True, {"snp_path": str(out), "size": out.stat().st_size, "port_count": 2,
               "port_count_source": "content", "solution": "Setup1 : Sweep", "pid": 1}, ""))
    monkeypatch.setattr(RA, "_call_com_child", PM._call_com_child, raising=False)

    res = RA.export_hfss_snp(str(aedt), "HFSSDesign1", "Setup1", "Sweep",
                             output_path=str(out), overwrite=True)
    assert res["success"] is True
    assert res["warnings"] == []


# ── com_child 的失败分档：什么条件下抛哪个 reason（此前只有 ad-hoc 验过，套件不红） ──

GUI = {"cmdline": "ansysedt.exe", "exe": r"C:\x\AnsysEM20.2\Win64\ansysedt.exe",
       "version": "2020.2", "is_helper": False}
SHELL = {"cmdline": "ansysedt.exe -Embedding", "exe": "", "version": "", "is_helper": True}


def _com_boom(*_a, **_k):
    raise RuntimeError("COM 连不上（桩）")


def _patch_com(monkeypatch, *, curver_version: str = "2020.2",
               reaped: list[int] | None = None) -> None:
    """把所有 COM 通道打成必失败，并固定 CurVer / 空壳清理结果。"""
    from win32com.client import Dispatch

    monkeypatch.setattr(Dispatch, "__call__", _com_boom, raising=False)
    monkeypatch.setattr("win32com.client.Dispatch", _com_boom)
    monkeypatch.setattr("win32com.client.GetActiveObject", _com_boom)
    monkeypatch.setattr(CC, "_reap_orphan_shells", lambda infos: list(reaped or []))
    monkeypatch.setattr(A, "curver",
                        lambda: (f"Ansoft.ElectronicsDesktop.{curver_version}", curver_version))


def test_attach_reason_not_running(monkeypatch):
    monkeypatch.setattr(CC, "_infos", lambda: {})
    with pytest.raises(CC.ComChildError) as ei:
        CC._attach()
    assert ei.value.reason == "not_running"


def test_attach_reason_shell_only(monkeypatch):
    """只剩 -Embedding 空壳且清掉了 → shell_only（提示重开 AEDT）。"""
    monkeypatch.setattr(CC, "_infos", lambda: {200: dict(SHELL)})
    _patch_com(monkeypatch, reaped=[200])
    with pytest.raises(CC.ComChildError) as ei:
        CC._attach()
    assert ei.value.reason == "shell_only"
    assert "200" in str(ei.value)


def test_attach_reason_version_mismatch(monkeypatch):
    """运行实例 2020.2、CurVer 却指 2024.2，且版本化 ProgID 也没连上 → version_mismatch。"""
    monkeypatch.setattr(CC, "_infos", lambda: {100: dict(GUI)})
    _patch_com(monkeypatch, curver_version="2024.2")
    with pytest.raises(CC.ComChildError) as ei:
        CC._attach()
    assert ei.value.reason == "version_mismatch"
    assert "2024.2" in str(ei.value) and "2020.2" in str(ei.value)


def test_attach_reason_attach_failed_when_versions_match(monkeypatch):
    monkeypatch.setattr(CC, "_infos", lambda: {100: dict(GUI)})
    _patch_com(monkeypatch, curver_version="2020.2")
    with pytest.raises(CC.ComChildError) as ei:
        CC._attach()
    assert ei.value.reason == "attach_failed"


def test_cmd_state_reason_permission_mismatch(monkeypatch):
    """连到空壳、同时机器上有真 GUI → permission_mismatch（UAC 隔离的典型形态）。"""
    infos = {100: dict(GUI), 200: dict(SHELL)}

    class _Desk:
        def GetProjectList(self):
            return []

        def GetActiveProject(self):
            return None

        def GetProcessID(self):
            return 200                       # 连到了空壳

    monkeypatch.setattr(CC, "_infos", lambda: infos)
    monkeypatch.setattr(CC, "_attach", lambda infos=None: (_Desk(), "Ansoft.ElectronicsDesktop.2020.2"))
    with pytest.raises(CC.ComChildError) as ei:
        CC.cmd_state()
    assert ei.value.reason == "permission_mismatch"
    assert "100" in str(ei.value)            # 指出真实 GUI 是哪个 PID


# ── Touchstone 端口数推断：标准形态 + 带端口阻抗形态 ────────────

@pytest.mark.parametrize("cols,n", [
    (4, 1),        # 1 端口：1 + 2*1
    (9, 2),        # 2 端口：1 + 2*4
    (33, 4),       # 4 端口：1 + 2*16
    # 注：1 端口带/不带端口阻抗都是 4 列（1+2 == 1+1+2），无法区分，口径一致
    (11, 2),       # 2 端口 + 端口阻抗：1 + 2 + 8
    (37, 4),       # 4 端口 + 端口阻抗：1 + 4 + 32
    (10, 0),       # 两种形态都不匹配 → 推不出来
])
def test_ports_from_cols(cols, n):
    assert CC._ports_from_cols(cols) == n


def test_snport_from_content_handles_port_impedance(tmp_path):
    """带端口阻抗的 2 端口 Touchstone（11 列）不能被判成「推不出来」。"""
    f = tmp_path / "x.s2p"
    f.write_text("# HZ S RI R 50\n1.0e9 " + " ".join(["0.1"] * 10) + "\n", encoding="utf-8")
    assert CC._snport_from_content(f) == 2


def test_snport_from_content_standard_two_port(tmp_path):
    f = tmp_path / "y.s2p"
    f.write_text("# HZ S MA\n1.0e9 " + " ".join(["0.1"] * 8) + "\n", encoding="utf-8")
    assert CC._snport_from_content(f) == 2
