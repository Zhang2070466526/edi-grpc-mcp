"""微波电路设计 —— 传输线阻抗/宽度互算 + 威尔金森功分器设计 + 滤波器阶数评估 + 匹配网络合成。

输入是材料、几何、阻抗或滤波规格，需要得到初始设计尺寸或网络参数时使用本包。
Python 内部从 `servers.microwave` 导入工具。传输线与功分器的工具参数在 `tools.py` 处理，计算逻辑放到对应算法模块。
已有射频级联数据或 Touchstone 文件需要结果分析时使用 `servers.rf_analysis`。

transline.py           传输线计算核心（KiCad 移植，6 种传输线，纯标准库）
wilkinson_designer.py  威尔金森功分器设计
tools.py               MCP 工具封装（calculate_transline / design_wilkinson）
matching_network.py    L 型匹配网络合成（design_matching_network 工具）
filter_order/          阶数评估子包（高通/低通/带通/带阻滤波器 + 功分器/巴伦节数）
"""

from servers.microwave.tools import calculate_transline, design_wilkinson
from servers.microwave.matching_network import design_matching_network
# filter_order 子包 re-export，触发其 @mcp.tool() 注册
from servers.microwave.filter_order import (
    filter_order_lowpass,
    filter_order_highpass,
    filter_order_bandpass,
    filter_order_bandstop,
    wilkinson_marchand_order,
)

__all__ = [
    "calculate_transline",
    "design_wilkinson",
    "design_matching_network",
    "filter_order_lowpass",
    "filter_order_highpass",
    "filter_order_bandpass",
    "filter_order_bandstop",
    "wilkinson_marchand_order",
]
