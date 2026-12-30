from __future__ import annotations

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import pytest

from servers import mcp
from servers.tasks import task_history
import servers.tooling.registry_server  # noqa: F401
from servers.simulation_tool import mixer_simulation, mixer_tasks
from servers.tasks.task_runner import TaskRunner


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


@pytest.fixture
def runner(monkeypatch):
    queue = TaskRunner(name_prefix="test-mixer")
    monkeypatch.setattr(mixer_tasks, "_runner", queue)
    try:
        yield queue
    finally:
        queue._executor.shutdown(wait=True)


def _completed(task_id, detail="full"):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        result = mixer_tasks.get_mixer_simulation_status(task_id, detail=detail)
        if result.get("completed"):
            return result
        time.sleep(0.005)
    pytest.fail(f"混频任务未完成: {result}")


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


def test_async_deduplicates_concurrent_submissions_and_keeps_result(monkeypatch, project, runner, tmp_path):
    calls = []

    def run(received, *args):
        calls.append((received, args))
        return {"success": True, "status": "failed", "non_ok_indicators": ["带内杂散"],
                "artifacts": [{"path": "response.json"}]}

    def submit():
        return mixer_tasks.start_mixer_simulation_async(project, idempotency_key="run-a")

    monkeypatch.setattr(mixer_tasks, "run_mixer_simulation", run)
    with ThreadPoolExecutor(max_workers=6) as callers:
        submitted = list(callers.map(lambda _: submit(), range(6)))
    assert sum(not item["reused"] for item in submitted) == 1
    assert len({item["task_id"] for item in submitted}) == 1
    task_id = submitted[0]["task_id"]
    status = _completed(task_id)
    assert status["status"] == "SUCCEEDED" and status["task_success"] is True
    assert status["result"]["status"] == "failed"
    assert status["result"]["artifacts"] == [{"path": "response.json"}]
    assert len(calls) == 1 and calls[0][0] == project

    # 文件变化后重试同一提交仍应返回原任务。复用标识提交新工况则应提示冲突。
    (tmp_path / "netlist.log").unlink()
    assert submit()["task_id"] == task_id
    assert mixer_tasks.start_mixer_simulation_async(project, workers=2, idempotency_key="run-a")[
        "error_code"] == "IDEMPOTENCY_KEY_CONFLICT"


def test_cancel_queued_only_and_never_execute_cancelled_task(monkeypatch, project, runner):
    active = threading.Event()
    release = threading.Event()
    calls = []

    def run(*_):
        calls.append(1)
        active.set()
        release.wait(5)
        return {"success": True}

    monkeypatch.setattr(mixer_tasks, "run_mixer_simulation", run)
    first = mixer_tasks.start_mixer_simulation_async(project)["task_id"]
    try:
        assert active.wait(3)
        queued = mixer_tasks.start_mixer_simulation_async(project)["task_id"]
        assert mixer_tasks.get_mixer_simulation_status(queued)["status"] == "QUEUED"
        assert mixer_tasks.cancel_mixer_simulation(first)["error_code"] == "TASK_NOT_CANCELLABLE"
        assert mixer_tasks.cancel_mixer_simulation(queued)["status"] == "CANCELLED"
        assert _completed(queued)["task_success"] is False
    finally:
        release.set()
    assert _completed(first)["task_success"] is True
    runner._executor.shutdown(wait=True)
    assert calls == [1]


@pytest.mark.parametrize(("underlying", "status", "known"), [
    ({"success": False, "error_code": "EDA_GRPC_OFFLINE"}, "FAILED", True),
    ({"success": False, "error_code": "TOOL_TIMEOUT", "outcome_known": False}, "UNKNOWN", False),
])
def test_async_reports_underlying_failure(monkeypatch, project, runner, underlying, status, known):
    monkeypatch.setattr(mixer_tasks, "run_mixer_simulation", lambda *_: underlying)
    task_id = mixer_tasks.start_mixer_simulation_async(project)["task_id"]
    result = _completed(task_id)
    assert result["status"] == status and result["outcome_known"] is known
    assert result["result"] == underlying
    assert result["task_success"] is (False if known else None)


def test_async_protocol_runs_shared_wrapper_and_returns_artifacts(monkeypatch, project, runner, tmp_path):
    monkeypatch.setattr(mixer_simulation, "tcp_port_open", lambda *_: True)
    monkeypatch.setattr(mixer_simulation, "result_dir", lambda: tmp_path)

    def engine(_exe, args, _timeout):
        output = Path(args[args.index("--out") + 1])
        run = {"status": "ok", "condition_count": 1, "results": [], "indicators": []}
        (output / "response.json").write_text(json.dumps(run), encoding="utf-8")
        return {"returncode": 0, "json": run, "stdout": "", "stderr": ""}

    monkeypatch.setattr(mixer_simulation, "run_exe", engine)
    output_dir = tmp_path / "out"
    submission = _call("start_mixer_simulation_async", {"project": project, "out_dir": str(output_dir)})
    _completed(submission["task_id"])
    status = _call("get_mixer_simulation_status", {"task_id": submission["task_id"]})
    assert status["status"] == "SUCCEEDED"
    assert status["result"]["condition_count"] == 1
    assert status["result"]["artifact_count"] > 0
    assert "artifacts" not in status["result"]
    assert status["next_actions"][0]["arguments"]["detail"] == "full"
    full = _call("get_mixer_simulation_status", status["next_actions"][0]["arguments"])
    assert any(item["name"] == "response.json" for item in full["result"]["artifacts"])


def test_mixer_status_falls_back_to_finished_history(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(task_history, "_history_path", lambda: tmp_path / "history.sqlite3")
    task_history.record_task("mixer", {
        "task_id": "mixer-history", "status": "SUCCEEDED", "created_at": 1, "finished_at": 2,
        "result": {"success": True, "artifacts": [{"path": "D:/mixer/response.json"}]},
    })
    response = _call("get_mixer_simulation_status", {"task_id": "mixer-history", "detail": "full"})
    assert response["status"] == "SUCCEEDED" and response["source"] == "history"
    assert response["outcome_known"] and not response["result_available"]
    assert response["next_actions"] == [{"tool": "fetch_artifact", "arguments": {"path": "D:/mixer/response.json"}}]
    assert mixer_tasks.get_mixer_simulation_status(" ")["error_code"] == "INVALID_PARAMETERS"


def test_mixer_status_keeps_history_interruption_and_missing_distinct(runner, tmp_path, monkeypatch):
    monkeypatch.setattr(task_history, "_history_path", lambda: tmp_path / "history.sqlite3")
    monkeypatch.setattr(task_history, "_owner_is_alive", lambda *_: False)
    task_history.record_task("mixer", {"task_id": "lost-run", "status": "RUNNING", "created_at": 1})
    interrupted = mixer_tasks.get_mixer_simulation_status("lost-run")
    assert interrupted["status"] == "TRACKING_INTERRUPTED"
    assert interrupted["source"] == "history" and not interrupted["outcome_known"]
    unknown = mixer_tasks.get_mixer_simulation_status("no-such-run")
    assert unknown["error_code"] == "TASK_NOT_FOUND"
    assert unknown["next_actions"][0]["arguments"]["task_id"] == "no-such-run"
