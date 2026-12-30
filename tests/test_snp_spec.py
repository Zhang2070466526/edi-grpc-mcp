from __future__ import annotations

import asyncio

import pytest

from servers import mcp
import servers.tooling.registry_server  # noqa: F401
from servers.rf_analysis.snp_spec import check_snp_spec


@pytest.fixture
def filter_path(tmp_path):
    path = tmp_path / "filter.s2p"
    path.write_text(
        "# MHz S DB R 75\n"
        "8000 -20 0 -2 0 -40 0 -15 0 ! S11 S21 S12 S22\n"
        "10000 -10 0 -1 0 -45 0 -16 0\n"
        "12000 -20 0 -3 0 -42 0 -17 0\n",
        encoding="utf-8",
    )
    return str(path)


def _rule(**fields):
    return {"output_port": 1, "input_port": 1, "start_ghz": 8, "stop_ghz": 12,
            "operator": "<=", "limit_db": -15, **fields}


def test_spec_worst_point_margin_and_asymmetric_port_order(filter_path):
    result = check_snp_spec(filter_path, [
        _rule(),
        _rule(output_port=2, operator=">=", limit_db=-3),
        _rule(input_port=2, limit_db=-30),
    ])
    assert result["success"] and result["status"] == "fail"
    assert result["reference_ohms"] == 75
    assert result["counts"] == {"pass": 2, "fail": 1, "insufficient_data": 0}
    first, forward, reverse = result["results"]
    assert (first["worst_freq_ghz"], first["worst_value_db"], first["margin_db"]) == (10, -10, -5)
    assert (forward["parameter"], forward["worst_freq_ghz"], forward["margin_db"]) == ("S(2,1)", 12, 0)
    assert (reverse["parameter"], reverse["worst_freq_ghz"], reverse["margin_db"]) == ("S(1,2)", 8, 10)


def test_band_edges_interpolate_and_outside_band_is_insufficient(filter_path):
    result = check_snp_spec(filter_path, [
        _rule(start_ghz=8.5, stop_ghz=9, limit_db=-15),
        _rule(start_ghz=7, stop_ghz=9),
        _rule(start_ghz=10, stop_ghz=10, limit_db=-10),
    ])
    assert result["status"] == "insufficient_data"
    within, outside, singleton = result["results"]
    assert (within["sample_count"], within["evaluated_points"], within["worst_value_db"]) == (0, 2, -15)
    assert within["status"] == singleton["status"] == "pass"
    assert outside["status"] == "insufficient_data" and "margin_db" not in outside
    assert singleton["sample_count"] == singleton["evaluated_points"] == 1


@pytest.mark.parametrize("fields", [
    {"start_ghz": 12, "stop_ghz": 8}, {"output_port": 3}, {"input_port": True},
    {"limit_db": float("nan")}, {"limit_db": -301}, {"operator": "<"},
])
def test_bad_rule_fails_with_index(filter_path, fields):
    result = check_snp_spec(filter_path, [_rule(), _rule(**fields)])
    assert result["error_code"] == "INVALID_PARAMETERS"
    assert result["details"]["rule_index"] == 1


@pytest.mark.parametrize("body", [
    "# GHz S DB R 50\n8 -10 0\n8 -20 0\n",  # Duplicate frequency.
    "# GHz S RI R 50\n8 nan 0\n12 .1 0\n",  # Non-finite value.
    "# GHz Y RI R 50\n8 .1 0\n12 .1 0\n",   # Admittance data is not S data.
])
def test_bad_dataset_is_not_a_pass(tmp_path, body):
    path = tmp_path / "invalid.s1p"
    path.write_text(body, encoding="utf-8")
    assert check_snp_spec(str(path), [_rule()])["error_code"] == "SNP_PARSE_FAILED"


def test_spec_is_callable_through_registry(filter_path):
    tool = mcp._tool_manager._tools["check_snp_spec"]
    assert tool.annotations.readOnlyHint
    items = tool.parameters["properties"]["rules"]["items"]
    assert {"output_port", "operator", "limit_db"} <= set(items["properties"])
    result = asyncio.run(mcp._tool_manager.call_tool(
        "check_snp_spec", {"path": filter_path, "rules": [_rule(limit_db=-10)]},
    ))
    if isinstance(result, tuple):
        result = result[1]
    assert result["status"] == "pass"
