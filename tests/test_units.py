"""验证光学量单位、边界及原始输入的保留。"""

import pytest
from pydantic import ValidationError

from optoeda.core.units import PowerRange, wavelength_to_m


@pytest.mark.parametrize(
    "unit, scale",
    [
        ("W", 1), ("mW", 1e-3), ("uW", 1e-6), ("µW", 1e-6), ("μW", 1e-6),
        ("nW", 1e-9), ("pW", 1e-12),
    ],
)
def test_power_units(unit, scale):
    power = PowerRange(minimum=1, maximum=10, unit=unit)
    assert power.watts() == pytest.approx((scale, 10 * scale), rel=1e-15, abs=0)
    assert power.model_dump() == {"minimum": 1, "maximum": 10, "unit": unit}


def test_power_single_point_and_immutability():
    assert PowerRange(minimum=0, maximum=0, unit="W").watts() == (0, 0)
    power = PowerRange(minimum=0.5, maximum=0.5, unit="mW")
    assert power.watts() == (5e-4, 5e-4)
    with pytest.raises(ValidationError, match="frozen"):
        power.unit = "W"
    with pytest.raises(ValidationError, match="extra_forbidden"):
        PowerRange(minimum=0, maximum=1, unit="W", scale=1)


@pytest.mark.parametrize(
    "low, high, field",
    [
        (-1, 0, "minimum"), (1, -1, "maximum"), (2, 1, "maximum"),
        (5e-324, 1, "minimum"), (0, 5e-324, "maximum"),
    ],
)
def test_invalid_power_interval(low, high, field):
    with pytest.raises(ValidationError, match=field):
        PowerRange(minimum=low, maximum=high, unit="pW")


@pytest.mark.parametrize(
    "unit, value",
    [
        ("m", 1.55e-6), ("mm", 0.00155), ("um", 1.55),
        ("µm", 1.55), ("μm", 1.55), ("nm", 1550),
    ],
)
def test_equivalent_wavelengths_at_curve_endpoint(unit, value):
    assert wavelength_to_m(value, unit) == 1.55e-6


@pytest.mark.parametrize("value", [0, -1, 5e-324])
def test_wavelength_must_remain_positive(value):
    with pytest.raises(ValueError):
        wavelength_to_m(value, "nm")


@pytest.mark.parametrize("value", [True, "1", float("inf"), float("-inf"), float("nan")])
def test_strict_finite_numbers(value):
    with pytest.raises(ValidationError, match="maximum"):
        PowerRange(minimum=0, maximum=value, unit="W")
    with pytest.raises(ValidationError):
        wavelength_to_m(value, "m")


@pytest.mark.parametrize("unit", ["", "MW", "Nm", "µ", "nm ", "dBm"])
def test_reject_ambiguous_or_unsupported_units(unit):
    with pytest.raises(ValidationError, match="unit"):
        PowerRange(minimum=0, maximum=1, unit=unit)
    with pytest.raises(ValidationError):
        wavelength_to_m(1, unit)
