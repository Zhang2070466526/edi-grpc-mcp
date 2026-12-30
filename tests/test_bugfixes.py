"""针对代码审查发现的中危 bug 修复的回归测试。

覆盖：
  1. start_simulation_async 超时范围校验
  2. update_components_from_schematic 丢弃查找错误（空实例名 / 同名歧义）
  3. launch_edi(wait_for_grpc=False) 成功语义
  4. _read_curve_csv_xy 的 x/y 列表错位
  5. compare interpolation 对所有文件校验单调
  6. close_hfss_project 关闭活动项目
  7. HFSS/CST runner 运行超时兜底
  8. Chat _prune 跳过持锁会话 + /upload 大小限制
  9. eda/config.py 返回注解用了 Any 但未导入（ruff F821）
"""
import asyncio
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch




# ── 0. 注解可解析（2026-10-08，ruff F821）────────────────────────

def test_eda_config_annotations_resolvable():
    """回归：`servers/eda/config.py` 的 `require_project_path` 注解写了 `dict[str, Any] | None`
    却没导入 `Any`（有 `from __future__ import annotations` 所以导入不报错，但内省会 NameError）。
    """
    import typing

    from servers.eda import config as eda_config

    hints = typing.get_type_hints(eda_config.require_project_path)
    assert "return" in hints


# ── 1. 异步仿真超时校验 ──────────────────────────────────────────

def test_start_simulation_async_rejects_invalid_timeout(monkeypatch):
    from servers.eda import simulation as sim
    monkeypatch.setattr(sim, "require_project_path", lambda p: (p, None))
    for bad in (0, -5, 3601, 99999):
        r = sim.start_simulation_async("C:/test.epp", timeout_seconds=bad)
        assert r["success"] is False, f"timeout_seconds={bad} 应被拒绝"
        assert r["error_code"] == "INVALID_PARAMETERS"


# ── 2. update 器件查找错误 ────────────────────────────────────────

def test_update_rejects_empty_instance_name(monkeypatch):
    from servers.eda import simulation_components as sc
    monkeypatch.setattr(sc, "require_project_path", lambda p: (p, None))
    r = sc.update_components_from_schematic(
        "C:/test.epp", "   ", {"Freq": {"value": "1", "unit": "GHz"}})
    assert r["success"] is False
    assert r["error_code"] == "EMPTY_INSTANCE_NAME"


def test_update_rejects_ambiguous_instance_name(monkeypatch):
    from servers.eda import simulation_components as sc
    from servers.common.utils import error_response
    monkeypatch.setattr(sc, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(sc, "_find_component_by_instance",
                        lambda p, n: (None, error_response("AMBIGUOUS_INSTANCE_NAME", "发现多个同名器件")))
    r = sc.update_components_from_schematic(
        "C:/test.epp", "R1", {"Freq": {"value": "1", "unit": "GHz"}})
    assert r["success"] is False
    assert r["error_code"] == "AMBIGUOUS_INSTANCE_NAME"


# ── 3. launch_edi 成功语义 ───────────────────────────────────────

def test_launch_edi_no_wait_returns_success(tmp_path, monkeypatch):
    from servers.eda import edi_launcher
    exe = tmp_path / "EDI.exe"
    exe.write_text("")
    monkeypatch.setattr(edi_launcher, "EDI_PATH", str(exe))

    monkeypatch.setattr(edi_launcher, "tcp_port_open", lambda *a, **k: False)
    monkeypatch.setattr(edi_launcher.subprocess, "Popen", lambda *a, **k: None)

    r = edi_launcher.launch_edi(wait_for_grpc=False)
    assert r["success"] is True
    assert r["process_started"] is True
    assert r["grpc_ready"] is False


# ── 4. CSV 解析 x/y 错位 ─────────────────────────────────────────

def test_read_curve_csv_xy_skips_bad_y_row(tmp_path):
    from servers.turbocharts import compare_results as cr
    csv = tmp_path / "c.csv"
    csv.write_text("x,y\n1.0,10.0\n2.0,bad\n3.0,30.0\n", encoding="utf-8")
    xv, yv = cr._read_curve_csv_xy(str(csv))
    assert len(xv) == len(yv) == 2, "x/y 列表必须长度一致"
    assert xv == [1.0, 3.0]
    assert yv == [10.0, 30.0]


# ── 5. 插值模式校验所有文件单调 ───────────────────────────────────

def test_compare_interpolation_checks_all_files(tmp_path, monkeypatch):
    from servers.turbocharts import compare_results as cr
    tc = tmp_path / "tc.exe"
    tc.write_text("")
    monkeypatch.setattr(cr, "TURBOCHARTS_PATH", str(tc))
    raw_a = tmp_path / "a.raw"
    raw_b = tmp_path / "b.raw"
    raw_a.write_text("")
    raw_b.write_text("")
    monkeypatch.setattr(cr, "run_turbocharts",
                        lambda cmd, timeout_seconds=60: SimpleNamespace(returncode=0, stderr=""))

    def _read(path):
        # 参考文件（a）单调递增，非参考文件（b）降序
        if "a.raw" in str(path):
            return ([1.0, 2.0, 3.0], [10.0, 11.0, 12.0])
        return ([3.0, 2.0, 1.0], [30.0, 20.0, 10.0])

    monkeypatch.setattr(cr, "_read_curve_csv_xy", _read)
    img = tmp_path / "cmp.png"
    result = cr.compare_simulation_results(
        raw_paths=[str(raw_a), str(raw_b)],
        curve="DB_S[2,1]", output_path=str(img),
        alignment="interpolation", reference_index=0)
    assert result["success"] is False
    assert result["error_code"] == "INVALID_RAW_DATA"


# ── 6. close_hfss_project 关闭活动项目 ───────────────────────────

def test_close_hfss_project_uses_active_project():
    from servers.ansys import project_manage
    desktop = MagicMock()
    desktop.GetProjectList.side_effect = [["ProjectA", "ProjectB"], ["ProjectA"]]
    active = MagicMock()
    active.GetName.return_value = "ProjectB"
    desktop.GetActiveProject.return_value = active
    with patch("servers.ansys.project_manage.aedt_is_running", return_value=True), \
         patch("servers.ansys.project_manage._attach_aedt", return_value=(None, desktop)), \
         patch("servers.ansys.config.pythoncom.CoInitialize"), \
         patch("servers.ansys.config.pythoncom.CoUninitialize"):
        r = project_manage.close_hfss_project()
    assert r["success"] is True
    desktop.CloseProject.assert_called_once_with("ProjectB")


# ── 7. HFSS/CST runner 运行超时兜底 ───────────────────────────────

def test_hfss_cst_runners_have_run_timeout():
    from servers.ansys.run_analysis import hfss_runner
    from servers.cst.cst_api import cst_runner
    assert hfss_runner._max_run_seconds > 0
    assert cst_runner._max_run_seconds > 0


# ── 8a. Chat _prune 跳过持锁会话 ─────────────────────────────────

def test_prune_skips_locked_sessions():
    from servers.chat.service import ChatService
    cs = ChatService()
    cs._sessions.clear()
    cs._last_prune = 0
    now = time.time()

    # s0 持锁且最旧（远超 TTL，但持锁应被 TTL 分支跳过、也不被超上限分支误删）
    s0 = MagicMock()
    s0.updated_at = now - 100000
    s0.chat_lock = MagicMock()
    s0.chat_lock.locked.return_value = True
    cs._sessions["s0"] = s0
    for i in range(1, 101):
        s = MagicMock()
        s.updated_at = now
        s.chat_lock = MagicMock()
        s.chat_lock.locked.return_value = False
        cs._sessions[f"s{i}"] = s

    cs._prune()

    assert "s0" in cs._sessions, "持锁的活跃会话不应被淘汰"
    assert len(cs._sessions) == 100


# ── 8b. /upload 大小限制 ─────────────────────────────────────────

def test_upload_rejects_oversized_file(monkeypatch):
    from servers.chat import routes
    monkeypatch.setattr(routes, "_MAX_UPLOAD_BYTES", 10)

    class _FakeFile:
        def __init__(self, data):
            self._data = data
            self._pos = 0

        def read(self, n=-1):
            if self._pos >= len(self._data):
                return b""
            chunk = self._data[self._pos:self._pos + n]
            self._pos += len(chunk)
            return chunk

    class _FakeUploaded:
        filename = "test.bin"
        file = _FakeFile(b"x" * 20)

    class _FakeForm:
        def get(self, name):
            return _FakeUploaded() if name == "file" else None

    class _FakeRequest:
        async def form(self):
            return _FakeForm()

    result = asyncio.run(routes.upload_file(_FakeRequest()))
    assert result.status_code == 413


# ── 低危修复回归 ────────────────────────────────────────────────

def test_open_document_rejects_invalid_path(tmp_path):
    """open_document 的路径校验（存在性、拒绝 UNC）仍生效。"""
    from servers.multimodal_vision import document
    missing = document.open_document(str(tmp_path / "nope.pdf"))
    assert missing["success"] is False and missing["error_code"] == "FILE_NOT_FOUND"
    unc = document.open_document("\\\\server\\share\\file.pdf")
    assert unc["success"] is False and unc["error_code"] == "INVALID_PATH"


def test_vswr_split_removes_consecutive_ampersand_and_passes_ac(tmp_path, monkeypatch):
    from servers.turbocharts import convert_raw as cr
    raw = tmp_path / "a.raw"
    raw.write_text("")
    monkeypatch.setattr(cr, "validate_file", lambda p, *a, **k: p)
    monkeypatch.setattr(cr, "TURBOCHARTS_PATH", "tc.exe")
    commands = []

    def _run(cmd, timeout_seconds=60):
        commands.append(cmd)
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(cr, "run_turbocharts", _run)
    monkeypatch.setattr(cr, "_engine_curve_info", lambda p: {
        "freq": [{"S[1,1]": ["db", "VSWR"]}, {"S[1,2]": ["db", "VSWR"]},
                 {"S[2,1]": ["db", "VSWR"]}, {"S[2,2]": ["db", "VSWR"]}],
    })
    cr.turbocharts_convert(
        raw_path=str(raw), output_path=str(tmp_path / "out.png"), chart_type="SP",
        csv_path=str(tmp_path / "out.csv"),
        linename="DB_S[2,1]&VSWR_S[1,1]&VSWR_S[2,2]&DB_S[1,2]",
        ac_config="phase#3#S[2,1]#fv#0.1")

    non_vswr_cmd = None
    for cmd in commands:
        if "--linename" in cmd:
            ln = cmd[cmd.index("--linename") + 1]
            if ln == "DB_S[2,1]&DB_S[1,2]":
                non_vswr_cmd = cmd
                break
    assert non_vswr_cmd is not None, "非 VSWR 导出应无连续 && 残留"
    assert "--ac" in non_vswr_cmd
    assert "phase#3#S[2,1]#fv#0.1" in non_vswr_cmd


def test_safe_args_redacts_paths():
    from servers.chat.service import _safe_args
    result = _safe_args({"project_path": "C:/Users/John/test.epp"})
    assert result["project_path"] == "test.epp"
    assert "John" not in result["project_path"]


def test_async_result_success_reflects_business_result(monkeypatch):
    from servers.eda import simulation as sim
    failed_result = {
        "success": False, "completed": True, "outcome_known": True,
        "task_success": False, "status": "FAILED", "message": "failed",
        "project_path": "C:/test.epp", "result_path": "",
        "ads_output": "", "log_complete": True,
    }
    task = {
        "task_id": "abc", "client_uuid": "uuid", "status": "FAILED",
        "message": "failed", "project_path": "C:/test.epp",
        "result_path": "", "result": failed_result,
        "log_chunks": [], "created_at": 0.0, "started_at": 0.0, "finished_at": 0.0,
    }
    monkeypatch.setattr(sim, "_get_task_snapshot", lambda tid, *, prune=False: task)
    r = sim.get_simulation_async_result("abc")
    assert r["success"] is False
    assert r["task_success"] is False
    assert r["status"] == "FAILED"


def test_compare_rejects_missing_output_dir(tmp_path, monkeypatch):
    from servers.turbocharts import compare_results as cr
    tc = tmp_path / "tc.exe"
    tc.write_text("")
    monkeypatch.setattr(cr, "TURBOCHARTS_PATH", str(tc))
    raw_a = tmp_path / "a.raw"
    raw_b = tmp_path / "b.raw"
    raw_a.write_text("")
    raw_b.write_text("")
    img = tmp_path / "nonexistent" / "cmp.png"  # 父目录不存在
    result = cr.compare_simulation_results(
        raw_paths=[str(raw_a), str(raw_b)],
        curve="DB_S[2,1]", output_path=str(img))
    assert result["success"] is False
    assert result["error_code"] == "OUTPUT_DIRECTORY_NOT_FOUND"


def test_analyze_image_max_tokens_non_int(monkeypatch):
    from servers.multimodal_vision import vision_analyzer as va
    monkeypatch.setattr(va, "VISION_API_KEY", "k")
    monkeypatch.setattr(va, "VISION_BASE_URL", "http://x")
    monkeypatch.setattr(va, "VISION_MODEL", "m")
    monkeypatch.setattr(va, "_validate",
                        lambda p: (None, {"success": False, "error_code": "IMAGE_NOT_FOUND", "message": "x"}))
    r = va.analyze_image("C:/x.png", max_tokens="abc")
    assert r["success"] is False
    assert r["error_code"] == "IMAGE_NOT_FOUND"


# ── GET_COMPONENTS_STATIC_PARAMS 新工具 ─────────────────────────

def test_get_components_static_params_validation(monkeypatch):
    from servers.eda import project_manage as pm
    # 空字符串数组元素 → 拒绝
    r = pm.get_components_static_params(component_uuids=["  "])
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    # 空数组 → 拒绝，报错信息精确
    r = pm.get_components_static_params(component_uuids=[])
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    assert "空数组" in r["message"]


def test_get_components_static_params_payload(monkeypatch):
    from servers.eda import project_manage as pm
    from proto import ecserver_pb2
    calls = []

    def _fake(task_type, payload, timeout, max_timeout_seconds=300):
        calls.append((task_type, payload))
        return {"success": True, "status": "SUCCEEDED"}

    monkeypatch.setattr(pm, "call_grpc", _fake)
    # 批量查询
    pm.get_components_static_params(component_uuids=["u1", "u2"])
    assert calls[-1][0] == ecserver_pb2.GET_COMPONENTS_STATIC_PARAMS
    assert calls[-1][1] == {"original_uuids": ["u1", "u2"]}
    # 单条查询（单元素数组）
    pm.get_components_static_params(component_uuids=["u3"])
    assert calls[-1][0] == ecserver_pb2.GET_COMPONENTS_STATIC_PARAMS
    assert calls[-1][1] == {"original_uuids": ["u3"]}


# ── BATCH_QUERY_COMPONENT 新工具 ─────────────────────────

def test_batch_query_component_rf_params_validation():
    from servers.eda import project_manage as pm
    # 空数组 → 拒绝
    r = pm.batch_query_component_rf_params(model_name_list=[])
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    # 空字符串元素 → 拒绝
    r = pm.batch_query_component_rf_params(model_name_list=["  "])
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    # 非字符串元素 → 拒绝
    r = pm.batch_query_component_rf_params(model_name_list=[1, "u2"])
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"


def test_batch_query_component_rf_params_payload(monkeypatch):
    from servers.eda import project_manage as pm
    from proto import ecserver_pb2
    calls = []

    def _fake(task_type, payload, timeout, max_timeout_seconds=300):
        calls.append((task_type, payload))
        return {"success": True, "status": "SUCCEEDED"}

    monkeypatch.setattr(pm, "call_grpc", _fake)
    pm.batch_query_component_rf_params(model_name_list=["MAAD_008866", "HMC462_DIE"])
    assert calls[-1][0] == ecserver_pb2.BATCH_QUERY_COMPONENT
    assert calls[-1][1] == {"originalid_list": ["MAAD_008866", "HMC462_DIE"]}


def test_batch_query_component_rf_params_alignment(monkeypatch):
    """下游 data 不保序且未命中被丢弃，应对齐输入顺序、未命中补 null、返回 missing。"""
    from servers.eda import project_manage as pm

    downstream = {
        "success": True, "status": "SUCCEEDED",
        "details": {
            "code": 200,
            "data": [
                {"model": "HMC462_DIE", "manufacturer": "ADI"},
                {"model": "MAAD_008866", "manufacturer": "MACOM"},
            ],
        },
    }
    monkeypatch.setattr(pm, "call_grpc", lambda *a, **k: downstream)

    r = pm.batch_query_component_rf_params(model_name_list=["MAAD_008866", "HMC462_DIE", "NOPE"])

    models = [item["model"] if item else None for item in r["details"]["data"]]
    assert models == ["MAAD_008866", "HMC462_DIE", None]  # 对齐到输入顺序 + 未命中补 null
    assert r["details"]["missing"] == ["NOPE"]


# ── 端口占用自动清理 ────────────────────────────────────────────

def test_find_port_pid(monkeypatch):
    import psutil
    import start_servers as ss
    fake = SimpleNamespace(status=psutil.CONN_LISTEN, laddr=SimpleNamespace(port=50026), pid=1234)
    monkeypatch.setattr(psutil, "net_connections", lambda kind: [fake])
    assert ss._find_port_pid(50026) == 1234
    # psutil 空 + netstat 也无结果 → None（netstat 兜底要一起 mock，否则会查到本机真实占用）
    monkeypatch.setattr(psutil, "net_connections", lambda kind: [])
    monkeypatch.setattr(ss.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=""))
    assert ss._find_port_pid(50026) is None


def test_find_port_pid_netstat_fallback(monkeypatch):
    """回归：psutil 拿不到别的进程 pid（None）时，回退 netstat -ano 解析 PID。"""
    import psutil
    import start_servers as ss
    fake = SimpleNamespace(status=psutil.CONN_LISTEN, laddr=SimpleNamespace(port=50026), pid=None)
    monkeypatch.setattr(psutil, "net_connections", lambda kind: [fake])
    netstat_out = "  TCP    0.0.0.0:50026          0.0.0.0:0              LISTENING       36432\n"
    monkeypatch.setattr(ss.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=netstat_out))
    assert ss._find_port_pid(50026) == 36432


def test_netstat_fallback_runs_without_console_window(monkeypatch):
    """冻结成 GUI 子系统（console=False）后跑 netstat 不能弹控制台窗口。

    启动瞬间闪一下的黑窗就是这个：父进程没有控制台时，Windows 会给控制台子进程
    新建一个控制台窗口（stdout 重定向到管道也挡不住）。
    """
    import psutil
    import start_servers as ss
    monkeypatch.setattr(psutil, "net_connections", lambda kind: [])
    seen: dict = {}

    def fake_run(*a, **k):
        seen.update(k)
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(ss.subprocess, "run", fake_run)
    ss._find_port_pid(50026)
    flags = int(seen.get("creationflags") or 0)
    assert flags & 0x08000000, f"缺 CREATE_NO_WINDOW，实际 creationflags={flags}"


def test_kill_port_process(monkeypatch):
    import psutil
    import start_servers as ss
    monkeypatch.setattr(ss, "_find_port_pid", lambda port: 1234)
    fake_proc = MagicMock()
    fake_proc.name.return_value = "python.exe"
    monkeypatch.setattr(psutil, "Process", lambda pid: fake_proc)
    assert ss._kill_port_process(50026) is True
    fake_proc.terminate.assert_called_once()
    fake_proc.wait.assert_called()


# ── 启动自检：服务托管不算「残留」───────────────────────────────

class _FakeProc:
    def __init__(self, name, pid, parent_name=None):
        self.info = {"name": name, "pid": pid}
        self._parent = SimpleNamespace(name=lambda: parent_name) if parent_name else None

    def parent(self):
        return self._parent

    def parents(self):
        # 真实服务链的尾部（COM 激活：svchost ← services.exe ← wininit.exe）。只有「祖先链」式
        # 实现会走到这里 —— 那种实现会把对照组的 pid=24/25 静音，让对照组失败。
        tail = [SimpleNamespace(name=lambda n=n: n) for n in ("services.exe", "wininit.exe")]
        return iter(([self._parent] if self._parent else []) + tail)


class _NoParentAccess(_FakeProc):
    def parent(self):
        raise PermissionError(13)  # psutil.AccessDenied 的语义等价物；模块顶层没 import psutil


def _run_self_check(monkeypatch, procs):
    import sys as _sys

    import psutil
    import start_servers as ss

    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: iter(procs))
    monkeypatch.setattr(_sys, "platform", "linux")  # 跳过 drawtool 管理员分支
    seen: list = []
    monkeypatch.setattr(ss._log, "warning",
                        lambda msg, *a, **k: seen.append(msg % a if a else msg))
    ss._startup_self_check()
    return " | ".join(seen)


def test_self_check_ignores_service_hosted_cst_processes(monkeypatch):
    """回归：CST 常驻服务进程不算残留（本机实测 cstd ← lmgrd、CSTDC* ← services.exe），
    旧实现只按 "cst" 前缀无条件上报 ⇒ 每次启动刷一条假 WARN，真残留反而被淹。"""
    procs = [
        _FakeProc("cstd.exe", 11, "lmgrd.exe"),
        _FakeProc("CSTDCMainController_AMD64.exe", 12, "services.exe"),
        _FakeProc("CSTDCSolverServer_AMD64.exe", 13, "services.exe"),
    ]
    assert "残留" not in _run_self_check(monkeypatch, procs)


def test_self_check_ignores_cst_studio_mcp_service(monkeypatch):
    """回归：cst-studio-mcp.exe（50028 兄弟 MCP 服务）名字撞 cst 前缀但不是 CST 残留，
    手动起停、父进程非服务 ⇒ 旧实现会误报成残留（实测日志 2 条）。"""
    procs = [
        _FakeProc("cst-studio-mcp.exe", 30, "cmd.exe"),
        _FakeProc("cst-studio-mcp.exe", 31),  # 父进程取不到也按名字前缀跳过
    ]
    assert "残留" not in _run_self_check(monkeypatch, procs)


def test_self_check_still_reports_real_leftovers(monkeypatch):
    """对照组：GUI 残留与 COM 激活的孤壳必须照旧上报，别把真残留一起静音。

    COM 激活（本服务 win32com.Dispatch）的父链是 svchost ← services.exe，所以只认直接父进程；
    父进程查不到（权限不足/已消失）也保守地上报。"""
    procs = [
        _FakeProc("CST DESIGN ENVIRONMENT_AMD64.exe", 21),
        _FakeProc("ansysedt.exe", 22, "explorer.exe"),
        _FakeProc("ansysedt.exe", 24, "svchost.exe"),  # -Embedding 孤壳（真机锁过 AEDT 通道）
        _FakeProc("CST DESIGN ENVIRONMENT_AMD64.exe", 25, "svchost.exe"),
        _NoParentAccess("ansysedt.exe", 26),
        _FakeProc("python.exe", 23, "services.exe"),  # 非目标软件，不该被扫
    ]
    out = _run_self_check(monkeypatch, procs)
    # 代码里 name 统一 lower() 再匹配，所以日志里是小写
    assert "cst design environment_amd64.exe(pid=21)" in out, out
    assert "ansysedt.exe(pid=22)" in out, out
    assert "ansysedt.exe(pid=24)" in out, out
    assert "cst design environment_amd64.exe(pid=25)" in out, out
    assert "ansysedt.exe(pid=26)" in out, out
    assert "python.exe" not in out, out


def test_shutdown_log_uses_laspcem_codes():
    """服务停止的日志码统一成 LASPCEM_*；旧的 LASPECM_ 拼写全仓清零。"""
    from pathlib import Path as _Path
    src = (_Path(__file__).resolve().parents[1] / "start_servers.py").read_text(encoding="utf-8")
    assert "LASPCEM_TASKS_STOPPED" in src
    assert "LASPCEM_TASKS_STOP_FAILED" in src
    assert "LASPECM_" not in src




# ── get_service_logs 新工具 ─────────────────────────────────────

def test_get_service_logs(tmp_path, monkeypatch):
    import datetime
    from types import SimpleNamespace
    from servers.eda import edi_launcher as el

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / f"eda_{datetime.date.today():%Y-%m-%d}.log"
    log_file.write_text(
        "2026-09-03 10:00:00 INFO 启动服务\n"
        "2026-09-03 10:01:00 WARN 连接超时\n"
        "2026-09-03 10:02:00 ERROR 仿真失败\n"
        "2026-09-03 10:03:00 ERROR Exception: Traceback\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(el, "get_settings", lambda: SimpleNamespace(edi_log_dir=str(log_dir)))

    r = el.get_service_logs(lines=10)
    assert r["success"] is True
    assert r["total_lines"] == 4
    assert r["error_count"] == 2
    assert r["warning_count"] == 1
    assert len(r["lines"]) == 4
    assert "2 个错误" in r["message"]

    # 关键词过滤
    r2 = el.get_service_logs(keyword="失败")
    assert r2["matched_lines"] == 1
    assert "仿真失败" in r2["lines"][0]

    # level 过滤
    r3 = el.get_service_logs(level="ERROR")
    assert r3["matched_lines"] == 2


def test_get_service_logs_mcp_source(tmp_path, monkeypatch):
    """source=mcp 读 MCP 服务自己的日志（%TEMP%/edi/data/log/edi_mcp_YYYYMM.log）。

    2026-12-02：原来只有 EDI 客户端日志可读，排查"MCP 工具为什么失败"时读到的却是
    GUI 侧的工作区扫描记录 —— 加 source 分离两份日志，默认 edi 保持旧行为。
    """
    import datetime
    from servers.eda import edi_launcher as el

    log_dir = tmp_path / "edi" / "data" / "log"
    log_dir.mkdir(parents=True)
    log_file = log_dir / f"edi_mcp_{datetime.date.today():%Y%m}.log"
    log_file.write_text(
        "[x] WARNING 启动自检：当前进程不是管理员\n"
        "[x] ERROR draw_chart 失败\n"
        "[x] INFO 就绪\n",
        encoding="utf-8",
    )
    # 路径由 utils.mcp_log_dir() 统一提供（写入端 start_servers 共用同一函数）
    monkeypatch.setattr(el, "mcp_log_dir", lambda: log_dir)

    r = el.get_service_logs(source="mcp")
    assert r["success"] is True, r
    assert r["source"] == "mcp"
    assert r["log_file"] == str(log_file)
    assert (r["error_count"], r["warning_count"]) == (1, 1)

    r2 = el.get_service_logs(keyword="管理员", source="mcp")
    assert r2["matched_lines"] == 1 and "不是管理员" in r2["lines"][0]

    # 非法 source 必须拒绝，而不是静默退回 edi
    bad = el.get_service_logs(source="cst")
    assert bad["error_code"] == "INVALID_PARAMETERS"


def test_get_service_logs_accepts_edi_prefix(tmp_path, monkeypatch):
    """现场机（star）只有 `edi_YYYY-MM-DD.log` 前缀 ⇒ 必须能读到。

    2026-11-16 实测：本机目录里 `eda_*.log`(12) 与 `edi_*.log`(1) 并存；现场机只有
    `edi_` 前缀，旧实现只 glob `eda_*.log` ⇒ 报 `LOG_NOT_FOUND`，而文件明明存在。
    """
    import datetime
    from types import SimpleNamespace

    from servers.eda import edi_launcher as el

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    only_edi = log_dir / f"edi_{datetime.date.today():%Y-%m-%d}.log"
    only_edi.write_text(
        "[2026-11-16 10:00:00.000] [主窗口] [info] 打开软件\n"
        "[2026-11-16 10:01:00.000] [仿真模块] [error] 仿真失败\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(el, "get_settings", lambda: SimpleNamespace(edi_log_dir=str(log_dir)))

    r = el.get_service_logs(lines=10)
    assert r["success"] is True, r
    assert r["log_file"].endswith(only_edi.name)
    assert r["total_lines"] == 2
    assert r["error_count"] == 1


def test_get_service_logs_fallback_prefers_newest_across_prefixes(tmp_path, monkeypatch):
    """当天两种前缀都没有时，回退要在 `eda_*` + `edi_*` 里挑最新的。"""
    import os
    from types import SimpleNamespace

    from servers.eda import edi_launcher as el

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    old_eda = log_dir / "eda_2020-01-01.log"
    old_eda.write_text("old eda\n", encoding="utf-8")
    new_edi = log_dir / "edi_2026-11-15.log"
    new_edi.write_text("new edi\n", encoding="utf-8")
    os.utime(old_eda, (1_000_000, 1_000_000))
    os.utime(new_edi, (2_000_000, 2_000_000))
    monkeypatch.setattr(el, "get_settings", lambda: SimpleNamespace(edi_log_dir=str(log_dir)))

    r = el.get_service_logs()
    assert r["success"] is True, r
    assert r["log_file"].endswith("edi_2026-11-15.log"), r.get("log_file")
    assert "当天日志不存在" in (r.get("message") or "")


def test_get_service_logs_not_found(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from servers.eda import edi_launcher as el
    monkeypatch.setattr(el, "get_settings",
                        lambda: SimpleNamespace(edi_log_dir=str(tmp_path / "nonexistent")))
    r = el.get_service_logs()
    assert r["success"] is False
    assert r["error_code"] == "LOG_NOT_FOUND"


def test_get_service_logs_fallback(tmp_path, monkeypatch):
    import datetime
    from types import SimpleNamespace
    from servers.eda import edi_launcher as el

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    # 只放昨天（及更早）的日志，今天的不存在 → 应回退到最新
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    older = (datetime.date.today() - datetime.timedelta(days=3)).strftime("%Y-%m-%d")
    (log_dir / f"eda_{older}.log").write_text("ERROR 旧错误\n", encoding="utf-8")
    (log_dir / f"eda_{yesterday}.log").write_text("ERROR 昨天的错误\n", encoding="utf-8")
    monkeypatch.setattr(el, "get_settings", lambda: SimpleNamespace(edi_log_dir=str(log_dir)))

    r = el.get_service_logs(lines=10)
    assert r["success"] is True
    assert yesterday in r["log_file"], "应回退到最新（昨天）的日志"
    assert "最近日志" in r["message"], "message 应带 fallback 提示"
    assert r["error_count"] == 1


# ── get_signal_chain 信号链路追踪 ─────────────────────────────

_NETLIST_SAMPLE = """Options ResourceUsage=yes

AmplifierDevice:NC10355C_29311 N__2 Out1 Bits="0"  Model="NC10355C_2931"  Temp=25

Port:PORT1 N__2 0 Num=1 Z=50 Ohm P[1]=polar(dbmtow(-20),0)

S_Param:SP1 CalcS=yes SweepPlan="SP1_stim"
SweepPlan:SP1_stim Start=29 GHz Stop=31 GHz
OutputPlan:SP1_Output Type="Output"

Port:TermG2 Out1 0 Num=2 Z=50 Ohm

;<VAR>
freqin=29
;</VAR>
"""


def test_parse_netlist():
    from servers.eda.signal_chain import _parse_netlist
    comps, node_map, meta = _parse_netlist(_NETLIST_SAMPLE)
    assert set(comps) == {"PORT1", "NC10355C_29311", "TermG2"}
    assert comps["PORT1"]["role"] == "source"
    assert comps["TermG2"]["role"] == "load"
    assert comps["NC10355C_29311"]["model"] == "NC10355C_2931"
    assert "N__2" in node_map and "Out1" in node_map
    # 控制块（S_Param/SweepPlan/OutputPlan/VAR）应被跳过
    assert meta["skipped_lines"] >= 6


def test_trace_chain():
    from servers.eda.signal_chain import _parse_netlist, _trace_chain
    comps, node_map, _ = _parse_netlist(_NETLIST_SAMPLE)
    chain, branches, truncated = _trace_chain(comps, node_map, "PORT1", 40)
    assert chain == ["PORT1", "NC10355C_29311", "TermG2"]
    assert branches == 0
    assert truncated is False


def test_get_signal_chain(tmp_path):
    from servers.eda.signal_chain import get_signal_chain
    proj = tmp_path / "1"
    proj.mkdir()
    epp = proj / "1.epp"
    epp.write_text("EDI-PROJECT")
    (proj / "netlist.log").write_text(_NETLIST_SAMPLE, encoding="utf-8")

    r = get_signal_chain(str(epp))
    assert r["success"] is True
    assert [c["instance"] for c in r["chain"]] == ["PORT1", "NC10355C_29311", "TermG2"]
    assert r["chain"][0]["role"] == "source"
    assert r["chain"][-1]["role"] == "load"
    assert r["branch_count"] == 0


def test_parse_netlist_attenuator():
    # Attenuator（衰减器）等非白名单器件类型也应纳入图
    from servers.eda.signal_chain import _parse_netlist
    netlist = (
        "Options ResourceUsage=yes\n"
        "Attenuator:Attenuator1 N__2 N__3 Loss=X dB\n"
        "Port:TermG1 N__2 0 Num=1 Z=50 Ohm\n"
        "Port:TermG2 N__3 0 Num=2 Z=50 Ohm\n"
    )
    comps, node_map, _ = _parse_netlist(netlist)
    assert "Attenuator1" in comps
    assert comps["Attenuator1"]["type"] == "Attenuator"
    assert "TermG1" in comps and "TermG2" in comps


# ── R3/R5/R39 回归 ──────────────────────────────────────────

def test_launch_edi_missing_path_returns_error():
    from servers.eda.edi_launcher import launch_edi
    r = launch_edi(edi_path="/__nonexistent_edi__.exe")
    assert isinstance(r, dict)
    assert r["success"] is False
    assert r["error_code"] == "EDI_NOT_FOUND"


def test_launch_edi_unset_grpc_server_returns_invalid_path(tmp_path, monkeypatch):
    """EDA-6：EDA_GRPC_SERVER=None 时 .strip() 会 AttributeError，须先判 None 回 INVALID_PATH。"""
    from servers.eda import edi_launcher
    exe = tmp_path / "edi.exe"
    exe.write_text("")
    monkeypatch.setattr(edi_launcher, "EDA_GRPC_SERVER", None)
    r = edi_launcher.launch_edi(edi_path=str(exe))
    assert r["success"] is False and r["error_code"] == "INVALID_PATH"


def test_design_chip_rejects_nonpositive_bandwidth():
    """EDA-5：bandwidth=0/负 应拒绝（相对带宽必须 >0）。"""
    from servers.eda import soft_ip
    r = soft_ip.design_chip(description="test filter", bandwidth=0)
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    assert "bandwidth" in r["message"]


def test_list_epp_projects_skips_broken_stat(tmp_path, monkeypatch):
    from servers.eda import project_manage as pm
    (tmp_path / "a.epp").write_text("")
    (tmp_path / "b.epp").write_text("")
    orig_stat = Path.stat

    def _stat(self, *a, **k):
        if self.name == "b.epp":
            raise OSError("simulated broken file")
        return orig_stat(self, *a, **k)

    monkeypatch.setattr(Path, "stat", _stat)
    r = pm.list_epp_projects(str(tmp_path))
    assert r["success"] is True
    assert [p["name"] for p in r["projects"]] == ["a"]
    assert r["skipped"] == 1


def test_get_signal_chain_empty_netlist(tmp_path):
    from servers.eda.signal_chain import get_signal_chain
    proj = tmp_path / "p"
    proj.mkdir()
    epp = proj / "p.epp"
    epp.write_text("EDI-PROJECT")
    (proj / "netlist.log").write_text("Options ResourceUsage=yes\n", encoding="utf-8")
    r = get_signal_chain(str(epp))
    assert r["success"] is False
    assert r["error_code"] == "NETLIST_EMPTY"


def test_get_signal_chain_no_source(tmp_path):
    # 无激励源（两端都是负载）时，自动取第一个端口作为起点
    from servers.eda.signal_chain import get_signal_chain
    proj = tmp_path / "p"
    proj.mkdir()
    epp = proj / "p.epp"
    epp.write_text("EDI-PROJECT")
    (proj / "netlist.log").write_text(
        "Attenuator:Attenuator1 N__2 N__3 Loss=X dB\n"
        "Port:TermG1 N__2 0 Num=1 Z=50 Ohm\n"
        "Port:TermG2 N__3 0 Num=2 Z=50 Ohm\n",
        encoding="utf-8",
    )
    r = get_signal_chain(str(epp))
    assert r["success"] is True
    assert [c["instance"] for c in r["chain"]] == ["TermG1", "Attenuator1", "TermG2"]


# ── create_project 新工具 ─────────────────────────────────────

def test_create_project_validation(monkeypatch):
    from servers.eda import project_manage as pm
    # 空名称 → 拒绝
    r = pm.create_project("  ")
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    # 非法字符 → 拒绝
    r = pm.create_project("a/b")
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"


def test_create_project_payload(monkeypatch, tmp_path):
    from servers.eda import project_manage as pm
    from proto import ecserver_pb2
    calls = []

    def _fake(task_type, payload, timeout, max_timeout_seconds=300):
        calls.append((task_type, payload))
        return {"success": True, "status": "SUCCEEDED"}

    monkeypatch.setattr(pm, "call_grpc", _fake)
    # 完整参数（path 用真实存在的目录，否则会被 P9 校验拒绝）
    pm.create_project("demo", author="JGL", path=str(tmp_path))
    assert calls[-1][0] == ecserver_pb2.CREATE_PROJECT
    assert calls[-1][1] == {"name": "demo", "author": "JGL", "path": str(tmp_path)}
    # 只传 name（author/path 空则不进 payload）
    pm.create_project("demo")
    assert calls[-1][1] == {"name": "demo"}


def test_create_project_rejects_missing_path(tmp_path):
    """P9：父目录不存在 → 拒绝，不静默 mkdir（与 switch_workspace 同口径）。"""
    from servers.eda import project_manage as pm
    missing = str(tmp_path / "nonexistent_subdir")
    r = pm.create_project("demo", path=missing)
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"
    assert "不存在" in r["message"]


# ── 读-改-写：读接口的 Value/CurrentUnit 必须能直接回灌（2026-11-27）──


def test_update_accepts_edi_readback_shape():
    """get_schematic_component_info 读回的是 EDI 原生字段（Value/CurrentUnit + 元数据）。

    以前写接口只认 value/unit，把读回的结构原样喂回去必然报
    「参数 Freq[1] 包含多余字段: CurrentUnit, Value」，逼调用方手工改大小写。
    """
    from servers.eda.simulation_components import _prepare_parameters

    wire, err = _prepare_parameters(
        "HarmonicBalance",
        {"Freq[1]": {"Value": "1.0", "CurrentUnit": "GHz", "DefaultUnit": "GHz",
                     "Unit": "None,Hz,kHz,MHz,GHz,THz", "Visible": "true"}},
        "update", allow_empty=False)
    assert err is None, err
    assert wire == {"Freq[1]": {"value": "1.0", "unit": "GHz"}}


def test_update_still_rejects_unknown_field():
    """归一化不能变成"什么都接收"：真正的拼写错误仍要报出来。"""
    from servers.eda.simulation_components import _prepare_parameters

    wire, err = _prepare_parameters(
        "HarmonicBalance", {"Freq[1]": {"valu": "1.0", "CurrentUnit": "GHz"}},
        "update", allow_empty=False)
    assert wire is None
    assert err["error_code"] == "INVALID_PARAMETER_VALUE"
    assert "valu" in err["message"]


# ── /ready 的 build 戳（排查「线上跑的是哪版」）────────────────────

def test_build_info_has_git_sha_and_code_mtime():
    """tools_hash 只覆盖工具名；build 戳要能定位到「代码最新改动时间」。"""
    import start_servers as ss

    info = ss._BUILD_INFO
    assert set(info) == {"git_sha", "code_mtime"}
    assert isinstance(info["git_sha"], str)
    # code_mtime 必须是可解析的时间戳，且不早于 mixer_simulation.py 的 mtime
    stamp = time.mktime(time.strptime(info["code_mtime"], "%Y-%m-%d %H:%M:%S"))
    src = Path(ss.__file__).resolve().parent / "servers" / "simulation_tool" / "mixer_simulation.py"
    assert stamp >= src.stat().st_mtime - 1, (info["code_mtime"], src.stat().st_mtime)


def test_ready_payload_includes_build():
    """/ready 返回用于确认服务版本的 build 信息。"""
    import json

    from starlette.applications import Starlette
    from starlette.requests import Request

    import start_servers as ss

    app = Starlette()
    app.state.mcp_ready = True
    request = Request({"type": "http", "app": app})
    body = json.loads(asyncio.run(ss.ready_check(request)).body)
    assert body["status"] == "ready"
    assert set(body["build"]) == {"git_sha", "code_mtime"}
