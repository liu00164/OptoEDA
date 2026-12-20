"""F-09、F-11 的独立节点方程、特例及高阶反例。所有模型均为合成参数。"""

import json
from math import inf, log10, nan, pi, sqrt

import numpy as np
import pytest

from optoeda.core.tia_frequency import SmallSignal, analyze_frequency, transfer


def signal(**changes):
    values = dict(rf_ohm=1e5, cin_f=0, cf_f=0, a0=2, gbw_hz=2)
    return SmallSignal(**(values | changes))


def approx(value):
    return pytest.approx(value, rel=1e-10, abs=0)


def test_finite_gain_kcl_and_shunt():
    model = signal(cin_f=10e-12, cf_f=1e-12, a0=99, gbw_hz=99e6, shunt_ohm=5e5)
    f = np.array([0, 1, 1e6, 1e8])
    h = transfer(model, f)
    # 依次对电流源、内部差分电压源加单位激励，独立解两个节点方程。
    for i, hz in enumerate(f):
        s = 2j * pi * hz
        a = 99 / (1 + 1j * hz / 1e6)
        yin = 2e-6 + s * 10e-12
        yf = 1e-5 + s * 1e-12
        d = np.array([[yin + yf, -yf], [a, 1]])
        _, (zt, en) = np.linalg.solve(d, [[1, 0], [0, a]])
        assert h.zt[i] == approx(zt)
        assert h.en[i] == approx(en)
        assert h.a[i] == approx(a)
        assert h.zf[i] == approx(1 / yf)
        assert h.zin[i] == approx(1 / yin)
        assert h.ng[i] == approx(1 + yin / yf)
        assert h.beta[i] == approx(yf / (yf + yin))
        assert h.loop[i] == approx(a * yf / (yf + yin))
    result = analyze_frequency(model)
    assert result.dc_gain_ohm == approx(1e5 * 99 / 100.2)
    assert result.noise_zero_hz == approx(1.2 / (2 * pi * 1e5 * 11e-12))
    assert result.noise_pole_hz == approx(1 / (2 * pi * 1e5 * 1e-12))


def test_capacitors_absent_and_single_pole():
    # T=2/(1+jf)，Zt=−200 kΩ/(3+jf)，频率单位为 Hz。
    m = signal()
    h = transfer(m, 0)
    assert h.yi[0] == 0 and h.zin.mask[0]
    assert h.zt[0] == approx(-2e5 / 3)
    result = analyze_frequency(m)
    assert result.stable
    assert result.poles_rad_s[0] == approx((-6 * pi, 0))
    assert result.bandwidth_hz == approx(3)
    assert result.peak_hz == result.peaking_db == 0
    assert result.unity_gain_hz == result.crossover_hz == approx(sqrt(3))
    assert result.phase_margin_deg == approx(120)
    assert result.gain_margin_db is None
    assert result.noise_pole_hz is None and result.noise_zero_hz is None
    assert any("GM" in w for w in result.warnings)
    assert json.loads(result.model_dump_json())["gain_margin_db"] is None
    assert analyze_frequency(m, include_curve=False).model_dump() == (
        result.model_dump() | {"curve": None}
    )


def test_uncompensated_peak_across_multiple_decades():
    # Zt=−99Rf/(100−f²+2jf)，闭环极点 −1 ± j√99（乘 2π）。
    m = signal(cin_f=1 / (2 * pi * 1e5), a0=99, gbw_hz=99)
    r = analyze_frequency(m)
    assert r.stable and r.dc_gain_ohm == approx(99000)
    assert r.peak_hz == approx(sqrt(98))
    assert r.peaking_db == approx(20 * log10(100 / sqrt(396)))
    assert r.bandwidth_hz == approx(sqrt(98 + sqrt(98**2 + 10000)))
    assert r.crossover_hz == approx(sqrt(98))
    assert r.phase_margin_deg < 15
    assert r.noise_pole_hz is None
    assert r.curve.phase_deg[0] < -180 and r.curve.phase_deg[-1] < -350
    assert r.curve.frequency_hz[0] < 1 and r.curve.frequency_hz[-1] > 100


def test_butterworth_quadratic():
    # |Zt/Zt(0)|²=4/(4+f⁴)，无正频率单位环路增益交点。
    m = signal(cin_f=1 / (2 * pi * 1e5), a0=1, gbw_hz=1)
    r = analyze_frequency(m)
    assert r.bandwidth_hz == approx(sqrt(2))
    assert r.peaking_db == 0
    assert r.crossover_hz is None and r.phase_margin_deg is None
    assert r.unity_gain_hz is None and r.stable
    assert any("PM" in w for w in r.warnings)


def test_analytic_estimate_is_not_bandwidth():
    # F-10 的 1 pF 算例，外推 Butterworth 带宽与保留 Cf 的模型存在偏差。
    m = signal(cin_f=10e-12, cf_f=1e-12, a0=1e5, gbw_hz=100e6 / pi)
    r = analyze_frequency(m)
    estimate_hz = sqrt(100e6 / pi / (2 * pi * 1e5 * 10e-12))
    assert 0.9 < r.bandwidth_hz / estimate_hz < 0.99
    assert r.phase_margin_deg > 60
    assert abs(transfer(m, r.bandwidth_hz).zt[0]) == approx(1e5 / 1.00001 / sqrt(2))


def test_multiple_loop_crossovers():
    # |T|²=4(1+10000f²)/[(1+f²)(25+10000f²)]，正根有两个。
    model = signal(rf_ohm=1, shunt_ohm=0.25, cf_f=100 / (2 * pi))
    r = analyze_frequency(model)
    assert len(r.crossovers_hz) == len(r.phase_margins_deg) == 2
    for f in r.crossovers_hz:
        assert (1 + f**2) * (25 + 10000 * f**2) == approx(4 * (1 + 10000 * f**2))
    assert r.crossover_hz == r.crossovers_hz[-1]
    assert r.phase_margin_deg == min(r.phase_margins_deg)
    assert any("多个环路" in w for w in r.warnings)


def test_multiple_half_power_crossings_and_unwrapped_phase():
    # 闭环分母可分解成 (1+0.2jf)(1001−f²+2jf)，存在三处半功率交点。
    m = signal(rf_ohm=1, cf_f=0.2 / (2 * pi), a0=1000, gbw_hz=1000, extra_poles_hz=(1,))
    r = analyze_frequency(m)
    assert r.stable and 5 < r.bandwidth_hz < 6
    assert len(r.bandwidth_crossings_hz) == 3
    for f in r.bandwidth_crossings_hz:
        assert abs((1 + 0.2j * f) * (1001 - f**2 + 2j * f)) == approx(1001 * sqrt(2))
    assert r.curve.phase_deg[-1] < -445
    freq = np.array(r.curve.frequency_hz)
    expected = -180 - np.degrees(np.arctan(0.2 * freq) + np.arctan2(2 * freq, 1001 - freq**2))
    assert np.array(r.curve.phase_deg) == approx(expected)
    assert any("多个半功率" in w for w in r.warnings)


def test_unstable_three_poles_and_negative_gain_margin():
    # F-11，A=27/(1+s)^3，闭环分母 (1+s)^3+27。
    fp = 1 / (2 * pi)
    m = signal(a0=27, gbw_hz=27 * fp, extra_poles_hz=(fp, fp))
    r = analyze_frequency(m)
    assert not r.stable and r.phase_margin_deg < 0
    assert sorted(p[0] for p in r.poles_rad_s) == approx([-4, 0.5, 0.5])
    assert max(p[1] for p in r.poles_rad_s) == approx(3 * sqrt(3) / 2)
    assert r.phase_crossings_hz == approx((sqrt(3) * fp,))
    assert r.gain_margin_db == approx(20 * log10(8 / 27))
    assert r.curve.loop_phase_deg[-1] < -260
    assert any("不能用于稳态" in w for w in r.warnings)


def test_exact_marginal_poles_have_no_finite_peak():
    # (1+s)^3+8=(s+3)(s²+3)，虚轴上不能把舍入残差当成有限峰值。
    with pytest.raises(ValueError, match="虚轴"):
        analyze_frequency(signal(a0=8, gbw_hz=8, extra_poles_hz=(1, 1)))


@pytest.mark.parametrize("invalid", [
    {"rf_ohm": 0}, {"rf_ohm": -1}, {"cin_f": -1e-20}, {"cf_f": -1e-12},
    {"gbw_hz": 0}, {"a0": -1}, {"gbw_hz": nan}, {"cin_f": inf},
    {"extra_poles_hz": (1, -1)}, {"shunt_ohm": 0}, {"a0": True}, {"cf_f": "1pF"},
])
def test_invalid_small_signal(invalid):
    with pytest.raises(ValueError):
        signal(**invalid)


@pytest.mark.parametrize("freq", [-1, nan, inf, [], [[1]], [0, True], "10 kHz", 1j])
def test_invalid_frequency(freq):
    with pytest.raises(ValueError, match="频率"):
        transfer(signal(), freq)


def test_overflow_is_not_a_missing_crossing():
    with pytest.raises(ValueError, match="浮点数"):
        analyze_frequency(signal(rf_ohm=1e308, cin_f=1e308))
    with pytest.raises(ValueError, match="浮点数"):
        transfer(signal(), 1e308)
