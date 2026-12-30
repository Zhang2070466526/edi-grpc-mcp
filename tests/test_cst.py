"""测试 CST 工具层 —— 作业调度（子进程协议）、工具信封、查询结构。

不依赖本机 CST：子进程与执行器都打桩，只验证协议与信封。
执行器本身的纯函数/3.6 语法守在 tests/test_cst_worker.py。
"""
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

# ── 查询工具返回结构（mock cst_runner.snapshot） ──

def _snap(**overrides):
    snap = {"status": "RUNNING", "message": "等待执行", "error": None,
            "started_at": 1.0, "finished_at": None, "result": None}
    snap.update(overrides)
    return snap


class TestClassifyCstError:
    """CST 原始报错 → 可操作错误码（求解/导出同一套底层，两种场景都会出现）。"""

    @pytest.mark.parametrize("text,code", [
        ("RuntimeError: File version mismatch: CST file was generated with version 2022.0",
         "CST_VERSION_MISMATCH"),
        ("Incomplete S-matrix: missing [(1, 2), (2, 2)]", "S_MATRIX_INCOMPLETE"),
        ("Model has no results: solve it first", "CST_SOLVE_REQUIRED"),
        (r"No S-Parameter results found: ['1D Results\\S-Parameters']", "NO_S_PARAMETER_RESULTS"),
        ("No valid S-Parameter items parsed: []", "NO_S_PARAMETER_RESULTS"),
        ("CST 作业停滞：300 秒内工程目录零写入且 CPU 未增长（op=solve）", "CST_JOB_STALLED"),
        ("run_solver returned False", None),
        (None, None),
    ])
    def test_classify(self, text, code):
        from servers.cst.cst_api import classify_cst_error
        assert classify_cst_error(text) == code

    def test_query_task_maps_failure_code_and_hint(self):
        from servers.cst import cst_api
        snap = _snap(status="FAILED", finished_at=2.0,
                     error="Incomplete S-matrix: missing [(1, 2)]")
        r = cst_api.query_task(
            "t1", snap, not_found_msg="x", running_msg="y",
            success_key="snp_path", success_msg="ok",
            fail_code="CST_EXPORT_FAILED", fail_msg="导出失败",
        )
        assert r["error_code"] == "S_MATRIX_INCOMPLETE", r
        assert "Excite" in r["hint"] or "激励" in r["hint"], r
        assert r["status"] == "FAILED" and r["retryable"] is False, r

    def test_query_task_keeps_generic_code_when_unknown(self):
        from servers.cst import cst_api
        snap = _snap(status="FAILED", finished_at=2.0, error="something else broke")
        r = cst_api.query_task(
            "t1", snap, not_found_msg="x", running_msg="y",
            success_key="snp_path", success_msg="ok",
            fail_code="CST_EXPORT_FAILED", fail_msg="导出失败",
        )
        assert r["error_code"] == "CST_EXPORT_FAILED", r


def test_open_project_docstring_states_inplace_side_effect():
    """可写的非归档 .cst 会被原地解包并改写 —— docstring 必须写明（实测踩过：以为只读）。"""
    from servers.cst import model
    doc = model.cst_open_project.__doc__ or ""
    assert "原地解包" in doc, doc
    assert ".bak1" in doc, doc
    assert "只读" in doc, doc


class TestSolveQuery:
    def test_running(self):
        from servers.cst import simulate
        with patch.object(simulate.cst_runner, "snapshot", return_value=_snap()):
            r = simulate.cst_solve_query("t1")
        assert r["success"] is True
        assert r["completed"] is False
        assert r["message"] == "求解进行中"

    def test_succeeded(self):
        from servers.cst import simulate
        snap = _snap(status="SUCCEEDED", finished_at=2.0, result="C:/x.cst")
        with patch.object(simulate.cst_runner, "snapshot", return_value=snap):
            r = simulate.cst_solve_query("t1")
        assert r["completed"] is True
        assert r["model_path"] == "C:/x.cst"

    def test_failed(self):
        from servers.cst import simulate
        snap = _snap(status="FAILED", finished_at=2.0, error="run_solver returned False")
        with patch.object(simulate.cst_runner, "snapshot", return_value=snap):
            r = simulate.cst_solve_query("t1")
        assert r["success"] is False
        assert r["error_code"] == "CST_SOLVE_FAILED"
        assert r["status"] == "FAILED"

    def test_not_found(self):
        from servers.cst import simulate
        with patch.object(simulate.cst_runner, "snapshot", return_value=None):
            r = simulate.cst_solve_query("t1")
        assert r["success"] is False
        assert r["error_code"] == "TASK_NOT_FOUND"
        assert r["status"] == "UNKNOWN"


class TestExportFarfieldQuery:
    def test_running(self):
        from servers.cst import result_export
        with patch.object(result_export.cst_runner, "snapshot", return_value=_snap()):
            r = result_export.cst_export_farfield_query("t1")
        assert r["completed"] is False
        assert r["message"] == "导出进行中"

    def test_succeeded(self):
        from servers.cst import result_export
        snap = _snap(status="SUCCEEDED", finished_at=2.0, result=["C:/f1.txt"])
        with patch.object(result_export.cst_runner, "snapshot", return_value=snap):
            r = result_export.cst_export_farfield_query("t1")
        assert r["completed"] is True
        assert r["farfield_txts"] == ["C:/f1.txt"]

    def test_failed(self):
        from servers.cst import result_export
        snap = _snap(status="FAILED", finished_at=2.0, error="execute_vba_code returned False")
        with patch.object(result_export.cst_runner, "snapshot", return_value=snap):
            r = result_export.cst_export_farfield_query("t1")
        assert r["success"] is False
        assert r["error_code"] == "CST_EXPORT_FARFIELD_FAILED"
        assert r["status"] == "FAILED"

    def test_not_found(self):
        from servers.cst import result_export
        with patch.object(result_export.cst_runner, "snapshot", return_value=None):
            r = result_export.cst_export_farfield_query("t1")
        assert r["error_code"] == "TASK_NOT_FOUND"
        assert r["status"] == "UNKNOWN"

    def test_nonempty_result_keeps_original_message(self):
        from servers.cst import result_export
        snap = _snap(status="SUCCEEDED", finished_at=2.0, result=["C:/f.txt"])
        with patch.object(result_export.cst_runner, "snapshot", return_value=snap):
            r = result_export.cst_export_farfield_query("t1")
        assert r["message"] == "远场方向图已导出"

    def test_running_message_untouched(self):
        from servers.cst import result_export
        with patch.object(result_export.cst_runner, "snapshot", return_value=_snap()):
            r = result_export.cst_export_farfield_query("t1")
        assert r["message"] == "导出进行中"

    def test_empty_after_solve_says_solved_but_cannot_export(self):
        """本次先求解、解完仍没有远场 ⇒ 必须如实说「求解后不能导出」，不能只给空列表。"""
        from servers.cst import result_export
        snap = _snap(status="SUCCEEDED", finished_at=2.0,
                     result={"farfield_txts": [], "solved_now": True,
                             "solve_seconds": 197.5, "note": ""})
        with patch.object(result_export.cst_runner, "snapshot", return_value=snap):
            r = result_export.cst_export_farfield_query("t1")
        assert r["farfield_txts"] == []
        assert r["solved_now"] is True
        assert r["solve_seconds"] == 197.5
        assert r["need_farfield_monitor"] is True
        assert "已先求解" in r["message"] and "不能导出远场方向图" in r["message"]

    def test_empty_without_solve_says_export_produced_nothing(self):
        """solved_now=False = 结果树已有远场、才跳过求解；空导出不该归因于「没配监视器」。"""
        from servers.cst import result_export
        snap = _snap(status="SUCCEEDED", finished_at=2.0,
                     result={"farfield_txts": [], "solved_now": False,
                             "solve_seconds": 0.0, "note": ""})
        with patch.object(result_export.cst_runner, "snapshot", return_value=snap):
            r = result_export.cst_export_farfield_query("t1")
        assert "need_farfield_monitor" not in r   # 不是没配监视器：是已有远场但没导出文件
        assert "本次未触发求解" in r["message"]
        assert "未产生新文件" in r["message"]

    def test_files_after_solve_report_solve_time(self):
        from servers.cst import result_export
        snap = _snap(status="SUCCEEDED", finished_at=2.0,
                     result={"farfield_txts": ["C:/f1.txt"], "solved_now": True,
                             "solve_seconds": 12.3, "note": ""})
        with patch.object(result_export.cst_runner, "snapshot", return_value=snap):
            r = result_export.cst_export_farfield_query("t1")
        assert r["farfield_txts"] == ["C:/f1.txt"]
        assert r["solved_now"] is True
        assert "已先求解" in r["message"] and "1 个文件" in r["message"]


# ── CST 解释器定位 ──

class TestCstPythonPath:
    def test_env_override_wins(self, tmp_path, monkeypatch):
        from servers.cst import cst_api
        fake = tmp_path / "python.exe"
        fake.write_text("x")
        monkeypatch.setenv("CST_PYTHON_PATH", str(fake))
        assert cst_api.cst_python_path() == str(fake)

    def test_env_override_missing_file_raises(self, tmp_path, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", str(tmp_path / "nope.exe"))
        with pytest.raises(RuntimeError) as exc:
            cst_api.cst_python_path()
        assert "CST_PYTHON_PATH" in str(exc.value)

    def test_registry_fallback(self, tmp_path, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.delenv("CST_PYTHON_PATH", raising=False)
        py = tmp_path / "python" / "python.exe"
        py.parent.mkdir(parents=True)
        py.write_text("x")
        monkeypatch.setattr(cst_api, "_cst_install_dir", lambda: str(tmp_path))
        assert cst_api.cst_python_path() == str(py)

    def test_registry_fallback_missing_raises(self, tmp_path, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.delenv("CST_PYTHON_PATH", raising=False)
        monkeypatch.setattr(cst_api, "_cst_install_dir", lambda: str(tmp_path))
        with pytest.raises(RuntimeError) as exc:
            cst_api.cst_python_path()
        assert "CST_PYTHON_PATH" in str(exc.value)


# ── 子进程作业协议 ──

def _fake_popen(write_result=None, returncode=0, out=b"", err=b"", inspect=None, timeout_expires=False):
    """构造 subprocess.Popen 替身，对齐实现契约：

    输出走**文件对象**（不是 PIPE）、父进程用 `wait(timeout)` 等待 —— 替身据此在
    `wait()` 里把 out/err 写进传入的文件句柄、并按作业文件生成结果文件。
    """
    class _Proc:
        def __init__(self, cmd, stdout=None, stderr=None, **kwargs):
            self.returncode = returncode
            self.pid = 4321
            self._cmd = cmd
            self._stdout = stdout
            self._stderr = stderr
            if inspect is not None:
                inspect["cmd"] = cmd
                inspect["stdout"] = stdout
                inspect["stderr"] = stderr
                inspect["popen_kwargs"] = kwargs

        def wait(self, timeout=None):
            if inspect is not None:
                inspect["timeout"] = timeout
            if timeout_expires:
                raise subprocess.TimeoutExpired(self._cmd, timeout or 1)
            for fh, data in ((self._stdout, out), (self._stderr, err)):
                if hasattr(fh, "write") and data:
                    fh.write(data)
            if write_result is not None:
                job = json.loads(Path(self._cmd[self._cmd.index("--job") + 1]).read_text(encoding="utf-8"))
                if inspect is not None:
                    inspect["job"] = job
                Path(job["result_path"]).write_text(json.dumps(write_result), encoding="utf-8")
            return self.returncode

        def poll(self):
            return None  # 视为仍在运行：kill_process_tree 走 taskkill 分支

        def kill(self):
            pass

    def fake_popen(cmd, **kwargs):
        return _Proc(cmd, **kwargs)

    return fake_popen


class TestRunCstJob:
    def test_success_returns_result_field(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)  # 任意存在的文件当解释器
        info = {}
        monkeypatch.setattr(cst_api.subprocess, "Popen",
                            _fake_popen({"success": True, "op": "solve", "result": "C:/x.cst"}, inspect=info))
        assert cst_api.run_cst_job("solve", model_path="C:/x.cst") == "C:/x.cst"
        # 作业参数应原样落到 job.json，并带上 op 与 result_path
        assert info["job"]["op"] == "solve"
        assert info["job"]["model_path"] == "C:/x.cst"
        assert info["job"]["result_path"].endswith("result.json")
        # 命令行 = [python, cst_worker.py, --job, <path>]
        assert info["cmd"][1].endswith("cst_worker.py")
        assert info["cmd"][2] == "--job"
        # 等待改成小步轮询（为了在等待期间做停滞检测）：单次 wait 不再传总超时
        assert info["timeout"] <= cst_api._STALL_POLL_SECONDS, info["timeout"]

    def test_failure_payload_raises_with_reason(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        monkeypatch.setattr(cst_api.subprocess, "Popen", _fake_popen({
            "success": False, "op": "solve", "error": "run_solver returned False",
            "traceback": "Traceback (most recent call last):\n  ...",
        }))
        with pytest.raises(RuntimeError) as exc:
            cst_api.run_cst_job("solve", model_path="C:/x.cst")
        assert "run_solver returned False" in str(exc.value)
        assert "Traceback" in str(exc.value)

    def test_no_result_file_uses_process_output(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        monkeypatch.setattr(cst_api.subprocess, "Popen",
                            _fake_popen(None, returncode=1, err=b"ImportError: cst gate"))
        with pytest.raises(RuntimeError) as exc:
            cst_api.run_cst_job("solve", model_path="C:/x.cst")
        assert "未产出结果" in str(exc.value)
        assert "ImportError" in str(exc.value)

    def test_output_goes_to_files_not_pipes(self, monkeypatch):
        """回归 F3：输出必须走临时文件。PIPE 会被 CST 子进程继承 ⇒ 取消后队列卡死。"""
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        info = {}
        monkeypatch.setattr(cst_api.subprocess, "Popen",
                            _fake_popen({"success": True, "op": "solve", "result": "r"}, inspect=info))
        assert cst_api.run_cst_job("solve", model_path="C:/x.cst") == "r"
        assert info["stdout"] is not subprocess.PIPE
        assert info["stderr"] is not subprocess.PIPE
        assert hasattr(info["stdout"], "write") and hasattr(info["stderr"], "write")
        assert info["popen_kwargs"].get("creationflags") == (
            cst_api._CREATE_NEW_PROCESS_GROUP | cst_api._CREATE_NO_WINDOW)

    def test_timeout_kills_process_tree(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        killed = []
        monkeypatch.setattr(cst_api, "kill_process_tree", lambda p: killed.append(p))
        monkeypatch.setattr(cst_api.subprocess, "Popen", _fake_popen(timeout_expires=True))
        with pytest.raises(RuntimeError) as exc:
            cst_api.run_cst_job("solve", model_path="C:/x.cst", timeout=30)
        assert "超时" in str(exc.value)
        assert len(killed) == 1  # 超时必须走「杀整棵树」，而不是只 kill worker

    def test_stalled_solve_reported_instead_of_waiting_forever(self, monkeypatch):
        """卡在 CST 模态框：工程零写入 + CPU 不涨 ⇒ 报停滞并杀进程树，不干等满 timeout。

        实测形态：demo_horn_24GHz 弹 Frequency Range Settings（Min/Max=0），
        cst_solve_query 连续 610 s 全是 RUNNING，工程目录 6 分钟零写入。
        """
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        killed = []
        monkeypatch.setattr(cst_api, "kill_process_tree", lambda p: killed.append(p))
        monkeypatch.setattr(cst_api, "_STALL_QUIET_SECONDS", 0.3)
        monkeypatch.setattr(cst_api, "_STALL_POLL_SECONDS", 0.05)
        monkeypatch.setattr(cst_api, "_progress_signature", lambda p: (123.0, 5))
        monkeypatch.setattr(cst_api, "_proc_cpu_seconds", lambda pid: 1.0)
        monkeypatch.setattr(cst_api.subprocess, "Popen", _fake_popen(timeout_expires=True))
        with pytest.raises(RuntimeError) as exc:
            cst_api.run_cst_job("solve", model_path="C:/x.cst", timeout=30)
        assert "停滞" in str(exc.value), exc.value
        assert "模态框" in str(exc.value), exc.value
        assert cst_api.classify_cst_error(str(exc.value)) == "CST_JOB_STALLED"
        assert killed, "停滞也要杀进程树，否则 CST 会话/许可留在那儿"

    def test_progress_keeps_watch_alive(self, monkeypatch):
        """有进展（文件在写）时不能误判停滞 —— 宁可超时也不能打断正常求解。"""
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        monkeypatch.setattr(cst_api, "kill_process_tree", lambda p: None)
        monkeypatch.setattr(cst_api, "_STALL_QUIET_SECONDS", 0.2)
        monkeypatch.setattr(cst_api, "_STALL_POLL_SECONDS", 0.05)
        ticks = {"n": 0}

        def _sig(path):
            ticks["n"] += 1
            return (float(ticks["n"]), 5)

        monkeypatch.setattr(cst_api, "_progress_signature", _sig)
        monkeypatch.setattr(cst_api, "_proc_cpu_seconds", lambda pid: 1.0)
        monkeypatch.setattr(cst_api.subprocess, "Popen", _fake_popen(timeout_expires=True))
        with pytest.raises(RuntimeError) as exc:
            cst_api.run_cst_job("solve", model_path="C:/x.cst", timeout=0.4)
        assert "超时" in str(exc.value), exc.value
        assert "停滞" not in str(exc.value), exc.value

    def test_kill_process_tree_calls_taskkill_with_tree_flag(self, monkeypatch):
        from servers.cst import cst_api
        calls = []

        class _Proc:
            pid = 4321
            def poll(self):
                return None
            def wait(self, timeout=None):
                return 0
            def kill(self):
                calls.append("kill")

        monkeypatch.setattr(cst_api.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
        cst_api.kill_process_tree(_Proc())
        assert calls[0][:3] == ["taskkill", "/T", "/F"]
        assert "4321" in calls[0]

    def test_kill_process_tree_noop_when_already_exited(self, monkeypatch):
        from servers.cst import cst_api
        calls = []

        class _Proc:
            pid = 4321
            def poll(self):
                return 0

        monkeypatch.setattr(cst_api.subprocess, "run", lambda cmd, **kw: calls.append(cmd))
        cst_api.kill_process_tree(_Proc())
        assert calls == []

    def test_cancel_active_false_without_running_job(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setattr(cst_api, "_active_proc", None)
        assert cst_api.cst_cancel_active() is False

    def test_temp_job_dir_is_removed(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", __file__)
        info = {}
        monkeypatch.setattr(cst_api.subprocess, "Popen",
                            _fake_popen({"success": True, "op": "solve", "result": "r"}, inspect=info))
        cst_api.run_cst_job("solve", model_path="C:/x.cst")
        job_dir = str(Path(info["job"]["result_path"]).parent)
        assert not Path(job_dir).exists()

    def test_missing_python_raises_before_spawn(self, monkeypatch):
        from servers.cst import cst_api
        monkeypatch.setenv("CST_PYTHON_PATH", "C:/definitely/not/here/python.exe")
        called = []
        monkeypatch.setattr(cst_api.subprocess, "run", lambda *a, **k: called.append(a))
        with pytest.raises(RuntimeError):
            cst_api.run_cst_job("solve", model_path="C:/x.cst")
        assert called == []


# ── 工具层 -> 作业调度 ──

class TestJobDispatch:
    def test_simulator_solve_dispatches_solve_op(self):
        from servers.cst import simulate
        with patch.object(simulate, "run_cst_job", return_value="C:/writable.cst") as job:
            assert simulate.CstSimulator().solve("C:/x.cst") == "C:/writable.cst"
        job.assert_called_once_with("solve", model_path="C:/x.cst")

    def test_solve_async_returns_task_id(self, tmp_path):
        from servers.cst import simulate
        model = tmp_path / "m.cst"
        model.write_text("x")
        with patch.object(simulate._simulator, "submit_solve", return_value="cst123"):
            r = simulate.cst_solve_async(str(model))
        assert r["success"] is True
        assert r["task_id"] == "cst123"
        assert r["status"] == "QUEUED"

    def test_solve_async_queue_full(self, tmp_path):
        from servers.cst import simulate
        model = tmp_path / "m.cst"
        model.write_text("x")
        with patch.object(simulate._simulator, "submit_solve", return_value=None):
            r = simulate.cst_solve_async(str(model))
        assert r["success"] is False
        assert r["error_code"] == "CST_QUEUE_FULL"

    def test_solve_async_rejects_missing_file(self, tmp_path):
        from servers.cst import simulate
        r = simulate.cst_solve_async(str(tmp_path / "nope.cst"))
        assert r["success"] is False

    def test_export_snp_dispatches_with_abspath(self):
        from servers.cst import result_export
        with patch.object(result_export, "run_cst_job", return_value="C:/out/m.s2p") as job:
            path = result_export.CstResultExporter().export_snp("C:/x.cst", "C:/out", 2)
        assert path == "C:/out/m.s2p"
        kwargs = job.call_args[1]
        assert job.call_args[0][0] == "export_snp"
        assert kwargs["output_dir"] == "C:/out"
        assert kwargs["port_count"] == 2
        assert kwargs["model_path"].lower().endswith("x.cst")

    def test_export_farfield_dispatches(self):
        from servers.cst import result_export
        with patch.object(result_export, "run_cst_job", return_value=["C:/out/f.txt"]) as job:
            out = result_export.CstResultExporter().export_farfield("C:/x.cst", "C:/out")
        assert out == ["C:/out/f.txt"]
        assert job.call_args[0][0] == "export_farfield"

    def test_export_snp_tool_wraps_failure(self, tmp_path):
        from servers.cst import result_export
        model = tmp_path / "m.cst"
        model.write_text("x")
        with patch.object(result_export._result_exporter, "export_snp",
                          side_effect=RuntimeError("No S-Parameter results found")):
            r = result_export.cst_export_snp(str(model))
        assert r["success"] is False
        # 报错文本命中分档规则 → 具体错误码 + 可操作 hint（不再一律 CST_EXPORT_FAILED）
        assert r["error_code"] == "NO_S_PARAMETER_RESULTS", r
        assert "先 cst_solve_async" in r["hint"], r
        assert "No S-Parameter" in r["message"]

    def test_export_snp_tool_success(self, tmp_path):
        from servers.cst import result_export
        model = tmp_path / "m.cst"
        model.write_text("x")
        with patch.object(result_export._result_exporter, "export_snp", return_value="C:/o/m.s2p"):
            r = result_export.cst_export_snp(str(model))
        assert r["success"] is True
        assert r["snp_path"] == "C:/o/m.s2p"

    def test_export_farfield_defaults_output_dir_to_result_dir(self, tmp_path):
        """output_dir 留空时落到默认产物目录（不再模型同级）。"""
        from servers.cst import result_export
        model = tmp_path / "m.cst"
        model.write_text("x")
        with patch.object(result_export.cst_runner, "submit", return_value="t1") as submit:
            r = result_export.cst_export_farfield(str(model))
        assert r["success"] is True
        out = submit.call_args[0][2]
        assert "cst_export_farfield_" in out and out != str(tmp_path)

    def test_export_farfield_queue_full(self, tmp_path):
        from servers.cst import result_export
        model = tmp_path / "m.cst"
        model.write_text("x")
        with patch.object(result_export.cst_runner, "submit", return_value=None):
            r = result_export.cst_export_farfield(str(model))
        assert r["error_code"] == "CST_QUEUE_FULL"

class TestParseFarfield:
    """远场绘图纯函数：切面参数解析 + 远场 txt 容错解析（不依赖 CST）。"""

    def test_parse_cut(self):
        from servers.cst import plot
        assert plot._parse_cut("phi=0") == ("phi", 0.0)
        assert plot._parse_cut(" theta = -90 ") == ("theta", -90.0)

    def test_parse_cut_rejects_bad(self):
        from servers.cst import plot
        with pytest.raises(ValueError):
            plot._parse_cut("nonsense")
        with pytest.raises(ValueError):
            plot._parse_cut("phi=1.2.3")  # 多小数点不合法

    def test_parse_farfield_real_cst_header_with_units_inside_tokens(self):
        """回归 F2：CST 真表头把单位塞在列名 token 里（`Abs(Gain)[dBi   ]`）并产生孤立 `]`。

        旧实现按「整 token 是 [xx]」跳过单位 ⇒ 列名被数成 14 个，而数据行只有 8 列
        ⇒ 门槛恒假、每行都被丢掉、报「未解析到数据行」—— 本工具曾在 cst_export_farfield
        自己产出的文件上 100% 失败（2026-09-28 实测）。
        """
        from servers.cst import plot
        text = (
            "Theta [deg.]  Phi   [deg.]  Abs(Gain)[dBi   ]   Abs(Theta)[dBi   ]  "
            "Phase(Theta)[deg.]  Abs(Phi  )[dBi   ]  Phase(Phi  )[deg.]  Ax.Ratio[dB    ]\n"
            + "-" * 150 + "\n"
            "-180.000         -90.000           -3.932e+00          -5.231e+00             287.253"
            "          -9.805e+00             107.253           4.000e+01\n"
            "-165.000         -90.000           -1.473e+01          -1.535e+01              56.593"
            "         -2.346e+01             301.817           9.209e+00\n"
            "   0.000         -90.000            1.447e+01           1.317e+01             260.467"
            "          8.601e+00             260.467           4.000e+01\n"
        )
        parsed = plot._parse_farfield(text)
        assert (parsed["theta_col"], parsed["phi_col"], parsed["gain_col"]) == (0, 1, 2)
        assert len(parsed["rows"]) == 3          # 分隔线不算数据行
        assert parsed["rows"][2][parsed["gain_col"]] == pytest.approx(14.47)

    def test_parse_farfield_columns(self):
        from servers.cst import plot
        text = (
            "Theta [deg.]  Phi [deg.]  Abs(Gain) [dBi]  Phase [deg.]  Ax.Ratio [dB]\n"
            "0.0  0.0  10.0  0.0  0.0\n"
            "1.0  0.0  9.5  10.0  0.1\n"
        )
        parsed = plot._parse_farfield(text)
        assert parsed["theta_col"] == 0
        assert parsed["phi_col"] == 1
        assert parsed["gain_col"] == 2
        assert len(parsed["rows"]) == 2

    def test_parse_farfield_reorders_columns(self):
        from servers.cst import plot
        text = (
            "Phi [deg.]  Abs(Gain) [dBi]  Theta [deg.]\n"
            "0.0  10.0  0.0\n"
            "90.0  5.0  0.0\n"
        )
        parsed = plot._parse_farfield(text)
        assert parsed["phi_col"] == 0
        assert parsed["gain_col"] == 1
        assert parsed["theta_col"] == 2

    def test_parse_farfield_missing_header(self):
        from servers.cst import plot
        with pytest.raises(ValueError):
            plot._parse_farfield("no header here\n1 2 3\n")

    def test_parse_farfield_rejects_multi_section(self):
        from servers.cst import plot
        text = (
            "Theta [deg.]  Phi [deg.]  Abs(Gain) [dBi]\n"
            "0.0  0.0  10.0\n"
            "Theta [deg.]  Phi [deg.]  Abs(Gain) [dBi]\n"  # 第二个频段表头
            "0.0  0.0  11.0\n"
        )
        with pytest.raises(ValueError) as exc:
            plot._parse_farfield(text)
        assert "多个频点" in str(exc.value)


def _raise_queue_busy(*args, **kwargs):
    from servers.tasks.task_runner import QueueBusyError
    raise QueueBusyError("queue busy")


class TestCstBusyGuard:
    """GW-1：CST 忙时同步入口立即回 CST_BUSY（不排队等到客户端超时、不留幽灵任务）。"""

    @staticmethod
    def _model_path(tmp_path):
        p = tmp_path / "m.cst"
        p.write_text("x", encoding="utf-8")
        return str(p)

    def test_model_info_returns_cst_busy(self, tmp_path, monkeypatch):
        from servers.cst import model
        monkeypatch.setattr(model.cst_runner, "run_sync", _raise_queue_busy)
        r = model.cst_get_model_info(self._model_path(tmp_path))
        assert r["success"] is False
        assert r["error_code"] == "CST_BUSY"
        assert r["retryable"] is True

    def test_list_results_returns_cst_busy(self, tmp_path, monkeypatch):
        from servers.cst import model
        monkeypatch.setattr(model.cst_runner, "run_sync", _raise_queue_busy)
        r = model.cst_list_results(self._model_path(tmp_path))
        assert r["error_code"] == "CST_BUSY"

    def test_open_project_returns_cst_busy(self, tmp_path, monkeypatch):
        from servers.cst import model
        monkeypatch.setattr(model.cst_runner, "run_sync", _raise_queue_busy)
        r = model.cst_open_project(self._model_path(tmp_path))
        assert r["error_code"] == "CST_BUSY"

    def test_export_snp_returns_cst_busy(self, tmp_path, monkeypatch):
        from servers.cst import result_export
        monkeypatch.setattr(result_export.cst_runner, "run_sync", _raise_queue_busy)
        r = result_export.cst_export_snp(self._model_path(tmp_path))
        assert r["error_code"] == "CST_BUSY"

    def test_real_busy_queue_returns_cst_busy(self, tmp_path):
        """不用 mock：往真实 cst_runner 里放一个占位任务，读类工具必须**立即**回 CST_BUSY。

        这就是 GW-1 的现场：求解 RUNNING 时 cst_list_results 排在单 worker 队列后面，
        一直等到客户端 120 s 超时，并在队列里留下幽灵任务。
        """
        import threading
        import time as _time

        from servers.cst import cst_api, model

        release = threading.Event()
        blocker = cst_api.cst_runner.submit(lambda: release.wait(10))
        assert blocker is not None
        try:
            t0 = _time.monotonic()
            r = model.cst_list_results(self._model_path(tmp_path))
            elapsed = _time.monotonic() - t0
            assert r["error_code"] == "CST_BUSY"
            assert elapsed < 1.0, f"忙时应立即返回，实测 {elapsed:.2f}s"
        finally:
            release.set()
            deadline = _time.time() + 5
            while _time.time() < deadline and cst_api.cst_runner.pending_count() > 0:
                _time.sleep(0.05)

    def test_sync_entries_pass_require_idle_and_kill(self, tmp_path, monkeypatch):
        """接线检查：同步入口必须带 require_idle=True 与 kill=cst_cancel_active。"""
        from servers.cst import model, result_export
        seen = []

        def fake_run_sync(func, *args, **kwargs):
            seen.append(kwargs)
            # export_snp 真实返回 .sNp 路径字符串（2026-11-30 起还要拿它建产物链接），
            # 其它三个工具返回无会话探测结果
            if getattr(func, "__name__", "") == "export_snp":
                return str(tmp_path / "fake.s2p")
            return {"result_items": [], "monitors": [], "notes": "",
                    "unpacked": True, "solved": False, "ports": 0, "freq_range": None}

        monkeypatch.setattr(model.cst_runner, "run_sync", fake_run_sync)
        path = self._model_path(tmp_path)
        model.cst_get_model_info(path)
        model.cst_list_results(path)
        model.cst_open_project(path)
        result_export.cst_export_snp(path)
        assert len(seen) == 4
        for kwargs in seen:
            assert kwargs.get("require_idle") is True
            assert kwargs.get("kill") is model.cst_cancel_active


# ── 非 ASCII 路径统一拦截（CST 自带库按 ANSI 路径查文件，2026-11-27 实测） ──

class TestNonAsciiPathGuard:
    @staticmethod
    def _cn_model(tmp_path):
        d = tmp_path / "案例数据"
        d.mkdir()
        p = d / "MSLINE.cst"
        p.write_text("x", encoding="utf-8")
        return str(p)

    def test_model_info_rejects_non_ascii(self, tmp_path, monkeypatch):
        from servers.cst import model
        called = []
        monkeypatch.setattr(model.cst_runner, "run_sync", lambda *a, **k: called.append(1))
        r = model.cst_get_model_info(self._cn_model(tmp_path))
        assert r["success"] is False
        assert r["error_code"] == "NON_ASCII_PATH"
        assert "纯英文" in r["hint"]
        assert called == [], "非 ASCII 路径不该进 CST 作业队列"

    def test_list_results_rejects_non_ascii(self, tmp_path):
        from servers.cst import model
        assert model.cst_list_results(self._cn_model(tmp_path))["error_code"] == "NON_ASCII_PATH"

    def test_open_project_rejects_non_ascii(self, tmp_path):
        from servers.cst import model
        assert model.cst_open_project(self._cn_model(tmp_path))["error_code"] == "NON_ASCII_PATH"

    def test_solve_async_rejects_non_ascii(self, tmp_path):
        from servers.cst import simulate
        assert simulate.cst_solve_async(self._cn_model(tmp_path))["error_code"] == "NON_ASCII_PATH"

    def test_export_snp_rejects_non_ascii(self, tmp_path):
        from servers.cst import result_export
        assert result_export.cst_export_snp(self._cn_model(tmp_path))["error_code"] == "NON_ASCII_PATH"

    def test_export_farfield_rejects_non_ascii(self, tmp_path):
        from servers.cst import result_export
        r = result_export.cst_export_farfield(self._cn_model(tmp_path))
        assert r["error_code"] == "NON_ASCII_PATH"

    def test_ascii_path_still_passes(self, tmp_path, monkeypatch):
        """对照组：ASCII 路径不被拦，避免把整条 CST 链误杀。"""
        from servers.cst import model
        monkeypatch.setattr(model.cst_runner, "run_sync",
                            lambda *a, **k: {"result_items": [], "monitors": [], "notes": "",
                                             "unpacked": True, "solved": False, "ports": 0,
                                             "freq_range": None})
        p = tmp_path / "m.cst"
        p.write_text("x", encoding="utf-8")
        assert model.cst_get_model_info(str(p))["success"] is True


class TestFarfieldMonitorPrecheck:
    """已求解但 monitors 为空 ⇒ 不提交任务（否则白跑一次 solver 并占满单会话）。"""

    @staticmethod
    def _model(tmp_path):
        p = tmp_path / "m.cst"
        p.write_text("x", encoding="utf-8")
        return str(p)

    def test_solved_without_farfield_rejected_before_submit(self, tmp_path, monkeypatch):
        from servers.cst import result_export
        submitted = []
        monkeypatch.setattr(result_export, "_probe_model_state",
                            lambda _p: {"solved": True, "monitors": [],
                                        "result_items": ["1D Results\\Energy"]})
        monkeypatch.setattr(result_export.cst_runner, "submit",
                            lambda *a, **k: submitted.append(1) or "cst-x")
        r = result_export.cst_export_farfield(self._model(tmp_path))
        assert r["success"] is False
        assert r["error_code"] == "NO_FARFIELD_MONITOR"
        assert submitted == []

    def test_unsolved_model_still_submits(self, tmp_path, monkeypatch):
        """未求解的模型不受限：求解后可能产生远场结果。"""
        from servers.cst import result_export
        monkeypatch.setattr(result_export, "_probe_model_state",
                            lambda _p: {"solved": False, "monitors": [], "result_items": []})
        monkeypatch.setattr(result_export.cst_runner, "submit", lambda *a, **k: "cst-y")
        r = result_export.cst_export_farfield(self._model(tmp_path))
        assert r["success"] is True
        assert r["task_id"] == "cst-y"

    def test_probe_failure_fails_open(self, tmp_path, monkeypatch):
        """探测失败（如 CST 忙）不能阻断正常导出。"""
        from servers.cst import result_export
        monkeypatch.setattr(result_export.cst_runner, "run_sync",
                            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("busy")))
        monkeypatch.setattr(result_export.cst_runner, "submit", lambda *a, **k: "cst-z")
        r = result_export.cst_export_farfield(self._model(tmp_path))
        assert r["success"] is True
        assert r["task_id"] == "cst-z"


class TestCstTaskListAliases:
    """2026-11-30（ENV-1）：`cst_task_list` 只回 `tasks` / `total`（`task_list` 已删）。"""

    def test_task_list_shape(self, monkeypatch):
        from servers.cst import tasks as cst_tasks
        import time as _t
        monkeypatch.setattr(cst_tasks.cst_runner, "list", lambda: [{
            "task_id": "a", "status": "RUNNING", "op": "solve",
            "created_at": _t.time(), "started_at": None, "finished_at": None,
            "error": None, "metadata": {"op": "solve", "model_path": "C:/m.cst"}}])
        r = cst_tasks.cst_task_list()
        assert "task_list" not in r, f"旧键应已删除，实际键：{sorted(r)}"
        assert r["total"] == len(r["tasks"]) == 1
        assert r["tasks"][0]["task_id"] == "a"

    def test_task_list_reports_failed_for_business_failure(self, monkeypatch):
        """任务体 return 了 success=False 的结果时，runner 仍记 SUCCEEDED，列表要纠偏成 FAILED 并透出错误码。"""
        from servers.cst import tasks as cst_tasks
        monkeypatch.setattr(cst_tasks.cst_runner, "list", lambda: [{
            "task_id": "b", "status": "SUCCEEDED",
            "created_at": 1.0, "started_at": 1.0, "finished_at": 2.0,
            "error": None, "metadata": {"op": "solve", "model_path": "C:/m.cst"},
            "result": {"success": False, "error_code": "CST_SOLVE_FAILED",
                       "message": "求解失败", "retryable": True}}])
        r = cst_tasks.cst_task_list()
        item = r["tasks"][0]
        assert item["status"] == "FAILED"
        assert item["error_code"] == "CST_SOLVE_FAILED"
        assert item["message"] == "求解失败"
        assert item["retryable"] is True


class TestCstExportArtifactLinks:
    """P2-8：CST 导出要回 artifacts + 可点链接（与其余产物类工具同口径，2026-11-30）。"""

    def test_export_snp_returns_artifacts_and_link(self, tmp_path, monkeypatch):
        from servers.cst import result_export
        model = tmp_path / "m.cst"
        model.write_text("x", encoding="utf-8")
        snp = tmp_path / "out.s2p"
        snp.write_text("! touchstone", encoding="utf-8")
        monkeypatch.setattr(result_export.cst_runner, "run_sync", lambda *a, **k: str(snp))

        r = result_export.cst_export_snp(str(model), output_dir=str(tmp_path))

        assert r["success"] is True and r["snp_path"] == str(snp)
        assert r["artifacts"] == [{"type": "snp", "path": str(snp), "name": "out.s2p",
                                   "generated_by": "cst_export_snp"}]
        assert r["file_uri"].startswith("file://")
        assert "markdown_link" in r and "download_url" in r

    def test_export_farfield_query_returns_artifacts_and_link(self, tmp_path, monkeypatch):
        from servers.cst import result_export
        txt = tmp_path / "ff.txt"
        txt.write_text("theta gain", encoding="utf-8")
        snap = {"task_id": "cst-f", "status": "SUCCEEDED", "error": None,
                "started_at": "2026-11-30 10:00:00", "finished_at": "2026-11-30 10:00:05",
                "result": {"farfield_txts": [str(txt)], "solved_now": False, "solve_seconds": 0}}
        monkeypatch.setattr(result_export.cst_runner, "snapshot", lambda tid: snap)

        r = result_export.cst_export_farfield_query("cst-f")

        assert r["completed"] is True and r["farfield_txts"] == [str(txt)]
        assert r["artifacts"][0]["path"] == str(txt)
        assert r["artifacts"][0]["generated_by"] == "cst_export_farfield"
        assert r["file_uri"].startswith("file://")


class TestCstScanFolder:
    """cst_scan_folder：目录批量体检 + 单个文件路径，都走 info 串行。"""

    @staticmethod
    def _info(**overrides):
        info = {"solved": False, "unpacked": True, "ports": 0, "freq_range": None,
                "monitors": [], "result_items": [], "notes": ""}
        info.update(overrides)
        return info

    def test_scan_directory(self, tmp_path, monkeypatch):
        from servers.cst import model
        (tmp_path / "a.cst").write_text("x", encoding="utf-8")
        (tmp_path / "b.cst").write_text("x", encoding="utf-8")
        monkeypatch.setattr(model.cst_runner, "run_sync",
                            lambda *a, **k: self._info(solved=True, monitors=["Farfield"], ports=2))
        r = model.cst_scan_folder(str(tmp_path))
        assert r["total"] == 2 and r["solved_count"] == 2 and r["farfield_count"] == 2
        assert [m["name"] for m in r["models"]] == ["a.cst", "b.cst"]

    def test_scan_single_file(self, tmp_path, monkeypatch):
        from servers.cst import model
        p = tmp_path / "only.cst"
        p.write_text("x", encoding="utf-8")
        (tmp_path / "other.cst").write_text("x", encoding="utf-8")
        monkeypatch.setattr(model.cst_runner, "run_sync", lambda *a, **k: self._info(solved=True))
        r = model.cst_scan_folder(str(p))
        assert r["total"] == 1
        assert r["models"][0]["name"] == "only.cst"

    def test_reject_non_cst_file(self, tmp_path):
        from servers.cst import model
        p = tmp_path / "x.txt"
        p.write_text("x", encoding="utf-8")
        assert model.cst_scan_folder(str(p))["error_code"] == "INVALID_PATH"

    def test_reject_missing_path(self, tmp_path):
        from servers.cst import model
        assert model.cst_scan_folder(str(tmp_path / "nope"))["error_code"] == "INVALID_PATH"

    def test_entry_fields_identical_for_ok_and_skipped(self, tmp_path, monkeypatch):
        """失败项与成功项字段必须同一套（消费方不必先判 error 再看 solved）。"""
        from servers.cst import model
        (tmp_path / "ok.cst").write_text("x", encoding="utf-8")
        (tmp_path / "Low Pass（低通）.cst").write_text("x", encoding="utf-8")
        monkeypatch.setattr(model.cst_runner, "run_sync", lambda *a, **k: self._info(solved=True))
        r = model.cst_scan_folder(str(tmp_path))
        ok = next(m for m in r["models"] if m["name"] == "ok.cst")
        bad = next(m for m in r["models"] if "低通" in m["name"])
        assert set(ok) == set(bad), (sorted(ok), sorted(bad))
        assert bad["error"] == "NON_ASCII_PATH"
        assert bad["solved"] is None and bad["unpacked"] is None and bad["ports"] is None
        assert ok["error"] is None and ok["solved"] is True

    def test_message_is_human_readable(self, tmp_path, monkeypatch):
        """message 不能是空串：要一句话说清扫了多少、多少已解包/已求解、跳过几个。"""
        from servers.cst import model
        (tmp_path / "a.cst").write_text("x", encoding="utf-8")
        monkeypatch.setattr(model.cst_runner, "run_sync",
                            lambda *a, **k: self._info(solved=True))
        r = model.cst_scan_folder(str(tmp_path))
        msg = r["message"]
        assert msg and "扫描 1 个模型" in msg, msg
        assert "已解包 1" in msg and "已求解 1" in msg, msg

    def test_message_reports_skipped_reason(self, tmp_path):
        from servers.cst import model
        (tmp_path / "中文（低通）.cst").write_text("x", encoding="utf-8")
        r = model.cst_scan_folder(str(tmp_path))
        assert "1 个跳过" in r["message"] and "NON_ASCII_PATH" in r["message"], r["message"]

    def test_unpacked_count_means_unpacked(self, tmp_path, monkeypatch):
        """unpacked_count 必须是「已解包」个数 —— 历史上统计反了（算的是未解包）。"""
        import os
        from servers.cst import model
        (tmp_path / "packed.cst").write_text("x", encoding="utf-8")
        (tmp_path / "archived.cst").write_text("x", encoding="utf-8")
        by_name = {
            "packed.cst": self._info(unpacked=True),
            "archived.cst": self._info(unpacked=False),
        }
        monkeypatch.setattr(model.cst_runner, "run_sync",
                            lambda fn, path, **k: by_name[os.path.basename(path)])
        r = model.cst_scan_folder(str(tmp_path))
        assert r["unpacked_count"] == 1, r["unpacked_count"]
        assert "已解包 1" in r["message"], r["message"]



class TestSnpMeta:
    """s2p 元信息解析：格式/端口/点数/频段。CST 默认导 MA，按 RI 解读会得荒谬数值。"""

    @staticmethod
    def _write(tmp_path, body, name="x.s2p"):
        p = tmp_path / name
        p.write_text(body, encoding="utf-8")
        return str(p)

    def test_ma_two_port(self, tmp_path):
        from servers.cst.result_export import snp_meta
        path = self._write(tmp_path,
                           "! Touchstone file exported by cst\r\n# GHz S MA R 50.0\r\n"
                           "2.2 9.83e-01 -78.68 8.60e-03 35.58 8.60e-03 35.58 9.83e-01 -78.68\r\n"
                           "2.7 4.01e-02 -46.5 2.42e-01 10.0 2.42e-01 10.0 4.01e-02 -46.5\r\n")
        m = snp_meta(path)
        assert m == {
            "snp_format": "MA", "snp_ports": 2, "snp_points": 2,
            "snp_freq_range": [2.2, 2.7], "snp_freq_unit": "GHz",
        }, m

    def test_ri_one_port(self, tmp_path):
        from servers.cst.result_export import snp_meta
        path = self._write(tmp_path,
                           "# Hz S RI R 50\n1000000 0.1 -0.2\n2000000 0.3 -0.4\n")
        m = snp_meta(path)
        assert m["snp_format"] == "RI"
        assert m["snp_ports"] == 1, "3 列 = 1 端口（1 + 2·1²）"
        assert m["snp_points"] == 2
        assert m["snp_freq_unit"] == "Hz"
        assert m["snp_freq_range"] == [1e6, 2e6]

    def test_db_two_port(self, tmp_path):
        from servers.cst.result_export import snp_meta
        path = self._write(tmp_path,
                           "# MHz S DB R 50\n100 -3.0 10 -20.0 45 -20.0 45 -3.0 10\n")
        m = snp_meta(path)
        assert m["snp_format"] == "DB"
        assert m["snp_ports"] == 2
        assert m["snp_freq_unit"] == "MHz"

    def test_missing_file_returns_none_fields(self, tmp_path):
        from servers.cst.result_export import snp_meta
        m = snp_meta(str(tmp_path / "nope.s2p"))
        assert set(m.values()) == {None}, m

    def test_bad_column_count_leaves_ports_none(self, tmp_path):
        from servers.cst.result_export import snp_meta
        path = self._write(tmp_path, "# GHz S MA R 50\n2.2 0.9 -78 0.01 35 0.01 35 0.9\n")  # 8 列
        m = snp_meta(path)
        assert m["snp_format"] == "MA"
        assert m["snp_ports"] is None, m
        assert m["snp_points"] == 1

    def test_export_response_carries_meta(self, tmp_path, monkeypatch):
        """导出成功时返回体必须带 snp_* 字段，并点明 MA 不是实部/虚部。"""
        from servers.cst import result_export as rx
        cst = tmp_path / "m.cst"
        cst.write_text("x", encoding="utf-8")
        snp = tmp_path / "m.s2p"
        snp.write_text("# GHz S MA R 50.0\n2.2 0.98 -78 0.01 35 0.01 35 0.98 -78\n",
                       encoding="utf-8")
        monkeypatch.setattr(rx.cst_runner, "run_sync", lambda *a, **k: str(snp))
        r = rx.cst_export_snp(str(cst), str(tmp_path))
        assert r["success"] is True, r
        assert r["snp_format"] == "MA", r
        assert r["snp_ports"] == 2, r
        assert r["snp_points"] == 1, r
        assert r["snp_freq_range"] == [2.2, 2.2], r
        assert "幅度/角度" in r["message"], r["message"]


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v", "-p", "no:cacheprovider"])
