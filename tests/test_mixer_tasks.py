from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

from servers import mcp
import servers.registry_server  # noqa: F401
from servers.simulation_tool import mixer_simulation


@pytest.fixture
def project(tmp_path):
    epp = tmp_path / "demo.epp"
    epp.touch()
    (tmp_path / "netlist.log").write_text(
        'Port:IN rf Num=1\nPort:OUT if Num=2\nMixer:MIX1 rf if\nSwitch:SW1 a b Control=1\n',
        encoding="utf-8",
    )
    return {"name": "demo", "epp": str(epp), "links": [{
        "in_port": 1, "out_port": 2, "input_freq_ghz": [33, 37, 1],
        "input_power_dbm": -30, "orders": {"FREQ": 5, "LO": 5},
        "lo": [{"instance": "MIX1", "freq_ghz": [29.1, 33.1], "power_dbm": 4,
                "direction": "down", "mode": "low", "sweep_mode": "tracking"}],
        "switch_controls": [{"instance": "SW1", "control": 1}],
        "indicators": [{"name": "变频增益"}],
    }]}


def _call(name, arguments):
    result = asyncio.run(mcp._tool_manager.call_tool(name, arguments))
    return result[1] if isinstance(result, tuple) else result


def test_preflight_checks_local_project_while_edi_is_offline(monkeypatch, project, tmp_path):
    exe = tmp_path / "mixer.exe"
    exe.touch()
    monkeypatch.setattr(mixer_simulation, "MIXER_SIMULATION_PATH", str(exe))
    monkeypatch.setattr(mixer_simulation, "tcp_port_open", lambda *_: False)
    monkeypatch.setattr(mixer_simulation, "detect_ads_path", lambda: "")
    monkeypatch.setattr(mixer_simulation, "run_exe", lambda *_: pytest.fail("预检不应启动仿真"))
    monkeypatch.setattr(mixer_simulation, "result_subdir", lambda *_: pytest.fail("预检不应创建目录"))
    supplied = deepcopy(project)

    result = mixer_simulation.preflight_mixer_simulation(project)

    assert project == supplied
    assert result["success"] and not result["ready"]
    assert result["checks"]["project_and_netlist"] == "checked"
    assert result["checks"]["edi_grpc"] == "offline"
    assert result["checks"]["ads_license"] == "unchecked"
    assert result["checks"]["frequency_plan"] == "unchecked"
    assert [issue["error_code"] for issue in result["blockers"]] == ["EDA_GRPC_OFFLINE"]
    assert result["project"]["netlist_facts"]["ports"] == [1, 2]
    assert result["project"]["netlist_facts"]["control_instances"] == ["SW1"]
    assert result["project"]["netlist_facts"]["mixer_instances"] == ["MIX1"]


def test_preflight_protocol_reports_shared_netlist_error(monkeypatch, project, tmp_path):
    monkeypatch.setattr(mixer_simulation, "MIXER_SIMULATION_PATH", str(tmp_path / "missing.exe"))
    monkeypatch.setattr(mixer_simulation, "tcp_port_open", lambda *_: True)
    monkeypatch.setattr(mixer_simulation, "detect_ads_path", lambda: str(tmp_path))
    project["links"][0]["out_port"] = 99
    sync = mixer_simulation.run_mixer_simulation(project)
    result = _call("preflight_mixer_simulation", {"project": project})
    assert not result["ready"]
    assert [item["error_code"] for item in result["blockers"]] == [sync["error_code"], "EXE_NOT_FOUND"]
    assert sync["error_code"] == "PORT_NOT_FOUND"


def test_preflight_invalid_edi_port_is_a_blocker(monkeypatch, project, tmp_path):
    monkeypatch.setattr(mixer_simulation, "EDA_GRPC_SERVER", "127.0.0.1:70000")
    monkeypatch.setattr(mixer_simulation, "tcp_port_open", lambda *_: pytest.fail("invalid target"))
    monkeypatch.setattr(mixer_simulation, "detect_ads_path", lambda: str(tmp_path))
    result = mixer_simulation.preflight_mixer_simulation(project)
    assert not result["ready"]
    assert result["checks"]["edi_grpc"] == "invalid_configuration"
    assert result["blockers"][0]["error_code"] == "INVALID_EDI_GRPC_TARGET"
