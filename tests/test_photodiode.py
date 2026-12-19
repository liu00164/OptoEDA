"""对照 F-01、F-02 和 F-05，所有输入与期望值均为 SI 单位。"""

from math import inf, nan, nextafter

import pytest

from optoeda.core.photodiode import (
    photocurrent,
    quantum_efficiency,
    responsivity,
    responsivity_from_qe,
    shot_noise_density,
    shot_noise_rms,
)


def approx_si(expected):
    # 默认绝对容差 1e-12 会让部分散粒噪声结果误算为零仍通过。
    return pytest.approx(expected, rel=1e-12, abs=0.0)


@pytest.mark.parametrize("power_w, current_a", [(1e-6, 0.9e-6), (10e-6, 9e-6)])
def test_known_responsivity(power_w, current_a):
    assert photocurrent(power_w, 0.9) == approx_si(current_a)
    assert responsivity(current_a, power_w) == approx_si(0.9)


def test_zero_signal():
    assert photocurrent(0, 0.9) == 0
    assert photocurrent(1e-6, 0) == 0
    assert responsivity(0, 1e-6) == 0
    assert responsivity_from_qe(0, 1550e-9) == 0
    assert quantum_efficiency(0, 1550e-9) == 0
    assert shot_noise_density(0, 0) == 0
    assert shot_noise_rms(0, 0, 1e6) == 0


def test_qe_at_1550_nm():
    # 按 SI 定义常数独立计算，避免用正向函数生成逆向测试的期望值。
    assert responsivity_from_qe(0.8, 1550e-9) == approx_si(1.0001274482313022)
    assert quantum_efficiency(0.9, 1550e-9) == approx_si(0.7199082489669693)


def test_unity_qe_limit():
    maximum = responsivity_from_qe(1, 1550e-9)
    assert maximum == approx_si(1.2501593102891278)
    assert quantum_efficiency(maximum, 1550e-9) == approx_si(1)
    with pytest.raises(ValueError, match="外量子效率大于 1"):
        quantum_efficiency(nextafter(maximum, inf), 1550e-9)


@pytest.mark.parametrize("light_a, dark_a", [(1e-6, 0), (0, 1e-6), (0.9e-6, 0.1e-6)])
def test_shot_noise_at_one_microamp(light_a, dark_a):
    # 各组总电流均为 1 µA。单边噪声密度乘以 √(1 MHz) 得到 RMS。
    assert shot_noise_density(light_a, dark_a) == approx_si(5.660700723408719e-13)
    assert shot_noise_rms(light_a, dark_a, 1e6) == approx_si(5.660700723408719e-10)


def test_dark_current_must_be_explicit():
    with pytest.raises((TypeError, ValueError)):
        shot_noise_density(1e-6)
    with pytest.raises((TypeError, ValueError)):
        shot_noise_rms(1e-6, enbw_hz=1e6)


@pytest.mark.parametrize(
    "calculate, args",
    [
        (photocurrent, (-1e-6, 0.9)),
        (photocurrent, (1e-6, -0.9)),
        (photocurrent, (True, 0.9)),
        (photocurrent, (1e-6, "0.9")),
        (responsivity, (-1e-6, 1e-6)),
        (responsivity, (0, 0)),
        (responsivity, (1e-6, inf)),
        (responsivity_from_qe, (-0.01, 1550e-9)),
        (responsivity_from_qe, (1.001, 1550e-9)),
        (responsivity_from_qe, (0.8, 0)),
        (quantum_efficiency, (-0.1, 1550e-9)),
        (quantum_efficiency, (0.9, 850e-9)),  # 无倍增 PIN 反推效率超过 1
        (quantum_efficiency, (0.9, -1550e-9)),
        (shot_noise_density, (-1e-9, 1e-6)),
        (shot_noise_density, (1e-6, -1e-9)),
        (shot_noise_density, (nan, 1e-9)),
        (shot_noise_rms, (1e-6, -1e-9, 1e6)),
        (shot_noise_rms, (1e-6, 0, 0)),
        (shot_noise_rms, (1e-6, 0, -1)),
        (shot_noise_rms, (1e-6, 0, inf)),
    ],
)
def test_invalid_input(calculate, args):
    with pytest.raises(ValueError):
        calculate(*args)


@pytest.mark.parametrize(
    "calculate, args",
    [
        (photocurrent, (1e308, 2)),
        (photocurrent, (1e-300, 1e-30)),
        (responsivity, (1e308, 1e-6)),
        (responsivity_from_qe, (0.8, 1e308)),
        (quantum_efficiency, (1, 1e308)),
        (shot_noise_rms, (5e-324, 0, 5e-324)),
    ],
)
def test_reject_unrepresentable_results(calculate, args):
    with pytest.raises(ValueError, match="浮点数"):
        calculate(*args)
