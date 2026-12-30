"""测试工具注册完整性。"""




def test_all_tools_registered():
    from start_servers import mcp
    tools = list(mcp._tool_manager._tools.keys())
    required = [
        "list_epp_projects", "create_project", "open_edi_project", "close_edi_project",
        "get_project_summary",
        "simulate_netlist",
        "compare_simulation_results",
        "start_simulation_async", "get_simulation_async_status", "get_simulation_async_result",
        "list_eda_tasks",
        "export_project_netlist", "capture_schematic", "get_signal_chain",
        "replace_schematic_components_from_csv", "launch_edi", "get_service_status",
        "get_service_logs",
        "list_result_curves", "turbocharts_convert",
        "show_image", "analyze_image", "analyze_variables",
        "open_document",
        "get_simulation_component_schema",
        "update_components_from_schematic", "delete_component_from_schematic",
        "set_component_active_state",
        "replace_port_component", "attach_out_component",
        "load_schematic_from_file", "update_schematic_components_transform",
        "list_schematic_components", "get_schematic_component_info",
        "get_components_static_params", "batch_query_component_rf_params",
        "get_model_category_params", "search_public_models", "search_personal_models",
        "list_ideal_components", "create_workspace", "switch_workspace",
        "get_current_workspace_path", "get_current_workspace_summary",
        "add_performance_component",
        "add_ideal_component", "clear_schematic", "add_wire", "delete_wire",
        "get_schematic_layout_endpoints", "run_schematic_layout",
        "design_schematic_topology",
        "export_schematic_components_to_csv",
        "design_chip",
        "modeling_capabilities", "modeling_get", "modeling_get_input_spec",
        "modeling_run", "modeling_status", "modeling_list_tasks", "modeling_cancel",
        "open_hfss_project", "close_hfss_project", "launch_aedt", "quit_aedt",
        "get_hfss_project_info", "export_hfss_snp",
        "launch_laspcem", "open_laspcem_project", "import_aedt_as_sem",
        "run_laspcem_solve_async", "run_laspcem_solve_batch_async", "laspcem_solve_query",
        "laspcem_task_cancel", "laspcem_task_list",
        "export_laspcem_snp", "build_laspcem_report", "get_laspcem_setup",
        "laspcem_cleanup_orphans",
        "close_laspcem_project",
        "start_hfss_analysis_async", "get_hfss_analysis_status",
        "get_hfss_solve_logs",
        "hfss_task_list", "hfss_task_cancel",
        "cst_solve_async", "cst_solve_query", "cst_export_snp",
        "cst_export_farfield", "cst_export_farfield_query",
        "cst_get_model_info", "cst_scan_folder", "cst_list_results", "cst_open_project", "cst_plot_farfield",
        "cst_task_list", "cst_task_cancel",
        "fetch_artifact",
        "calculate_transline", "design_wilkinson", "design_matching_network",
        "filter_order_lowpass", "filter_order_highpass", "filter_order_bandstop",
        "filter_order_bandpass",
        "wilkinson_marchand_order",
        "export_simulation_report", "run_tr_simulation",
        "run_mixer_simulation",
        "start_mixer_simulation_async", "get_mixer_simulation_status", "cancel_mixer_simulation",
        "preflight_mixer_simulation",
        "analyze_mixer_spur", "calculate_rf_dynamic_range", "calculate_cascade",
        "compare_snp", "check_snp_spec",
        "draw_chart",
        "find_netlist_paths",
        "describe_tool",
        "list_simulation_history", "check_tool_readiness",
    ]
    assert len(tools) == len(required), f"expected {len(required)} tools, got {len(tools)} ({sorted(tools)})"
    for name in required:
        assert name in tools, f"missing tool: {name}"


def test_relocated_tools_keep_their_groups():
    from start_servers import mcp
    from servers.tooling.tool_classify import classify_tool

    expected = {
        "describe_tool": ("自描述", "工具查询"),
        "list_simulation_history": ("自描述", "任务与运行条件"),
        "check_tool_readiness": ("自描述", "任务与运行条件"),
        "compare_snp": ("本地纯计算", "射频链路"),
        "check_snp_spec": ("本地纯计算", "射频链路"),
    }
    for name, group in expected.items():
        tool = mcp._tool_manager.get_tool(name)
        assert tool is not None, name
        assert classify_tool(tool.fn.__module__) == group, name


def test_grpc_timeout_limits():
    from servers.eda.grpc_client import call_grpc
    r = call_grpc(1, {}, 99999, max_timeout_seconds=300)
    assert r["success"] is False
    assert r["error_code"] == "INVALID_PARAMETERS"


def test_chat_tool_map_consistency():
    """CHAT_TOOL_MAP 的每个工具都已在 MCP 注册，且与 CHAT_TOOLS_SCHEMA 一致。"""
    from start_servers import mcp
    mcp_tools = set(t.name for t in mcp._tool_manager._tools.values())

    from servers.chat.service import CHAT_TOOL_MAP, CHAT_TOOLS_SCHEMA
    schema_names = set(t["function"]["name"] for t in CHAT_TOOLS_SCHEMA)
    map_names = set(CHAT_TOOL_MAP.keys())

    # MAP ⊂ MCP
    only_in_map = map_names - mcp_tools
    assert not only_in_map, f"Chat MAP 中有未在 MCP 注册的工具: {sorted(only_in_map)}"

    # MAP ↔ SCHEMA 必须一致
    only_in_map_vs_schema = map_names - schema_names
    only_in_schema = schema_names - map_names
    assert not only_in_map_vs_schema, f"MAP 中有 SCHEMA 没有的工具: {sorted(only_in_map_vs_schema)}"
    assert not only_in_schema, f"SCHEMA 中有 MAP 没有的工具: {sorted(only_in_schema)}"


def test_mcp_only_tools_are_expected():
    """MCP 独有的工具应该是已知的非 Chat 工具（同步仿真、ANSYS COM 等）。"""
    from start_servers import mcp
    mcp_tools = set(t.name for t in mcp._tool_manager._tools.values())

    from servers.chat.service import _auto_build_chat_tools
    # 直接现构建（而非模块级 CHAT_TOOL_MAP），避免 import 顺序导致 map 早于部分工具注册
    chat_tools = set(_auto_build_chat_tools()[0].keys())

    mcp_only = mcp_tools - chat_tools
    expected = {
        "simulate_netlist",           # 需要本地网表文件
        "open_hfss_project",          # ANSYS COM 依赖
        "close_hfss_project",
        "launch_aedt",
        "quit_aedt",
        "get_hfss_project_info",
        "start_hfss_analysis_async",
        "get_hfss_analysis_status",
        "get_hfss_solve_logs",        # 只能按 task_id 查，Chat 里拿不到 HFSS task_id
        "run_tr_simulation",          # 直接调 TR_Simulator.exe，同步阻塞 ADS 仿真
    }
    unexpected = mcp_only - expected
    assert not unexpected, (
        f"MCP 独有的非预期工具（需要在 Chat 中注册或添加到 expected 列表）: "
        f"{sorted(unexpected)}"
    )


def test_tool_count_dynamic():
    """工具数量应为动态统计，不为零即可。"""
    from start_servers import mcp
    count = len(mcp._tool_manager._tools)
    assert count > 30, f"工具数量异常少: {count}"


def test_destructive_tools_in_map():
    """破坏性工具必须同时在 MCP 和 Chat MAP 中。"""
    from start_servers import mcp
    mcp_tools = set(t.name for t in mcp._tool_manager._tools.values())

    from servers.chat.service import _DESTRUCTIVE_CHAT_TOOLS
    missing = _DESTRUCTIVE_CHAT_TOOLS - mcp_tools
    assert not missing, f"破坏性工具未在 MCP 注册: {sorted(missing)}"


def test_all_tool_params_have_description():
    """每个工具 inputSchema 的每个参数都应有 description（由 schema_descriptions 注入）。

    防止以后新增工具时忘了写 docstring 的 Args: 段，导致参数 description 缺失、
    标准 MCP 客户端「看不懂参数」。
    """
    from start_servers import mcp
    missing: dict[str, list[str]] = {}
    for name, tool in sorted(mcp._tool_manager._tools.items()):
        params = getattr(tool, "parameters", {})
        if not isinstance(params, dict):
            continue
        properties = params.get("properties", {})
        if not isinstance(properties, dict):
            continue
        bare = [
            p for p, f in properties.items()
            if isinstance(f, dict) and not f.get("description")
        ]
        if bare:
            missing[name] = bare
    assert not missing, (
        f"以下工具的参数缺少 inputSchema description（请在 docstring 补 Args: 段）: {missing}"
    )


def test_tool_descriptions_are_concise():
    """工具 description 应只含首行摘要，不含 用法/Args/Returns 整段。

    防止 description 被塞进全文 docstring，导致 LLM 工具选择上下文膨胀、语义搜索噪声大。
    """
    from start_servers import mcp
    bad: dict[str, str] = {}
    for name, tool in sorted(mcp._tool_manager._tools.items()):
        desc = getattr(tool, "description", "") or ""
        if "\n\n" in desc or any(kw in desc for kw in ("用法:", "Args:", "Returns:")):
            bad[name] = desc[:60]
    assert not bad, f"以下工具 description 未截断（仍含多段或用法/Args/Returns）: {bad}"


if __name__ == "__main__":
    test_all_tools_registered()
    test_grpc_timeout_limits()
    test_chat_tool_map_consistency()
    test_mcp_only_tools_are_expected()
    test_tool_count_dynamic()
    test_destructive_tools_in_map()
    test_all_tool_params_have_description()
    print("test_tool_registry.py: all passed")
