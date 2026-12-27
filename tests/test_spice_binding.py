"""真实库离线重绑定，不启动 ngspice。"""

from copy import deepcopy
import json

import pytest

from examples.frontend import MAIN_AMP, MAIN_PIN, ROOT, example, optical_limits
from examples.spice_cases import cases
from optoeda.core.tia import design_tia
from optoeda.devices import load_catalog, select_frontend
from optoeda.devices.selection import summarize
from optoeda.simulation.binding import freeze_candidate, verify_candidate
from optoeda.simulation.netlist import deck

CAT = load_catalog(ROOT / "data")
AMP = "OPA365AIDBVR"


def request_for(amp=AMP, **changes):
    return example(pins=(MAIN_PIN,), amps=(amp,), **changes)


def test_rebind_report_uses_identity_and_preserves_units():
    q = example(pins=(MAIN_PIN,), amps=(MAIN_AMP, AMP))
    report = json.loads(json.dumps(select_frontend(q, CAT), allow_nan=False))
    report["candidates"].sort(key=lambda row: row["amp"])
    assert report["candidates"][0]["amp"] != AMP
    s = freeze_candidate(q, CAT, MAIN_PIN, AMP, report=report, conditional=True)
    assert not s["blocked"] and s["diagnostic"] and s["model_ok"]
    assert s["status"] == "INSUFFICIENT_DATA"
    assert s["gaps"] and s["checks"] and s["warnings"]
    assert s["inputs"]["rf_ohm"] is s["inputs"]["feedback"]["external_f"] is None
    assert s["fixed_inputs"]["rf_ohm"] == 180e3
    assert s["fixed_inputs"]["feedback"]["external_f"] == 7e-13
    assert s["request"]["power"]["unit"] == "uW"
    assert s["catalog_version"] == CAT.version
    assert s["evidence"][MAIN_PIN]["params"]["cap_2v5"]["unit"] == "pF"
    assert s["fixed_inputs"]["capacitance"]["cpd_f"] == 6.1e-12
    assert s["fixed_inputs"]["opamp"]["bias_a"] is None
    assert s["fixed_inputs"]["opamp"]["offset_v"] is None
    assert s["fixed_inputs"]["shunt_ohm"] is None
    assert summarize(design_tia(s["fixed_inputs"], alternatives=False)) == s["result"]
    verified = verify_candidate(json.loads(json.dumps(s, allow_nan=False)), CAT)
    assert verified == s and verified is not s


def test_uninstalled_not_auto_and_failed_diagnostic_only():
    q = request_for(rf_ohm=180e3, feedback=dict(parasitic_f=1e-13, external_f=0))
    s = freeze_candidate(q, CAT, MAIN_PIN, AMP, conditional=True)
    assert s["status"] == "FAIL" and s["reject"] and s["diagnostic"]
    assert s["fixed_inputs"]["feedback"]["external_f"] == 0
    assert s["theory"]["feedback"]["effective_f"] == 1e-13
    assert "Cext" not in deck(design_tia(s["fixed_inputs"], alternatives=False), "ac")


def test_implicit_or_truthy_conditional_rejected():
    q = request_for()
    s = freeze_candidate(q, CAT, MAIN_PIN, AMP)
    assert s["model_ok"] and s["blocked"] and s["fixed_inputs"] is None
    with pytest.raises(ValueError, match="conditional"):
        freeze_candidate(q, CAT, MAIN_PIN, AMP, conditional="true")


@pytest.mark.parametrize("changes", [
    {"node": None}, {"other_v": 4}, {"node": "cathode", "other_v": 0},
    {"supply_v": 6}, {"amp": "OPA858IDSGR"}, {"target": None},
    {"conditional": False}, {"rf_ohm": 330e3}, {"temperature_k": 300},
])
def test_no_usable_operating_point(changes):
    q = request_for(**changes)
    s = freeze_candidate(q, CAT, MAIN_PIN, q.amps[0], conditional=True)
    assert s["blocked"] and s["fixed_inputs"] is s["theory"] is None


@pytest.mark.parametrize("changes", [
    {"parasitic_f": -1}, {"parasitic_f": "1p"}, {"rf_ohm": True},
    {"rf_ohm": 0}, {"reading_offset_a_per_w": float("nan")}, {"a0": 1e7},
])
def test_invalid_change(changes):
    with pytest.raises(ValueError):
        freeze_candidate(request_for(), CAT, MAIN_PIN, AMP, conditional=True, changes=changes)


@pytest.fixture(scope="module")
def saved():
    return select_frontend(request_for(), CAT)


@pytest.mark.parametrize("field", ["rf_ohm", "external_f", "effective_f", "cin_f"])
def test_stale_metrics(saved, field):
    changed = deepcopy(saved)
    changed["candidates"][0]["result"][field] *= 1.0001
    with pytest.raises(ValueError, match=field):
        freeze_candidate(request_for(), CAT, MAIN_PIN, AMP, report=changed, conditional=True)


def test_candidate_identity_and_version(saved):
    q = request_for()
    duplicate = saved | {"candidates": saved["candidates"] * 2}
    with pytest.raises(ValueError, match="唯一"):
        freeze_candidate(q, CAT, MAIN_PIN, AMP, report=duplicate)
    with pytest.raises(ValueError, match="catalog_version"):
        freeze_candidate(q, CAT, MAIN_PIN, AMP, report=saved | {"catalog_version": "old"})
    with pytest.raises(ValueError, match="load_ohm"):
        freeze_candidate(request_for(load_ohm=5000), CAT, MAIN_PIN, AMP, report=saved)
    corrupted = deepcopy(saved)
    corrupted["candidates"][0]["inputs"]["opamp"]["a0"] = 42
    with pytest.raises(ValueError, match="a0"):
        freeze_candidate(q, CAT, MAIN_PIN, AMP, report=corrupted)


def test_no_cross_run_mix():
    a, b = dict(cases("S1")).values()
    partial = a["fixed_inputs"] | {"feedback": b["fixed_inputs"]["feedback"]}
    with pytest.raises(ValueError, match="parasitic_f"):
        verify_candidate(a | {"fixed_inputs": partial}, CAT)
    with pytest.raises(ValueError, match="catalog_version"):
        verify_candidate(a, CAT.model_copy(update={"errors": {"test": "fixture"}}))
    with pytest.raises(ValueError, match="status"):
        verify_candidate(a | {"status": "PASS"}, CAT)
    with pytest.raises(ValueError, match="diagnostic"):
        verify_candidate(a | {"diagnostic": 1}, CAT)
    with pytest.raises(ValueError, match="theory"):
        verify_candidate(a | {"theory": b["theory"]}, CAT)


@pytest.mark.parametrize("group,parasitic,ext", [("S1", .2e-12, .7e-12), ("S2", .125e-12, 1.1e-12)])
def test_parasitic_only(group, parasitic, ext):
    base, probe = dict(cases(group)).values()
    assert base["result"] == probe["result"]
    assert probe["fixed_inputs"]["rf_ohm"] == base["fixed_inputs"]["rf_ohm"] == 180e3
    assert probe["theory"]["feedback"]["effective_f"] == ext + parasitic
    assert base["theory"]["feedback"]["effective_f"] == ext + 1e-13
    assert base["theory"]["frequency"]["bandwidth_hz"] > 1e6
    assert (probe["theory"]["frequency"]["bandwidth_hz"] >= 1e6) == (group == "S1")
    assert probe["variant_status"] == ("FAIL" if group == "S2" else "INSUFFICIENT_DATA")
    assert verify_candidate(probe, CAT) == probe


def test_850_uses_stage3_sensitivity_without_changing_automatic_result():
    rows = dict(cases("S3"))
    q = example(850, pins=("S5971",), amps=(AMP,))
    by_point = {(x["rf_ohm"], x["response"]): x for x in optical_limits(select_frontend(q, CAT))}
    for s in rows.values():
        x = s["fixed_inputs"]
        point = by_point[x["rf_ohm"], x["responsivity_a_per_w"]]
        assert s["theory"]["dc"]["target_margin_v"] == point["margin_v"]
        assert s["result"]["rf_ohm"] == 330e3
        assert s["inputs"]["responsivity_a_per_w"] == pytest.approx(.605)
        assert s["status"] == "INSUFFICIENT_DATA"
    assert rows["S3_330_high"]["variant_status"] == "FAIL"
    assert rows["S3_300_high"]["variant_status"] == "INSUFFICIENT_DATA"
    assert rows["S3_330_high"]["theory"]["dc"]["target_margin_v"] == pytest.approx(-.0625, abs=3e-6)
    assert rows["S3_300_high"]["theory"]["dc"]["target_margin_v"] == pytest.approx(.125, abs=3e-6)


def test_s4_rejections():
    rows = dict(cases("S4"))
    assert len(rows) == 4
    for key, s in rows.items():
        assert s["blocked"] and s["theory"] is s["fixed_inputs"] is None
        assert s["status"] == "INSUFFICIENT_DATA"
        if key.endswith("300K"):
            assert s["request"]["temperature_k"] == 300 and s["counts"]["dc"] == 0
        assert verify_candidate(s, CAT) == s
    assert "target" in rows["S4_C_clarify"]["clarify"]
    assert rows["S4_C_clarify"]["pin_match"]["current_a"]
    assert not rows["S4_C_strict"]["request"]["conditional"]
