"""F-12、F-13 手算、解析积分、缺参及线性区边界。"""

import json
from math import atan, hypot, inf, log, log10, nan, pi, sqrt

import numpy as np
import pytest

from optoeda.core.tia_frequency import SmallSignal
from optoeda.core.tia_noise import NoiseAnalysisResult, NoiseParameters, analyze_noise
from optoeda.core.tia_performance import analyze_performance

Q = 1.602176634e-19
K = 1.380649e-23


def circuit(**updates):
    # 无电容时闭环极点为 100 kHz，|Zt(0)|=99000 Ω，He(0)=0.99。
    values = dict(a0=99, gbw_hz=99e3, rf_ohm=100e3, cin_f=0, cf_f=0)
    return SmallSignal(**(values | updates))


def band(**updates):
    values = dict(
        low_hz=0, high_hz=1e5, temperature_k=300, en_v_sqrt_hz=2e-9, in_a_sqrt_hz=1e-13,
        in_corner_hz=0, en_corner_hz=0, reference_v_sqrt_hz=0, bias_ohm=0,
    )
    return NoiseParameters(**(values | updates))


def noise(model=None, params=None, **updates):
    values = dict(responsivity_a_per_w=0.9, power_w=1e-6, dark_current_a=1e-7)
    return analyze_noise(model or circuit(), params or band(), **(values | updates))


def perf(n, **updates):
    values = dict(
        power_min_w=1e-6, power_max_w=10e-6, zero_v=2.5, direction="in",
        output_v=(0.1, 4.8), detection_snr=3,
    )
    return analyze_performance(n, **(values | updates))


def si(expected, rel=1e-12):
    return pytest.approx(expected, rel=rel, abs=0)


def test_white_noise_and_analytic_enbw():
    n = noise()
    assert n.complete and not n.missing
    enbw = pi * 1e5 / 4
    assert n.current_enbw_hz == si(enbw)
    assert n.voltage_enbw_hz == si(enbw)
    assert n.current_weight_ohm2_hz == si(enbw * 99000**2)
    assert n.voltage_weight_hz == si(enbw * 0.99**2)
    sources = dict(
        photo_shot=2 * Q * 0.9e-6, dark_shot=2 * Q * 1e-7, feedback=1.6567788e-25,
        inverting=1e-26, voltage=4e-18,
    )
    assert set(n.sources) == set(sources)
    for key, psd in sources.items():
        item = n.sources[key]
        gain = 0.99 if key == "voltage" else 99000
        assert item.input_asd[0] == si(sqrt(psd))
        assert item.output_asd_v_sqrt_hz[-1] == si(sqrt(psd / 2) * gain)
        assert item.rms_v == si(sqrt(psd * enbw) * gain)
        assert item.variance_fraction == si((item.rms_v / n.output_rms_v) ** 2)
    assert sum(s.variance_fraction for s in n.sources.values()) == si(1)
    assert n.dominant == "photo_shot" and n.advice
    floor = 2 * Q * 1e-7 + 4 * K * 300 / 1e5 + 1e-26 + (2e-9 / 1e5) ** 2
    total = floor + 2 * Q * 0.9e-6
    assert n.input_asd_a_sqrt_hz[-1] == si(sqrt(total))
    assert n.input_rms_a == si(sqrt(total * 1e5))
    assert n.dc_equivalent_rms_a == si(sqrt(total * enbw))
    assert n.output_rms_v == si(99000 * sqrt(total * enbw))
    assert n.nep_w_sqrt_hz[0] == si(sqrt(floor) / 0.9)
    assert n.nep_w_sqrt_hz[-1] == si(n.nep_w_sqrt_hz[0])
    assert n.cumulative_rms_v[0] == 0
    assert n.cumulative_rms_v[-1] == si(n.output_rms_v)
    assert np.all(np.diff(n.cumulative_rms_v) >= 0)


def test_one_over_f_and_refinement():
    # ∫ (1+fc/f)/(1+(f/B)²) df，令 x=f/B 后积分，拐点处 ASD 增大 √2。
    p = band(low_hz=10, high_hz=1e6, en_corner_hz=10, in_corner_hz=1e3)
    coarse = noise(params=p, points=129)
    fine = noise(params=p, points=2049)
    assert fine.complete and fine.integration_error_v < coarse.integration_error_v
    assert fine.sources["voltage"].input_asd[0] == si(2e-9 * sqrt(2))

    def area(x, corner):
        return 1e5 * atan(x) + corner * log(x / hypot(1, x))

    for weight, gain, corner in (
        (fine.voltage_weight_hz, 0.99, 10), (fine.current_weight_ohm2_hz, 99000, 1e3),
    ):
        expected = (area(10, corner) - area(1e-4, corner)) * gain**2
        assert weight == si(expected, 2e-11)
    assert fine.output_rms_v == si(coarse.output_rms_v, 1e-6)


def test_differential_capacitance_reference_and_shunt():
    m = circuit(cin_f=40e-12, cf_f=1e-12, shunt_ohm=2e6)
    p = band(bias_ohm=100, reference_v_sqrt_hz=2e-9, plus_a_sqrt_hz=1e-12, plus_corner_hz=0)
    n = noise(m, p, cdiff_f=35e-12)
    assert n.complete
    assert n.sources["shunt"].input_asd[0] == si(sqrt(4 * K * 300 / 2e6))
    assert n.sources["bias"].input_asd[0] == si(sqrt(4 * K * 300 * 100))
    # 直接按方程求解最后一个频点，无需被测 transfer 的结果。
    s = 2j * pi * 1e5
    a = 99 / (1 + 100j)
    yi, yf = 1 / 2e6 + s * 40e-12, 1 / 1e5 + s * 1e-12
    z = a / (yi + (1 + a) * yf)
    he, hr = abs(z * (yi + yf)), abs(z * (yi + yf - s * 35e-12))
    assert n.sources["voltage"].output_asd_v_sqrt_hz[-1] == si(2e-9 * he)
    assert n.sources["reference"].output_asd_v_sqrt_hz[-1] == si(2e-9 * hr)
    assert n.sources["noninverting"].output_asd_v_sqrt_hz[-1] == si(100 * 1e-12 * hr)
    assert n.sources["bias"].output_asd_v_sqrt_hz[-1] == si(sqrt(4 * K * 300 * 100) * hr)
    assert n.voltage_enbw_hz > n.current_enbw_hz
    assert "cdiff_f" in noise(m, p).missing
    with pytest.raises(ValueError, match="差模电容"):
        noise(m, p, cdiff_f=41e-12)
    with pytest.raises(ValueError, match="参考源阻抗"):
        noise(m, band(bias_ohm=1e5), cdiff_f=35e-12)


def test_narrow_resonance_is_integrated():
    # 归一化二阶低通 ∫₀^∞ |H|² df = π f0 Q / 2，积分尾部在该例可忽略。
    m = circuit(a0=1e8, gbw_hz=1e8, cin_f=1 / (2 * pi * 1e5))
    n = noise(m, band(high_hz=1e8))
    # p/(2π)=1 Hz，2πRfCin=1 s，所以 f0²=A0+1，Q=f0/2。
    assert n.current_enbw_hz == si(pi * (1e8 + 1) / 4, 1e-6)
    assert len(n.frequency_hz) > 1025
    coarse = noise(m, band(high_hz=1e8), points=129)
    assert not coarse.complete and any("未收敛" in item for item in coarse.missing)


def test_dark_floor_and_detection_threshold_are_independent_of_operating_point():
    dark, bright = noise(power_w=0), noise(power_w=10e-6)
    p, other = perf(dark), perf(bright)
    assert p == other and p.complete
    assert bright.output_rms_v > dark.output_rms_v
    assert p.noise_max_v == si(bright.output_rms_v)
    assert p.signal_min_v == si(0.0891)
    assert p.signal_max_v == si(0.891)
    assert p.snr_max == si(0.891 / bright.output_rms_v)
    assert p.snr_max_db == si(20 * log10(0.891 / bright.output_rms_v))
    assert p.snr_min < p.snr_max < p.snr_min * 10
    assert p.saturation_w == si(2.4 / 89100)
    assert p.margin_v == si(2.4 - 0.891)
    assert perf(dark, direction="out").saturation_w == si(2.3 / 89100)
    assert p.detection_w > 3 * dark.output_rms_v / 89100
    assert (89100 * p.detection_w / noise(power_w=p.detection_w).output_rms_v) == si(3)
    assert p.dynamic_range == si(p.saturation_w / p.detection_w)
    assert p.dynamic_range_db == si(10 * log10(p.saturation_w / p.detection_w))


def test_hand_algebra_and_empty_range():
    # 只替换性能层需要的代数系数，F-13 的 G=1,a=2,b=1，门槛 1。
    n = noise().model_copy(update=dict(
        dc_gain_ohm=1, responsivity_a_per_w=1, dark_variance_v2=2, shot_variance_v2_per_w=1,
    ))
    p = perf(n, zero_v=1, direction="out", output_v=(0, 21), detection_snr=1)
    assert (p.detection_w, p.saturation_w, p.dynamic_range_db) == si((2, 20, 10))
    impossible = perf(n, zero_v=1, output_v=(0, 21), detection_snr=1)
    assert impossible.dynamic_range_db < 0 and impossible.warnings
    zero = perf(n, zero_v=0, output_v=(0, 21))
    assert zero.saturation_w == 0 and zero.dynamic_range_db is None and zero.margin_v < 0
    clipped = perf(n, zero_v=-1, output_v=(0, 21))
    assert clipped.saturation_w is None and clipped.margin_v < 0 and clipped.warnings


def test_partial_spectra_and_absent_reference():
    n = noise(params=NoiseParameters(low_hz=1, high_hz=5e6), dark_current_a=None)
    assert set(n.sources) == {"photo_shot"}
    assert not n.complete and n.output_rms_v > 0
    assert {"temperature_k", "inverting", "voltage", "dark_current_a"} <= set(n.missing)
    assert n.voltage_weight_hz is None and n.current_weight_ohm2_hz is None
    p = perf(n, zero_v=None, detection_snr=None)
    assert not p.complete and p.saturation_w is None and p.detection_w is None
    assert p.snr_max and p.dynamic_range_db is None
    only_floor = noise(params=band(en_corner_hz=None))
    assert "voltage_corner_hz" in only_floor.missing and "voltage" in only_floor.sources
    dark = noise(params=NoiseParameters(low_hz=1, high_hz=5e6), dark_current_a=None, power_w=0)
    assert not dark.complete and dark.dominant is None
    assert perf(dark, power_min_w=0).snr_min is None


def test_zero_signal_and_strict_json():
    n = noise(power_w=0)
    p = perf(n, power_min_w=0)
    assert p.snr_min == 0 and p.snr_min_db is None and p.warnings
    assert NoiseAnalysisResult.model_validate_json(n.model_dump_json()) == n
    json.dumps([n.model_dump(), p.model_dump()], allow_nan=False)


@pytest.mark.parametrize("updates", [
    dict(low_hz=-1), dict(high_hz=0), dict(low_hz=1e5), dict(temperature_k=0),
    dict(in_a_sqrt_hz=-1e-15), dict(en_v_sqrt_hz=inf), dict(reference_v_sqrt_hz=nan),
    dict(bias_ohm=-1), dict(en_corner_hz=5), dict(in_corner_hz=1), dict(plus_corner_hz=-1),
    dict(temperature_k="300"), dict(temperature_k=True), dict(low_khz=0),
])
def test_invalid_spectrum(updates):
    with pytest.raises(ValueError):
        band(**updates)


@pytest.mark.parametrize("updates", [
    dict(points=8), dict(power_w=-1), dict(responsivity_a_per_w=0), dict(dark_current_a=-1e-15),
    dict(params=band(en_v_sqrt_hz=1e300)), dict(params=band(in_a_sqrt_hz=1e-300)),
    dict(params=band(temperature_k=5e-324)),
])
def test_invalid_noise(updates):
    with pytest.raises(ValueError):
        noise(**updates)


@pytest.mark.parametrize("updates", [
    dict(power_min_w=2e-5), dict(output_v=(1, 1)), dict(direction="bad"),
    dict(zero_v=nan), dict(detection_snr=0), dict(power_max_w=1e308), dict(detection_snr=1e308),
    dict(output_v=(0, 3), zero_v=5e-324),
])
def test_invalid_performance(updates):
    with pytest.raises(ValueError):
        perf(noise(), **updates)


def test_reject_unstable_noise():
    with pytest.raises(ValueError, match="不稳定"):
        noise(circuit(a0=27, gbw_hz=27, extra_poles_hz=(1, 1)))
