# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec — EDA MCP 本地服务打包
# 目录模式，对 NumPy/Matplotlib/gRPC 兼容性最好

import os
import sys
from pathlib import Path

block_cipher = None
root = Path(SPECPATH).parent

# VC++ 运行库：msvcp140 系列（C++ 标准库）。PyInstaller 只自动带 vcruntime140，
# 不带 msvcp140；grpcio / protobuf / matplotlib 等 C++ 扩展需要它。
# Win7 目标机若没装 VC++ redist，会因缺 msvcp140 加载失败，故打包时一并带上。
_sys32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
_msvc_dlls = [
    (str(_sys32 / "msvcp140.dll"), "."),
    (str(_sys32 / "msvcp140_1.dll"), "."),
    (str(_sys32 / "msvcp140_2.dll"), "."),
    (str(_sys32 / "msvcp140_atomic_wait.dll"), "."),
]

# scipy 子模块多、带动态库；只写两条 hiddenimports 会漏收 —— 2026-10-20 实测：包内
# _internal/scipy 目录齐全却 import 失败，3 个阶数评估工具全报 DEPENDENCY_MISSING。
# 用官方 collect_all 一次收全（datas / binaries / hiddenimports 三份都要并入）。
from PyInstaller.utils.hooks import collect_all, collect_submodules

_scipy_datas, _scipy_binaries, _scipy_hiddenimports = collect_all("scipy")

# 手维护 servers.* 的 hiddenimports 会漂移（漏新模块 / 留已删模块 ⇒ 源码 vs 打包工具割裂）。
# 这里按 .py 文件现扫 servers 包下全部子模块，一劳永逸；下面再留几处显式项仅作历史注释。
_servers_submodules = collect_submodules("servers")

a = Analysis(
    # 入口必须是 edi_entry.py：它在 import start_servers 之前拦截 `--com-child`，
    # 让冻结产物同时充当 COM 隔离子进程的"解释器"（包内没有 python.exe）。
    [str(root / 'edi_entry.py')],
    pathex=[str(root)],
    binaries=_msvc_dlls + _scipy_binaries,
    datas=_scipy_datas + [
        (str(root / 'servers' / 'chat' / 'index.html'), 'servers/chat'),
        (str(root / 'servers' / 'chat' / 'tool_browser.html'), 'servers/chat'),
        (str(root / 'servers' / 'eda' / 'simulation_component_catalog.json'), 'servers/eda'),
        (str(root / 'servers' / 'cst' / 'cst_worker.py'), 'servers/cst'),
        (str(root / 'servers' / 'ansys' / 'com_child.py'), 'servers/ansys'),
        (str(root / 'servers' / 'turbocharts' / 'RAW 转图像工具使用说明.txt'), 'servers/turbocharts'),
        # simulation_tool 的 5 份说明 .md → 打包后经 edi://reference/*-guide Resource 供 agent 读
        (str(root / 'servers' / 'simulation_tool' / 'Mixer_Simulator使用说明.md'), 'servers/simulation_tool'),
        (str(root / 'servers' / 'simulation_tool' / 'TR_Simulator使用说明.md'), 'servers/simulation_tool'),
        (str(root / 'servers' / 'simulation_tool' / 'Netlist_Pathfinder使用说明.md'), 'servers/simulation_tool'),
        (str(root / 'servers' / 'simulation_tool' / 'Report_Exporter使用说明.md'), 'servers/simulation_tool'),
        (str(root / 'servers' / 'simulation_tool' / 'xy_chart(drawtool)使用说明.md'), 'servers/simulation_tool'),
        # 射频纯计算的公式推导说明（源码态随包，冻结态必须收进 datas 否则「见 .md」悬空）
        (str(root / 'servers' / 'rf_analysis' / '混频杂散分析说明.md'), 'servers/rf_analysis'),
        (str(root / 'servers' / 'rf_analysis' / '射频链路灵敏度与动态范围计算说明.md'), 'servers/rf_analysis'),
    ],
    hiddenimports=[
        # 自动收集 servers 下全部子模块（含以后新增的工具模块，防手维护漏收）
        *_servers_submodules,
        # MCP 核心
        'servers',
        'servers.tooling.registry_server',
        # edi_entry.py 在函数内 import（静态分析能抓到，仍显式列出防漏）
        'start_servers',

        # Chat 模块
        'servers.chat',
        'servers.chat.service',
        'servers.chat.routes',

        # MCP Resources & Prompts（子模块由 collect_submodules 覆盖）
        'servers.resources_prompts',

        # EDA 工具
        'servers.eda',
        'servers.eda.config',
        'servers.eda.grpc_client',
        'servers.eda.project_manage',
        'servers.eda.simulation',
        'servers.eda.simulation_components',
        'servers.eda.design_export',
        'servers.eda.model_replace',
        'servers.eda.edi_launcher',

        # TurboCharts 工具
        'servers.turbocharts',
        'servers.turbocharts.config',
        'servers.turbocharts.convert_raw',
        'servers.turbocharts.compare_results',

        # ANSYS 工具
        'servers.ansys',
        'servers.ansys.config',
        'servers.ansys.project_manage',
        'servers.ansys.run_analysis',
        'servers.ansys.tasks',
        # ⚠️ 冻结态由 `edi_mcp_server.exe --com-child` 走到这个模块（edi_entry.py 里
        # 函数内 import）。漏收 ⇒ 打包后 export_snp/open/state 报 ModuleNotFoundError。
        'servers.ansys.com_child',
        # com_child 与 config 都 `from servers.ansys import aedt_procs`（空壳/版本/ProgID 公共层）。
        # config 是模块级 import，静态分析能抓到；com_child 也放在模块级（try/except 兜脚本直跑），
        # 但 `--com-child` 是函数内 import 走的另一条入口，历史上有过漏收，显式列出防漏。
        'servers.ansys.aedt_procs',

        # 图片 / 视觉 / 文档工具
        'servers.multimodal_vision',
        'servers.multimodal_vision.image_display',
        'servers.multimodal_vision.vision_analyzer',
        'servers.multimodal_vision.document',
        'servers.multimodal_vision.validators',

        # 运行时配置
        'servers.common.utils',
        'servers.common.settings',
        'servers.protocol.process_guard',

        # Proto / gRPC
        'proto',
        'proto.ecserver_pb2',
        'proto.ecserver_pb2_grpc',
        'grpc',
        'grpc._cython',

        # 绘图（Agg 后端）
        'matplotlib',
        'matplotlib.backends.backend_agg',
        'numpy',
        'numpy.core._methods',

        # 依赖
        'dotenv',
        'starlette',
        'uvicorn',
        'uvicorn.loops',
        'uvicorn.protocols',

        # 滤波器阶数评估（scipy.optimize SLSQP）：子模块/数据由 collect_all 收全
        *_scipy_hiddenimports,
        # ⚠️ 三个算法模块由 tools.py 的 importlib.import_module 动态加载，PyInstaller 静态分析
        # 发现不了 ⇒ 必须逐个列出，否则包里缺模块、3 个工具报 DEPENDENCY_MISSING。
        # 2026-10-20 实测：包内 scipy 齐全，真因就是缺这 3 个模块（NO module named ...estimator_*）。
        'servers.microwave.filter_order.filter_order_estimator_lowpass',
        'servers.microwave.filter_order.filter_order_estimator_highpass',
        'servers.microwave.filter_order.filter_order_estimator_bandstop',
        'servers.microwave.filter_order.filter_order_estimator_bandpass',
        # 微波/射频本地纯计算 + HFSS 任务管理（静态可分析，仍显式列出防漏）
        'servers.microwave.matching_network',
        'servers.rf_analysis.cascade',

        # Windows COM（ANSYS 依赖）
        'pythoncom',
        'pywintypes',
        'win32com',
        'win32com.client',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        'tkinter',
        'PyQt5', 'PyQt6',
        'PySide2', 'PySide6',
        'wx',
        'IPython', 'jupyter', 'notebook',
        'matplotlib.tests',
        'numpy.tests',
        # Pillow 可选格式插件（AVIF/BLP 未使用；保留 WebP 供 analyze_image 校验）
        'PIL.AvifImagePlugin', 'PIL.BlpImagePlugin',
        # matplotlib 3D 工具（未使用）
        'mpl_toolkits',
        # 文档模块（不能排除 unittest：matplotlib 依赖的 pyparsing.testing 会 import unittest；
        # 也不能排除 pydoc：scipy._lib._docscrape 顶层 import pydoc）
        'doctest',
    ],
    hooksconfig={
        'matplotlib': {
            'backends': ['Agg'],
        },
    },
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='edi_mcp_server',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(root / 'scripts' / 'Logo.ico'),
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='edi-mcp',
)
