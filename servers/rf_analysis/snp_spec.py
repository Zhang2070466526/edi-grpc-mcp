"""按频段和门限验收 Touchstone S 参数。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from servers import mcp
from servers.rf_analysis.snp_compare import parse_touchstone, s_to_db
from servers.common.utils import error_response, require_file


class SnpSpecRule(BaseModel):
    """一个 S 参数限值。端口按 S(输出端口, 输入端口) 的顺序填写。"""

    model_config = ConfigDict(extra="forbid")

    output_port: int = Field(ge=1, strict=True, description="S(i,j) 的 i，输出端口号，从 1 开始")
    input_port: int = Field(ge=1, strict=True, description="S(i,j) 的 j，输入端口号，从 1 开始")
    start_ghz: float = Field(ge=0, strict=True, allow_inf_nan=False, description="频段起点，单位 GHz")
    stop_ghz: float = Field(ge=0, strict=True, allow_inf_nan=False, description="频段终点，单位 GHz")
    operator: Literal["<=", ">="] = Field(description="上限用 <=，下限用 >=，含等号")
    limit_db: float = Field(ge=-300, strict=True, allow_inf_nan=False,
                            description="S 参数幅度门限，单位 dB，最低 −300 dB")


def _evaluate_rule(rule: SnpSpecRule, freqs: np.ndarray, s: np.ndarray) -> dict[str, Any]:
    start, stop = rule.start_ghz, rule.stop_ghz
    result = {**rule.model_dump(), "parameter": f"S({rule.output_port},{rule.input_port})"}
    left, right = freqs.searchsorted([start, stop], side="left")
    native_count = int(freqs.searchsorted(stop, side="right") - left)
    result["sample_count"] = native_count
    if start < freqs[0] or stop > freqs[-1]:
        return {**result, "status": "insufficient_data", "reason": "数据频段未覆盖要求的完整频段"}

    # 按相邻两点的幅度 dB 线性插值，区间内的极值在采样点或带边上。
    grid = np.unique(np.r_[start, freqs[left:right], stop])
    values = s_to_db(s, rule.output_port - 1, rule.input_port - 1)
    measured = np.interp(grid, freqs, values)
    margins = rule.limit_db - measured if rule.operator == "<=" else measured - rule.limit_db
    worst = int(np.argmin(margins))
    margin = float(margins[worst])
    # DB 格式转线性再转回 dB 时可能出现 1e-14 级舍入误差。
    passed = margin >= -1e-10
    return {
        **result, "status": "pass" if passed else "fail",
        "evaluated_points": int(grid.size),
        "worst_freq_ghz": float(grid[worst]),
        "worst_value_db": round(float(measured[worst]), 10),
        "margin_db": round(margin, 10) if abs(margin) > 1e-10 else 0.0,
    }


@mcp.tool()
def check_snp_spec(path: str, rules: list[SnpSpecRule]) -> dict[str, Any]:
    """按频段和上下限验收 Touchstone S 参数，返回逐条结论、最差频点和达标余量。

    使用文件中的参考阻抗，检查幅度 dB。保留频段内的采样点，带边用相邻采样点线性插值。
    数据覆盖不足时返回 insufficient_data，最差余量为负表示超限。

    Args:
        path: S 参数 Touchstone 文件的绝对路径，例如 .s1p、.s2p 或 .s4p。
        rules: 1 到 100 条限值。每条包含 output_port、input_port、start_ghz、stop_ghz、operator 和 limit_db。
    """
    if not isinstance(rules, list) or not 1 <= len(rules) <= 100:
        return error_response("INVALID_PARAMETERS", "rules 必须包含 1 到 100 条规格")
    checked_rules = []
    for index, item in enumerate(rules):
        try:
            rule = SnpSpecRule.model_validate(item)
        except ValidationError as exc:
            field = ".".join(str(part) for part in exc.errors()[0]["loc"])
            return error_response("INVALID_PARAMETERS", f"rules[{index}] 的规格字段无效",
                                  rule_index=index, field=field)
        if rule.start_ghz > rule.stop_ghz:
            return error_response("INVALID_PARAMETERS", f"rules[{index}] 的起始频率不能大于结束频率",
                                  rule_index=index)
        checked_rules.append(rule)

    resolved, error = require_file(path)
    if error:
        return error
    if not re.fullmatch(r"\.s[1-9]\d*p", Path(resolved).suffix, re.IGNORECASE):
        return error_response("INVALID_PARAMETERS", "需要 .s1p、.s2p 等 S 参数 Touchstone 文件")
    try:
        data = parse_touchstone(resolved)
    except (OSError, ValueError) as exc:
        return error_response("SNP_PARSE_FAILED", f"无法读取 Touchstone：{exc}")

    freqs, s = data["freqs"], data["s"]
    if not (np.isfinite(freqs).all() and np.isfinite(s).all()
            and freqs[0] >= 0 and (np.diff(freqs) > 0).all()
            and np.isfinite(data["z0"]) and data["z0"] > 0):
        return error_response("SNP_PARSE_FAILED", "需要有限的 S 参数值、严格递增的非负频率和有效的参考阻抗")
    results = []
    for index, rule in enumerate(checked_rules):
        if max(rule.output_port, rule.input_port) > data["nports"]:
            return error_response("INVALID_PARAMETERS", f"rules[{index}] 的端口号超出文件端口数",
                                  rule_index=index, port_count=data["nports"])
        results.append(_evaluate_rule(rule, freqs, s))

    counts = {status: sum(result["status"] == status for result in results)
              for status in ("pass", "fail", "insufficient_data")}
    if counts["fail"]:
        status = "fail"
    elif counts["insufficient_data"]:
        status = "insufficient_data"
    else:
        status = "pass"
    return {"success": True, "status": status, "path": resolved, "port_count": data["nports"],
            "reference_ohms": data["z0"], "data_range_ghz": [float(freqs[0]), float(freqs[-1])],
            "counts": counts, "results": results}
