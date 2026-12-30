"""Curated arguments for HTTP documentation, using disposable example projects."""


_ROOT = "D:/MCP-Sandbox"
_EPP = f"{_ROOT}/edi/demo/demo.epp"
_AEDT = f"{_ROOT}/hfss/demo.aedt"
_CST = f"{_ROOT}/cst/demo.cst"
_SEM = f"{_ROOT}/laspcem/demo.sem"
_COMPONENT_UUID = "11111111-1111-4111-8111-111111111111"


ARGUMENT_EXAMPLES = {
    # EDI projects, models and workspace
    "list_epp_projects": {"folder_path": f"{_ROOT}/edi"},
    "create_project": {"name": "PostmanDemo", "path": f"{_ROOT}/edi"},
    "close_edi_project": {"project_path": _EPP, "need_save": False},
    "get_project_summary": {"project_path": _EPP, "include_latest_result": True},
    "analyze_variables": {"project_path": _EPP},
    "list_schematic_components": {"project_path": _EPP, "summary_only": True, "limit": 20, "offset": 0},
    "get_schematic_component_info": {"project_path": _EPP, "instance_name": ["R1", "R2"]},
    "get_components_static_params": {"component_uuids": [_COMPONENT_UUID]},
    "batch_query_component_rf_params": {"model_name_list": ["MAAD_008866"]},
    "get_model_category_params": {"categories_only": False},
    "search_personal_models": {"sub_type": "62", "limit": 5},
    "add_performance_component": {
        "project_path": _EPP, "component_uuid": _COMPONENT_UUID, "position": {"x": 200, "y": 100},
    },
    "replace_schematic_components_from_csv": {
        "project_path": _EPP, "input_csv_path": f"{_ROOT}/edi/model-replacements.csv",
    },
    "create_workspace": {"path": f"{_ROOT}/edi-workspace"},
    "switch_workspace": {"path": f"{_ROOT}/edi-workspace"},
    "get_current_workspace_path": {},
    "get_current_workspace_summary": {},
    # EDI schematics, simulation and diagnostics
    "get_simulation_component_schema": {"component_type": "SParameter"},
    "list_ideal_components": {},
    "clear_schematic": {"project_path": _EPP, "confirm_clear": True},
    "delete_wire": {
        "project_path": _EPP, "first_instance_name": "R1", "first_pin_index": 0,
        "second_instance_name": "R2", "second_pin_index": 0,
    },
    "get_schematic_layout_endpoints": {"project_path": _EPP},
    "run_schematic_layout": {
        "project_path": _EPP, "chains": [{"chain_index": 1, "endpoint_instance_name": "TermG2"}],
    },
    "attach_out_component": {"project_path": _EPP, "target_instance_name": "R1", "pin_index": 0},
    "delete_component_from_schematic": {"project_path": _EPP, "instance_name": "R1"},
    "load_schematic_from_file": {
        "project_path": _EPP, "schematic_path": f"{_ROOT}/edi/source/schematics/main/schematic.ep",
    },
    "replace_port_component": {
        "project_path": _EPP, "target_instance_name": "TermG1", "replacement_component_type": "P_nToneG",
    },
    "set_component_active_state": {"project_path": _EPP, "instance_name": "R1", "state": "DISABLED"},
    "export_project_netlist": {"project_path": _EPP},
    "capture_schematic": {"project_path": _EPP},
    "export_schematic_components_to_csv": {"project_path": _EPP},
    "get_signal_chain": {"project_path": _EPP},
    "start_simulation_async": {"project_path": _EPP, "log_source": "postman"},
    "get_simulation_async_result": {"task_id": "<EDI 仿真 task_id>"},
    "simulate_netlist": {"netlist_path": f"{_ROOT}/edi/demo/netlist.log"},
    "list_eda_tasks": {"status": "RUNNING"},
    "launch_edi": {"wait_for_grpc": True, "timeout_seconds": 30},
    "get_service_status": {},
    "get_service_logs": {"source": "mcp", "lines": 30, "level": "WARN"},
    # Model fitting
    "modeling_capabilities": {"general_type": 29, "include_parameter_schema": True},
    "modeling_get": {"general_type": 29, "sub_type": 62, "model_type": "fitting"},
    "modeling_get_input_spec": {"general_type": 29, "sub_type": 62},
    "modeling_run": {
        "model_type": "fitting", "library_path": f"{_ROOT}/eda-models/Postman.V.1.0.lib",
        "name": "PostmanLna", "version": "1.0.0", "general_type": 29, "sub_type": 62,
        "modeling_config": {
            "Type": "nonlinear",
            "Algorithm": {"name": "IAPEO", "pop-size": 5, "max-iter": 10, "num-process": 1},
            "Datas": [{
                "ID": "product0", "productName": "LNA demo",
                "S-Param": [f"{_ROOT}/measurements/lna.s2p"],
                "P1dB": [f"{_ROOT}/measurements/lna_p1db.csv"], "NF": [f"{_ROOT}/measurements/lna_nf.csv"],
                "Temp": [25], "Bits": [], "Power": [],
            }],
        },
    },
    "modeling_status": {"task_id": "<建模 task_id>", "wait_seconds": 0},
    "modeling_cancel": {"task_id": "<建模 task_id>"},
    "modeling_list_tasks": {"status": "RUNNING"},
    # HFSS / AEDT
    "launch_aedt": {"timeout_seconds": 30},
    "close_hfss_project": {"project_name": "demo", "project_path": _AEDT, "save_before_close": False},
    "quit_aedt": {"force": False, "confirm": False},
    "get_hfss_project_info": {},
    "start_hfss_analysis_async": {
        "project_path": _AEDT, "design_name": "HFSSDesign1", "setup_name": "Setup1",
        "save_before_run": False, "close_aedt_when_done": False,
    },
    "get_hfss_analysis_status": {"task_id": "<HFSS 求解 task_id>", "wait_seconds": 0},
    "get_hfss_solve_logs": {"task_id": "<HFSS 求解 task_id>", "max_messages": 50},
    "export_hfss_snp": {
        "project_path": _AEDT, "design_name": "HFSSDesign1", "setup_name": "Setup1", "sweep_name": "Sweep",
    },
    "hfss_task_list": {},
    "hfss_task_cancel": {"task_id": "<HFSS 求解 task_id>"},
    # CST
    "cst_get_model_info": {"model_path": _CST},
    "cst_scan_folder": {"folder_path": f"{_ROOT}/cst"},
    "cst_list_results": {"model_path": _CST},
    "cst_open_project": {"model_path": _CST},
    "cst_solve_query": {"task_id": "<CST 求解 task_id>", "wait_seconds": 0},
    "cst_export_snp": {"model_path": _CST, "ref_z": 50},
    "cst_export_farfield": {"model_path": _CST},
    "cst_export_farfield_query": {"task_id": "<CST 远场导出 task_id>", "wait_seconds": 0},
    "cst_plot_farfield": {"txt_path": f"{_ROOT}/artifacts/farfield.txt", "cut": "phi=0"},
    "cst_task_list": {},
    "cst_task_cancel": {"task_id": "<CST 任务 task_id>"},
    # LASPCEM
    "launch_laspcem": {},
    "open_laspcem_project": {"sem_path": _SEM, "force_new_instance": False},
    "close_laspcem_project": {"sem_path": _SEM, "force": False, "include_script_sessions": False},
    "import_aedt_as_sem": {"aedt_path": _AEDT, "output_dir": f"{_ROOT}/laspcem", "ansys_version": "2020.2"},
    "get_laspcem_setup": {"sem_path": _SEM},
    "run_laspcem_solve_async": {"sem_path": _SEM, "then_export": True},
    "run_laspcem_solve_batch_async": {"sem_paths": [_SEM, f"{_ROOT}/laspcem/demo2.sem"], "then_export": True},
    "laspcem_solve_query": {"task_id": "<LASPCEM 求解 task_id>", "wait_seconds": 0},
    "laspcem_task_list": {},
    "laspcem_task_cancel": {"task_id": "<LASPCEM 求解 task_id>"},
    "laspcem_cleanup_orphans": {"sem_path": _SEM, "dry_run": True, "include_unattributed": False},
    "export_laspcem_snp": {"sem_path": _SEM},
    "build_laspcem_report": {"sem_path": _SEM, "report_name": "PostmanSParameters"},
    # RF, mixed simulation status and tool discovery
    "design_matching_network": {"source_impedance_ohm": 50, "load_impedance_ohm": 100, "freq_ghz": 2.45},
    "calculate_cascade": {"stages": [{"gain_db": 15, "nf_db": 2}, {"gain_db": -3, "nf_db": 3}]},
    "compare_snp": {
        "paths": [f"{_ROOT}/artifacts/hfss.s2p", f"{_ROOT}/artifacts/laspcem.s2p"],
        "labels": ["HFSS", "LASPCEM"], "renormalize_to": 50,
    },
    "get_mixer_simulation_status": {"task_id": "<混频仿真 task_id>", "detail": "summary"},
    "cancel_mixer_simulation": {"task_id": "<混频仿真 task_id>"},
    "describe_tool": {"name": "run_mixer_simulation"},
    # Files and visual analysis
    "show_image": {"image_path": f"{_ROOT}/artifacts/schematic.png"},
    "analyze_image": {
        "image_path": f"{_ROOT}/artifacts/gain.png", "prompt": "请说明坐标轴、峰值和曲线变化。",
    },
    "open_document": {"file_path": f"{_ROOT}/artifacts/report.pdf", "mode": "link"},
    "fetch_artifact": {"file_path": f"{_ROOT}/artifacts/hfss.s2p"},
}


EXAMPLE_NOTES = {
    "analyze_image": "需配置视觉模型。调用会向该模型服务发送图片，只使用可共享的测试图片。",
    "clear_schematic": "会清空指定工程的原理图。仅对已备份的测试工程使用确认参数。",
    "close_hfss_project": "示例关闭指定测试工程且不保存。执行前确认未保存改动已妥善处理。",
    "get_components_static_params": "将示例 UUID 换成 get_schematic_component_info 返回的 component_uuid。",
    "add_performance_component": "将示例 UUID 换成当前工作区摘要中的性能模型 UUID。",
    "import_aedt_as_sem": "将 ansys_version 改为源 AEDT 文件对应的版本。",
    "laspcem_cleanup_orphans": "此请求只预览该测试工程的残留进程，dry_run=true 不终止进程。",
    "modeling_run": "先用 modeling_get_input_spec 核对实际型号需要的数据与算法配置，并确认目标库已存在。",
    "quit_aedt": "此示例适用于由服务启动的 AEDT。退出影响该 AEDT 实例中的所有工程。",
    "run_schematic_layout": "示例为单链路工程。多链路时以 get_schematic_layout_endpoints 的结果填全 chains。",
}
