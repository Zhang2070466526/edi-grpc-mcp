"""射频链路计算工具回归测试（算法 + MCP 封装）。

算法期望值来自标准 RF 公式（动态范围）与杂散枚举手算（C++ demo 的 Python 重写对照）。
"""
from __future__ import annotations

import math

from servers.rf_analysis.mixer_spur import analyze_mixer_spur
from servers.rf_analysis.rf_dynamic_range import calculate_rf_dynamic_range


def _near(a, b, tol=1e-9):
    return math.isclose(a, b, rel_tol=0.0, abs_tol=tol)


def _mixer(rf, relation="low_side", rf_bw=0.0, if_bw=0.0):
    return {"name": "M1", "enabled": True, "relation": relation,
            "rf_center_mhz": rf, "rf_bandwidth_mhz": rf_bw,
            "if_bandwidth_mhz": if_bw}


# ── 动态范围 ─────────────────────────────────────────────────────

def test_dynamic_range_formula():
    # NF=3dB, P1dB=-10dBm, BW=1MHz, SNR=10dB
    # 噪声底=-174+60+3=-111、灵敏度=-101、动态范围=91
    r = calculate_rf_dynamic_range(3.0, -10.0, 1.0, "mhz", 10.0)
    assert r["success"] is True
    assert _near(r["noise_floor_dbm"], -111.0), r
    assert _near(r["sensitivity_dbm"], -101.0), r
    assert _near(r["dynamic_range_db"], 91.0), r
    assert "meets_target" not in r


def test_dynamic_range_target():
    r = calculate_rf_dynamic_range(3.0, -10.0, 1.0, "mhz", 10.0,
                                   target_dynamic_range_db=80.0)
    assert r["meets_target"] is True
    assert _near(r["margin_db"], 11.0), r
    assert _near(r["required_sensitivity_dbm"], -90.0), r


def test_dynamic_range_empty_unit_defaults_to_mhz():
    # 空串/纯空格单位按默认 mhz（不能静默兜成 hz —— 差 60 dB）
    base = calculate_rf_dynamic_range(3.0, -10.0, 1.0, "mhz", 10.0)
    for unit in ("", "   ", " mhz ", "MHz"):
        r = calculate_rf_dynamic_range(3.0, -10.0, 1.0, unit, 10.0)
        assert r["success"] is True, (unit, r)
        assert _near(r["noise_floor_dbm"], base["noise_floor_dbm"]), (unit, r)
        assert _near(r["dynamic_range_db"], base["dynamic_range_db"]), (unit, r)


def test_dynamic_range_non_numeric_returns_error_code():
    # 源码直调传非数值：走 INVALID_PARAMETERS，不能裸抛 TypeError
    r = calculate_rf_dynamic_range("3", -10.0, 1.0, "mhz")
    assert r["success"] is False, r
    assert r["error_code"] == "INVALID_PARAMETERS", r


# ── 混频杂散 ─────────────────────────────────────────────────────

def test_spur_no_collision():
    # 接收低边 RF=1000 IF=100 → LO=900，maxOrder=1 无杂散落 IF
    res = analyze_mixer_spur([_mixer(1000.0)], [100.0], max_order=1)
    assert res["success"] is True
    assert res["passed_if_candidates_mhz"] == [100.0], res
    lo = res["candidate_results"][0]["mixer_results"][0]["lo_center_mhz"]
    assert _near(lo, 900.0), res


def test_spur_collision():
    # 接收低边 RF=900 IF=300 → LO=600；(m=1,n=2,sign=-1): 900-1200=-300 → |300|=IF 碰撞
    res = analyze_mixer_spur([_mixer(900.0)], [300.0], max_order=3)
    assert res["success"] is True
    assert res["passed_if_candidates_mhz"] == [], res
    colls = res["candidate_results"][0]["mixer_results"][0]["collisions"]
    assert any(c["m"] == 1 and c["n"] == 2 and c["sign"] == -1 for c in colls), colls


def test_spur_negative_lo():
    # 发射 diff_if：LO=IF-RF，RF=1000 IF=100 → LO=-900 < 0
    res = analyze_mixer_spur([_mixer(1000.0, relation="diff_if")], [100.0],
                             max_order=2, direction="transmit")
    mr = res["candidate_results"][0]["mixer_results"][0]
    assert mr["error"] == "目标变频关系产生了负 LO 频率" and mr["passed"] is False, mr


def test_spur_range_merge():
    res = analyze_mixer_spur([_mixer(1000.0)], [100.0, 101.0, 102.0, 200.0],
                             max_order=1, if_candidate_step_mhz=1.0)
    assert res["passed_if_ranges_mhz"] == [(100.0, 102.0), (200.0, 200.0)], res


def test_invalid_params():
    assert analyze_mixer_spur([], [100.0])["success"] is False
    assert analyze_mixer_spur([_mixer(1000.0)], [])["success"] is False
    assert analyze_mixer_spur([_mixer(1000.0)], [100.0], direction="bad")["success"] is False
    assert calculate_rf_dynamic_range(-1.0, 0.0, 1.0, "mhz")["success"] is False  # NF 负


# ── 入参归一化与校验（缺省默认值 / relation / 升序）──────────────

def test_spur_missing_fields_use_documented_defaults():
    # 只给 rf_center：其余按说明文档默认值补全，并逐条写进 warnings（不静默）
    res = analyze_mixer_spur([{"name": "M1", "rf_center_mhz": 1000.0}], [100.0], max_order=1)
    assert res["success"] is True, res
    mixer = res["candidate_results"][0]["mixer_results"][0]["mixer"]
    assert mixer["relation"] == "low_side"
    assert _near(mixer["rf_bandwidth_mhz"], 0.0)
    assert _near(mixer["if_bandwidth_mhz"], 1.0)
    assert any("rf_bandwidth_mhz" in w for w in res["warnings"]), res["warnings"]
    assert any("relation" in w for w in res["warnings"]), res["warnings"]
    # 功率字段只展示不参与计算，不进 warnings
    assert not any("power_dbm" in w for w in res["warnings"]), res["warnings"]


def test_spur_relation_must_match_direction():
    # 接收方向给发射专用 relation → 参数错误（不再误报"负 LO 频率"）
    res = analyze_mixer_spur([_mixer(1000.0, relation="sum")], [100.0])
    assert res["success"] is False
    assert res["error_code"] == "INVALID_PARAMETERS"
    assert "relation" in res["message"], res


def test_spur_candidates_must_be_strictly_ascending():
    assert analyze_mixer_spur([_mixer(1000.0)], [200.0, 100.0])["success"] is False
    dup = analyze_mixer_spur([_mixer(1000.0)], [100.0, 100.0])
    assert dup["success"] is False and "升序" in dup["message"], dup
    chart = analyze_mixer_spur([_mixer(1000.0)], [100.0],
                               chart_if_candidates_mhz=[300.0, 200.0])
    assert chart["success"] is False and "chart_if_candidates_mhz" in chart["message"], chart


def test_spur_mixer_field_validation():
    bad = analyze_mixer_spur([{"name": "M1", "rf_center_mhz": "1GHz"}], [100.0])
    assert bad["success"] is False and "rf_center_mhz" in bad["message"], bad
    neg = analyze_mixer_spur([{"name": "M1", "rf_center_mhz": 1000.0,
                              "if_bandwidth_mhz": -1.0}], [100.0])
    assert neg["success"] is False and "if_bandwidth_mhz" in neg["message"], neg


def test_spur_disabled_mixer_tolerated():
    # enabled=false 的 Mixer 字段非法也不陪葬整批
    res = analyze_mixer_spur(
        [{"name": "BAD", "enabled": False, "relation": "sum", "rf_center_mhz": "x"},
         _mixer(1000.0)], [100.0], max_order=1)
    assert res["success"] is True, res
    assert res["enabled_mixer_count"] == 1, res


def test_spur_relation_default_follows_direction():
    # 发射方向省略 relation → 缺省 sum（与 C++ GUI 切方向后的默认项一致），LO = RF − IF
    res = analyze_mixer_spur([{"name": "M1", "rf_center_mhz": 30000.0}], [1000.0],
                             max_order=1, direction="transmit")
    assert res["success"] is True, res
    mr = res["candidate_results"][0]["mixer_results"][0]
    assert mr["mixer"]["relation"] == "sum", mr["mixer"]
    assert _near(mr["lo_center_mhz"], 29000.0), mr
    assert any("relation" in w and "transmit" in w for w in res["warnings"]), res["warnings"]


def test_spur_disabled_relation_falls_back_to_direction_default():
    # 禁用 Mixer 的非法 relation 回落到当前方向缺省值（transmit→sum），不陪葬整批
    res = analyze_mixer_spur(
        [{"name": "BAD", "enabled": False, "relation": "low_side", "rf_center_mhz": 30000.0},
         {"name": "OK", "relation": "sum", "rf_center_mhz": 30000.0}],
        [1000.0], max_order=1, direction="transmit")
    assert res["success"] is True, res
    assert res["enabled_mixer_count"] == 1, res


def test_spur_rf_center_must_be_positive():
    res = analyze_mixer_spur([{"name": "M1", "rf_center_mhz": 0.0}], [100.0])
    assert res["success"] is False and "正数" in res["message"], res


def test_spur_enabled_must_be_bool():
    res = analyze_mixer_spur([{"name": "M1", "enabled": "false", "rf_center_mhz": 1000.0}],
                             [100.0])
    assert res["success"] is False and "布尔" in res["message"], res


def test_spur_lo_leakage_reported_for_both_signs_like_cpp():
    """C++ 口径锁定：absoluteRange 把 ±LO 折成同一区间，m=0,n=1 会各出一条同范围碰撞，勿去重。

    对照 servers/c++demo/.../mixerspuranalyzer.cpp 的 absoluteRange + analyzeMixer：
    RF=1000、IF=500（带宽全 0）→ LO=500 恰好落在 IF 带内，sign=-1/+1 都命中同一区间 [500,500]。
    """
    res = analyze_mixer_spur(
        [{"name": "M1", "relation": "low_side", "rf_center_mhz": 1000.0,
          "rf_bandwidth_mhz": 0.0, "if_bandwidth_mhz": 0.0}], [500.0], max_order=1)
    mr = res["candidate_results"][0]["mixer_results"][0]
    got = {(c["m"], c["n"], c["sign"], c["min_mhz"], c["max_mhz"]) for c in mr["collisions"]}
    assert got == {(0, 1, -1, 500.0, 500.0), (0, 1, 1, 500.0, 500.0)}, got
    assert mr["passed"] is False


def test_spur_detail_truncation_is_flagged():
    """明细被 maximum_detail_count 截断时必须显式喊出来（detail_truncated + warning）。"""
    # 3 个候选点，只留 2 条明细
    res = analyze_mixer_spur([_mixer(30000.0)], [1000.0, 2000.0, 3000.0],
                             max_order=1, maximum_detail_count=2)
    assert res["detail_truncated"] is True, res
    assert len(res["candidate_results"]) == 2, res["candidate_results"]
    assert len(res["passed_if_candidates_mhz"]) == 3, "通过点列表不应受截断影响"
    assert any("截断" in w for w in res["warnings"]), res["warnings"]

    # 全留：不截断、也不该凭空多出 warnings
    full = analyze_mixer_spur([_mixer(30000.0)], [1000.0, 2000.0],
                              max_order=1, maximum_detail_count=-1)
    assert full["detail_truncated"] is False
    assert len(full["candidate_results"]) == 2
    assert "warnings" not in full, full.get("warnings")

    # 0 = 按请求不保存明细（C++ 口径），不算截断、也不报警
    zero = analyze_mixer_spur([_mixer(30000.0)], [1000.0], max_order=1, maximum_detail_count=0)
    assert zero["detail_truncated"] is False and zero["candidate_results"] == [], zero
    assert "warnings" not in zero, zero.get("warnings")

    # 明细够用时不能误报
    enough = analyze_mixer_spur([_mixer(30000.0)], [1000.0, 2000.0], max_order=1)
    assert enough["detail_truncated"] is False


def test_spur_warns_when_require_any_hides_mixer_error():
    """require_all_mixers=false 时，算不出来的 Mixer 会按"不通过"计入 any_of —— 必须点名。"""
    bad = {"name": "BAD_IF_GT_RF", "relation": "low_side", "rf_center_mhz": 500.0,
           "rf_bandwidth_mhz": 200.0, "if_bandwidth_mhz": 200.0}

    res = analyze_mixer_spur([bad, _mixer(30000.0)], [1000.0], max_order=1,
                             require_all_mixers=False)
    assert res["passed_if_candidates_mhz"] == [1000.0], res      # C++ any_of 语义不变
    assert any("mixers[0]" in w and "负 LO" in w for w in res["warnings"]), res["warnings"]

    # 全通过模式不加这条：错误本身已让候选点不通过，不重复喊
    strict = analyze_mixer_spur([bad, _mixer(30000.0)], [1000.0], max_order=1)
    assert strict["passed_if_candidates_mhz"] == []
    assert not any("计算失败" in w for w in strict.get("warnings", [])), strict.get("warnings")


def test_spur_warns_when_step_too_small_to_merge():
    """扫描点较多、步长 < 候选点间隔时 merge_ranges 合不上，必须提示（判定/输出不变）。"""
    scan = [1000.0, 1100.0, 1200.0, 1300.0, 1400.0, 1500.0]
    res = analyze_mixer_spur([_mixer(30000.0)], scan, max_order=1, if_candidate_step_mhz=1.0)
    assert res["passed_if_ranges_mhz"] == [(f, f) for f in scan], res
    assert any("不会合并" in w for w in res["warnings"]), res["warnings"]

    ok = analyze_mixer_spur([_mixer(30000.0)], scan, max_order=1, if_candidate_step_mhz=100.0)
    assert ok["passed_if_ranges_mhz"] == [(1000.0, 1500.0)], ok
    assert "warnings" not in ok, ok.get("warnings")

    # 少数手挑的稀疏点（2~3 个）不该被这条提示打扰
    sparse = analyze_mixer_spur([_mixer(30000.0)], [1000.0, 2000.0, 3000.0], max_order=1)
    assert not any("不会合并" in w for w in sparse.get("warnings", [])), sparse.get("warnings")


def test_spur_max_order_must_be_int():
    """RF-6：max_order 非 int 时 range(max_order+1) TypeError，须显式拒绝。"""
    r = analyze_mixer_spur([_mixer(1000.0)], [100.0], max_order=2.5)
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
