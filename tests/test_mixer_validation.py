"""run_mixer_simulation 参数表校验回归 —— 指标名/必填字段在 MCP 层就拦，别等 exe 报错。

覆盖（2026-12-02 对齐新版 exe：defaults 删除、链路参数平铺、lo 带 direction/mode/sweep_mode、
orders 上移到链路级、14 指标、peer_link→victim）：
  ① 14 指标目录顺序与使用说明一致
  ② 指标名写错 → UNKNOWN_INDICATOR + 相似名建议
  ③ 缺硬性字段（P1dB 缺 input_power_sweep_dbm 等）→ LINK_MISSING_FIELD + 点名补哪个
  ④ 合法参数表 → None（放行）
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import servers.tooling.registry_server  # noqa: F401
from servers import mcp

from servers.simulation_tool.mixer_simulation import (
    _INDICATOR_REQUIRES,
    _MINIMAL_PROJECT,
    _MIXER_INDICATORS,
    _check_netlist_consistency,
    _check_project,
    _failure_message,
    _fmt_errors,
    _missing_field,
    _read_netlist_facts,
    run_mixer_simulation,
)


def _link(**over):
    """一条合法链路（新版平铺格式），over 覆盖链路级字段。"""
    link = {
        "in_port": 1, "out_port": 2, "input_freq_ghz": [33, 37, 1],
        "input_power_dbm": -30, "orders": {"FREQ": 5, "LO": 5},
        "lo": [{"instance": "MIX1", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
                "direction": "down", "mode": "low", "sweep_mode": "tracking"}],
        "indicators": [{"name": "变频增益"}],
    }
    link.update(over)
    return {"name": "68", "epp": "C:/fake/p.epp", "links": [link]}


def _project(indicators):
    return _link(indicators=indicators)


def test_catalog_has_14_indicators_in_document_order():
    assert len(_MIXER_INDICATORS) == 14
    assert _MIXER_INDICATORS[0] == "变频增益"
    assert _MIXER_INDICATORS[4] == "输入P1dB"
    assert _MIXER_INDICATORS[-1] == "单通道线性动态范围"
    assert set(_INDICATOR_REQUIRES["输入P1dB"]) == {"input_freq_ghz", "input_power_sweep_dbm"}
    assert _INDICATOR_REQUIRES["带内杂散"] == ("output_freq_ghz",)
    assert _INDICATOR_REQUIRES["通道间隔离度"] == ("victim",)


def test_unknown_indicator_suggests_correct_name():
    r = _check_project(_project([{"name": "变频增"}]))
    assert r["error_code"] == "UNKNOWN_INDICATOR"
    assert r["did_you_mean"] == "变频增益"
    assert len(r["valid_indicators"]) == 14


def test_missing_hard_field_is_pinpointed():
    r = _check_project(_project([{"name": "输入P1dB"}]))
    assert r["error_code"] == "LINK_MISSING_FIELD"
    assert r["missing_field"] == "input_freq_ghz"
    assert "输入P1dB" in r["message"]

    r = _check_project(_project([{"name": "通道间隔离度"}]))
    assert r["missing_field"] == "victim"

    r = _check_project(_project([{"name": "带内杂散"}]))
    assert r["missing_field"] == "output_freq_ghz"


def test_valid_project_passes():
    assert _check_project(_project([{"name": "变频增益"}])) is None
    assert _check_project(_project([{"name": "输入P1dB", "input_freq_ghz": 35.0,
                                     "input_power_sweep_dbm": {"start": -40, "stop": -10, "step": 1}}])) is None
    assert _check_project(_project([{"name": "带内杂散", "output_freq_ghz": [0.06, 0.08]}])) is None
    # 归一化命中：带空格/大小写差异都写回 exe 原名（P1dB 无空格）
    p = _project([{"name": "输入 p1db", "input_freq_ghz": 35.0,
                   "input_power_sweep_dbm": {"start": -40, "stop": -10, "step": 1}}])
    assert _check_project(p) is None
    assert p["links"][0]["indicators"][0]["name"] == "输入P1dB"


def test_empty_indicators_rejected():
    """exe 要求 indicators 非空：空数组/缺字段都在本地就拦。"""
    p = _link(indicators=[])
    r = _check_project(p)
    assert r["error_code"] == "LINK_JSON_INVALID" and "indicators" in r["location"], r

    p = _link()
    del p["links"][0]["indicators"]
    r = _check_project(p)
    assert r["error_code"] == "LINK_MISSING_FIELD" and r["missing_field"] == "indicators", r


def test_duplicate_indicator_names_rejected():
    r = _check_project(_project([{"name": "噪声"}, {"name": "噪声"}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "重复" in r["message"], r


def test_removed_indicator_fields_rejected():
    """旧版参数表残留（orders / frequency_sweep_ghz / peer_link）→ 提前拦，别等 exe 报「未定义字段」。"""
    r = _check_project(_project([{"name": "变频增益", "orders": {"FREQ": 5}}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "orders" in r["location"], r
    r = _check_project(_project([{"name": "变频增益", "frequency_sweep_ghz": [1, 2]}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "frequency_sweep_ghz" in r["location"], r


def test_freq2_order_rejected():
    r = _check_project(_link(orders={"FREQ": 5, "LO": 5, "FREQ2": 3}))
    assert r["error_code"] == "LINK_JSON_INVALID" and "FREQ2" in r["message"], r


def test_non_positive_frequencies_rejected():
    """exe 要求频率区间为正：input_freq start>0、lo freq min>0。"""
    r = _check_project(_link(input_freq_ghz=[0, 10, 1]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "正频率" in r["message"], r
    r = _check_project(_link(lo=[{"instance": "MIX1", "freq_ghz": [0, 5], "power_dbm": 4,
                                  "direction": "down", "mode": "low", "sweep_mode": "tracking"}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "正频率" in r["message"], r


def test_fixed_lo_must_be_single_tone():
    r = _check_project(_link(lo=[{"instance": "MIX1", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
                                  "direction": "down", "mode": "low", "sweep_mode": "fixed"}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "点频" in r["message"], r


def test_indicator_input_freq_outside_band_rejected():
    r = _check_project(_project([{"name": "输入P1dB", "input_freq_ghz": 50.0,
                                  "input_power_sweep_dbm": {"start": -40, "stop": -10, "step": 1}}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "范围" in r["message"], r


def test_control_instance_conflicts_rejected():
    """同一实例不能同时出现在 switch_controls / attenuator_controls；lo 开关不能与链路开关重名、跨级 control 必须一致。"""
    r = _check_project(_link(switch_controls=[{"instance": "SW1", "control": 1}],
                             attenuator_controls=[{"instance": "SW1", "control": 0}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "attenuator_controls" in r["location"], r

    r = _check_project(_link(switch_controls=[{"instance": "SW1", "control": 1}],
                             lo=[{"instance": "MIX1", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
                                  "direction": "down", "mode": "low", "sweep_mode": "tracking",
                                  "switch_controls": [{"instance": "SW1", "control": 1}]}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "lo[0].switch_controls[0].instance" in r["location"], r

    two_lo = [{"instance": "MIX1", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
               "direction": "down", "mode": "low", "sweep_mode": "tracking",
               "switch_controls": [{"instance": "LOSW", "control": 2}]},
              {"instance": "MIX2", "freq_ghz": [2.4, 2.4], "power_dbm": 4,
               "direction": "down", "mode": "high", "sweep_mode": "fixed",
               "switch_controls": [{"instance": "LOSW", "control": 1}]}]
    r = _check_project(_link(lo=two_lo))
    assert r["error_code"] == "LINK_JSON_INVALID" and "control 必须一致" in r["message"], r


def test_non_dict_indicator_rejected():
    r = _check_project(_project(["变频增益"]))  # 字符串而不是 {"name": ...}
    assert r["error_code"] == "LINK_JSON_INVALID"


def test_link_required_fields_and_ranges():
    # 缺链路级字段 → 点名
    p = _link()
    del p["links"][0]["orders"]  # 删掉 orders（_link 默认带它）
    r = _check_project(p)
    assert r["error_code"] == "LINK_MISSING_FIELD" and r["all_errors"][0]["missing_field"] == "orders", r

    # input_freq_ghz 形状错（缺 step）→ LINK_JSON_INVALID
    r = _check_project(_link(input_freq_ghz=[33, 37]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "step" in r["message"], r

    # input_freq_ghz step<=0 → 拦
    r = _check_project(_link(input_freq_ghz=[33, 37, 0]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "step" in r["message"], r

    # lo 空数组 → 拦
    r = _check_project(_link(lo=[]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "lo" in r["message"], r


def test_lo_required_fields_and_enums():
    # lo 缺 instance/direction/mode/sweep_mode → 逐个点名
    r = _check_project(_link(lo=[{"freq_ghz": [29.1, 33.1], "power_dbm": 4}]))
    assert r["error_code"] == "LINK_MISSING_FIELD", r
    missing = {e.get("missing_field") for e in r["all_errors"] if e.get("missing_field")}
    assert {"instance", "direction", "mode", "sweep_mode"} <= missing, missing

    # direction/mode/sweep_mode 非法值 → 拦（fixed 用点频，避免混入「fixed 必须点频」的另一条错）
    r = _check_project(_link(lo=[{"instance": "MIX1", "freq_ghz": [29.1, 29.1], "power_dbm": 4,
                                  "direction": "sideways", "mode": "low", "sweep_mode": "fixed"}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "direction" in r["message"], r


@pytest.mark.parametrize("control", ["1", True, -1, 1.0, 1.5, None])
def test_control_requires_nonnegative_integer(control):
    r = _check_project(_link(switch_controls=[{"instance": "SW1", "control": control}]))
    assert r["error_code"] == "LINK_JSON_INVALID"
    assert r["location"] == "links[0].switch_controls[0].control"


def test_rejects_legacy_controls_at_all_levels():
    project = _link(switch_bits=[], attenuator_controls=[{"instance": "ATT1", "bits": "01"}])
    link = project["links"][0]
    link["lo"][0]["switch_bits"] = []
    link["indicators"] = [{"name": "通道间隔离度", "victim": {
        "in_port": 3, "out_port": 4, "attenuator_bits": None,
        "lo": [{"instance": "MIX2", "switch_bits": []}],
    }}]
    errors = _check_project(project)["all_errors"]
    assert {e["location"] for e in errors} == {
        "links[0].switch_bits", "links[0].attenuator_controls[0].bits", "links[0].lo[0].switch_bits",
        "links[0].indicators[0].victim.attenuator_bits", "links[0].indicators[0].victim.lo[0].switch_bits",
    }


def test_phase_shifter_conflicts_and_malformed_lo_controls():
    project = _link(switch_controls=[{"instance": "SW1", "control": 0}],
                    phase_shifter_controls=[{"instance": "SW1", "control": 0}])
    project["links"][0]["lo"][0]["switch_controls"] = 1
    errors = _check_project(project)["all_errors"]
    assert {e["location"] for e in errors} == {"links[0].phase_shifter_controls", "links[0].lo[0].switch_controls"}


def _lo_sweep_project():
    project = _link(input_freq_ghz=[1.1, 1.1, 1.0])
    project["links"][0]["lo"][0].update(
        freq_ghz=[4.8, 5.6], direction="up", mode="difference", sweep_mode="sweep", step_freq_ghz=0.2,
    )
    return project


@pytest.mark.parametrize("step", [0, -0.1, float("inf"), float("nan"), True, "0.2"])
def test_lo_sweep_requires_finite_positive_step(step):
    project = _lo_sweep_project()
    project["links"][0]["lo"][0]["step_freq_ghz"] = step
    assert _check_project(project)["location"] == "links[0].lo[0].step_freq_ghz"


def test_lo_sweep_requires_one_stage_and_single_tone():
    project = _lo_sweep_project()
    link = project["links"][0]
    other = dict(link["lo"][0], instance="MIX2")
    link["lo"].append(other)
    link["input_freq_ghz"] = [1.1, 1.2, 0.1]
    del link["lo"][0]["step_freq_ghz"]
    errors = _check_project(project)["all_errors"]
    assert {e.get("location") or e.get("missing_field") for e in errors} == {
        "links[0].lo", "links[0].input_freq_ghz", "step_freq_ghz",
    }


@pytest.mark.parametrize("mode", ["fixed", "tracking"])
def test_lo_sweep_step_is_rejected_for_other_modes(mode):
    project = _lo_sweep_project()
    project["links"][0]["lo"][0].update(sweep_mode=mode, freq_ghz=[5, 5])
    assert _check_project(project)["location"] == "links[0].lo[0].step_freq_ghz"


@pytest.mark.parametrize("name", ["镜像抑制", "输入P1dB", "输出P1dB", "Psat"])
def test_lo_sweep_rejects_unsupported_indicators(name):
    project = _lo_sweep_project()
    project["links"][0]["indicators"] = [{"name": name}]
    result = _check_project(project)
    assert result["location"] == "links[0].indicators[0].name"
    assert "fixed" in result["message"]


def test_victim_shape():
    r = _check_project(_link(indicators=[{"name": "通道间隔离度", "victim": {"in_port": 1}}]))
    assert r["error_code"] == "LINK_JSON_INVALID" and "victim" in r["message"], r
    ok = _link(indicators=[{"name": "通道间隔离度",
                            "victim": {"in_port": 3, "out_port": 4,
                                       "lo": [{"instance": "MIX1"}]}}])
    assert _check_project(ok) is None


def test_precheck_netlist_before_exe(tmp_path, monkeypatch):
    """netlist.log 必须在 epp 同目录（缺了直接点名、不启动 exe）；component.json 新版已不读 → 缺了不拦。"""
    import servers.simulation_tool.mixer_simulation as mixer_mod

    epp = tmp_path / "p.epp"
    epp.write_text("", encoding="utf-8")
    proj = {"name": "68", "epp": str(epp), "links": [_link()["links"][0]]}
    r = run_mixer_simulation(project=proj, out_dir=str(tmp_path / "out"))
    assert r["success"] is False and r["error_code"] == "FILE_NOT_FOUND", r
    assert "netlist.log" in r["message"], r

    # 只有 netlist.log、没有 component.json：应当继续往下走（这里是 EDI 离线 → 停在那一步）
    (tmp_path / "netlist.log").write_text("", encoding="utf-8")
    monkeypatch.setattr(mixer_mod, "tcp_port_open", lambda *a, **k: False)
    r = run_mixer_simulation(project=proj, out_dir=str(tmp_path / "out"))
    assert r["error_code"] == "EDA_GRPC_OFFLINE", r


def test_status_failed_with_usable_indicators_is_success(tmp_path, monkeypatch):
    """exe 的 status=failed 只因指标 incomplete（带内杂散无产物）时：success=True + warnings，不掉结果。

    同时断言 CLI 只传新版 exe 认的三个参数（不再有 --turbocharts-exe）。
    """
    import servers.simulation_tool.mixer_simulation as mixer_mod

    epp = tmp_path / "p.epp"
    epp.write_text("", encoding="utf-8")
    (tmp_path / "netlist.log").write_text(_NETLIST, encoding="utf-8")
    proj = {"name": "t", "epp": str(epp), "links": [_link()["links"][0]]}
    seen = {}

    def fake_run_exe(exe, args, timeout):
        seen["args"] = args
        out_dir = Path(args[args.index("--out") + 1])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "response.json").write_text(json.dumps({
            "status": "failed", "output_dir": str(out_dir), "condition_count": 3,
            "results": [
                {"status": "ok", "condition_id": "0:带内杂散:0", "indicator": "带内杂散"},
                {"status": "ok", "condition_id": "0:变频增益:0", "indicator": "变频增益", "link_index": 0,
                 "postprocess": {"status": "ok", "points": [
                     {"input_freq_ghz": 2.2, "output_freq_ghz": 0.4, "gain_db": 0.02},
                     {"input_freq_ghz": 2.3, "output_freq_ghz": 0.5, "gain_db": -0.01},
                 ]}},
            ],
            "indicators": [
                {"link_index": 0, "indicator": "带内杂散", "status": "incomplete", "unit": "dBm", "value": None},
                {"link_index": 0, "indicator": "带内杂散抑制", "status": "incomplete", "unit": "dBc",
                 "value": None,
                 "incomplete_dependencies": [{"indicator": "带内杂散", "reason": "依赖指标结果不完整"}],
                 "message": "依赖指标结果不完整，未执行派生指标计算"},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        return {"returncode": 2, "stdout": '{"status": "failed", "condition_count": 3}',
                "stderr": "", "json": {"status": "failed", "condition_count": 3}, "json_error": ""}

    monkeypatch.setattr(mixer_mod, "run_exe", fake_run_exe)
    monkeypatch.setattr(mixer_mod, "tcp_port_open", lambda *a, **k: True)

    r = run_mixer_simulation(project=proj, out_dir=str(tmp_path / "out"))
    assert r["success"] is True and r["status"] == "failed", r
    assert r["condition_count"] == 3
    assert {x["indicator"] for x in r["non_ok_indicators"]} == {"带内杂散", "带内杂散抑制"}
    assert all(x["detail"] for x in r["non_ok_indicators"]), r["non_ok_indicators"]
    assert "非 ok 指标" in r["warnings"][0], r["warnings"]
    assert "--turbocharts-exe" not in seen["args"], seen["args"]
    # 变频增益不在 indicators[] 里 → 包装层从 results[].postprocess 提成 gain_points
    assert r["gain_points"] == [
        {"link_index": 0, "input_freq_ghz": 2.2, "output_freq_ghz": 0.4, "gain_db": 0.02},
        {"link_index": 0, "input_freq_ghz": 2.3, "output_freq_ghz": 0.5, "gain_db": -0.01},
    ], r["gain_points"]
    assert "返回 2 个变频增益点" in r["message"]


def test_command_level_failure_still_errors(tmp_path, monkeypatch):
    """命令级失败（error.json + stdout errors，无 response.json）仍按失败返回。"""
    import servers.simulation_tool.mixer_simulation as mixer_mod

    epp = tmp_path / "p.epp"
    epp.write_text("", encoding="utf-8")
    (tmp_path / "netlist.log").write_text(_NETLIST, encoding="utf-8")
    proj = {"name": "t", "epp": str(epp), "links": [_link()["links"][0]]}
    out = tmp_path / "out"

    def fake_run_exe(exe, args, timeout):
        assert Path(args[args.index("--out") + 1]) == out
        payload = {"status": "failed", "errors": [{"location": "epp", "reason": "未找到网表 x"}]}
        (out / "error.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return {"returncode": 2, "stdout": json.dumps(payload, ensure_ascii=False),
                "stderr": "", "json": payload, "json_error": ""}

    monkeypatch.setattr(mixer_mod, "run_exe", fake_run_exe)
    monkeypatch.setattr(mixer_mod, "tcp_port_open", lambda *a, **k: True)

    r = run_mixer_simulation(project=proj, out_dir=str(out))
    assert r["success"] is False and r["error_code"] == "SIMULATION_EXECUTION_FAILED", r
    assert "未找到网表" in r["message"], r


@pytest.fixture
def mixer_rerun(tmp_path, monkeypatch):
    import servers.simulation_tool.mixer_simulation as mixer_mod

    epp = tmp_path / "p.epp"
    epp.touch()
    (tmp_path / "netlist.log").write_text(_NETLIST, encoding="utf-8")
    project = _link()
    project["epp"] = str(epp)
    monkeypatch.setattr(mixer_mod, "tcp_port_open", lambda *args: True)
    monkeypatch.setattr(mixer_mod, "result_dir", lambda: str(tmp_path))
    previous_dir = tmp_path / "out"
    previous_artifacts = {
        previous_dir / "response.json": b'{"status":"ok","condition_count":1}',
        previous_dir / "condition_matrix.json": b'{"conditions":[]}',
        previous_dir / "runs" / "previous.log": b"previous run",
    }
    for path, content in previous_artifacts.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return mixer_mod, project, previous_dir, previous_artifacts


@pytest.mark.parametrize(("timeout", "error_code"), [(0, "INVALID_PARAMETERS"), (1, "EXE_NOT_FOUND")])
def test_rerun_preflight_preserves_previous_artifacts(mixer_rerun, monkeypatch, timeout, error_code):
    mixer_mod, project, previous_dir, previous_artifacts = mixer_rerun
    missing_exe = previous_dir.parent / "missing.exe"
    monkeypatch.setattr(mixer_mod, "MIXER_SIMULATION_PATH", str(missing_exe))

    result = run_mixer_simulation(project, str(previous_dir), timeout_seconds=timeout)

    assert result["success"] is False and result["error_code"] == error_code
    assert all(path.read_bytes() == content for path, content in previous_artifacts.items())
    assert not list(previous_dir.parent.glob("out_run_*"))


@pytest.mark.parametrize(("failure", "error_code"), [
    ("timeout", "TOOL_TIMEOUT"), ("exe_error", "SIMULATION_EXECUTION_FAILED"),
])
def test_failed_rerun_keeps_previous_artifacts_and_its_own_diagnostics(
    mixer_rerun, monkeypatch, failure, error_code,
):
    mixer_mod, project, previous_dir, previous_artifacts = mixer_rerun

    def fake_run_exe(exe, args, timeout):
        actual = Path(args[args.index("--out") + 1])
        assert actual.parent == previous_dir.parent and actual != previous_dir
        payload = {"status": "failed", "errors": [{"reason": "fixture failure"}]}
        (actual / "error.json").write_text(json.dumps(payload), encoding="utf-8")
        if failure == "timeout":
            raise RuntimeError("fixture timeout")
        return {"json": payload, "returncode": 2}

    monkeypatch.setattr(mixer_mod, "run_exe", fake_run_exe)
    result = run_mixer_simulation(project, str(previous_dir))

    assert result["success"] is False and result["error_code"] == error_code
    assert (Path(result["details"]["out_dir"]) / "error.json").is_file()
    assert all(path.read_bytes() == content for path, content in previous_artifacts.items())
    if failure == "timeout":
        assert result["outcome_known"] is False and result["retryable"] is False
        assert result["next_actions"][0]["tool"] == "get_service_logs"


def test_successful_reruns_return_distinct_current_artifacts(mixer_rerun, monkeypatch):
    mixer_mod, project, previous_dir, previous_artifacts = mixer_rerun

    def fake_run_exe(exe, args, timeout):
        actual = Path(args[args.index("--out") + 1])
        payload = {"status": "ok", "condition_count": 1, "results": [
            {"status": "ok", "link_index": 0, "indicator": "变频增益"},
        ]}
        (actual / "response.json").write_text(json.dumps(payload), encoding="utf-8")
        return {"json": payload, "returncode": 0}

    monkeypatch.setattr(mixer_mod, "run_exe", fake_run_exe)
    first = run_mixer_simulation(project, str(previous_dir))
    second = run_mixer_simulation(project, str(previous_dir))

    assert first["out_dir"] != second["out_dir"]
    for result in (first, second):
        assert result["success"] is True and result["condition_count"] == 1
        actual = Path(result["out_dir"])
        assert actual.parent == previous_dir.parent and actual != previous_dir
        assert {Path(item["path"]) for item in result["artifacts"]} == {actual, actual / "response.json"}
    assert all(path.read_bytes() == content for path, content in previous_artifacts.items())


def test_all_conditions_failed_is_error(tmp_path, monkeypatch):
    """所有工况都带 failure 时按失败返回（哪怕 indicators[] 有条目）。"""
    import servers.simulation_tool.mixer_simulation as mixer_mod

    epp = tmp_path / "p.epp"
    epp.write_text("", encoding="utf-8")
    (tmp_path / "netlist.log").write_text(_NETLIST, encoding="utf-8")
    proj = {"name": "t", "epp": str(epp), "links": [_link()["links"][0]]}
    out = tmp_path / "out"

    def fake_run_exe(exe, args, timeout):
        out_dir = Path(args[args.index("--out") + 1])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "response.json").write_text(json.dumps({
            "status": "failed", "condition_count": 2,
            "results": [
                {"status": "failed", "condition_id": "0:噪声:0", "indicator": "噪声",
                 "failure": {"stage": "simulation", "code": "simulation_failed", "reason": "hpeesofsim 崩了"}},
                {"status": "failed", "condition_id": "0:噪声:1", "indicator": "噪声",
                 "failure": {"stage": "simulation", "code": "simulation_failed", "reason": "hpeesofsim 崩了"}},
            ],
            "indicators": [{"link_index": 0, "indicator": "噪声", "status": "failed", "unit": "dB", "value": None}],
        }, ensure_ascii=False), encoding="utf-8")
        return {"returncode": 2, "stdout": '{"status": "failed"}', "stderr": "",
                "json": {"status": "failed"}, "json_error": ""}

    monkeypatch.setattr(mixer_mod, "run_exe", fake_run_exe)
    monkeypatch.setattr(mixer_mod, "tcp_port_open", lambda *a, **k: True)

    r = run_mixer_simulation(project=proj, out_dir=str(out))
    assert r["success"] is False and r["error_code"] == "SIMULATION_EXECUTION_FAILED", r
    assert "hpeesofsim" in r["message"], r


# ── 网表一致性预检：端口 / 开关实例 / LO 数量 ────────────────────────────────
_NETLIST = """Options ResourceUsage=yes
MixerDevice:MIX1 N__1 N__2 N__3 IN_Freq=FREQ LO_Freq=LO Model="M" Temp=25
LinearDevice:SW1 N__4 N__5 Control=0 Model="SW" Temp=25
LinearDevice:ATT1 N__6 N__7 Control=0 Model="A" Temp=25
LinearDevice:PS1 N__5 N__6 Control=0 Model="PS" Temp=25
LinearDevice:LOSW N__8 N__9 Control=1 Model="LOS" Temp=25
Port:P1 N__1 0 Num=1 Z=50 Ohm
Port:P2 N__7 0 Num=2 Z=50 Ohm
Port:PLO N__3 0 Num=3 Z=50 Ohm
"""


def _netlist_file(tmp_path):
    f = tmp_path / "netlist.log"
    f.write_text(_NETLIST, encoding="utf-8")
    return f


def _project_with(**over):
    p = _project([{"name": "变频增益"}])
    p["links"][0].update(over)
    return p


def test_read_netlist_facts(tmp_path):
    facts = _read_netlist_facts(_netlist_file(tmp_path))
    assert facts["ports"] == {1, 2, 3}
    assert facts["controls"] == {"SW1", "ATT1", "PS1", "LOSW"}
    assert facts["mixers"] == 1


def test_port_not_found(tmp_path):
    r = _check_netlist_consistency(_project_with(in_port=9), _netlist_file(tmp_path))
    assert r["error_code"] == "PORT_NOT_FOUND", r


def test_switch_not_found(tmp_path):
    p = _project_with()
    p["links"][0]["switch_controls"] = [{"instance": "NOPE", "control": 1}]
    r = _check_netlist_consistency(p, _netlist_file(tmp_path))
    assert r["error_code"] == "SWITCH_NOT_FOUND", r


def test_attenuator_controls_instance_checked_against_netlist(tmp_path):
    """衰减器实例名写错也要拦（此前只校验 switch_controls）。"""
    p = _project_with()
    p["links"][0]["attenuator_controls"] = [{"instance": "NOPE_ATT", "control": 0}]
    r = _check_netlist_consistency(p, _netlist_file(tmp_path))
    assert r["error_code"] == "SWITCH_NOT_FOUND", r
    assert "attenuator_controls" in r["message"], r


def test_lo_switch_controls_instance_checked_against_netlist(tmp_path):
    """LO 链路上的开关实例同样要在网表里。"""
    p = _project_with()
    p["links"][0]["lo"][0]["switch_controls"] = [{"instance": "NOPE_LO_SW", "control": 1}]
    r = _check_netlist_consistency(p, _netlist_file(tmp_path))
    assert r["error_code"] == "SWITCH_NOT_FOUND", r
    assert "lo[0].switch_controls" in r["message"], r


def test_phase_shifter_and_victim_controls_checked_against_netlist(tmp_path):
    project = _link(phase_shifter_controls=[{"instance": "UNKNOWN_PS", "control": 0}])
    project["links"][0]["indicators"] = [{"name": "通道间隔离度", "victim": {
        "in_port": 3, "out_port": 2, "lo": [{"instance": "MIX1", "switch_controls": [
            {"instance": "UNKNOWN_LO_SW", "control": 1},
        ]}],
    }}]
    result = _check_netlist_consistency(project, _netlist_file(tmp_path))
    assert [error["error_code"] for error in result["all_errors"]] == ["SWITCH_NOT_FOUND"] * 2
    assert "links[0].phase_shifter_controls[0].instance" in result["all_errors"][0]["message"]
    assert "links[0].indicators[0].victim.lo[0].switch_controls[0].instance" in result["all_errors"][1]["message"]


def test_netlist_with_only_legacy_bits_cannot_apply_controls(tmp_path):
    netlist = tmp_path / "netlist.log"
    netlist.write_text('LinearDevice:SW1 A B Bits="0"\n', encoding="utf-8")
    result = _check_netlist_consistency(_link(switch_controls=[{"instance": "SW1", "control": 1}]), netlist)
    assert result["error_code"] == "SWITCH_NOT_FOUND"
    assert "Bits" in result["message"] and "Control" in result["message"]
    assert "重新导出" in result["hint"]
    assert result["details"] == {"instance": "SW1", "location": "links[0].switch_controls[0].instance",
                                  "netlist_field": "Bits", "expected_field": "Control"}


def test_lo_count_exceeds_netlist_mixers(tmp_path):
    p = _project_with()
    p["links"][0]["lo"] = [{"instance": "MIX1", "freq_ghz": [1, 1], "power_dbm": 0,
                            "direction": "down", "mode": "low", "sweep_mode": "fixed"}] * 2
    r = _check_netlist_consistency(p, _netlist_file(tmp_path))
    assert r["error_code"] == "LO_COUNT_MISMATCH", r


def test_valid_project_passes_netlist_check(tmp_path):
    assert _check_netlist_consistency(_project_with(), _netlist_file(tmp_path)) is None


def test_empty_links_rejected(tmp_path):
    epp = tmp_path / "p.epp"
    epp.write_text("<project/>", encoding="utf-8")
    p = {"name": "t", "epp": str(epp), "links": []}
    r = run_mixer_simulation(project=p, out_dir=str(tmp_path / "out"))
    assert r["error_code"] == "NO_LINKS", r


def test_netlist_check_collects_all_errors(tmp_path):
    p = _project_with(in_port=9)
    p["links"][0]["switch_controls"] = [{"instance": "NOPE", "control": 1}]
    p["links"][0]["lo"] = [{"instance": "MIX1", "freq_ghz": [1, 1], "power_dbm": 0,
                            "direction": "down", "mode": "low", "sweep_mode": "fixed"}] * 2
    r = _check_netlist_consistency(p, _netlist_file(tmp_path))
    assert r["error_code"] == "PORT_NOT_FOUND", r
    assert r["error_count"] >= 3, r
    codes = {e["error_code"] for e in r["all_errors"]}
    assert {"PORT_NOT_FOUND", "SWITCH_NOT_FOUND", "LO_COUNT_MISMATCH"} <= codes, codes


def test_in_port_equals_out_port_rejected():
    r = _check_project(_project_with(in_port=1, out_port=1))
    assert r["error_code"] == "LINK_JSON_INVALID", r
    assert "in_port" in r["message"], r


def test_missing_netlist_does_not_block(tmp_path):
    assert _check_netlist_consistency(_project_with(), tmp_path / "nope.log") is None


# ── 错误透传 / 结果自检 ─────────────────────────────────────────────────────
def test_fmt_errors_passes_location_through():
    msg = _fmt_errors([{"location": "links[0].input_freq_ghz", "reason": "step 必须 > 0"}])
    assert msg == "links[0].input_freq_ghz: step 必须 > 0", msg


def test_fmt_errors_truncates_after_three():
    errs = [{"location": f"L{i}", "reason": "x"} for i in range(5)]
    assert _fmt_errors(errs).endswith("（另有 2 条）"), _fmt_errors(errs)


def test_extract_failures_maps_results():
    """新版 results[] 里的失败工况要映射成 {id, indicator, error}。"""
    from servers.simulation_tool.mixer_simulation import _extract_failures

    results = [
        {"status": "ok", "condition_id": "0:变频增益:0", "indicator": "变频增益"},
        {"status": "failed", "condition_id": "1:噪声:0", "indicator": "噪声",
         "failure": {"stage": "postprocess", "code": "unexpected", "reason": "RAW 解析失败"}},
    ]
    got = _extract_failures(results)
    assert got == [{"id": "1:噪声:0", "indicator": "噪声", "error": "RAW 解析失败"}]


def test_failure_message_priority():
    assert _failure_message({}, [], [{"location": "a", "reason": "b"}], "") == "a: b"
    msg = _failure_message({}, [{"id": "0:x:0", "indicator": "变频增益", "error": "boom"}], [], "")
    assert "boom" in msg
    assert "工况矩阵为空" in _failure_message({"condition_count": 0}, [], [], "")
    assert "未给出" in _failure_message({"condition_count": 3}, [], [], "")


def test_missing_field_hint_carries_runnable_skeleton():
    """缺字段的 hint 要直接给可抄的最小骨架 —— 别再让调用方靠报错反推结构。"""
    r = _missing_field("links[0]", "lo")
    assert r["error_code"] == "LINK_MISSING_FIELD" and r["missing_field"] == "lo"
    assert _MINIMAL_PROJECT in r["hint"]
    skeleton = json.loads(_MINIMAL_PROJECT)
    # 骨架本身是合法 JSON，且链路字段平铺（新版无 defaults）
    link = skeleton["links"][0]
    assert {"in_port", "out_port", "input_freq_ghz", "input_power_dbm", "orders", "lo"} <= set(link)
    assert {"instance", "freq_ghz", "power_dbm", "direction", "mode", "sweep_mode"} <= set(link["lo"][0])


def test_input_freq_step_positive_rejected_locally():
    """input_freq_ghz 的 step 必须 > 0，本地就拦（省一轮 exe 报错）。"""
    r = _check_project(_link(input_freq_ghz=[33, 37, 0]))
    assert r and r["error_code"] == "LINK_JSON_INVALID"
    assert "step" in r["message"]


def test_orders_must_name_each_lo_on_multimixer_link(tmp_path):
    """双混频链路只写 {"FREQ","LO"} → 提前拦成 ORDERS_MISSING_LO（exe 会退回）。

    级数按链路自己的 `lo[]` 算，不按网表混频器总数：双通道工程（网表 2 个混频器、
    每条路径 1 级）不该被逼着写 LO1+LO2 —— 2026-12-02 双通道实测的误拦。
    """
    nl = tmp_path / "netlist.log"
    nl.write_text(
        "Mixer2:Mixer21 A B C\n"
        "TableMixer:HMC1 D E F\n"
        "Port:P1 X 0 Num=1 Z=50 Ohm\n"
        "Port:P2 Y 0 Num=2 Z=50 Ohm\n", encoding="utf-8")
    two_stage = [{"instance": "Mixer21", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
                  "direction": "down", "mode": "low", "sweep_mode": "fixed"},
                 {"instance": "HMC1", "freq_ghz": [3.0, 3.0], "power_dbm": 4,
                  "direction": "down", "mode": "low", "sweep_mode": "fixed"}]

    # 真·两级链路只给 LO → 必须拦
    proj = _link(orders={"FREQ": 5, "LO": 5}, lo=two_stage)
    r = _check_netlist_consistency(proj, nl)
    assert r and r["error_code"] == "ORDERS_MISSING_LO", r
    assert "LO1" in r["message"] and "LO2" in r["message"]
    ok = _link(orders={"FREQ": 5, "LO1": 5, "LO2": 5}, lo=two_stage)
    assert _check_netlist_consistency(ok, nl) is None

    # 双通道工程（网表 2 个混频器、本链路 1 级）不能被误拦
    single = _link(orders={"FREQ": 5, "LO": 5})
    assert _check_netlist_consistency(single, nl) is None


def test_numeric_floor_warning_explains_sideband_mismatch():
    from servers.simulation_tool.mixer_simulation import _numeric_floor_warning

    inds = [{"indicator": "变频增益", "status": "incomplete", "unit": "dB",
             "min": -939.0, "max": -939.0, "points": 100}]
    msg = _numeric_floor_warning(inds)
    assert "数值底" in msg and "边带" in msg and "run.json" in msg
    assert _numeric_floor_warning([{"indicator": "变频增益", "status": "ok", "value": 25.0}]) == ""


def test_numeric_floor_warning_sees_nested_values():
    """新版 exe 把增益数值埋在 points[] 里（顶层没有 value），要能递归看到。"""
    from servers.simulation_tool.mixer_simulation import _numeric_floor_warning

    inds = [{"indicator": "变频增益", "status": "incomplete",
             "points": [{"input_freq_ghz": 2.2, "gain_db": -939.0},
                        {"input_freq_ghz": 2.3, "gain_db": -939.0}]}]
    msg = _numeric_floor_warning(inds)
    assert "变频增益" in msg and "数值底" in msg, msg
    # LO 泄漏的 −300 dBm 是「低于数值底」的正常标记，不能被当成无信号的证据
    leak = [{"indicator": "本振泄漏", "status": "incomplete", "value_dbc": None,
             "per_lo": [{"points": [{"lo_dbm": -300.0, "carrier_dbm": -30.0}]}]}]
    assert _numeric_floor_warning(leak) == ""


def test_non_ok_detail_falls_back_to_nested_reason_then_hint():
    """实测：本振泄漏的原因在 per_lo[].points[].reason；P1dB 只有 points，得按指标类型补提示。"""
    from servers.simulation_tool.mixer_simulation import _non_ok_indicators

    inds = [
        {"indicator": "本振泄漏", "status": "incomplete", "value_dbc": None,
         "per_lo": [{"points": [{"lo_dbm": -300.0, "reason": "LO line below -300 dBm"}]}],
         "per_point": [{"lo_dbm": -300.0}]},
        {"indicator": "输入P1dB", "status": "incomplete", "value": None,
         "points": [{"pin_dbm": -10.0, "pout_dbm": -10.0, "compression_db": 0.0}]},
        {"indicator": "带内杂散", "status": "incomplete", "value": None},
    ]
    got = _non_ok_indicators(inds)
    assert got[0]["detail"] == "LO line below -300 dBm", got[0]
    assert "1 dB 压缩点" in got[1]["detail"], got[1]
    assert "有效状态" in got[2]["detail"], got[2]
    assert all(x["detail"] for x in got), got


def test_model_limit_note_only_for_model_capability_hints():
    """理想模型没有该效应导致的 incomplete 要单独归因；exe 给了真原因时不归因。"""
    from servers.simulation_tool.mixer_simulation import (
        _INCOMPLETE_HINTS, _model_limit_note, _non_ok_indicators)

    inds = [
        # 理想 Mixer2：exe 会给「LO line below -300 dBm」这种低于数值底的原因，
        # 同样属于模型没有该效应（实测 2026-12-02）
        {"link_index": 0, "indicator": "本振泄漏", "status": "incomplete", "value_dbc": None,
         "per_lo": [{"points": [{"lo_dbm": -300.0, "reason": "LO line below -300 dBm"}]}]},
        # 无压缩点
        {"link_index": 0, "indicator": "输入P1dB", "status": "incomplete", "value": None,
         "points": [{"pin_dbm": -10.0, "compression_db": 0.0}]},
        # exe 给了真原因（LO 端口不匹配）→ 不能被归因成模型限制
        {"link_index": 0, "indicator": "通道间隔离度", "status": "incomplete",
         "reason": "源链路与受害链路的外部 LO 端口不一致"},
    ]
    note = _model_limit_note(_non_ok_indicators(inds))
    assert "器件模型能力限制" in note, note
    assert "本振泄漏" in note and "输入P1dB" in note, note
    assert "通道间隔离度" not in note, note

    ok_only = [{"link_index": 0, "indicator": "变频增益", "status": "ok"}]
    assert _model_limit_note(_non_ok_indicators(ok_only)) == ""

    # 提示文案本身仍可读（避免只改归因、丢了可操作建议）
    assert "调高" in _INCOMPLETE_HINTS["输入P1dB"]


def test_mcp_controls_and_lo_gain_axis(tmp_path, monkeypatch):
    import servers.simulation_tool.mixer_simulation as mixer_mod

    epp = tmp_path / "p.epp"
    epp.touch()
    _netlist_file(tmp_path)
    project = _lo_sweep_project()
    project["epp"] = str(epp)
    link = project["links"][0]
    link.update(switch_controls=[{"instance": "SW1", "control": 1}],
                attenuator_controls=[{"instance": "ATT1", "control": 0}],
                phase_shifter_controls=[{"instance": "PS1", "control": 0}])
    link["lo"][0]["switch_controls"] = [{"instance": "LOSW", "control": 2}]

    def fake_run_exe(exe, args, timeout):
        payload = json.loads(Path(args[args.index("--project") + 1]).read_text(encoding="utf-8"))
        assert payload == project
        return {"json": {"status": "ok", "condition_count": 1, "results": [{
            "link_index": 0, "status": "ok", "indicator": "变频增益", "postprocess": {"sweep_var": "LO", "points": [
                {"input_freq_ghz": 1.1, "sweep_freq_ghz": 4.8, "output_freq_ghz": 3.7, "gain_db": 2.0},
                {"input_freq_ghz": 1.1, "sweep_freq_ghz": 5.0, "output_freq_ghz": 3.9, "gain_db": 2.1},
            ]},
        }]}}

    monkeypatch.setattr(mixer_mod, "run_exe", fake_run_exe)
    monkeypatch.setattr(mixer_mod, "tcp_port_open", lambda *args: True)
    result = asyncio.run(mcp._tool_manager.call_tool(
        "run_mixer_simulation", {"project": project, "out_dir": str(tmp_path / "out")},
    ))
    if isinstance(result, tuple):
        result = result[1]
    assert result["success"] is True
    points = result["gain_points"]
    assert [(p["input_freq_ghz"], p["sweep_freq_ghz"], p["sweep_var"]) for p in points] == [
        (1.1, 4.8, "LO"), (1.1, 5.0, "LO"),
    ]
    assert result["message"] == "混频仿真完成：1 个工况、返回 2 个变频增益点"

    link["switch_bits"] = None
    rejected = asyncio.run(mcp._tool_manager.call_tool(
        "run_mixer_simulation", {"project": project, "out_dir": str(tmp_path / "out")},
    ))
    assert rejected.isError is True
    assert rejected.structuredContent["location"] == "links[0].switch_bits"


def test_mixer_types_cover_mixerwithlo(tmp_path):
    """内置库里的 MixerWithLO 也要算混频器，否则 lo 数量上界/兜底会松。"""
    from servers.simulation_tool.mixer_simulation import _MIXER_TYPES, _read_netlist_facts

    assert "MixerWithLO" in _MIXER_TYPES
    nl = tmp_path / "netlist.log"
    nl.write_text("MixerWithLO:MIX9 A B C\nPort:P1 A 0 Num=1 Z=50 Ohm\n", encoding="utf-8")
    facts = _read_netlist_facts(nl)
    assert facts["mixers"] == 1, facts
