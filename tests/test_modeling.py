"""测试 modeling.py —— 建模工具封装（capabilities 解析 / run 校验 / 异步状态机 / 取消）。

覆盖 2026-11-27 真机核对出的三个约定：
* EDI 事件 status 是 ``RESULT_STATUS_RUNNING`` 这种全名（裸 "RUNNING" 永不命中）；
* cancel 必须复用 run 的 client_uuid（换 uuid 会静默失效）；
* 成功判据是事件 SUCCESS + payload ``state == "success"``，并且要带出 progress/log/误差。
"""
from __future__ import annotations

import threading
import time
import uuid

import pytest

from proto import ecserver_pb2
from servers.eda import modeling


@pytest.fixture(autouse=True)
def clean_tasks(tmp_path, monkeypatch):
    """每个用例前后清空任务表 + 把 job 索引指到临时文件（不碰用户真实索引）。"""
    monkeypatch.setattr(modeling, "_job_index_path",
                        lambda: tmp_path / "modeling_jobs.json")
    with modeling._modeling_lock:
        modeling._modeling_tasks.clear()
    yield
    with modeling._modeling_lock:
        modeling._modeling_tasks.clear()


def _new_task(task_id: str = "t-test", **extra) -> dict:
    task = {
        "task_id": task_id, "client_uuid": "client-run", "operation": "modeling_run",
        "name": "A", "library_path": "C:/lib", "model_type": "fitting",
        "general_type": 29, "sub_type": 62, "status": "QUEUED", "message": "",
        "success": None, "progress": 0, "state": "", "log_chunks": [],
        "result": None, "error": None, "created_at": 0.0,
        "started_at": None, "finished_at": None,
    }
    task.update(extra)
    modeling._modeling_tasks[task_id] = task
    return task


# ---------------------------------------------------------------------------
# capabilities
# ---------------------------------------------------------------------------

def test_capabilities_parses_general_and_sub_types_and_omits_schema(monkeypatch):
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True,
        "details": {
            "general_types": "3:数控衰减器;29:放大器(低噪声放大器);",
            "sub_types": "51:1位数控衰减器:3;62:低噪声放大器:29;124:理想低噪声放大器:29;",
            "parameter_schema": {"放大器(低噪声放大器)": {"properties": []},
                                 "数控衰减器": {"properties": []}},
            "actions": ["capabilities", "run"], "model_types": ["fitting", "parametric"],
        },
    })
    r = modeling.modeling_capabilities()
    d = r["details"]
    assert d["general_type_map"] == {"3": "数控衰减器", "29": "放大器(低噪声放大器)"}
    assert d["sub_type_map"]["62"] == {"name": "低噪声放大器", "general_type": 29}
    assert d["sub_type_map"]["51"]["general_type"] == 3
    assert d["sub_types_by_general"]["29"] == ["62", "124"]
    assert d["category_count"] == 2
    # 默认不返回 67KB 的 parameter_schema
    assert "parameter_schema" not in d
    assert d["parameter_schema_omitted"] is True


def test_capabilities_can_include_schema_for_one_category(monkeypatch):
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True,
        "details": {
            "general_types": "29:放大器(低噪声放大器);3:数控衰减器;",
            "sub_types": "62:低噪声放大器:29;",
            "parameter_schema": {"放大器(低噪声放大器)": {"properties": ["gain"]},
                                 "数控衰减器": {"properties": ["atten"]}},
        },
    })
    r = modeling.modeling_capabilities(include_parameter_schema=True, general_type=29)
    d = r["details"]
    assert list(d["parameter_schema"]) == ["放大器(低噪声放大器)"]
    assert list(d["general_type_map"]) == ["29"]
    assert len(d["sub_type_map"]) == 1


# ---------------------------------------------------------------------------
# run 参数校验
# ---------------------------------------------------------------------------

def _stub_executor(monkeypatch) -> dict:
    """把执行器换成记录器，避免用例真的起线程/打网络。"""
    calls = {}

    class _Exec:
        def submit(self, fn, *args, **kwargs):
            calls["fn"] = fn
            calls["args"] = args

    monkeypatch.setattr(modeling, "_MODELING_EXECUTOR", _Exec())
    return calls


def test_run_rejects_bad_model_type():
    assert modeling.modeling_run("bad", "C:/lib", "A", "1.0.0", 29, 62,
                                 {"Type": "nonlinear"})["error_code"] == "INVALID_PARAMETERS"


def test_run_rejects_bad_timeout():
    r = modeling.modeling_run("fitting", "C:/lib", "A", "1.0.0", 29, 62,
                              {"Type": "nonlinear"}, timeout_seconds=99999)
    assert r["error_code"] == "INVALID_PARAMETERS"


def test_run_requires_config_for_fitting():
    r = modeling.modeling_run("fitting", "C:/lib", "A", "1.0.0", 29, 62, None)
    assert r["error_code"] == "INVALID_PARAMETERS"
    assert "modeling_config" in r["message"]


def test_run_rejects_bad_name():
    r = modeling.modeling_run("fitting", "C:/lib", "1bad-name", "1.0.0", 29, 62,
                              {"Type": "nonlinear"})
    assert r["error_code"] == "INVALID_PARAMETERS"
    assert "name" in r["message"]


def test_run_rejects_bad_general_type():
    r = modeling.modeling_run("fitting", "C:/lib", "A", "1.0.0", 0, 62, {"Type": "nonlinear"})
    assert r["error_code"] == "INVALID_PARAMETERS"


def test_run_allows_parametric_without_config(monkeypatch):
    _stub_executor(monkeypatch)
    r = modeling.modeling_run("parametric", "C:/lib", "ParamA", "1.0.0", 29, 62)
    assert r["success"] is True
    assert r["status"] == "QUEUED"


def test_run_persists_job_index(monkeypatch):
    """提交时把 task_id → client_uuid 落盘，服务重启后 status 才能接回。"""
    _stub_executor(monkeypatch)
    r = modeling.modeling_run("fitting", "C:/lib", "IdxA", "1.0.0", 29, 62,
                              {"Type": "nonlinear"})
    entry = modeling._load_job_index()[r["task_id"]]
    assert entry["client_uuid"] == r["client_uuid"]
    assert entry["name"] == "IdxA"


def test_run_passes_snp_networks_and_records_client_uuid(monkeypatch):
    calls = _stub_executor(monkeypatch)
    snp = [{"path": "C:/a.s2p", "name": "sub1"}]
    r = modeling.modeling_run("parametric", "C:/lib", "ParamB", "1.0.0", 29, 62,
                              snp_networks=snp)
    assert r["success"] is True
    payload = calls["args"][2]
    assert payload["snp_networks"] == snp
    assert "modeling_config" not in payload
    task = modeling._modeling_tasks[r["task_id"]]
    assert task["client_uuid"] == r["client_uuid"]


def test_run_passes_project_name_when_given(monkeypatch):
    """project_name 非空才进 payload（实测 EDI 接受并回显该字段）。"""
    calls = _stub_executor(monkeypatch)
    r = modeling.modeling_run("parametric", "C:/lib", "ParamC", "1.0.0", 29, 62,
                              project_name="四通道TR链路")
    assert r["success"] is True
    payload = calls["args"][2]
    assert payload["project_name"] == "四通道TR链路"


def test_run_omits_project_name_when_empty(monkeypatch):
    calls = _stub_executor(monkeypatch)
    r = modeling.modeling_run("parametric", "C:/lib", "ParamD", "1.0.0", 29, 62)
    assert r["success"] is True
    payload = calls["args"][2]
    assert "project_name" not in payload


# ---------------------------------------------------------------------------
# 事件回调 / 状态机
# ---------------------------------------------------------------------------

def test_running_event_uses_full_status_name():
    """EDI 发的是 RESULT_STATUS_RUNNING，不是裸 RUNNING（写错会永远停在 QUEUED）。"""
    task = _new_task()
    assert modeling._STATUS_RUNNING == ecserver_pb2.ResultStatus.Name(
        ecserver_pb2.RESULT_STATUS_RUNNING)
    modeling._handle_modeling_event("t-test", {
        "status": modeling._STATUS_RUNNING, "message": "task accepted",
        "details": {"progress": 35, "log": "#progress 35.0\n#fitness 0.12\n"},
    })
    assert task["status"] == "RUNNING"
    assert task["started_at"] is not None
    assert task["progress"] == 35
    assert "#fitness 0.12" in "".join(task["log_chunks"])


def test_accepted_event_moves_queued_to_accepted():
    task = _new_task()
    modeling._handle_modeling_event("t-test", {"status": "ACCEPTED", "message": "ok"})
    assert task["status"] == "ACCEPTED"


def test_status_reports_progress_and_log_tail_while_running():
    _new_task()
    modeling._handle_modeling_event("t-test", {
        "status": modeling._STATUS_RUNNING, "message": "task accepted",
        "details": {"progress": 66, "log": "#progress 66.7\n#fitness 0.119\n"},
    })
    r = modeling.modeling_status("t-test")
    assert r["completed"] is False
    assert r["status"] == "RUNNING"
    assert r["progress"] == 66
    assert "#progress 66.7" in r["log_tail"]


def test_run_task_success_requires_state_success(monkeypatch):
    _new_task()
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED", "message": "model generated and saved",
        "details": {"state": "success", "component_path": "C:/lib/cmp/1",
                    "component_uuid": "uuid-1", "model_json": "C:/lib/cmp/1/dep/A.json",
                    "progress": 100, "error": 0.119376,
                    "log": "#progress 100.0\n"},
    })
    modeling._run_modeling_task("t-test", "client-run", {"action": "run"}, 60)
    r = modeling.modeling_status("t-test")
    assert r["completed"] is True and r["success"] is True
    assert r["status"] == "SUCCEEDED"
    assert r["state"] == "success"
    assert r["component_uuid"] == "uuid-1"
    assert r["model_json"].endswith("A.json")
    assert r["fitness_error"] == 0.119376
    assert r["links"]["model_json"]["path"].endswith("A.json")


def test_run_task_state_not_success_is_failure(monkeypatch):
    """事件 SUCCESS 但 state=failed 时不能报成功（规范要求 state=success）。"""
    _new_task()
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED", "message": "done",
        "details": {"state": "failed", "log": "#fitness 9.9\n"},
    })
    modeling._run_modeling_task("t-test", "client-run", {"action": "run"}, 60)
    r = modeling.modeling_status("t-test")
    assert r["completed"] is True
    assert r["success"] is False
    assert r["status"] == "FAILED"
    assert "#fitness 9.9" in r["log_tail"]


def test_run_task_cancelled_becomes_cancelled_status(monkeypatch):
    _new_task()
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": False, "status": "FAILED", "message": "modeling cancelled",
        "details": {"state": "cancelled"},
    })
    modeling._run_modeling_task("t-test", "client-run", {"action": "run"}, 60)
    r = modeling.modeling_status("t-test")
    assert r["status"] == "CANCELLED"
    assert r["success"] is False


# ---------------------------------------------------------------------------
# status 回落 EDI
# ---------------------------------------------------------------------------

def test_status_unknown_task_without_index_does_not_ask_edi(monkeypatch):
    """落盘索引里没有的 task_id：直接 TASK_NOT_FOUND，不拿新 uuid 去白问 EDI。"""
    def boom(*a, **k):
        raise AssertionError("索引里没有 task_id 时不该调用 EDI")

    monkeypatch.setattr(modeling, "call_grpc", boom)
    for tid in ("nope123456", str(uuid.uuid4())):
        r = modeling.modeling_status(tid)
        assert r["error_code"] == "TASK_NOT_FOUND"


def test_status_unknown_uuid_uses_persisted_client_uuid(monkeypatch):
    """服务重启后靠落盘索引里的 client_uuid 接回 job（必须带原 uuid，换新会被拒）。"""
    seen = {}

    def fake_call_grpc(task_type, payload, timeout, **kw):
        seen["payload"] = payload
        seen["client_uuid"] = kw.get("client_uuid")
        return {"success": True, "status": "SUCCEEDED", "message": "ok",
                "details": {"state": "success", "component_uuid": "u-9", "progress": 100,
                            "log": "#progress 100.0\n"}}

    monkeypatch.setattr(modeling, "call_grpc", fake_call_grpc)
    tid = str(uuid.uuid4())
    modeling._remember_job(tid, "cu-from-disk", name="X")
    r = modeling.modeling_status(tid)
    assert seen["payload"] == {"action": "status", "job_id": tid}
    assert seen["client_uuid"] == "cu-from-disk"
    assert r["source"] == "edi+disk"
    assert r["recovered_from"] == "job_index"
    assert r["completed"] is True and r["component_uuid"] == "u-9"


def test_status_running_job_from_disk_is_not_completed(monkeypatch):
    """EDI 对运行中的 job 回 state="running"：不能当成已完成。"""
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED", "message": "ok",
        "details": {"state": "running", "job_id": "j", "log": "#progress 42.0\n"},
    })
    tid = str(uuid.uuid4())
    modeling._remember_job(tid, "cu-x")
    r = modeling.modeling_status(tid)
    assert r["completed"] is False
    assert r["status"] == "RUNNING"
    assert "#progress 42.0" in r["log_tail"]


def test_status_from_disk_maps_state_to_unified_status(monkeypatch):
    """回落路径要和本地路径用同一套 status 词（SUCCEEDED 而不是 SUCCESS），并带回拟合误差。"""
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED", "message": "ok",
        "details": {"state": "success", "error": 0.119376, "progress": 100,
                    "log": "#progress 100.0\n"},
    })
    tid = str(uuid.uuid4())
    modeling._remember_job(tid, "cu-z")
    r = modeling.modeling_status(tid)
    assert r["status"] == "SUCCEEDED"
    assert r["completed"] is True
    assert r["hint"] == "ok"
    assert r["fitness_error"] == 0.119376


def test_status_unknown_uuid_edi_also_missing(monkeypatch):
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": False, "status": "FAILED", "message": "modeling job not found",
    })
    tid = str(uuid.uuid4())
    modeling._remember_job(tid, "cu-x")
    r = modeling.modeling_status(tid)
    assert r["error_code"] == "TASK_NOT_FOUND"


def test_job_index_roundtrip_and_tolerates_garbage(tmp_path, monkeypatch):
    modeling._remember_job("t-1", "cu-1", name="A")
    assert modeling._load_job_index()["t-1"]["client_uuid"] == "cu-1"
    # 文件损坏时按空表处理，不能让状态查询跟着崩
    modeling._job_index_path().write_text("{not json", encoding="utf-8")
    assert modeling._load_job_index() == {}


# ---------------------------------------------------------------------------
# 防抖（幂等）
# ---------------------------------------------------------------------------

_CFG = {"Type": "nonlinear", "Datas": [{"ID": "p0", "S-Param": ["C:/a.s2p"]}]}


def _counting_executor(monkeypatch) -> list:
    calls = []

    class _Exec:
        def submit(self, fn, *args, **kwargs):
            calls.append(args)

    monkeypatch.setattr(modeling, "_MODELING_EXECUTOR", _Exec())
    return calls


def test_run_dedupes_same_request_in_flight(monkeypatch):
    """同一请求连着提交两次 → 同一个 task_id，只提交给执行器一次。"""
    calls = _counting_executor(monkeypatch)
    r1 = modeling.modeling_run("fitting", "C:/lib", "Dup_1", "1.0.0", 29, 62, _CFG)
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_1", "1.0.0", 29, 62, _CFG)
    assert r1["success"] is True and r1["deduplicated"] is False
    assert r2["deduplicated"] is True
    assert r2["task_id"] == r1["task_id"]
    assert r2["status"] == "QUEUED"
    assert len(calls) == 1, calls
    assert len(modeling._modeling_tasks) == 1


def test_run_dedupes_regardless_of_key_order(monkeypatch):
    """参数键顺序不同也算同一请求（指纹按 sort_keys 规范化）。"""
    _counting_executor(monkeypatch)
    cfg_a = {"Type": "nonlinear", "Algorithm": {"name": "IAPEO"}, "Datas": [{"ID": "p0"}]}
    cfg_b = {"Datas": [{"ID": "p0"}], "Algorithm": {"name": "IAPEO"}, "Type": "nonlinear"}
    r1 = modeling.modeling_run("fitting", "C:/lib", "Dup_2", "1.0.0", 29, 62, cfg_a)
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_2", "1.0.0", 29, 62, cfg_b)
    assert r2["deduplicated"] is True and r2["task_id"] == r1["task_id"]


def test_run_dedupes_after_success(monkeypatch):
    """已成功的同一请求再提交 → 复用原 task_id（不再往库里造第二个模型）。"""
    calls = _counting_executor(monkeypatch)
    r1 = modeling.modeling_run("fitting", "C:/lib", "Dup_3", "1.0.0", 29, 62, _CFG)
    monkeypatch.setattr(modeling, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED", "message": "ok",
        "details": {"state": "success", "component_uuid": "u-1"}})
    modeling._run_modeling_task(r1["task_id"], r1["client_uuid"], {"action": "run"}, 60)
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_3", "1.0.0", 29, 62, _CFG)
    assert r2["deduplicated"] is True and r2["task_id"] == r1["task_id"]
    assert r2["status"] == "SUCCEEDED" and r2["hint"] == "ok"
    assert len(calls) == 1


def test_run_allows_retry_after_failure(monkeypatch):
    """已失败/已取消的同一请求允许重新提交（那是重试，不是重复创建）。"""
    calls = _counting_executor(monkeypatch)
    r1 = modeling.modeling_run("fitting", "C:/lib", "Dup_4", "1.0.0", 29, 62, _CFG)
    task = modeling._modeling_tasks[r1["task_id"]]
    task["status"] = "FAILED"
    task["success"] = False
    task["finished_at"] = 1.0
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_4", "1.0.0", 29, 62, _CFG)
    assert r2["deduplicated"] is False
    assert r2["task_id"] != r1["task_id"]
    assert len(calls) == 2


def test_run_in_flight_dedupes_regardless_of_age(monkeypatch):
    """还在跑的任务：多久都复用（重复提交只会白跑一次拟合 + 撞模型名）。"""
    calls = _counting_executor(monkeypatch)
    r1 = modeling.modeling_run("fitting", "C:/lib", "Dup_7", "1.0.0", 29, 62, _CFG)
    modeling._modeling_tasks[r1["task_id"]]["created_at"] = time.time() - 600
    modeling._modeling_tasks[r1["task_id"]]["status"] = "RUNNING"
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_7", "1.0.0", 29, 62, _CFG)
    assert r2["deduplicated"] is True and r2["task_id"] == r1["task_id"] and len(calls) == 1


def test_run_old_success_is_new_task(monkeypatch):
    """已成功但超出 30s 窗口：按新请求处理（不算重复）。"""
    calls = _counting_executor(monkeypatch)
    r1 = modeling.modeling_run("fitting", "C:/lib", "Dup_8", "1.0.0", 29, 62, _CFG)
    task = modeling._modeling_tasks[r1["task_id"]]
    task["status"] = "SUCCEEDED"
    task["success"] = True
    task["finished_at"] = time.time()
    task["created_at"] = time.time() - (modeling._DEDUPE_WINDOW_SECONDS + 1)
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_8", "1.0.0", 29, 62, _CFG)
    assert r2["deduplicated"] is False and r2["task_id"] != r1["task_id"] and len(calls) == 2


def test_run_different_payload_is_not_deduped(monkeypatch):
    calls = _counting_executor(monkeypatch)
    modeling.modeling_run("fitting", "C:/lib", "Dup_5", "1.0.0", 29, 62, _CFG)
    r2 = modeling.modeling_run("fitting", "C:/lib", "Dup_6", "1.0.0", 29, 62, _CFG)
    assert r2["deduplicated"] is False and len(calls) == 2


# ---------------------------------------------------------------------------
# 取消
# ---------------------------------------------------------------------------

def test_cancel_unknown_task_is_not_found():
    assert modeling.modeling_cancel("nope")["error_code"] == "TASK_NOT_FOUND"


def test_cancel_finished_task_is_rejected():
    _new_task(status="SUCCEEDED", finished_at=1.0, success=True)
    r = modeling.modeling_cancel("t-test")
    assert r["error_code"] == "TASK_ALREADY_FINISHED"


def test_cancel_uses_run_client_uuid(monkeypatch):
    """关键回归：cancel 必须带 run 那个 client_uuid，换新 uuid 会静默失效。"""
    _new_task(client_uuid="client-run-42")
    monkeypatch.setattr(modeling, "_CANCEL_CONFIRM_SECONDS", 0.0)
    seen = {}

    def fake_cancel(client_uuid, job_id, timeout=15.0):
        seen["client_uuid"] = client_uuid
        seen["job_id"] = job_id
        return {"ok": True, "message": "取消成功", "state": "ok"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake_cancel)
    r = modeling.modeling_cancel("t-test")
    assert seen == {"client_uuid": "client-run-42", "job_id": "t-test"}
    assert r["success"] is True
    assert r["status"] == "CANCEL_REQUESTED"
    assert modeling._modeling_tasks["t-test"]["cancel_requested_at"] > 0


def test_cancel_confirms_cancelled(monkeypatch):
    """取消提交后 run 的终态事件把任务翻成 CANCELLED —— cancel 要直接回报已取消。"""
    import time as _time
    task = _new_task()
    monkeypatch.setattr(modeling, "_CANCEL_CONFIRM_SECONDS", 1.0)

    def fake_cancel(client_uuid, job_id, timeout=15.0):
        task["status"] = "CANCELLED"
        task["success"] = False
        task["message"] = "modeling cancelled"
        task["finished_at"] = _time.time()
        return {"ok": True, "message": "cancel accepted"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake_cancel)
    r = modeling.modeling_cancel("t-test")
    assert r["success"] is True
    assert r["completed"] is True
    assert r["status"] == "CANCELLED"
    assert r["deduplicated"] is False          # 统一契约：每个返回路径都带该键


def test_cancel_always_reports_deduplicated(monkeypatch):
    """契约：cancel 的每条成功返回都要带 deduplicated（agent 靠它区分真下发/防抖）。"""
    # ① 已 CANCELLED
    _new_task(status="CANCELLED", finished_at=1.0, success=False)
    assert "deduplicated" in modeling.modeling_cancel("t-test")
    # ② 取消在途（窗口内）
    modeling._modeling_tasks.clear()
    _new_task(cancel_requested_at=time.time() - 2)
    assert "deduplicated" in modeling.modeling_cancel("t-test")
    # ③ 真下发但 5s 内没终态
    modeling._modeling_tasks.clear()
    _new_task(status="RUNNING")
    monkeypatch.setattr(modeling, "_cancel_via_grpc", lambda *a, **k: {"ok": True, "message": "accepted"})
    monkeypatch.setattr(modeling, "_CANCEL_CONFIRM_SECONDS", 0.0)
    assert "deduplicated" in modeling.modeling_cancel("t-test")
    # ④ 真下发且确认到 CANCELLED
    modeling._modeling_tasks.clear()
    task = _new_task(status="RUNNING")

    def fake(cu, job, timeout=15.0):
        task["status"] = "CANCELLED"
        task["success"] = False
        task["finished_at"] = time.time()
        return {"ok": True, "message": "accepted"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake)
    monkeypatch.setattr(modeling, "_CANCEL_CONFIRM_SECONDS", 1.0)
    r = modeling.modeling_cancel("t-test")
    assert r["status"] == "CANCELLED" and r["deduplicated"] is False


def test_cancel_too_late(monkeypatch):
    """取消晚了一步（任务已自行结束）要明确报 too_late，不能回"已提交"。"""
    import time as _time
    task = _new_task()
    monkeypatch.setattr(modeling, "_CANCEL_CONFIRM_SECONDS", 1.0)

    def fake_cancel(client_uuid, job_id, timeout=15.0):
        task["status"] = "SUCCEEDED"
        task["success"] = True
        task["finished_at"] = _time.time()
        return {"ok": True, "message": "cancel accepted"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake_cancel)
    r = modeling.modeling_cancel("t-test")
    assert r["error_code"] == "MODELING_CANCEL_TOO_LATE"


def test_cancel_is_idempotent_when_already_cancelled(monkeypatch):
    """重复取消：已 CANCELLED 直接回同一终态，不再下发第二次。"""
    _new_task(status="CANCELLED", finished_at=1.0, success=False)

    def boom(*a, **k):
        raise AssertionError("已取消的任务不该再下发 cancel")

    monkeypatch.setattr(modeling, "_cancel_via_grpc", boom)
    r = modeling.modeling_cancel("t-test")
    assert r["success"] is True and r["completed"] is True
    assert r["status"] == "CANCELLED" and r["deduplicated"] is True


def test_cancel_in_flight_is_not_resent_within_window(monkeypatch):
    """30s 窗口内重复取消 → 不重复下发，回 CANCEL_REQUESTED + deduplicated。"""
    _new_task(cancel_requested_at=time.time() - 2)

    def boom(*a, **k):
        raise AssertionError("窗口内重复取消不该再下发")

    monkeypatch.setattr(modeling, "_cancel_via_grpc", boom)
    r = modeling.modeling_cancel("t-test")
    assert r["success"] is True and r["completed"] is False
    assert r["status"] == "CANCEL_REQUESTED" and r["deduplicated"] is True


def test_cancel_resent_after_window(monkeypatch):
    """超过窗口还没终态（比如上次取消丢了）→ 允许再下发一次。"""
    _new_task(cancel_requested_at=time.time() - (modeling._DEDUPE_WINDOW_SECONDS + 5))
    called = {}

    def fake(cu, job, timeout=15.0):
        called["yes"] = True
        return {"ok": True, "message": "cancel accepted"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake)
    modeling._CANCEL_CONFIRM_SECONDS = 0.0
    r = modeling.modeling_cancel("t-test")
    assert called.get("yes") is True
    assert r.get("deduplicated") is False


def test_cancel_failure_is_reported(monkeypatch):
    _new_task()
    monkeypatch.setattr(modeling, "_cancel_via_grpc", lambda *a, **k: {
        "ok": False, "code": "EDI_FAILED", "message": "modeling job not found"})
    r = modeling.modeling_cancel("t-test")
    assert r["error_code"] == "MODELING_CANCEL_FAILED"
    assert "not found" in r["message"]


# ---------------------------------------------------------------------------
# list_modeling_tasks
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 并发（竞态回归）
# ---------------------------------------------------------------------------

def test_remember_job_is_thread_safe(monkeypatch):
    """落盘索引的读-改-写要串行：并发提交不能互相覆盖（曾实测 300 次丢 298 次）。"""
    orig_save = modeling._save_job_index

    def slow_save(index):
        time.sleep(0.005)          # 放大读-改-写窗口
        orig_save(index)

    monkeypatch.setattr(modeling, "_save_job_index", slow_save)
    threads = [threading.Thread(target=modeling._remember_job, args=("t%d" % i, "cu%d" % i))
               for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    index = modeling._load_job_index()
    assert len(index) == 12, sorted(index)
    assert all(index["t%d" % i]["client_uuid"] == "cu%d" % i for i in range(12))


def test_cancel_concurrent_sends_once(monkeypatch):
    """并发 cancel 只下发一次（检查与占位在同一把锁里）。"""
    _new_task(status="RUNNING")
    sent = []

    def fake(cu, job, timeout=15.0):
        sent.append(job)
        time.sleep(0.2)            # 模拟网络往返，放大检查-行动窗口
        return {"ok": True, "message": "cancel accepted"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake)
    modeling._CANCEL_CONFIRM_SECONDS = 0.0
    threads = [threading.Thread(target=modeling.modeling_cancel, args=("t-test",)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(sent) == 1, sent


def test_cancel_failure_rolls_back_placeholder(monkeypatch):
    """下发失败要回滚占位，否则 30s 内的重试会被误判成"已在途"而不真发。"""
    _new_task(status="RUNNING")
    calls = []
    state = {"fail": True}

    def fake(cu, job, timeout=15.0):
        calls.append(job)
        if state["fail"]:
            return {"ok": False, "code": "GRPC_UNAVAILABLE", "message": "channel down"}
        return {"ok": True, "message": "cancel accepted"}

    monkeypatch.setattr(modeling, "_cancel_via_grpc", fake)
    modeling._CANCEL_CONFIRM_SECONDS = 0.0
    r1 = modeling.modeling_cancel("t-test")
    assert r1["error_code"] == "MODELING_CANCEL_FAILED"
    assert modeling._modeling_tasks["t-test"].get("cancel_requested_at") is None
    state["fail"] = False
    r2 = modeling.modeling_cancel("t-test")
    assert len(calls) == 2, calls
    assert r2.get("deduplicated") is False


def test_list_tasks_filters_and_sorts():
    import time as _time
    _new_task("a", status="RUNNING", created_at=2.0, progress=40)
    _new_task("b", status="FAILED", created_at=3.0, error="boom",
              finished_at=_time.time())
    r = modeling.modeling_list_tasks()
    assert r["total"] == 2
    assert [t["task_id"] for t in r["tasks"]] == ["b", "a"]
    only_failed = modeling.modeling_list_tasks(status="failed")
    assert only_failed["total"] == 1
    assert only_failed["tasks"][0]["task_id"] == "b"
    assert modeling.modeling_list_tasks(status="NOPE")["error_code"] == "INVALID_STATUS"
