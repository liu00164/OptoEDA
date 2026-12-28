"""F5 离线核查器。独立写出脚位预期与测试网表，不运行 CLI。"""

import json
from copy import deepcopy
from decimal import Decimal

import pytest

from optoeda.eda.check import check, is_rf_fault, read_json, value_si


@pytest.fixture
def sample():
    expected = {
        "case": "S0",
        "parts": {
            "D1": {"props": {"Supplier Part": ""}, "pins": {"1": "VDD", "2": "SUM"}},
            "U1": {"props": {"Manufacturer Part": ""},
                   "pins": {"1": "OUT", "2": "GND", "3": "VREF", "4": "SUM", "5": "VDD"},
                   "pin_names": {"3": "+IN", "4": "-IN"}},
            "R1": {"props": {"Manufacturer Part": "0603WAF2203T5E", "Supplier Part": "C22961",
                             "Value": "220kΩ", "FootprintName": "R0603"},
                   "pins": {"1": "SUM", "2": "OUT"}},
            "C1": {"props": {"Value": "0.5pF"}, "pins": {"1": "SUM", "2": "OUT"}},
            "J1": {"props": {}, "pins": {"1": "VDD", "2": "GND", "3": "VREF", "4": "OUT"}},
        },
    }

    def part(ref, nets, **props):
        pins = {str(i): {"number": str(i), "net": net} for i, net in enumerate(nets, 1)}
        return {"props": {"Designator": ref, **props}, "pinInfoMap": pins}

    parts = {
        "d": part("D1", ["VDD", "SUM"]),
        "u": part("U1", ["OUT", "GND", "VREF", "SUM", "VDD"]),
        "r": part("R1", ["SUM", "OUT"], Value="220kΩ", FootprintName="R0603",
                  **{"Manufacturer Part": "0603WAF2203T5E", "Supplier Part": "C22961"}),
        "c": part("C1", ["SUM", "OUT"], Value="0.5pF"),
        "j": part("J1", ["VDD", "GND", "VREF", "OUT"]),
    }
    parts["u"]["pinInfoMap"]["3"]["name"] = "+IN"
    parts["u"]["pinInfoMap"]["4"]["name"] = "-IN"
    editor = [{"props": p["props"].copy(), "pins": list(p["pinInfoMap"])} for p in parts.values()]
    return expected, {"version": "2.0.0", "components": parts}, editor


@pytest.mark.parametrize("text, unit, si", [
    ("220000Ω", "Ω", "220000"), ("0.22 MΩ", "Ω", "220000"), ("0.5pF", "F", "5e-13"),
    ("0.0005nF", "F", "5e-13"), ("500fF", "F", "5e-13"), ("1µF", "F", "1e-6"),
])
def test_value_si(text, unit, si):
    assert value_si(text, unit) == Decimal(si)


@pytest.mark.parametrize("bad", [None, True, 0.5, "0.5", "0.5p", "nanF", "1PF", "0F",
                                 "0.5pΩ", "-1pF", "5e-13F", "0,5pF", "0.5pF±0.1pF"])
def test_value_rejects_ambiguous_or_wrong_unit(bad):
    with pytest.raises(ValueError):
        value_si(bad, "F")


def test_comparison_keeps_raw_equivalent_values_and_networks(sample):
    expected, netlist, editor = sample
    netlist["components"]["r"]["props"]["Value"] = "220000Ω"
    editor[3]["props"]["Value"] = "500fF"
    original = deepcopy(sample)
    result = check(expected, netlist, editor)
    assert result["ok"] and result["pins"] == 15 and not is_rf_fault(result)
    assert result["normalized"]["R1"]["props"]["Value"] == "220000Ω"
    assert result["nets"]["SUM"] == ["C1.1", "D1.2", "R1.1", "U1.4"]
    assert sample == original


@pytest.mark.parametrize("ref, field, value", [
    ("c", "Value", "0.5nF"), ("c", "Value", "0.6pF"), ("r", "Value", "220"),
    ("r", "Value", "220.00000000000000000000000000000001kΩ"),
    ("r", "Manufacturer Part", ""), ("r", "Supplier Part", "C1671"),
    ("r", "FootprintName", "R0402"), ("u", "Manufacturer Part", "unexpected"),
])
def test_wrong_material(sample, ref, field, value):
    expected, netlist, editor = sample
    netlist["components"][ref]["props"][field] = value
    result = check(expected, netlist, editor)
    assert not result["ok"] and not is_rf_fault(result)
    diff, = result["differences"]
    assert diff["field"] == field and diff["actual"] == value and diff["source"] == "netlist"


def test_stale_reopen_and_hidden_or_duplicate_editor_pin(sample):
    expected, netlist, editor = sample
    editor[2]["props"]["Value"] = "180kΩ"
    editor[1]["pins"].append("5")
    result = check(expected, netlist, editor)
    assert {(d["ref"], d["field"], d["source"]) for d in result["differences"]} == {
        ("R1", "Value", "readback"), ("U1", "pins", "readback")}


def test_readback_pin_names_checked_independently(sample):
    expected, netlist, editor = sample
    editor[1]["pin_names"] = {"3": "+IN", "4": "-IN"}
    assert check(expected, netlist, editor)["ok"]
    editor[1]["pin_names"]["3"] = "-IN"
    diff, = check(expected, netlist, editor)["differences"]
    assert diff["source"] == "readback" and diff["ref"] == "U1" and diff["field"] == "3"
    assert diff["expected"] == "+IN" and diff["actual"] == "-IN"


@pytest.mark.parametrize("op", ["extra", "missing", "duplicate", "extra_pin", "missing_pin",
                                "pin_number", "pin_prop", "pin_name", "readback_duplicate"])
def test_part_set_and_pin_identity(sample, op):
    expected, netlist, editor = sample
    parts = netlist["components"]
    pins = parts["u"]["pinInfoMap"]
    if op in ("duplicate", "extra"):
        parts["new"] = deepcopy(parts["u"])
        if op == "extra":
            parts["new"]["props"]["Designator"] = "U2"
    elif op == "missing":
        del parts["u"]
    elif op == "extra_pin":
        pins["6"] = {"number": "6", "net": "VDD"}
    elif op == "missing_pin":
        del pins["5"]
    elif op == "pin_number":
        pins["4"]["number"] = 4
    elif op == "pin_prop":
        pins["4"]["props"] = {"Pin Number": "3"}
    elif op == "pin_name":
        pins["4"]["name"] = "+IN"
    elif op == "readback_duplicate":
        editor.append(editor[1])
    result = check(expected, netlist, editor)
    assert not result["ok"] and not is_rf_fault(result)
    assert {d["ref"] for d in result["differences"]} == {"U2" if op == "extra" else "U1"}


@pytest.mark.parametrize("ref, wrong", [
    ("d", {"1": "SUM", "2": "VDD"}), ("u", {"3": "SUM", "4": "VREF"}),
    ("u", {"3": "GND"}), ("c", {"1": "OUT"}), ("r", {"1": "unexpected"}),
    ("r", {"1": "OUT"}), ("r", {"2": ""}),
])
def test_polarity_swaps_splits_and_short_circuits(sample, ref, wrong):
    expected, netlist, editor = sample
    for number, net in wrong.items():
        netlist["components"][ref]["pinInfoMap"][number]["net"] = net
    result = check(expected, netlist, editor)
    assert not result["ok"] and not is_rf_fault(result)
    assert {d["field"]: d["actual"] for d in result["differences"]} == wrong


def test_anonymous_rename_requires_full_pin_set(sample):
    expected, netlist, _ = sample
    expected["anonymous"] = ["local"]
    for ref, key, pin in (("J1", "j", "2"), ("U1", "u", "2")):
        expected["parts"][ref]["pins"][pin] = "local"
        netlist["components"][key]["pinInfoMap"][pin]["net"] = "$N11"
    assert check(expected, netlist)["ok"]
    netlist["components"]["j"]["pinInfoMap"]["2"]["net"] = "$N12"
    assert not check(expected, netlist)["ok"]
    expected["anonymous"] = ["SUM"]
    with pytest.raises(ValueError, match="匿名"):
        check(expected, netlist)


def test_case_is_independent_and_distinct_from_confirmed_nc(sample):
    expected, netlist, editor = sample
    expected["parts"]["D1"]["pins"]["3"] = "@CASE"
    editor[0]["pins"].append("3")
    pins = netlist["components"]["d"]["pinInfoMap"]
    assert not check(expected, netlist, editor)["ok"]
    pins["3"] = {"number": "3", "net": "GND"}
    assert not check(expected, netlist, editor)["ok"]
    pins["3"]["net"] = ""
    assert check(expected, netlist, editor)["ok"]
    editor[0]["active_nc"] = ["3"]
    assert not check(expected, netlist, editor)["ok"]
    expected["parts"]["D1"]["pins"]["3"] = "@NC"
    assert check(expected, netlist, editor)["ok"]
    assert not check(expected, netlist)["ok"]


def test_fault_requires_only_r1_pin_1_and_intact_feedback(sample):
    expected, netlist, editor = sample
    pins = netlist["components"]["r"]["pinInfoMap"]
    pins["1"]["net"] = ""
    result = check(expected, netlist, editor)
    assert is_rf_fault(result) and not result["ok"]
    assert result["differences"] == [dict(case="S0", ref="R1", field="1", expected="SUM",
                                          actual="", reason="连接不符，空网名", source="netlist")]
    del pins["1"]["net"]
    assert not is_rf_fault(check(expected, netlist, editor))
    del pins["1"]
    assert is_rf_fault(check(expected, netlist, editor))
    assert not is_rf_fault(check(expected, netlist))
    editor[2]["pins"].remove("1")
    assert not is_rf_fault(check(expected, netlist, editor))
    editor[2]["pins"].append("1")
    netlist["components"]["c"]["pinInfoMap"]["1"]["net"] = ""
    assert not is_rf_fault(check(expected, netlist, editor))


@pytest.mark.parametrize("text", ["", "{", '{"k":{"1":{},"1":{}}}', "[NaN]", "Infinity", "1e999"])
def test_json_rejects_corruption_and_duplicate_keys(text, tmp_path):
    path = tmp_path / "网表 有空格.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        read_json(path)
    path.write_text(json.dumps({"value": 1.5}), encoding="utf-8-sig")
    assert read_json(path) == {"value": 1.5}


@pytest.mark.parametrize("bad", [[], {}, {"version": "3.0.0", "components": {}},
                                 {"version": "2.0.0", "components": []},
                                 {"version": "2.0.0", "components": {"r": {}}}])
def test_malformed_netlist_is_never_a_detected_fault(sample, bad):
    with pytest.raises(ValueError):
        check(sample[0], bad)


def test_no_parts_cannot_match_or_trigger_fault(sample):
    result = check(sample[0], {"version": "2.0.0", "components": {}})
    assert not result["ok"] and not is_rf_fault(result)
