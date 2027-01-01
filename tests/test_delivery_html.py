"""报告只读结构化证据。离线测试不连接模型、浏览器、EDA 或求解器。"""

import json
from xml.etree import ElementTree

import numpy as np
import pytest

from optoeda.agent.design import Draft, evaluate
from optoeda.report import html, wave


def doc():
    return dict(run="test", source="archive/unknown", host={"host": "offline"},
                mode="offline", revision=3, status="finished", sealed=True,
                qualified=False, tools=[], turns=[{"answer": "不得公开", "model_text": "原始会话"}])


def calculation(action, **fields):
    d = Draft.model_validate(fields)
    result = evaluate(d, action)
    detail = result.pop("detail", None)
    tool = dict(turn=1, index=2, action=action, draft=fields, result=result, detail=detail)
    return doc() | {"tools": [tool]}


@pytest.mark.parametrize("denied", [dict(sealed=False), dict(qualified=True), dict(qualified=None)])
def test_require_seal_and_no_release(denied):
    with pytest.raises(ValueError):
        html.render(doc() | denied)


def test_empty_and_injection():
    r = doc()
    r["source"] = '<a href="unknown">访问</a>'
    text = html.render(r)
    assert "没有工具结果" in text and "未获工程签核" in text
    assert "&lt;a href=" in text and "<a " not in text
    assert "原始会话" not in text and "不得公开" not in text
    assert "default-src 'none'" in text and "@media print" in text
    assert not html.metrics(r)


def test_zero_and_unverified():
    r = calculation("photocurrent", responsivity_a_per_w=.82,
                    power=dict(minimum=0, maximum=8, unit="µW"))
    text = html.render(r)
    assert "0 → 6.56 µA" in text and "0 → 8 µW" in text
    assert 'R3' in text and "#2" in text and '--revision 3' in text
    row, = html.metrics(r)
    assert (row["等效仿真"], row["厂商模型"], row["实物"]) == ("未运行", "未验证", "未测")
    assert "<svg" not in text and "未生成可用 BOM" in text


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_rejected(value):
    with pytest.raises(ValueError):
        html._fmt(value)


def test_clarification_and_blocked_tool():
    r = calculation("select", wavelength_nm=1550, target_v=2)
    r["tools"].append(dict(turn=1, index=3, denied=True, action="create", draft={},
                           result=dict(status="blocked", reason='<img src=x onerror="prompt()">')))
    r["turns"] = [dict(turn=1, unfulfilled=["create"])]
    text = html.render(r)
    assert "对地" in text and "待补充" in text and "已阻止" in text and "未派发" in text
    assert "未完成的动作" in text and "<img" not in text and "&lt;img" in text


def test_synthetic_theory_and_units():
    r = calculation("tia", preset="synthetic_b")
    text = html.render(r)
    assert "仅供评审" in text and "未获工程签核" in text and "@page" in text
    assert "未生成可用 BOM" in text and "等效瞬态" not in text and "理论 · 跨阻" in text
    assert "历史等效分析有 20 ns 边沿越限风险" in text
    assert "光生散粒" in text and "单边积分范围 10 至 10000000 Hz" in text
    rows = {row["指标"]: row for row in html.metrics(r)}
    assert rows["外接 Cf / pF"]["理论"] == "0.5"
    assert rows["有效 Cf / pF"]["理论"] == "0.6"
    assert rows["反馈寄生 / pF"]["理论"] == "0.1"
    assert rows["输入总电容 / pF"]["理论"] == "10"
    assert rows["弱光 SNR / dB"]["理论"] != html.NA
    assert rows["瞬态 |ΔV| 峰值 / V"]["判定"] == "待核"


def test_failure_not_a_release():
    r = calculation("tia", preset="synthetic_b", rf_ohm=470000)
    text = html.render(r)
    assert "理论判定为不满足" in text and "470 kΩ" in text
    assert "output 未通过" in text and "未获工程签核" in text


@pytest.mark.parametrize("wavelength,pin,cf", [(1550, "G15553-003C", "0.7"), (850, "S5971", "0.5")])
def test_selection_evidence_and_gaps(wavelength, pin, cf):
    r = calculation("select", preset="external_b", wavelength_nm=wavelength,
                    power=dict(minimum=1, maximum=10, unit="uW"), target="baseline",
                    target_v=2, supply_v=5, reference_v=2.5, other_v=5, node="anode",
                    load_ohm=10000, load_pf=5, bandwidth_hz=1e6,
                    temperature_c=25, conditional=True, pins=[pin], amps=["OPA365AIDBVR"])
    text = html.render(r)
    assert "缺证 1 对，确认合格 0 对" in text and "手册位置" in text
    assert "298.15 K" in text and "25 °C" in text and pin in text
    rows = {row["指标"]: row for row in html.metrics(r)}
    assert rows["外接 Cf / pF"]["理论"] == cf
    for key in ("弱光 SNR / dB", "光动态范围 / dB", "最坏目标余量 / mV"):
        assert rows[key]["理论"] == html.NA


def test_tiny_record_of_an_engineering_failure():
    r = calculation("tia", preset="synthetic_b")
    r["tools"].append(dict(turn=1, index=4, action="simulate",
                           result=dict(status="ok", version="离线单元测试", solver="OK",
                                       calibration="OK", analyses=2, tolerances="本例仅检验展示",
                                       output_met=True, margin_v=.025, bandwidth_met=True,
                                       transient_peak_v=2.3, edge_s=22e-9,
                                       transient_margin_v=-.3, transient_exceeds=True)))
    text = html.render(r)
    assert "22 ns 边沿" in text and "2.300000 V" in text and "-300.000 mV" in text
    assert "瞬态越限" in text and "无波形证据" in text and "求解状态 OK" in text
    assert "等效瞬态" not in text and "未获工程签核" in text


def test_extrema_kept_in_order_and_svg_self_contained():
    x = np.linspace(0, 2e-6, 10001)
    y = np.ones(len(x))
    y[540], y[541], y[542] = 2.91, .03, 1.2
    pairs = wave._envelope(x, y)
    assert len(pairs) < 1000 and pairs[0] == [0, 1] and pairs[-1] == [2e-6, 1]
    assert [x[540], 2.91] in pairs and [x[541], .03] in pairs
    assert pairs == sorted(pairs)
    tran, ac = wave.charts(dict(tran=pairs, limit_v=2.25, ac=[[10, 1e5], [1e8, 100]], bandwidth_hz=2e6))
    assert "2.910000 V" in tran and "2.25 V" in tran and "2.000000 MHz" in ac
    for chart in (tran, ac):
        assert ElementTree.fromstring(chart).tag.endswith("svg")
        assert "href=" not in chart and "script" not in chart and "<polyline" in chart
    assert not wave.charts({}) and not wave.theoretical({})


@pytest.mark.parametrize("x,y", [([0], [1]), ([0, 0], [1, 1]), ([0, 1], [1]), ([0, 1], [1, float("nan")])])
def test_corrupt_wave(x, y):
    with pytest.raises(ValueError):
        wave._envelope(x, y)


@pytest.mark.parametrize("path", ["../spice-a", "simulate/spice-a/../../outside", "spice-x", "C:/spice"])
def test_refuse_foreign_reference(tmp_path, path):
    with pytest.raises(ValueError):
        wave.extract(tmp_path, dict(status="ok", model="equivalent", case="S0", run=path))
    assert wave.extract(tmp_path, dict(status="failed")) == {}


def test_wrong_receipt_owner_rejected(monkeypatch, tmp_path):
    root = tmp_path / "agent-test"
    (root / "simulate/spice-x/S0/equivalent").mkdir(parents=True)
    (root / "simulate/receipt.json").write_text(json.dumps(dict(owner="different")), encoding="utf-8")
    monkeypatch.setattr(wave, "safe", lambda path: path)
    with pytest.raises(ValueError, match="来源"):
        wave.extract(root, dict(status="ok", model="equivalent", case="S0", run="simulate/spice-x"))
