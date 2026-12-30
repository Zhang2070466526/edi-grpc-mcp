"""射频链路计算与 Touchstone 结果分析。

已有链路参数时，用 `calculate_cascade` 算级联指标，
用`calculate_rf_dynamic_range` 算灵敏度与动态范围，
用 `analyze_mixer_spur` 枚举混频杂散。
已有 Touchstone 文件时，用 `compare_snp` 对比并出图，
用 `check_snp_spec`按规格验收。
Python 内部可从包入口导入这些工具。

维护 Touchstone 读入、频率对齐和阻抗重归一化时使用 `snp_compare.py`，
面向调用方的对比和验收逻辑分别在 `snp_compare_tool.py` 和 `snp_spec.py`。
需要实际执行混频或从引擎导出 S 参数时，使用对应的仿真或引擎包。
"""
from servers.rf_analysis.mixer_spur import analyze_mixer_spur
from servers.rf_analysis.rf_dynamic_range import calculate_rf_dynamic_range
from servers.rf_analysis.cascade import calculate_cascade
from servers.rf_analysis.snp_compare_tool import compare_snp
from servers.rf_analysis.snp_spec import check_snp_spec

__all__ = ["analyze_mixer_spur", "calculate_rf_dynamic_range", "calculate_cascade", "compare_snp", "check_snp_spec"]
