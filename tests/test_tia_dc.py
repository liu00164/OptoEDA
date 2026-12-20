"""F-06、F-07 独立手算和异常输入。"""

import pytest

from optoeda.core.tia_dc import design_dc, standard_resistors
from optoeda.core.tia_models import DCDesignInput


def case(**changes):
    return DCDesignInput(**(dict(source="合成 A", power=dict(minimum=1, maximum=10, unit="uW"),
                                responsivity_a_per_w=0.9, target="baseline", target_v=2) | changes))


def test_baseline_and_span():
    a = design_dc(case())
    assert (a.i_min_a, a.i_max_a) == pytest.approx((9e-7, 9e-6), rel=1e-12, abs=0)
    assert a.ideal_rf_ohm == pytest.approx(2 / 9e-6, rel=1e-12)
    assert a.rf_ohm == 220000
    assert (a.delta_min_v, a.delta_max_v, a.span_v) == pytest.approx((.198, 1.98, 1.782))
    assert a.zero_v is a.v_max_v is None
    assert "a0" in a.missing and "tolerance.rf" in a.missing
    assert design_dc(case(target="span")).ideal_rf_ohm == pytest.approx(2 / 8.1e-6)


@pytest.mark.parametrize("direction,expected", [("in", (2.302, .52)), ("out", (2.698, 4.48))])
def test_direction(direction, expected):
    dc = design_dc(case(direction=direction, reference_v=2.5))
    assert (dc.v_min_v, dc.v_max_v) == pytest.approx(expected)


def test_absolute_and_offset():
    x = case(target="absolute", target_v=.52, absolute_limit="min", direction="in",
             reference_v=2.5, dark_current_a=1e-9,
             opamp=dict(offset_v=.001, bias_a=1e-9, a0=999))
    d = design_dc(x)
    assert d.ideal_rf_ohm == pytest.approx(220e3)
    assert d.zero_v == pytest.approx(.999 * 2.501)
    assert d.v_max_v == pytest.approx(.999 * .521)
    assert d.nominal.maximum == pytest.approx((2.501 - .52 / .999) / 9e-6)
    assert d.rf_ohm == 220e3


def test_lower_bound_and_zero_net():
    x = case(target="absolute", target_v=2, absolute_limit="min", reference_v=0, direction="out")
    assert design_dc(x).rf_ohm == 240e3
    d = design_dc(x.model_copy(update={"opamp": type(x.opamp)(bias_a=-9e-6), "rf_ohm": 220e3}))
    assert not d.nominal.feasible


def test_worst_case_preserves_offsets():
    d = design_dc(case(direction="in", reference_v=2.5, dark_current_a=1e-9,
                       tolerance=dict(rf=.01, responsivity=.01, dark_a=1e-9,
                                      reference_v=.05, bias_a=1e-9, offset_v=.02)))
    assert d.target_margin_v > 0
    assert d.worst_target_margin_v == pytest.approx(2 - 2.019798)
    assert d.worst.candidates[0] == 200e3
    assert d.worst_output_v[0] == pytest.approx(2.43 - 222200 * (9.09e-6 + 3e-9))


def test_dual_and_saturation():
    d = design_dc(case(supply_v=(-2.5, 2.5), reference_v=0, direction="in", rf_ohm=220e3,
                       opamp=dict(output_v=(-1.9, 1.9), common_mode_v=(.1, 1))))
    assert d.saturation_margin_v == pytest.approx(-.08)
    assert d.supply_margin_v == pytest.approx(.52)
    assert d.common_mode_margin_v == pytest.approx(-.1)
    assert d.nominal.maximum == pytest.approx(1.9 / 9e-6)


def test_shunt_linearized_at_reference():
    d = design_dc(case(reference_v=2, direction="in", rf_ohm=1e5, shunt_ohm=1e5,
                       opamp=dict(a0=100, offset_v=.01)))
    assert d.zero_v == pytest.approx(2.02 / 1.02)
    assert d.delta_max_v == pytest.approx(.9 / 1.02)


@pytest.mark.parametrize("series,count,top", [("E24", 24, 910), ("E96", 96, 976)])
def test_table(series, count, top):
    values = standard_resistors(100, 999, series)
    assert len(set(values)) == count
    assert values[0] == top and values[-1] == 100
    assert standard_resistors(0, 219999, series)[0] < 220000
    assert standard_resistors(218000, 219999, series) == ()
    with pytest.raises(ValueError):
        standard_resistors(100, 1, series)


@pytest.mark.parametrize("change", [
    dict(power=dict(minimum=-1, maximum=1, unit="W")),
    dict(power=dict(minimum=2, maximum=1, unit="W")),
    dict(responsivity_a_per_w=0), dict(responsivity_a_per_w=-1),
    dict(wavelength_m=850e-9), dict(rf_ohm=0), dict(rf_ohm=-1),
    dict(tolerance=dict(rf=1)), dict(target="absolute"), dict(supply_v=(5, 0)),
    dict(reference_v=6, supply_v=(0, 5)), dict(opamp=dict(output_v=(3, 3))),
    dict(opamp=dict(a0=float("inf"))), dict(rf_ohm=float("nan")),
    dict(rf_ohm=True), dict(target_v="2"), dict(reference_v=1, supply_v=(0, 1),
                                                 opamp=dict(output_v=(0, 5))),
    dict(rf_ohm=1e308, responsivity_a_per_w=1e10),
    dict(power=dict(minimum=0, maximum=0, unit="W")),
])
def test_invalid(change):
    with pytest.raises(ValueError):
        design_dc(case(**change))

def test_decimal_boundary():
    assert design_dc(case(responsivity_a_per_w=1)).rf_ohm == 200e3
    assert design_dc(case(responsivity_a_per_w=1, target_v=1.5)).target_margin_v == 0
    assert design_dc(case(responsivity_a_per_w=.1, target_v=1)).rf_ohm == 1e6
    assert design_dc(case(responsivity_a_per_w=.1, target_v=.9999999999999998)).rf_ohm == 910e3
