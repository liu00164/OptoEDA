"""结构化入口、真实调用链、候选运放和缺参处理。"""

import json
from math import pi, sqrt

import pytest

from optoeda.core.tia import TIADesignInput, TIADesignResult, design_tia


def sample(**changes):
    return dict(
        source="合成输入，无并联漏导", power=dict(minimum=1, maximum=10, unit="uW"),
        responsivity_a_per_w=.9, target="baseline", target_v=2,
        reference_v=2.5, direction="in", supply_v=(0, 5), dark_current_a=0,
        tolerance=dict(rf=.001, responsivity=.001, offset_v=0, reference_v=0, dark_a=0, bias_a=0),
        opamp=dict(a0=1e5, gbw_hz=40e6, bias_a=0, offset_v=0, drive_a=.1,
                   slew_v_s=10e6, output_v=(.1, 4.9), common_mode_v=(.1, 4.9)),
        capacitance=dict(ac_ground=True, total_f=10e-12),
        feedback=dict(parasitic_f=.1e-12, candidates_f=(.5e-12, .7e-12)),
        load_f=0, load_ohm=1e4, bandwidth_hz=1e6, phase_margin_deg=60, peaking_db=.5,
        detection_snr=1, snr_min_db=40, dynamic_range_db=20,
        bias_budget_v=1e-3, offset_budget_v=1e-3,
        noise=dict(low_hz=10, high_hz=1e6, temperature_k=300, reference_v_sqrt_hz=0,
                   bias_ohm=0, en_v_sqrt_hz=2e-9, en_corner_hz=0, in_a_sqrt_hz=1e-13, in_corner_hz=0),
    ) | changes


def by_name(r):
    return {c.name: c for c in r.checks}


def test_end_to_end():
    r = design_tia(sample())
    assert r.verdict == "PASS" and not r.alternatives
    assert all(c.basis and c.advice and c.margin >= 0 for c in r.checks)
    assert r.frequency.dc_gain_ohm == pytest.approx(r.dc.delta_max_v / 9e-6, rel=1e-12)
    assert r.performance.signal_min_v == pytest.approx(.198 / 1.00001, rel=1e-12)
    assert r.performance.margin_v == pytest.approx(r.dc.saturation_margin_v)
    assert r.feedback.external_f == pytest.approx(.5e-12, abs=0, rel=1e-12)
    checks = by_name(r)
    assert checks["slew"].target == pytest.approx(pi * 1e6 * 1.782 / 1.00001)
    assert checks["bias"].target == pytest.approx(1e-3 * 1.00001 / 220000, abs=0, rel=1e-12)
    assert checks["offset"].target == pytest.approx(.00100001)
    assert checks["drive"].target > 2.49e-4
    assert TIADesignResult.model_validate_json(r.model_dump_json()) == r
    json.dumps(r.model_dump(), allow_nan=False)


def test_f14_noise_budget():
    r = design_tia(sample())
    for name, key, weight in (("en", "voltage", r.noise.voltage_weight_hz),
                              ("in", "inverting", r.noise.current_weight_ohm2_hz)):
        rest = sum(v.rms_v**2 for k, v in r.noise.sources.items() if k != key)
        allowed = (.198 / 1.00001 / 100) ** 2
        assert by_name(r)[name].target == pytest.approx(sqrt((allowed-rest)/weight), rel=1e-12, abs=0)
    impossible = design_tia(sample(snr_min_db=130), alternatives=False)
    assert all(by_name(impossible)[k].status == "FAIL" for k in ("en", "in", "snr"))


def test_recalculated_alternatives_and_infeasible_fixed_capacitor():
    x = sample()
    x["feedback"]["external_f"] = 0
    r = design_tia(x)
    assert r.verdict == "FAIL" and r.frequency.phase_margin_deg < 20
    assert by_name(r)["compensation"].status == "FAIL"
    assert by_name(r)["peaking"].status == "FAIL"
    assert len(r.alternatives) == 6
    first = r.alternatives[0]
    assert first.verdict == "PASS" and first.output_rms_v < r.noise.output_rms_v
    assert first.phase_margin_deg > 60 and first.bandwidth_hz < r.frequency.bandwidth_hz
    assert first.gain_ohm == r.frequency.dc_gain_ohm
    assert design_tia(first.inputs).frequency.bandwidth_hz == first.bandwidth_hz


def test_conflicts():
    x = sample(rf_ohm=470e3, rf_min_ohm=470e3, bandwidth_hz=5e6)
    x["opamp"].update(gbw_hz=2e6, slew_v_s=1e5, drive_a=1e-6)
    r = design_tia(x)
    checks = by_name(r)
    assert not r.dc.nominal.feasible
    assert all(checks[k].status == "FAIL" for k in
               ("saturation", "rf", "output", "bandwidth", "drive", "slew"))
    assert checks["gbw"].status == "WARNING"
    assert checks["snr"].status == "INSUFFICIENT_DATA"
    assert all(a.verdict == "FAIL" for a in r.alternatives)


@pytest.mark.parametrize("part,key,affected", [
    ("opamp", "a0", "stable"), ("opamp", "gbw_hz", "phase_margin"),
    ("noise", "in_a_sqrt_hz", "snr"), ("noise", "temperature_k", "noise"),
    ("tolerance", "offset_v", "worst_saturation"), ("opamp", "bias_a", "saturation"),
])
def test_missing(part, key, affected):
    x = sample()
    del x[part][key]
    r = design_tia(x)
    assert r.verdict == by_name(r)[affected].status == "INSUFFICIENT_DATA"
    assert by_name(r)[affected].reason
    if part == "noise":
        assert r.noise.output_rms_v > 0 and not r.noise.complete
    if key == "bias_a":
        assert not r.performance.complete and r.performance.saturation_w is None


def test_no_crossing_and_unstable():
    x = sample()
    x["opamp"].update(a0=.5)
    r = design_tia(x, alternatives=False)
    assert by_name(r)["phase_margin"].status == "INSUFFICIENT_DATA"
    x["opamp"].update(a0=27, gbw_hz=27, extra_poles_hz=(1, 1))
    r = design_tia(x, alternatives=False)
    assert by_name(r)["stable"].status == "FAIL"
    assert r.noise is None and r.performance is None


@pytest.mark.parametrize("change", [
    dict(bandwidth_hz=0), dict(bandwidth_hz=-1), dict(load_ohm=-1000),
    dict(peaking_db=-1), dict(phase_margin_deg=200), dict(load_f=-1e-13),
    dict(detection_snr=0), dict(bandwidth_mhz=1), dict(snr_min_db=-1e308),
])
def test_input_errors(change):
    with pytest.raises(ValueError):
        design_tia(TIADesignInput(**sample(**change)))


def test_agent_json_and_conservative_drive():
    data = json.loads(TIADesignInput(**sample()).model_dump_json())
    data["opamp"]["drive_a"] = 255e-6
    r = design_tia(data, alternatives=False)
    assert by_name(r)["drive"].status == "PASS"
    assert by_name(r)["ac_drive"].status == "WARNING"
    assert r.verdict == "WARNING"


def test_invalid_optional_trial_does_not_hide_fixed_value():
    r = design_tia(sample(
        rf_ohm=1e5, opamp=dict(a0=8, gbw_hz=8e6, extra_poles_hz=(1e6,)),
        capacitance=dict(ac_ground=True, total_f=1 / (2 * pi * 1e5 * 1e6)),
        feedback=dict(parasitic_f=0, external_f=1e-12),
    ), alternatives=False)
    assert r.frequency.stable and any("虚轴" in w for w in r.warnings)
    with pytest.raises(ValueError, match="下溢"):
        design_tia(sample(rf_ohm=1e-200, power=dict(minimum=1e-150, maximum=1, unit="W")))
