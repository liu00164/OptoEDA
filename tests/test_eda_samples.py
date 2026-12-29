"""4.1.128 的真实 S0 重开样本。保留业务字段，移除工程标识与无关库数据。"""

from pathlib import Path

import pytest

from optoeda.eda import workflow as flow
from optoeda.eda.check import check, is_rf_fault, read_json
from optoeda.eda.design import load_design
from optoeda.eda.topology import expected


@pytest.fixture
def samples():
    folder = Path(__file__).parent / "fixtures"
    return tuple(read_json(folder / f"tia_{name}.json") for name in ("good", "fault", "readback"))


@pytest.fixture(scope="module")
def spec():
    return expected(load_design("S0"))


def test_saved_s0_break_is_unique(spec, samples):
    good, fault, editor = samples
    before = check(spec, good, editor)
    after = check(spec, fault, editor)
    assert before["ok"] and before["nets"] == spec["nets"]
    assert before["pins"] == after["pins"] == 15
    assert is_rf_fault(after)
    assert after["differences"] == [dict(case="S0", ref="R1", field="1", expected="SUM",
                                          actual="", reason="连接不符，空网名", source="netlist")]
    assert after["nets"]["SUM"] == ["C1.1", "D1.1", "U1.4"]
    assert before["nets"]["OUT"] == after["nets"]["OUT"]


@pytest.mark.parametrize("key,value", [
    ("DeviceName", ""), ("Supplier Part", "C667174"), ("FootprintName", "R0402"),
    ("Manufacturer Part", "TD03G1803BT"), ("Tolerance", "±1%"),
])
def test_correct_value_cannot_mask_wrong_device(spec, samples, key, value):
    good, _, editor = samples
    resistor = next(x for x in good["components"].values() if x["props"]["Designator"] == "R1")
    resistor["props"][key] = value
    diff, = check(spec, good, editor)["differences"]
    assert (diff["source"], diff["field"], diff["actual"]) == ("netlist", key, value)


@pytest.mark.parametrize("key,value,field", [
    ("symbol", "wrong", "symbol"), ("pads", {}, "pads"), ("active_nc", ["3"], "3"),
    ("pins", ["1", "2", "3", "4"], "pins"),
])
def test_readback_cannot_be_replaced_by_clean_netlist(spec, samples, key, value, field):
    good, fault, editor = samples
    next(r for r in editor if r["props"]["Designator"] == "U1")[key] = value
    diff, = check(spec, good, editor)["differences"]
    assert (diff["source"], diff["field"]) == ("readback", field)
    assert not is_rf_fault(check(spec, fault, editor))


@pytest.mark.parametrize("key", ["active_nc", "pin_names"])
def test_missing_terminal_evidence(spec, samples, key):
    good, _, editor = samples
    del editor[0][key]
    with pytest.raises(ValueError, match="缺少主动 NC 状态或引脚名"):
        check(spec, good, editor)


def test_name_of_input_terminal(spec, samples):
    good, _, editor = samples
    next(r for r in editor if r["props"]["Designator"] == "U1")["pin_names"]["4"] = "IN+"
    diff, = check(spec, good, editor)["differences"]
    assert (diff["ref"], diff["field"], diff["expected"]) == ("U1", "4", "IN-")


def test_same_parts_with_different_conditions():
    base, changed = (expected(load_design(case)) for case in ("S1_base", "S1_parasitic"))
    assert base["parts"] == changed["parts"]
    labels = list(base["texts"].values())
    assert "寄生 0.1 pF 仅用于模型" in labels
    flow._check_texts(base["texts"], labels[::-1])
    with pytest.raises(ValueError, match="title.*parasitic"):
        flow._check_texts(changed["texts"], labels)
    labels.remove("OUT 对地外接 10 kΩ ∥ 5 pF，仅加载一次")
    with pytest.raises(ValueError, match="load"):
        flow._check_texts(base["texts"], labels)
    with pytest.raises(ValueError, match="未导出"):
        flow._check_texts(base["texts"], None)


def test_equivalent_edit_must_preserve_properties_and_position(samples):
    _, _, rows = samples
    before = flow._stable_parts(rows, edited=True)
    resistor = next(r for r in rows if r["props"]["Designator"] == "R1")
    resistor["props"].update({"Value": "220000Ω", "Unique ID": "new"})
    assert before == flow._stable_parts(rows, edited=True)
    resistor["x"] = 612
    assert before != flow._stable_parts(rows, edited=True)
    del resistor["x"]
    resistor["props"]["Name"] = "220kΩ"
    assert before != flow._stable_parts(rows, edited=True)


@pytest.mark.parametrize("ref,pin,level,result", [
    ("R1", "1", "warn", True), ("R1", "2", "warn", False),
    ("C1", "1", "warn", False), ("R1", "1", "error", False),
])
def test_no_additional_drc_defect_in_fault_copy(ref, pin, level, result):
    issue = dict(type=level, rule="CHECKFLOATPIN", primitives=[dict(designator=ref, name=pin)])
    assert flow._fault_drc(dict(strict=False, issues=[issue])) is result
    assert not flow._fault_drc(dict(strict=False, issues=[issue, issue]))
    assert not flow._fault_drc(dict(strict=False, issues=[]))
    assert flow._fault_drc(dict(strict=True, issues=[]))
