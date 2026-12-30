from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import closing

import pytest

import servers.tooling.registry_server  # noqa: F401
from servers.eda import simulation
from servers.tasks import task_history
from servers.tasks.task_runner import TaskRunner


@pytest.fixture
def history(tmp_path, monkeypatch):
    path = tmp_path / "tasks.sqlite3"
    monkeypatch.setattr(task_history, "_history_path", lambda: path)
    return path


def _task(task_id, status="QUEUED", **fields):
    return {"task_id": task_id, "status": status, "created_at": time.time(), **fields}


def _wait_until_test(condition):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.01)
    pytest.fail("任务未在测试等待时间内完成")


def test_history_distinguishes_queue_interruption_from_execution_interruption(history):
    task_history.record_task("edi", _task("raw-run", "SUCCEEDED", finished_at=10,
                                       result_path="D:/test/result.raw", result={"ads_output": "discard me"}))
    task_history.record_task("hfss", _task("old-running", "RUNNING", started_at=8, finished_at=None))
    task_history.record_task("mixer", _task("live-queued", finished_at=None))
    task_history.record_task("edi", _task("old-queued"))
    task_history.record_task("edi", _task("old-submitting", "SUBMITTING"))
    with closing(sqlite3.connect(history)) as db, db:
        db.execute("UPDATE tasks SET owner_started=1 WHERE task_id LIKE 'old-%'")

    result = task_history.list_simulation_history()
    tasks = {task["task_id"]: task for task in result["tasks"]}
    assert result["total"] == 5
    assert tasks["raw-run"]["artifact_paths"] == ["D:/test/result.raw"]
    assert "discard me" not in str(tasks)
    assert tasks["old-running"]["status"] == "TRACKING_INTERRUPTED"
    assert tasks["old-running"]["reason_code"] == "SERVICE_PROCESS_EXITED"
    assert tasks["old-running"]["source_status"] == "RUNNING"
    assert not tasks["old-running"]["outcome_known"] and tasks["old-running"]["finished_at"] is None
    assert tasks["live-queued"]["status"] == "QUEUED"
    assert tasks["old-queued"]["status"] == "QUEUE_INTERRUPTED"
    assert "未记录到执行开始" in tasks["old-queued"]["message"]
    assert tasks["old-submitting"]["status"] == "TRACKING_INTERRUPTED"
    assert tasks["old-submitting"]["source_status"] == "SUBMITTING"
    filtered = task_history.list_simulation_history(engine="hfss", status="tracking_interrupted", task_id="old-running")
    assert filtered["tasks"] == [tasks["old-running"]]
    assert task_history.list_simulation_history(limit=1, offset=1)["tasks"] == [result["tasks"][1]]


def test_history_keeps_last_state_if_process_probe_denied(history, monkeypatch):
    task_history.record_task("edi", _task("inaccessible", "ACCEPTED"))
    monkeypatch.setattr(task_history, "_owner_is_alive", lambda *_: None)
    [task] = task_history.list_simulation_history(task_id="inaccessible")["tasks"]
    assert task["status"] == "ACCEPTED"
    assert task["reason_code"] == "SERVICE_PROCESS_UNVERIFIED"


def test_history_preserves_partial_artifacts_and_unknown_outcome(history):
    task_history.record_task("laspcem", _task("partial", "SUCCEEDED", finished_at=12, result={
        "success": False, "error_code": "REPORT_FAILED", "export_result": {"output_path": "D:/result.s2p"},
    }))
    task_history.record_task("hfss", _task("no-evidence", "SUCCEEDED", finished_at=12, result={
        "outcome_known": False, "result_directory": "D:/demo.aedtresults",
    }))
    task_history.record_task("mixer", _task("timeout", "SUCCEEDED", finished_at=13, result={
        "success": False, "outcome_known": False, "error_code": "TOOL_TIMEOUT",
        "details": {"out_dir": "D:/mixer/output"},
    }))
    tasks = {task["task_id"]: task for task in task_history.list_simulation_history()["tasks"]}
    assert tasks["partial"]["status"] == "FAILED" and tasks["partial"]["outcome_known"]
    assert tasks["partial"]["artifact_paths"] == ["D:/result.s2p"]
    assert tasks["no-evidence"]["status"] == "UNKNOWN"
    assert tasks["timeout"]["status"] == "TIMEOUT"
    assert not tasks["timeout"]["outcome_known"]
    assert tasks["timeout"]["artifact_paths"] == ["D:/mixer/output"]


def test_runner_journals_async_transitions_without_internal_sync_jobs(history):
    runner = TaskRunner(history_engine="cst")
    active = threading.Event()
    release = threading.Event()

    def operation():
        active.set()
        release.wait(5)
        return {"farfield_txts": ["D:/farfield.txt"]}

    try:
        first = runner.submit(operation, metadata={"op": "export_farfield", "model_path": "D:/test.cst"})
        assert active.wait(3)
        assert task_history.list_simulation_history(task_id=first)["tasks"][0]["status"] == "RUNNING"
        queued = runner.submit(lambda: pytest.fail("已取消的任务被执行"))
        assert task_history.list_simulation_history(task_id=queued)["tasks"][0]["status"] == "QUEUED"
        assert runner.cancel(queued, queued_only=True)[0]
        release.set()
        assert runner.run_sync(lambda: 4) == 4
        tasks = {task["task_id"]: task for task in task_history.list_simulation_history(engine="cst")["tasks"]}
        assert set(tasks) == {first, queued}
        assert tasks[queued]["status"] == "CANCELLED" and tasks[queued]["outcome_known"]
        assert tasks[first]["status"] == "SUCCEEDED"
        assert tasks[first]["artifact_paths"] == ["D:/farfield.txt"]
        assert tasks[first]["project_path"] == "D:/test.cst"
    finally:
        release.set()
        runner._executor.shutdown(wait=True)


def test_edi_submission_records_terminal_result(history, monkeypatch):
    monkeypatch.setattr(simulation, "require_project_path", lambda path: (path, None))
    observed = []

    def run(*args, task_id, on_event, **kwargs):
        observed.append(task_history.list_simulation_history(task_id=task_id)["tasks"][0]["status"])
        on_event({"status": "ACCEPTED"})
        on_event({"status": simulation._RESULT_STATUS_RUNNING, "ads_output_chunk": "not archived"})
        return {"success": True, "status": "SUCCEEDED", "message": "完成", "result_path": "D:/out.raw"}

    monkeypatch.setattr(simulation, "call_grpc", run)
    task_id = simulation.start_simulation_async("D:/test.epp")["task_id"]
    _wait_until_test(lambda: simulation._get_task_snapshot(task_id, log_mode="none")["finished_at"] is not None)
    [task] = task_history.list_simulation_history(engine="edi", task_id=task_id)["tasks"]
    assert observed == ["SUBMITTING"]
    assert task["status"] == "SUCCEEDED" and task["started_at"] is not None
    assert task["artifact_paths"] == ["D:/out.raw"]
    assert "not archived" not in str(task)


def test_history_io_failure_does_not_stop_solver(tmp_path, monkeypatch):
    monkeypatch.setattr(task_history, "_history_path", lambda: tmp_path)  # Directory instead of a database.
    runner = TaskRunner(history_engine="hfss")
    try:
        task_id = runner.submit(lambda: {"outcome_known": True})
        _wait_until_test(lambda: runner.snapshot(task_id)["finished_at"] is not None)
        assert runner.snapshot(task_id)["status"] == "SUCCEEDED"
        assert task_history.list_simulation_history()["error_code"] == "TASK_HISTORY_UNAVAILABLE"
    finally:
        runner._executor.shutdown(wait=True)


def test_history_respects_engine_filtering(history, monkeypatch):
    from types import SimpleNamespace

    task_history.record_task("mixer", _task("visible-in-full-mode"))
    task_history.record_task("cst", _task("visible-in-cst-mode"))
    monkeypatch.setattr(task_history, "registered_tools", lambda _: [SimpleNamespace(name="cst_solve_async")])
    assert task_history.list_simulation_history()["total"] == 1
    assert task_history.list_simulation_history(engine="mixer")["total"] == 0
