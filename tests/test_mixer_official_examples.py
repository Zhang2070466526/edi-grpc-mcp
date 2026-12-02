"""官方示例参数表 + 双通道取数：真 exe 数据的回归测试（全部来自实测，不用桩）。

fixtures:
- ``tests/fixtures/mixer_projects/*.json``：2026-12-01 版 ``mixer_simulation.exe`` 附带的
  6 份官方示例参数表（4 份含 incomplete 指标、1 份四通道 ``out_port=6/7/8/9``、1 份 XDB 双变频）。
  它们必须无条件通过包装层预检 —— 预检比 exe 严就会把这些官方合法输入拦掉。
- ``tests/fixtures/mixer_dual_channel_response.json``：2026-12-02 在 ``MixerLinkSmoke`` 双通道工程上
  真跑出来的 ``response.json``（两路 ``Mixer2`` 的 ConvGain 分别设 0 dB / 10 dB，
  ``Out1`` / ``Out2`` 两个输出节点）。用于锁住「新版 exe 按链路读各自 Out 节点」——
  旧版缺陷下两路会读到同一个节点、给出同一个数值。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from servers.simulation_tool.mixer_simulation import _check_project, _gain_points

_FIXTURES = Path(__file__).parent / "fixtures"
_EXAMPLES = sorted((_FIXTURES / "mixer_projects").glob("*.json"))


def test_official_examples_are_present():
    assert len(_EXAMPLES) == 6, [p.name for p in _EXAMPLES]


@pytest.mark.parametrize("path", _EXAMPLES, ids=lambda p: p.stem)
def test_official_example_passes_precheck(path: Path):
    project = copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))
    result = _check_project(project)
    assert result is None, f"{path.stem} 被预检拦了：{result}"


def test_dual_channel_gain_reads_each_output_node():
    data = json.loads((_FIXTURES / "mixer_dual_channel_response.json").read_text(encoding="utf-8"))
    points = _gain_points(data["results"])

    link0 = [p for p in points if p["link_index"] == 0]
    link1 = [p for p in points if p["link_index"] == 1]
    assert len(link0) == 3 and len(link1) == 3, points

    # ch1 = MIX1 ConvGain 0 dB；ch2 = MIX2 ConvGain 10 dB
    assert all(abs(p["gain_db"]) < 1e-6 for p in link0), link0
    assert all(abs(p["gain_db"] - 10.0) < 1e-6 for p in link1), link1

    # 判别性：两路数值必须不同（读错节点会得到同一个数）
    assert abs(link1[0]["gain_db"] - link0[0]["gain_db"]) > 9.0, (link0[0], link1[0])

    # 两路都是下变频 low：IF = RF − 1.8 GHz
    for p in points:
        assert abs(p["output_freq_ghz"] - (p["input_freq_ghz"] - 1.8)) < 1e-9, p
