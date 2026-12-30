from __future__ import annotations

from types import SimpleNamespace

import pytest

import servers.tooling.registry_server  # noqa: F401
from servers.tooling import tool_readiness as readiness
from servers.tooling.describe_tool import describe_tool
from servers.eda.edi_launcher import get_service_status


@pytest.mark.parametrize(("query", "tool"), [
    ("跨引擎任务历史", "list_simulation_history"),
    ("混频工具的运行条件", "check_tool_readiness"),
])
def test_discover_new_operations(query, tool):
    assert describe_tool(query)["detail"]["name"] == tool


def test_offline_mixer_reports_edi_executable_ads_and_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(readiness, "get_service_status", lambda: {
        "channel_state": "unhealthy", "grpc_target": "127.0.0.1:50055", "queue_locked": False,
    })
    monkeypatch.setattr(readiness.sim_config, "MIXER_SIMULATION_PATH", str(tmp_path / "missing.exe"))
    monkeypatch.setattr(readiness.sim_config, "detect_ads_path", lambda: str(tmp_path))
    result = readiness.check_tool_readiness("start_mixer_simulation_async")
    assert result["status"] == "blocked" and result["ready"] is False
    checks = {item["name"]: item for item in result["checks"]}
    assert checks["edi_grpc"]["status"] == "blocked"
    assert checks["mixer_executable"]["status"] == "blocked"
    assert checks["ads_installation"]["path"] == str(tmp_path)
    assert checks["ads_license"]["status"] == "unverified"
    assert checks["mixer_queue"]["limit"] == 16


def test_hfss_busy_queue_and_unverified_conditions(monkeypatch):
    monkeypatch.setattr(readiness, "aedt_is_running", lambda: True)
    monkeypatch.setattr(readiness, "hfss_runner", SimpleNamespace(pending_count=lambda: 1))
    busy = readiness.check_tool_readiness("start_hfss_analysis_async")
    assert busy["status"] == "busy" and busy["ready"] is False
    unverified = readiness.check_tool_readiness("export_hfss_snp")
    assert unverified["status"] == "unverified" and unverified["ready"] is None


def test_cst_no_default_interpreter(monkeypatch):
    def missing():
        raise RuntimeError("CST_PYTHON_PATH 指向的文件不存在")

    monkeypatch.setattr(readiness, "cst_python_path", missing)
    result = readiness.check_tool_readiness("cst_solve_async")
    assert result["status"] == "blocked"
    assert result["checks"][0]["name"] == "cst_python"
    assert "CST_PYTHON_PATH" in result["checks"][0]["message"]


@pytest.mark.parametrize("name", ["check_snp_spec", "get_mixer_simulation_status", "preflight_mixer_simulation"])
def test_local_tools_do_not_probe_unrelated_engines(monkeypatch, name):
    monkeypatch.setattr(readiness, "get_service_status", lambda: pytest.fail("应只查所选工具的条件"))
    result = readiness.check_tool_readiness(name)
    assert result["status"] == "ready" and result["ready"] is True


def test_hidden_and_unknown_tools_return_not_found(monkeypatch):
    monkeypatch.setattr(readiness, "registered_tools", lambda _: [])
    result = readiness.check_tool_readiness("start_mixer_simulation_async")
    assert result["error_code"] == "TOOL_NOT_FOUND"
    assert result["next_actions"][0]["tool"] == "describe_tool"


def test_service_status_accepts_optional_tool_name():
    assert get_service_status("check_snp_spec") == readiness.check_tool_readiness("check_snp_spec")
