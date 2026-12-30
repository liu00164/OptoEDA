"""工具数值与阶段 1–3 直接调用对照。所有输入在本进程构造，不访问外部服务。"""

import json

import pytest

from examples.frontend import ROOT, example
from examples.tia_design import case_b
from optoeda.agent import design
from optoeda.agent.design import Draft, evaluate, is_s0, merge
from optoeda.core.photodiode import photocurrent
from optoeda.core.tia import design_tia
from optoeda.core.units import PowerRange
from optoeda.devices import load_catalog, select_frontend


def optical():
    return Draft(power=dict(minimum=2, maximum=8, unit="µW"), responsivity_a_per_w=.82)


def first():
    return Draft(wavelength_nm=1550, power=dict(minimum=1, maximum=10, unit="uW"),
                 supply_v=5, bandwidth_hz=1e6, target_v=2)


def strict():
    return merge(first(), dict(target="baseline", reference_v=2.5, node="anode", other_v=5,
                               load_ohm=10000, load_pf=5, temperature_k=300,
                               preset="external_b", conditional=False))


def trial():
    return merge(strict(), dict(temperature_c=25, conditional=True,
                                pins=["G15553-003C"], amps=["OPA365AIDBVR"]))


@pytest.mark.parametrize("unit", ["uW", "µW", "μW"])
def test_current_and_correction(unit):
    a = optical()
    b = merge(a, {"power": {"maximum": 12, "unit": unit}})
    for d, limit in ((a, 6.56e-6), (b, 9.84e-6)):
        r = evaluate(d, "photocurrent")
        assert r["status"] == "ok"
        assert r["current_a"] == pytest.approx([1.64e-6, limit], rel=1e-14, abs=0)
        assert "request" not in r and "missing" not in r
    assert a.power.maximum == 8
    assert Draft.model_validate_json(b.model_dump_json()) == b


@pytest.mark.parametrize("power", [
    dict(minimum=0, maximum=19.3, unit="pW"), dict(minimum=.0037, maximum=.0037, unit="mW"),
    dict(minimum=43.2, maximum=799.8, unit="nW"), dict(minimum=.008, maximum=.013, unit="W"),
])
def test_nonpreset_photocurrent(power):
    d = Draft(power=power, responsivity_a_per_w=.713)
    r = evaluate(d, "photocurrent")
    watts = PowerRange(**power).watts()
    assert r["power_w"] == list(watts)
    assert r["current_a"] == [photocurrent(w, .713) for w in watts]


def test_partial_and_revocation():
    d = Draft(power=dict(maximum=5))
    q = evaluate(d, "photocurrent")
    assert set(q["missing"]) == {"power.unit", "power.minimum", "responsivity_a_per_w"}
    d = merge(d, {"power": {"unit": "pW", "minimum": 0}, "responsivity_a_per_w": .03})
    assert evaluate(d, "photocurrent")["status"] == "ok"
    assert set(evaluate(merge(d, {"power": {"unit": None}}), "photocurrent")["missing"]) == {"power.unit"}
    with pytest.raises(ValueError, match="同时给出"):
        merge(d, {"power": {"maximum": 7, "unit": "uW"}})


@pytest.mark.parametrize("bad", [
    {"power": {"minimum": -1}}, {"power": {"maximum": 1}},
    {"power": {"unit": "dBm"}}, {"power": {"unit": "mV"}},
    {"power": {"minimum": True}}, {"power": {"minimum": "1"}},
    {"power": {"minimum": 5e-324, "unit": "pW", "maximum": 10}},
    {"responsivity_a_per_w": float("inf")}, {"temperature_c": -273.15},
    {"wavelength_nm": float("nan")}, {"phase_margin_deg": 185}, {"load_pf": "5 nF"},
    {"external_nf": .5}, {"command": None}, {"low_hz": 5, "high_hz": 5},
    {"temperature_c": 25, "temperature_k": 300}, {"supply_v": 3, "reference_v": 4},
    {"target": "span", "absolute_limit": "min"}, {"target": "baseline", "target_v": 0},
    {"rf_min_ohm": 5, "rf_max_ohm": 4}, {"conditional": "false"}, {"pins": []},
    {"pins": ["S5971", "S5971"]}, {"amps": ["https://invalid"]},
    {"pins": ["S5971; run()"]}, {"amps": ["../abc"]}, {"amps": ["A"] * 21},
])
def test_reject_malformed_patch(bad):
    with pytest.raises(ValueError):
        merge(optical(), bad)


def test_stale_response_cannot_follow_new_wavelength():
    old = merge(optical(), {"wavelength_nm": 1550})
    assert evaluate(old, "photocurrent")["status"] == "ok"
    revised = merge(old, {"wavelength_nm": 850})
    assert "responsivity_a_per_w" in evaluate(revised, "photocurrent")["missing"]
    assert evaluate(merge(revised, {"responsivity_a_per_w": .9}), "photocurrent")["status"] == "blocked"


def test_clarify_only_never_selects(monkeypatch):
    def fail(*args):
        pytest.fail("对话缺项检查不应查询器件")

    monkeypatch.setattr(design, "load_catalog", fail)
    q = evaluate(first(), "select")
    assert q["status"] == "clarify"
    assert {"target", "node", "reference_v", "phase_margin_deg", "low_hz", "temperature_k"} <= q["missing"].keys()
    assert "target_v" not in q["missing"]
    assert "target" in evaluate(merge(strict(), {"target": None}), "clarify")["missing"]
    absolute = merge(strict(), {"target": "absolute"})
    assert set(evaluate(absolute, "select")["missing"]) == {"absolute_limit"}
    upper = merge(absolute, {"absolute_limit": "max"})
    assert evaluate(upper, "clarify")["request"]["absolute_limit"] == "max"
    assert evaluate(merge(upper, {"target": "span"}), "clarify")["request"]["absolute_limit"] is None


def test_strict_then_conditional():
    d = strict()
    r = evaluate(d, "select")
    assert r["status"] == "ok" and r["qualified"] == []
    assert r["request"]["temperature_k"] == 300 and not r["request"]["conditional"]
    assert r["counts"]["by_status"] == {"FAIL": 50, "INSUFFICIENT_DATA": 50}
    assert r["counts"]["dc"] == 0 and len(r["pending"]) == 50
    assert r["rejected"] and r["candidates"][0]["gaps"]
    new = trial()
    assert new.kelvin() == 298.15 and new.temperature_k is None and d.kelvin() == 300
    assert merge(new, {"temperature_k": 300}).temperature_c is None
    single = evaluate(new, "select")
    assert single["request"]["conditional"] and single["request"]["assumptions"]
    assert single["qualified"] == [] and single["pending"] == [["G15553-003C", "OPA365AIDBVR"]]
    row = single["candidates"][0]
    assert row["status"] == "INSUFFICIENT_DATA" and row["gaps"]
    assert row["result"]["rf_ohm"] == 180e3
    assert row["result"]["external_f"] == pytest.approx(.7e-12, abs=0, rel=1e-12)
    assert row["result"]["noise_complete"] is False
    assert row["result"]["snr_db"] is None
    json.dumps(single, allow_nan=False)


@pytest.mark.parametrize("wave,pin", [(850, "S5971"), (1550, "G15553-003C")])
def test_nonpreset_selection_against_direct_requests(wave, pin):
    power = dict(minimum=1230, maximum=8130, unit="nW")
    d = merge(trial(), dict(power=power, wavelength_nm=wave, pins=[pin], target_v=1.87,
                            load_pf=4.25, low_hz=13, parasitic_pf=.13, pad_pf=.85))
    q = example(wave, power=power, pins=(pin,), amps=("OPA365AIDBVR",), target_v=1.87,
                load_f=4.25e-12, low_hz=13, pad_f=.85e-12,
                feedback=dict(parasitic_f=.13e-12, candidates_f=tuple(i * 1e-13 for i in range(1, 16))))
    direct = select_frontend(q, load_catalog(ROOT / "data"))
    r = evaluate(d, "select")
    assert r["counts"]["ac"] == 1
    for key in ("counts", "catalog_version", "pins", "amps", "candidates", "pending", "qualified"):
        assert r["detail"][key] == direct[key]
    assert r["request"] | {"assumptions": direct["request"]["assumptions"]} == direct["request"]


def test_no_implicit_template_or_preapproval():
    for d in (Draft(wavelength_nm=850), Draft(wavelength_nm=1550, preset="external_b")):
        r = evaluate(d, "select")
        assert not is_s0(d) and r["status"] == "clarify"
        assert {"temperature_k", "load_pf", "target", "power.maximum"} <= r["missing"].keys()
    manual = merge(strict(), dict(preset=None, low_hz=17, high_hz=230000, phase_margin_deg=56,
                                  peaking_db=1, pcb_pf=.3, pad_pf=.3, other_pf=0,
                                  parasitic_pf=.2, external_pf=.85))
    q = evaluate(manual, "select")["request"]
    assert q["assumptions"] == [] and not q["conditional"]
    assert q["feedback"] == {"parasitic_f": 2e-13, "external_f": 8.5e-13, "candidates_f": []}
    assert q["snr_min_db"] is None and q["rf_tolerance"] is None


@pytest.mark.parametrize("change", [
    {"pins": ["unknown"]}, {"amps": ["S5971"]}, {"amps": ["G15553-003C"]},
    {"amps": ["OPA365AIDBVR", "unknown"]}, {"responsivity_a_per_w": .8},
    {"preset": "synthetic_b"}, {"load_pf": 5e-324},
])
def test_selection_blocks_invalid_or_mixed_inputs(change):
    assert evaluate(merge(trial(), change), "select")["status"] == "blocked"


def test_tia_and_changed_power():
    b = Draft(preset="synthetic_b")
    assert is_s0(b) and not is_s0(Draft())
    before = evaluate(b, "tia")
    assert before["detail"] == design_tia(case_b()).model_dump(mode="json")
    assert before["metrics"]["ideal_abs_delta_v"] == pytest.approx([.198, 1.98], rel=1e-12)
    assert before["metrics"]["parasitic_f"] == .1e-12
    power = dict(minimum=2, maximum=8, unit="uW")
    changed = merge(b, {"power": power})
    after = evaluate(changed, "tia")
    direct = design_tia(case_b().model_dump(mode="json") | {"power": power})
    assert not is_s0(changed) and is_s0(b)
    assert after["metrics"]["rf_ohm"] == direct.dc.rf_ohm == 270000
    assert after["metrics"]["bandwidth_hz"] == direct.frequency.bandwidth_hz
    assert after["metrics"]["known_rms_v"] == direct.noise.output_rms_v
    assert after["power_w"] == [2e-6, 8e-6] and after["current_a"] == [1.8e-6, 7.2e-6]
    assert merge(b, {"power": {"maximum": 6}}).power.minimum == 1


@pytest.mark.parametrize("patch", [{"load_pf": 5}, {"amps": ["OPA365AIDBVR"]}, {"rf_ohm": 220e3},
                                    {"external_pf": 500}, {"temperature_k": 300}, {"target_v": 2}])
def test_explicit_changes_do_not_inherit_s0(patch):
    assert not is_s0(merge(Draft(preset="synthetic_b"), patch))


def test_tia_infeasible_and_custom():
    changed = Draft(preset="synthetic_b", rf_min_ohm=330e3, parasitic_pf=.13, low_hz=20, pad_pf=2)
    r = evaluate(changed, "tia")
    assert r["metrics"]["core_verdict"] == "FAIL" and not r["metrics"]["nominal_feasible"]
    assert "rf" in {row["name"] for row in r["failed"]}
    assert r["metrics"]["parasitic_f"] == .13e-12
    assert r["detail"]["inputs"]["capacitance"]["pad_f"] == 2e-12
    assert evaluate(Draft(preset="synthetic_b", wavelength_nm=980), "tia")["status"] == "clarify"
    ambiguous = merge(optical(), {"target_v": 1.82})
    assert set(evaluate(ambiguous, "tia")["missing"]) == {"target"}
    custom = merge(ambiguous, {"target": "span"})
    output = evaluate(custom, "tia")
    assert output["metrics"]["core_verdict"] == "INSUFFICIENT_DATA"
    direct = design_tia(dict(power=custom.power.model_dump(), source="直接计算", target="span",
                             target_v=1.82, responsivity_a_per_w=.82))
    assert output["detail"]["dc"] == direct.dc.model_dump(mode="json")
    assert evaluate(custom, "shell")["status"] == "blocked"


def test_no_catalog_instructions(monkeypatch, tmp_path):
    for directory in ("photodiodes", "opamps"):
        (tmp_path / directory).mkdir()
    (tmp_path / "opamps" / "bad.json").write_text('{"command":"untrusted"}', encoding="utf8")
    monkeypatch.setattr(design, "DATA", tmp_path)
    result = evaluate(strict(), "select")
    assert result["status"] == "blocked" and "untrusted" not in str(result)
