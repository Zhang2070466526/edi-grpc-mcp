"""工具注册元数据。每个工具的可见性、检查口径和客户端标记只维护在一处。"""

from __future__ import annotations

from dataclasses import dataclass

from servers.tooling.tool_classify import classify_tool


@dataclass(frozen=True)
class ToolMetadata:
    label: str = ""
    visibility: str = "public"
    access: str = "write"
    readiness: str = ""
    chat: str = "enabled"
    chat_description: str = ""
    annotation_title: str = ""
    history_engine: str = ""
    source_only: bool = False
    soft_ip: bool = False


TOOLS: dict[str, ToolMetadata] = {
    "add_ideal_component": ToolMetadata('加理想器件', visibility='internal', readiness='edi'),
    "add_performance_component": ToolMetadata('放性能器件', visibility='internal', readiness='edi'),
    "add_wire": ToolMetadata('连线', visibility='internal', readiness='edi'),
    "analyze_image": ToolMetadata(
        '分析图片',
        access='read',
        readiness='vision',
        source_only=True,
        chat_description="调用视觉模型分析图片内容（会上传到第三方）。仅用户明确要求分析时调用，显示用 show_image。prompt 参数尽量具体，如'详细描述图中的曲线数据、文字标注、数值范围'",
    ),
    "analyze_mixer_spur": ToolMetadata('混频杂散', visibility='calculation', access='read'),
    "analyze_variables": ToolMetadata('分析变量', readiness='local'),
    "attach_out_component": ToolMetadata('挂载Out器件', visibility='internal', readiness='edi'),
    "batch_query_component_rf_params": ToolMetadata('批量查型号', visibility='internal', access='read', readiness='edi'),
    "build_laspcem_report": ToolMetadata('建报告', readiness='laspcem'),
    "calculate_cascade": ToolMetadata('级联计算'),
    "calculate_rf_dynamic_range": ToolMetadata('动态范围', visibility='calculation', access='read'),
    "calculate_transline": ToolMetadata('传输线计算', visibility='calculation', access='read'),
    "cancel_mixer_simulation": ToolMetadata('取消排队的混频任务', visibility='internal', readiness='local'),
    "capture_schematic": ToolMetadata('截图原理图', visibility='internal', readiness='edi'),
    "check_snp_spec": ToolMetadata('S参数规格验收', visibility='calculation', access='read'),
    "check_tool_readiness": ToolMetadata('查询工具运行条件', visibility='shared', access='read', readiness='local'),
    "clear_schematic": ToolMetadata('清空原理图', visibility='internal', access='destructive', chat='confirm', readiness='edi'),
    "close_edi_project": ToolMetadata(
        '关闭工程',
        visibility='internal',
        access='destructive',
        chat='confirm',
        readiness='edi',
        annotation_title='关闭 EDI 工程',
    ),
    "close_hfss_project": ToolMetadata('关闭HFSS', access='destructive', chat='excluded', annotation_title='关闭 AEDT 工程'),
    "close_laspcem_project": ToolMetadata('关闭LASPCEM', access='destructive', annotation_title='关闭 LASPCEM 工程'),
    "compare_simulation_results": ToolMetadata('对比仿真结果', visibility='internal', readiness='turbocharts'),
    "compare_snp": ToolMetadata('S参数对比', visibility='internal'),
    "create_project": ToolMetadata('创建工程', visibility='internal', readiness='edi'),
    "create_workspace": ToolMetadata('创建工作区', visibility='internal', readiness='edi'),
    "cst_export_farfield": ToolMetadata('CST导出远场方向图', readiness='cst_async', history_engine='cst'),
    "cst_export_farfield_query": ToolMetadata('CST导出远场查询', access='read', readiness='local'),
    "cst_export_snp": ToolMetadata('CST导出S参数', readiness='cst'),
    "cst_get_model_info": ToolMetadata('CST模型信息', access='read', readiness='cst'),
    "cst_list_results": ToolMetadata('CST结果列表', access='read', readiness='cst'),
    "cst_open_project": ToolMetadata('打开CST', readiness='cst'),
    "cst_plot_farfield": ToolMetadata('CST远场图', readiness='local'),
    "cst_scan_folder": ToolMetadata('CST批量体检', readiness='cst'),
    "cst_solve_async": ToolMetadata('CST求解', readiness='cst_async', history_engine='cst'),
    "cst_solve_query": ToolMetadata('CST求解查询', access='read', readiness='local'),
    "cst_task_cancel": ToolMetadata('CST取消任务', access='destructive', annotation_title='取消 CST 任务'),
    "cst_task_list": ToolMetadata('CST任务列表', access='read', readiness='local'),
    "delete_component_from_schematic": ToolMetadata(
        '删除器件',
        visibility='internal',
        access='destructive_once',
        chat='confirm',
        readiness='edi',
        chat_description='按实例名删除任意原理图器件及其连接线；删除直接由 EDI 执行',
    ),
    "delete_wire": ToolMetadata('删除连线', visibility='internal', access='destructive_once', chat='confirm', readiness='edi'),
    "describe_tool": ToolMetadata('查工具', visibility='shared', access='read', readiness='local'),
    "design_chip": ToolMetadata('软IP设计', visibility='internal', readiness='edi', soft_ip=True),
    "design_matching_network": ToolMetadata('匹配网络'),
    "design_schematic_topology": ToolMetadata('拓扑设计', visibility='internal', readiness='edi'),
    "design_wilkinson": ToolMetadata('功分器设计', visibility='calculation', access='read'),
    "draw_chart": ToolMetadata('绘图', visibility='internal', readiness='draw_chart'),
    "export_hfss_snp": ToolMetadata('HFSS导出S参数', readiness='hfss'),
    "export_laspcem_snp": ToolMetadata('导出S参数', readiness='laspcem'),
    "export_project_netlist": ToolMetadata('导出网表', visibility='internal', readiness='edi'),
    "export_schematic_components_to_csv": ToolMetadata('导出器件CSV', visibility='internal', readiness='edi'),
    "export_simulation_report": ToolMetadata('导出报告', visibility='internal', readiness='report'),
    "fetch_artifact": ToolMetadata('取产物', access='read', readiness='local'),
    "filter_order_bandpass": ToolMetadata('带通阶数', visibility='calculation', access='read'),
    "filter_order_bandstop": ToolMetadata('带阻阶数', visibility='calculation', access='read'),
    "filter_order_highpass": ToolMetadata('高通阶数', visibility='calculation', access='read'),
    "filter_order_lowpass": ToolMetadata('低通阶数', visibility='calculation', access='read'),
    "find_netlist_paths": ToolMetadata('网表寻路', visibility='internal', readiness='pathfinder'),
    "get_components_static_params": ToolMetadata('器件固有参数', visibility='internal', access='read', readiness='edi'),
    "get_current_workspace_path": ToolMetadata('当前工作区', visibility='internal', access='read', readiness='edi'),
    "get_current_workspace_summary": ToolMetadata('工作区概要', visibility='internal', access='read', readiness='edi'),
    "get_hfss_analysis_status": ToolMetadata('HFSS仿真状态', access='read', chat='excluded'),
    "get_hfss_project_info": ToolMetadata('HFSS信息', access='read', chat='excluded'),
    "get_hfss_solve_logs": ToolMetadata(access='read', chat='excluded', readiness='local'),
    "get_laspcem_setup": ToolMetadata('求解设置', access='read'),
    "get_mixer_simulation_status": ToolMetadata('查询混频任务', visibility='internal', access='read', readiness='local'),
    "get_model_category_params": ToolMetadata('模型分类', visibility='internal', access='read', readiness='edi'),
    "get_project_summary": ToolMetadata('工程概览', access='read', readiness='local'),
    "get_schematic_component_info": ToolMetadata('查器件详情', visibility='internal', access='read', readiness='edi'),
    "get_schematic_layout_endpoints": ToolMetadata('布局端点', visibility='internal', access='read', readiness='edi'),
    "get_service_logs": ToolMetadata('服务日志', visibility='internal', access='read', readiness='local'),
    "get_service_status": ToolMetadata('服务状态', visibility='internal', access='read', readiness='local'),
    "get_signal_chain": ToolMetadata('信号链追踪', visibility='internal', access='read'),
    "get_simulation_async_result": ToolMetadata('获取仿真结果', visibility='internal', access='read', readiness='local'),
    "get_simulation_async_status": ToolMetadata('查询仿真状态', visibility='internal', access='read', readiness='local'),
    "get_simulation_component_schema": ToolMetadata(
        '控件参数',
        access='read',
        readiness='local',
        chat_description='查询仿真控件支持的参数、类型和单位；配置控件前优先调用',
    ),
    "hfss_task_cancel": ToolMetadata('HFSS取消任务'),
    "hfss_task_list": ToolMetadata('HFSS任务列表', readiness='local'),
    "import_aedt_as_sem": ToolMetadata('导入AEDT', readiness='laspcem'),
    "laspcem_cleanup_orphans": ToolMetadata('清理残留'),
    "laspcem_solve_query": ToolMetadata('求解查询', access='read', readiness='local'),
    "laspcem_task_cancel": ToolMetadata('取消任务', access='destructive', annotation_title='取消 LASPCEM 任务'),
    "laspcem_task_list": ToolMetadata('任务列表', access='read', readiness='local'),
    "launch_aedt": ToolMetadata('启动AEDT', chat='excluded', readiness='hfss_launch'),
    "launch_edi": ToolMetadata('启动EDI', visibility='internal', readiness='edi_executable'),
    "launch_laspcem": ToolMetadata('启动LASPCEM', readiness='laspcem'),
    "list_eda_tasks": ToolMetadata('仿真任务列表', visibility='internal', access='read', readiness='local'),
    "list_epp_projects": ToolMetadata('扫描工程', access='read', readiness='local'),
    "list_ideal_components": ToolMetadata('理想器件', visibility='internal', access='read', readiness='local'),
    "list_result_curves": ToolMetadata('RAW曲线列表', visibility='internal', access='read', readiness='turbocharts'),
    "list_schematic_components": ToolMetadata('实时器件列表', visibility='internal', access='read', readiness='edi'),
    "list_simulation_history": ToolMetadata('跨引擎仿真历史', visibility='shared', access='read', readiness='local'),
    "load_schematic_from_file": ToolMetadata(
        '替换原理图',
        visibility='internal',
        access='destructive',
        chat='confirm',
        readiness='edi',
        annotation_title='整图替换原理图',
    ),
    "modeling_cancel": ToolMetadata('取消建模', access='destructive', readiness='edi', annotation_title='取消建模任务'),
    "modeling_capabilities": ToolMetadata('建模能力', access='read', readiness='edi'),
    "modeling_get": ToolMetadata('建模属性', access='read', readiness='edi'),
    "modeling_get_input_spec": ToolMetadata('建模数据要求', access='read', readiness='edi'),
    "modeling_list_tasks": ToolMetadata('建模任务', access='read', readiness='local'),
    "modeling_run": ToolMetadata('提交建模', readiness='edi'),
    "modeling_status": ToolMetadata('建模进度', access='read'),
    "open_document": ToolMetadata(
        '打开文档',
        access='read',
        readiness='local',
        chat_description='打开本地文档：link 模式生成临时 HTTP 链接，local 模式系统默认程序打开。仅用户明确要求时调用，生成报告后不得自动打开',
    ),
    "open_edi_project": ToolMetadata('打开工程', visibility='internal', readiness='edi'),
    "open_hfss_project": ToolMetadata('打开HFSS', chat='excluded', readiness='hfss_launch'),
    "open_laspcem_project": ToolMetadata('打开LASPCEM', readiness='laspcem'),
    "preflight_mixer_simulation": ToolMetadata('混频仿真预检', visibility='internal', access='read', readiness='local'),
    "quit_aedt": ToolMetadata('退出AEDT', access='destructive', chat='excluded', annotation_title='退出 AEDT 程序'),
    "replace_port_component": ToolMetadata(
        '替换端口',
        visibility='internal',
        access='destructive',
        chat='confirm',
        readiness='edi',
        annotation_title='替换端口器件',
        chat_description='替换端口器件类型（TermG-P_nToneG），服务端保留位置和连线',
    ),
    "replace_schematic_components_from_csv": ToolMetadata(
        '批量替换模型',
        visibility='internal',
        access='destructive',
        chat='confirm',
        readiness='edi',
    ),
    "run_laspcem_solve_async": ToolMetadata('LASPCEM求解', readiness='laspcem_async', history_engine='laspcem'),
    "run_laspcem_solve_batch_async": ToolMetadata('LASPCEM批量求解', readiness='laspcem_async', history_engine='laspcem'),
    "run_mixer_simulation": ToolMetadata('混频仿真', visibility='internal', readiness='mixer'),
    "run_schematic_layout": ToolMetadata(
        '优化布局',
        visibility='internal',
        access='destructive_once',
        chat='confirm',
        readiness='edi',
        annotation_title='原理图优化布局',
    ),
    "run_tr_simulation": ToolMetadata('TR链路仿真', visibility='internal', chat='excluded', readiness='tr'),
    "search_personal_models": ToolMetadata('搜个人模型', visibility='internal', access='read', readiness='edi'),
    "search_public_models": ToolMetadata('搜公共模型', visibility='internal', access='read', readiness='edi'),
    "set_component_active_state": ToolMetadata(
        '设置器件状态',
        visibility='internal',
        readiness='edi',
        chat_description='确定性设置器件状态为 NORMAL、DISABLED 或 SHORTED，不是状态切换',
    ),
    "show_image": ToolMetadata('显示图片', access='read', readiness='local', chat_description='读取本地图片，返回 MCP ImageContent（不要自行生成 MEDIA）'),
    "simulate_netlist": ToolMetadata('仿真网表', visibility='internal', chat='excluded', readiness='edi_ads'),
    "start_hfss_analysis_async": ToolMetadata('HFSS异步仿真', chat='excluded', readiness='hfss_async', history_engine='hfss'),
    "start_mixer_simulation_async": ToolMetadata('提交混频仿真', visibility='internal', readiness='mixer_async', history_engine='mixer'),
    "start_simulation_async": ToolMetadata('启动异步仿真', visibility='internal', readiness='edi_async', history_engine='edi'),
    "switch_workspace": ToolMetadata('切换工作区', visibility='internal', access='destructive', readiness='edi'),
    "turbocharts_convert": ToolMetadata(
        'RAW转曲线图',
        visibility='internal',
        readiness='turbocharts',
        chat_description='ADS RAW 转曲线图和 CSV。linename=<前缀>_<变量名>（dBm_S[2,1]），多条用 & 分隔禁用逗号；变量名大小写要与 RAW 一致。HB 多曲线/VSWR 多曲线会自动拆分 CSV。导出后看 curve_labels 与 warnings',
    ),
    "update_components_from_schematic": ToolMetadata(
        '更新仿真器件',
        visibility='internal',
        readiness='edi',
        chat_description='按实例名更新器件参数。SP/HB/XDB 支持校验，其他类型参数原样发送',
    ),
    "update_schematic_components_transform": ToolMetadata('批量变换', visibility='internal', readiness='edi'),
    "wilkinson_marchand_order": ToolMetadata('功分器阶数', visibility='calculation', access='read'),
}

_DEFAULT = ToolMetadata()


def tool_metadata(name: str) -> ToolMetadata:
    return TOOLS.get(name, _DEFAULT)


def tool_visible(name: str, module: str, mode: int, *, frozen: bool = False) -> bool:
    metadata = tool_metadata(name)
    if frozen and metadata.source_only:
        return False
    if mode == 1:
        return metadata.visibility != "internal"
    if mode == 2:
        return metadata.visibility in {"internal", "calculation", "shared"}
    if mode == 3:
        return not (metadata.soft_ip or classify_tool(module)[0] == "LASPCEM")
    return True
