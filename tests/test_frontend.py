"""阶段 3 联调和独立异常夹具。临时变种不写回原厂库。"""

import json

import pytest

from examples.frontend import MAIN_AMP, MAIN_PIN, ROOT, example
from optoeda.core.tia import design_tia
from optoeda.devices import Catalog, Device, FrontendRequest, load_catalog, select_frontend
from optoeda.devices import selection

CAT = load_catalog(ROOT / "data")


def trial(pin=MAIN_PIN, amp=MAIN_AMP, catalog=CAT, **changes):
    request = example(pins=(pin,), amps=(amp,), **changes)
    return select_frontend(request, catalog)["candidates"][0]


def fixture(part, **changes):
    d = CAT.get(part)
    raw = d.model_dump(mode="json")
    for k, v in changes.items():
        raw["params"][k].update(v)
    device = Device.model_validate_json(json.dumps(raw))
    return Catalog(records=tuple(device if r.part == part else r for r in CAT.records), errors={})


@pytest.mark.parametrize("fixed", [True, False])
def test_main_source_to_core(fixed):
    row = trial(fixed=fixed)
    x, m = row["inputs"], row["result"]
    r = design_tia(x, alternatives=False)
    assert r.inputs.model_dump(mode="json") == x
    assert selection.summarize(r) == m
    assert row["checks"] == [item.model_dump() for item in r.checks]
    assert x["responsivity_a_per_w"] == 1.1 and x["dark_current_a"] == 73e-12
    assert r.cin_f == pytest.approx(17.1e-12, rel=1e-12, abs=0)
    assert r.dc.i_min_a == pytest.approx(1.1e-6, abs=0)
    assert r.dc.i_max_a == pytest.approx(11e-6, abs=0)
    assert r.dc.rf_ohm == (220e3 if fixed else 180e3)
    assert r.dc.delta_max_v == pytest.approx((2.42 if fixed else 1.98) / (1 + 10**-6.6))
    assert r.feedback.external_f == pytest.approx((.5 if fixed else 1.1)*1e-12, rel=1e-12, abs=0)
    assert row["status"] == ("FAIL" if fixed else "INSUFFICIENT_DATA")
    assert r.inputs.shunt_ohm is None and r.inputs.opamp.output_v is None
    assert r.inputs.opamp.bias_a is None and r.inputs.opamp.offset_v is None
    assert r.inputs.opamp.drive_a is None and r.inputs.tolerance.responsivity is None
    assert r.inputs.noise.en_corner_hz is None and r.inputs.noise.in_a_sqrt_hz is None
    assert not r.noise.complete and r.noise.output_rms_v > 0
    assert m["worst_margin_v"] is m["snr_db"] is m["dynamic_range_db"] is None


@pytest.mark.parametrize("node,v,expected", [
    ("anode", 5, 2.5), ("cathode", 0, 2.5), ("anode", 0, -2.5), ("cathode", 5, -2.5),
])
def test_f15(node, v, expected):
    q = example(node=node, other_v=v)
    assert q.reverse_v == expected
    row = trial(node=node, other_v=v)
    if expected < 0:
        assert row["status"] == "FAIL" and not row["inputs"]
    else:
        assert row["inputs"]["direction"] == ("in" if node == "anode" else "out")


@pytest.mark.parametrize("wave,response", [(840, .60), (850, .605), (860, .61)])
def test_si_curve_endpoints(wave, response):
    p = trial("S5971", "OPA365AIDBVR", wavelength_nm=wave)
    assert p["inputs"]["responsivity_a_per_w"] == pytest.approx(response)
    assert p["inputs"]["capacitance"]["cpd_f"] == 7.2e-12
    assert p["result"]["bandwidth_hz"] > 0


@pytest.mark.parametrize("wave,stage", [(839, "spectrum"), (861, "spectrum"), (1550, "limits")])
def test_no_extrapolation_or_gap(wave, stage):
    r = trial("S5971", wavelength_nm=wave)
    assert r["stage"] == stage and not r["result"]


@pytest.mark.parametrize("key", ["target", "target_v", "reference_v", "node", "other_v"])
def test_clarification(key):
    q = example(pins=(MAIN_PIN,), amps=(MAIN_AMP,), **{key: None})
    r = select_frontend(q, CAT)
    assert key in r["clarify"] and r["counts"]["dc"] == 0
    assert r["pins"][MAIN_PIN]["current_a"] is not None


@pytest.mark.parametrize("changes", [
    {"low_hz": 1e7}, {"reference_v": 6}, {"power": dict(minimum=3, maximum=1, unit="uW")},
    {"wavelength_nm": -1}, {"max_trials": 0}, {"target_v": -1}, {"supply_v": float("nan")},
    {"rf_min_ohm": 1e5, "rf_max_ohm": 1}, {"assumptions": ()},
])
def test_invalid_request(changes):
    with pytest.raises(ValueError):
        example(**changes)


def test_reversed_spectral_segment_and_conditions():
    with pytest.raises(ValueError, match="条件"):
        fixture("S5971", resp_840={"bias_v": 1})
    raw = CAT.get("S5971").model_dump(mode="json")
    raw["params"] = dict(reversed(list(raw["params"].items())))
    with pytest.raises(ValueError, match="递增"):
        Device.model_validate_json(json.dumps(raw))


def test_temperature_conflict_bias_and_missing():
    assert trial(temperature_k=300)["stage"] == "spectrum"
    assert trial(conditional=False)["stage"] == "spectrum"
    assert trial(catalog=fixture(MAIN_PIN, resp_1550={"conflict": True}))["stage"] == "spectrum"
    assert trial(catalog=fixture(MAIN_PIN, resp_1550={"bias_v": 5}))["stage"] == "spectrum"
    assert trial(other_v=30)["stage"] == "limits"
    p = trial(other_v=4)
    assert p["inputs"]["dark_current_a"] is p["inputs"]["capacitance"] is None
    assert p["result"]["bandwidth_hz"] is None
    p = trial(bandwidth_hz=2e6)
    assert p["inputs"]["capacitance"] is None
    assert trial(catalog=fixture(MAIN_AMP, aol={"grade": "min"}))["inputs"]["opamp"]["a0"] is None


def test_supply_cm_and_model():
    assert trial(supply_v=6)["stage"] == "limits"
    assert trial(amp="OPA356AIDBVR", reference_v=4)["stage"] == "limits"
    assert trial(amp="OPA858IDSGR")["stage"] == "model"
    assert trial(amp="AD8655ARZ")["inputs"]["opamp"]["a0"] is None
    assert trial(amp="OPA810IDBVR")["inputs"]["opamp"]["gbw_hz"] is None
    assert trial(amp="ADA4805-1ARJZ-R7")["result"]["bandwidth_hz"] is None
    bad = trial(amp="ADA4528-1ARMZ")
    assert "耦合" in bad["noise_error"]["reason"]
    assert bad["noise_error"]["inputs"]["noise"] and bad["inputs"]["noise"] is None
    assert bad["result"]["bandwidth_hz"] and bad["result"]["known_rms_v"] is None


def test_parasitic_limit_and_resistor_search():
    x = trial(feedback={"parasitic_f": 3e-12, "candidates_f": (.1e-12,)}, max_trials=2)
    assert "compensation" in x["reject"] and not x["feedback"]["feasible_external_f"]
    assert len(x["trials"]) == 2 and x["trials"][0]["rf_ohm"] > x["trials"][1]["rf_ohm"]
    assert x["trials"][0]["bandwidth_hz"] != x["trials"][1]["bandwidth_hz"]
    y = trial("G15553-005C", "AD8615AUJZ-REEL7")
    assert len(y["trials"]) > 1 and not y["result"]["failed"]
    assert trial(series="E96")["result"]["rf_ohm"] == 178000
    assert "output" in trial(fixed=True)["reject"]


def test_deterministic_and_no_leakage():
    q = example(amps=(MAIN_AMP, "AD8655ARZ", "OPA858IDSGR"))
    result = select_frontend(q, CAT)
    again = select_frontend(q.model_dump(mode="json"), CAT)
    assert json.loads(json.dumps(result, allow_nan=False)) == again
    assert not result["qualified"] and result["counts"]["pairs"] == 30
    assert result["counts"]["ac"] == 5 and result["counts"]["dc"] == 10
    for row in result["candidates"]:
        if row["amp"] == "AD8655ARZ" and row["inputs"]:
            assert row["inputs"]["opamp"]["a0"] is None
    assert FrontendRequest.model_validate_json(json.dumps(result["request"])) == q
    with pytest.raises(ValueError, match="订货号"):
        select_frontend(example(amps=("bad",)), CAT)


def test_one_error_does_not_abort(monkeypatch):
    def broken(x, *, alternatives):
        if MAIN_AMP in x.source:
            raise ValueError("fixture:aol")
        return design_tia(x, alternatives=alternatives)

    monkeypatch.setattr(selection, "design_tia", broken)
    r = select_frontend(example(pins=(MAIN_PIN,), amps=(MAIN_AMP, "OPA365AIDBVR")), CAT)
    assert r["counts"]["by_stage"] == {"theory": 1, "error": 1}
    assert "fixture:aol" in r["candidates"][-1]["gaps"]


def test_partial_limits_trigger_new_trial_and_do_not_certify():
    row = trial(amp="OPA356AIDBVR", rf_tolerance=.05)
    assert row["trials"][0]["known_corner_margin_v"] < -.078
    assert row["result"]["rf_ohm"] == 160e3
    assert row["result"]["known_corner_margin_v"] > .152
    assert row["result"]["worst_margin_v"] is None
    assert row["status"] == "INSUFFICIENT_DATA"


def test_conditions_are_independent():
    assert trial(amp="OPA356AIDBVR", reference_v=4, conditional=False)["stage"] == "limits"
    for name in ("wave_max", "reverse_max"):
        r = trial(catalog=fixture(MAIN_PIN, **{name: {"conflict": True}}))
        assert r["inputs"] is None and any(name in gap for gap in r["gaps"])
    q = example(pins=(MAIN_PIN,), amps=("bad", MAIN_AMP))
    batch = select_frontend(q, CAT)
    assert batch["counts"]["dc"] == 1 and "bad" in batch["errors"]


def test_unknown_load_does_not_supply_linear_swing():
    changes = dict(load_ohm=10000, load_to="ground")
    c = fixture(MAIN_AMP, swing_low=changes | {"value": .8}, swing_high=changes)
    row = trial(catalog=c, fixed=True)
    assert row["inputs"]["opamp"]["output_v"] == [.8, 4.9]
    assert "rf" in row["reject"]
    assert trial()["inputs"]["opamp"]["output_v"] is None


def test_near_zero_rsh_is_not_differential_resistance():
    row = trial(other_v=2.51)
    assert row["inputs"]["shunt_ohm"] is None
    assert any("shunt_diff" in message for message in row["gaps"])
    raw = CAT.get(MAIN_PIN).model_dump(mode="json")
    raw["params"]["shunt_diff"] = dict(
        value=42, unit="Mohm", grade="typ", temp_c=25, bias_v=.01,
        ref="fixture", conditions="单测构造的局部微分电阻",
    )
    device = Device.model_validate_json(json.dumps(raw))
    cat = Catalog(records=(device, CAT.get(MAIN_AMP)), errors={})
    assert trial(other_v=2.51, catalog=cat)["inputs"]["shunt_ohm"] == 42e6
    assert trial(catalog=cat)["inputs"]["shunt_ohm"] is None


def test_conflict_is_reported_at_affected_bias_only():
    r = trial("S5973", wavelength_nm=850, other_v=5.8)
    for key in ("cap", "dark"):
        assert any(f"{key} 测试条件冲突" in gap and "p.1" in gap for gap in r["gaps"])
    assert r["inputs"]["capacitance"] is r["inputs"]["dark_current_a"] is None
    at_curve_point = trial("S5973", wavelength_nm=850)
    assert at_curve_point["inputs"]["capacitance"]["cpd_f"] == 1.7e-12
