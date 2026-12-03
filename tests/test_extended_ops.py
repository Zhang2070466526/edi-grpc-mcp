"""9 个新增 gRPC 工具（枚举 27~35）的 payload 构造与校验回归测试。

覆盖：
  workspace_ops.py   create_workspace / switch_workspace / get_current_workspace_path
  model_library.py   add_performance_component
  schematic_ops.py   list_ideal_components / add_ideal_component / clear_schematic / add_wire
所有测试 mock call_grpc，不访问真实 EDI。
"""





# ── 工作区 ──────────────────────────────────────────────────

def test_create_workspace_payload(monkeypatch, fake_caller):
    from servers.eda import workspace_ops as wo
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(wo, "call_grpc", _fake)
    wo.create_workspace("D:/EDI-Workspace-New")
    assert calls[-1][0] == ecserver_pb2.CREATE_WORKSPACE
    assert calls[-1][1] == {"path": "D:/EDI-Workspace-New"}


def test_create_workspace_rejects_empty(monkeypatch, fake_caller):
    from servers.eda import workspace_ops as wo
    monkeypatch.setattr(wo, "call_grpc", lambda *a, **k: {"success": True})
    r = wo.create_workspace("   ")
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"


def test_switch_workspace_payload(monkeypatch, fake_caller, tmp_path):
    from servers.eda import workspace_ops as wo
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(wo, "call_grpc", _fake)
    wo.switch_workspace(str(tmp_path))
    assert calls[-1][0] == ecserver_pb2.SWITCH_WORKSPACE
    assert calls[-1][1] == {"path": str(tmp_path)}


def test_get_current_workspace_path_payload(monkeypatch, fake_caller):
    from servers.eda import workspace_ops as wo
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(wo, "call_grpc", _fake)
    wo.get_current_workspace_path()
    assert calls[-1][0] == ecserver_pb2.GET_CURRENT_WORKSPACE
    assert calls[-1][1] == {}


def test_get_current_workspace_summary_payload(monkeypatch, fake_caller):
    """概要与路径查询一样是空 payload，任务类型必须是 68。"""
    from servers.eda import workspace_ops as wo
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(wo, "call_grpc", _fake)
    wo.get_current_workspace_summary()
    assert calls[-1][0] == ecserver_pb2.GET_CURRENT_WORKSPACE_SUMMARY == 68
    assert calls[-1][1] == {}


def test_get_current_workspace_summary_flattens_models(monkeypatch):
    """models 按子类型分组 → models_flat 摊平成 类型/uuid/名称，并给出两个计数。"""
    from servers.eda import workspace_ops as wo

    def _fake(task_type, payload, timeout, max_timeout_seconds=300):
        return {"success": True, "status": "SUCCEEDED", "details": {
            "workspace_path": "D:/ws",
            "epp_files": ["D:/ws/a.epp", "D:/ws/b.epp"],
            "models": {
                "放大器": [{"uuid": "u1", "name": "MAAD_011047"}],
                "衰减器": [{"uuid": "u2", "name": "ATT-1"}, {"uuid": "u3", "name": "ATT-2"}],
                "结构异常": "not-a-list",
            },
        }}

    monkeypatch.setattr(wo, "call_grpc", _fake)
    details = wo.get_current_workspace_summary()["details"]
    assert details["epp_count"] == 2
    assert details["model_count"] == 3
    assert {"sub_type": "放大器", "uuid": "u1", "name": "MAAD_011047"} in details["models_flat"]
    # 原始分组结构不动，异常分支只跳过不抛错
    assert details["models"]["结构异常"] == "not-a-list"


def test_get_current_workspace_summary_without_details_untouched(monkeypatch):
    """失败响应（无 details）不能被整形改写成半成品。"""
    from servers.eda import workspace_ops as wo
    monkeypatch.setattr(wo, "call_grpc",
                        lambda *a, **k: {"success": False, "message": "EDI 未连接"})
    r = wo.get_current_workspace_summary()
    assert r["success"] is False and "details" not in r


# ── 模型库（性能器件放置）──────────────────────────

def test_add_performance_component_payload(monkeypatch, fake_caller):
    from servers.eda import model_library as ml
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(ml, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(ml, "call_grpc", _fake)
    ml.add_performance_component("C:/test.epp", "12345678-1234-4234-8234-123456789abc", {"x": 0, "y": 0})
    assert calls[-1][0] == ecserver_pb2.ADD_PERFORMANCE_COMPONENT
    assert calls[-1][1] == {"project_path": "C:/test.epp", "component_uuid": "12345678-1234-4234-8234-123456789abc",
                            "position": {"x": 0, "y": 0}}


def test_add_performance_component_rejects_bad_position(monkeypatch, fake_caller):
    from servers.eda import model_library as ml
    monkeypatch.setattr(ml, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(ml, "call_grpc", lambda *a, **k: {"success": True})
    for pos in (None, {"x": 1}, {"x": "1", "y": 2}, {"x": 1, "y": float("inf")}):
        r = ml.add_performance_component("C:/test.epp", "12345678-1234-4234-8234-123456789abc", pos)
        assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS", pos


# ── 原理图扩展（内置器件 / 清空 / 连线）────────────────────────

def test_list_ideal_components_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.list_ideal_components()
    assert calls[-1][0] == ecserver_pb2.LIST_IDEAL_COMPONENTS
    assert calls[-1][1] == {}


def test_add_ideal_component_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.add_ideal_component("C:/test.epp", "R", {"x": 100, "y": 200})
    assert calls[-1][0] == ecserver_pb2.ADD_IDEAL_COMPONENT
    assert calls[-1][1] == {"project_path": "C:/test.epp", "component_type": "R",
                            "position": {"x": 100, "y": 200}}


def test_add_ideal_component_rejects_bad_position(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {"success": True})
    for pos in (None, "x=1", {"x": 1}, {"x": "1", "y": 2}, {"x": 1, "y": float("nan")}):
        r = so.add_ideal_component("C:/test.epp", "R", pos)
        assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS", pos


def test_clear_schematic_requires_confirm(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    # 未确认 → 拒绝，不调用 gRPC
    r = so.clear_schematic("C:/test.epp")
    assert r["success"] is False and r["error_code"] == "CLEAR_CONFIRMATION_REQUIRED"
    assert calls == []
    # 确认 → 调用 CLEAR_SCHEMATIC，payload 仅 project_path（confirm 不进 gRPC）
    so.clear_schematic("C:/test.epp", confirm_clear=True)
    assert calls[-1][0] == ecserver_pb2.CLEAR_SCHEMATIC
    assert calls[-1][1] == {"project_path": "C:/test.epp"}


def test_add_wire_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.add_wire("C:/test.epp", "R1", 0, "C1", 1)
    assert calls[-1][0] == ecserver_pb2.ADD_WIRE
    assert calls[-1][1] == {
        "project_path": "C:/test.epp",
        "first_instance_name": "R1", "first_pin_index": 0,
        "second_instance_name": "C1", "second_pin_index": 1,
    }


def test_add_wire_rejects_bad_pin_index(monkeypatch):
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {"success": True})
    for bad in (-1, 2147483648, 1.5, "0", True):
        r = so.add_wire("C:/test.epp", "R1", bad, "C1", 0)
        assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS", bad


def test_attach_out_component_rejects_bool_pin_index(monkeypatch):
    from servers.eda import simulation_components as sc
    monkeypatch.setattr(sc, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(sc, "call_project_grpc", lambda *a, **k: {"success": True})
    r = sc.attach_out_component("C:/test.epp", "U1", pin_index=True)
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"


# ── 批量器件变换（枚举 64）──────────────────────────

def test_update_transform_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.update_schematic_components_transform("C:/test.epp", [
        {"instance_name": "R1", "position": {"x": 100, "y": 200}, "rotation_deg": 90,
         "mirrored_horizontal": True},
        {"uuid": "11111111-1111-4111-8111-111111111111", "position": {"x": 300, "y": 200}},
    ])
    assert calls[-1][0] == ecserver_pb2.UPDATE_SCHEMATIC_COMPONENTS_TRANSFORM
    # payload 保持最小：不带顶层 sub_type / filters（2026-11-13 实测二者均非必填，
    # 曾经缺 sub_type 报错是 EDI 那次实例的问题，重启后消失）
    assert calls[-1][1] == {
        "project_path": "C:/test.epp",
        "components": [
            {"instance_name": "R1", "position": {"x": 100, "y": 200}, "rotation_deg": 90,
             "mirrored_horizontal": True},
            {"uuid": "11111111-1111-4111-8111-111111111111", "position": {"x": 300, "y": 200}},
        ],
    }


def test_update_transform_rejects_bad_input(monkeypatch):
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {"success": True})
    bad_cases = [
        [],                                                  # 空数组
        [{"position": {"x": 1, "y": 2}}],                    # 缺 uuid/instance_name
        [{"instance_name": "R1"}],                           # 缺变换字段
        [{"uuid": "not-a-uuid", "position": {"x": 1, "y": 2}}],  # uuid 非法
        [{"instance_name": "R1", "rotation_deg": "90"}],     # rotation 非数值
        [{"instance_name": "R1", "mirrored_horizontal": "true"}],  # 镜像非布尔
        [{"instance_name": "R1", "position": {"x": 1}}],     # position 缺 y
        [{"instance_name": "R1", "position": {"x": 2e9, "y": 0}}],  # position 越界（>1e9）
    ]
    for components in bad_cases:
        r = so.update_schematic_components_transform("C:/test.epp", components)
        assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS", components


def test_update_transform_null_identifier_falls_back(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.update_schematic_components_transform("C:/test.epp", [
        {"uuid": None, "instance_name": "R1", "position": {"x": 100, "y": 200}},
        {"uuid": "11111111-1111-4111-8111-111111111111", "instance_name": None,
         "rotation_deg": 90},
    ])
    comps = calls[-1][1]["components"]
    assert comps[0] == {"instance_name": "R1", "position": {"x": 100, "y": 200}}
    assert comps[1] == {"uuid": "11111111-1111-4111-8111-111111111111", "rotation_deg": 90}


# ── ENV-1（2026-11-30）：业务数据搬到顶层，details 丢弃 ──────

def test_update_transform_lifts_components_to_top(monkeypatch):
    """gRPC 信封 details{project_path, component_count, components} → 顶层 + total。"""
    from servers.eda import schematic_ops as so

    def _fake(task_type, payload, timeout, max_timeout_seconds=300):
        return {"success": True, "status": "SUCCEEDED",
                "details": {"project_path": payload["project_path"], "component_count": 1,
                            "components": [{"instance_name": "R1"}]}}

    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    r = so.update_schematic_components_transform(
        "C:/test.epp", [{"instance_name": "R1", "position": {"x": 1, "y": 2}}])
    assert "details" not in r and "component_count" not in r
    assert r["components"] == [{"instance_name": "R1"}] and r["total"] == 1
    assert r["project_path"] == "C:/test.epp"


def test_update_transform_failure_keeps_details(monkeypatch):
    """失败时 details（诊断）必须原样保留，且不得凭空长出 components/total。"""
    from servers.eda import schematic_ops as so

    def _fake(task_type, payload, timeout, max_timeout_seconds=300):
        return {"success": False, "status": "FAILED", "message": "components[0]: component not found",
                "details": {"failures": ["components[0]: component not found"],
                            "components": [], "component_count": 0}}

    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    r = so.update_schematic_components_transform(
        "C:/test.epp", [{"instance_name": "NO_SUCH", "position": {"x": 1, "y": 2}}])
    assert r["success"] is False
    assert r["details"]["failures"] == ["components[0]: component not found"]
    assert "total" not in r and "components" not in r


# ── delete_wire / 布局优化（71/72） ──────────────────────

def test_delete_wire_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.delete_wire("C:/test.epp", "R1", 0, "C1", 1)
    assert calls[-1][0] == ecserver_pb2.DELETE_WIRE
    assert calls[-1][1] == {
        "project_path": "C:/test.epp",
        "first_instance_name": "R1", "first_pin_index": 0,
        "second_instance_name": "C1", "second_pin_index": 1,
    }


def test_delete_wire_rejects_bad_pin_index(monkeypatch):
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {"success": True})
    for bad in (-1, 2147483648, 1.5, "0", True):
        r = so.delete_wire("C:/test.epp", "R1", bad, "C1", 0)
        assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS", bad
    r = so.delete_wire("C:/test.epp", "R1", 0, "R1", 0)
    assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS"


def test_get_schematic_layout_endpoints_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.get_schematic_layout_endpoints("C:/test.epp")
    assert calls[-1][0] == ecserver_pb2.OPTIMIZE_SCHEMATIC_LAYOUT
    assert calls[-1][1] == {"project_path": "C:/test.epp", "action": "get"}


def test_run_schematic_layout_payload(monkeypatch, fake_caller):
    from servers.eda import schematic_ops as so
    ecserver_pb2, calls, _fake = fake_caller
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", _fake)
    so.run_schematic_layout("C:/test.epp", [{"chain_index": 1, "endpoint_instance_name": "Term1"}])
    assert calls[-1][0] == ecserver_pb2.OPTIMIZE_SCHEMATIC_LAYOUT
    assert calls[-1][1] == {
        "project_path": "C:/test.epp", "action": "run",
        "chains": [{"chain_index": 1, "endpoint_instance_name": "Term1"}],
    }


def test_run_schematic_layout_rejects_bad_chains(monkeypatch):
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {"success": True})
    for chains in (
        [],
        [{"chain_index": 0, "endpoint_instance_name": "T1"}],
        [{"chain_index": "1", "endpoint_instance_name": "T1"}],
        [{"chain_index": 1, "endpoint_instance_name": ""}],
        [{"chain_index": 1, "endpoint_instance_name": "T1"},
         {"chain_index": 1, "endpoint_instance_name": "T2"}],
        [{"endpoint_instance_name": "T1"}],
    ):
        r = so.run_schematic_layout("C:/test.epp", chains)
        assert r["success"] is False and r["error_code"] == "INVALID_PARAMETERS", chains


def test_get_schematic_layout_endpoints_lifts_chains(monkeypatch):
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED",
        "details": {"action": "get", "chain_count": 2,
                    "chains": [{"chain_index": 1, "endpoint_instance_names": ["Term1", "Term2"]},
                               {"chain_index": 2, "endpoint_instance_names": []}]},
    })
    r = so.get_schematic_layout_endpoints("C:/test.epp")
    assert r["success"] is True
    assert r["chains"] == [
        {"chain_index": 1, "endpoint_instance_names": ["Term1", "Term2"]},
        {"chain_index": 2, "endpoint_instance_names": []},
    ]
    assert r["total"] == 2
    assert "details" not in r


def test_get_schematic_layout_endpoints_zero_chains_not_runnable(monkeypatch):
    """chain_count=0（原理图没有可布局链路）不能报 runnable=True。"""
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED",
        "details": {"action": "get", "chain_count": 0, "chains": []},
    })
    r = so.get_schematic_layout_endpoints("C:/test.epp")
    assert r["success"] is True
    assert r["total"] == 0 and r["chains"] == []
    assert r["runnable"] is False
    assert "没有可布局的链路" in r["warning"]
    assert "chains_without_endpoints" not in r


def test_get_schematic_layout_endpoints_marks_empty_candidate_chains(monkeypatch):
    """任一条链路缺端点候选时 runnable=False 并给出空候选链路编号。"""
    from servers.eda import schematic_ops as so
    monkeypatch.setattr(so, "require_project_path", lambda p: (p, None))
    monkeypatch.setattr(so, "call_grpc", lambda *a, **k: {
        "success": True, "status": "SUCCEEDED",
        "details": {"action": "get", "chain_count": 2, "chains": [
            {"chain_index": 1, "endpoint_instance_names": ["TermG1"]},
            {"chain_index": 3, "endpoint_instance_names": []},
        ]},
    })
    r = so.get_schematic_layout_endpoints("C:/test.epp")
    assert r["runnable"] is False
    assert r["chains_without_endpoints"] == [3]
    assert "链路 [3]" in r["warning"]
