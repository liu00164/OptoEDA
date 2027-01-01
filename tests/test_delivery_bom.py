"""仅在临时目录构造 F5 文件，验证 F6 分栏。测试补入的纳入标记不作实机证据。"""

import csv
import io
import json
from copy import deepcopy

import pytest

from optoeda.eda import project
from optoeda.eda.check import check, read_json
from optoeda.eda.design import ROOT, load_design
from optoeda.eda.topology import expected
from optoeda.report.bom import audit, csv_files, sample


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _by_ref(rows, ref):
    return next(x for x in rows if x["props"]["Designator"] == ref)


def _read(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


@pytest.fixture
def build(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "独立 BOM 样本"
    monkeypatch.setattr(project, "OUTPUTS", root)
    folder = root / "create" / "normal"
    folder.mkdir(parents=True)
    design = load_design("S0")
    spec = expected(design)
    fixtures = ROOT / "tests/fixtures"
    _write(folder.parent / "design.json", design.model_dump(mode="json"))
    _write(folder.parent / "expected.json", spec)

    def prepare(change=None, *, fault=False):
        net = read_json(fixtures / ("tia_fault.json" if fault else "tia_good.json"))
        rows = read_json(fixtures / "tia_readback.json")
        for item in [*rows, *net["components"].values()]:
            item["props"].setdefault("Add into BOM", "yes")
        if change:
            change(rows, net["components"])
        _write(folder / "netlist.json", net)
        _write(folder / "readback.json", rows)
        _write(folder / "check.json", check(spec, net, rows))
        return folder
    return prepare


@pytest.mark.parametrize("fault", [True, False])
def test_sample_never_infers_add_from_expected(fault):
    result = sample(fault)
    assert "离线样本" in result["warning"] and "未执行 DRC" in result["warning"]
    assert result["connection_ok"] is not fault and not result["material_ok"]
    assert len(result["connection_differences"]) == int(fault)
    assert len(result["material_differences"]) == 6
    assert result["pending"] == ["C1", "J1", "R1"] and result["included"] == []
    assert result["excluded"] == ["D1", "U1"]
    assert not _read(csv_files(result)["bom.csv"])
    if fault:
        d, = result["connection_differences"]
        assert (d["ref"], d["field"], d["expected"], d["actual"]) == ("R1", "1", "SUM", "")
        assert "C1.1" in result["nets"]["SUM"] and "C1.2" in result["nets"]["OUT"]


def test_sample_replay_requires_matching_action_and_saved_check(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "OUTPUTS", tmp_path.resolve())
    folder = tmp_path / "check_fault-test"
    folder.mkdir()
    design = load_design("S0")
    spec = expected(design)
    fixtures = ROOT / "tests/fixtures"
    saved = check(spec, read_json(fixtures / "tia_fault.json"), read_json(fixtures / "tia_readback.json"))
    _write(folder / "design.json", design.model_dump(mode="json"))
    _write(folder / "expected.json", spec)
    _write(folder / "check.json", saved)
    assert sample(fault=True, folder=folder) == sample(fault=True)
    with pytest.raises(ValueError, match="动作"):
        sample(fault=False, folder=folder)
    _write(folder / "check.json", saved | {"ok": True})
    with pytest.raises(ValueError, match="原记录"):
        sample(fault=True, folder=folder)


@pytest.mark.parametrize("fault,change", [(False, "net"), (True, "net"), (False, "rows"), (True, "both")])
def test_sample_replay_rejects_unrecorded_add_changes(tmp_path, monkeypatch, fault, change):
    monkeypatch.setattr(project, "OUTPUTS", tmp_path.resolve())
    monkeypatch.setattr("optoeda.report.bom.ROOT", tmp_path.resolve())
    folder = tmp_path / ("check_fault-test" if fault else "check_good-test")
    folder.mkdir()
    copy = tmp_path / "tests/fixtures"
    copy.mkdir(parents=True)
    name = "tia_fault.json" if fault else "tia_good.json"
    net = read_json(ROOT / "tests/fixtures" / name)
    rows = read_json(ROOT / "tests/fixtures/tia_readback.json")
    design = load_design("S0")
    spec = expected(design)
    saved = check(spec, net, rows)
    _write(folder / "design.json", design.model_dump(mode="json"))
    _write(folder / "expected.json", spec)
    _write(folder / "check.json", saved)
    # 重新排版不影响核查。
    _write(copy / name, net)
    _write(copy / "tia_readback.json", rows)
    assert sample(fault, folder=folder)["included"] == []
    if change in {"net", "both"}:
        _by_ref(net["components"].values(), "R1")["props"]["Add into BOM"] = "yes"
        _write(copy / name, net)
    if change in {"rows", "both"}:
        _by_ref(rows, "R1")["props"]["Add into BOM"] = "yes"
        _write(copy / "tia_readback.json", rows)
    # F5 逐脚检查结果没有变化，F6 仍须拒绝引用改写后的物料标记。
    assert check(spec, net, rows) == saved
    with pytest.raises(ValueError, match="已审核版本不符"):
        sample(fault, folder=folder)


@pytest.mark.parametrize("case,target,lookup,rf,cf,parasitic", [
    ("S1_base", "G15553-003C", "C67891", "180kΩ", "0.7pF", "0.1 pF"),
    ("S1_parasitic", "G15553-003C", "C67891", "180kΩ", "0.7pF", "0.2 pF"),
    ("S3_300", "S5971", "C9900155491", "300kΩ", "0.5pF", "0.1 pF"),
])
def test_symbol_query_cannot_become_a_part_number(
        tmp_path, monkeypatch, case, target, lookup, rf, cf, parasitic):
    monkeypatch.setattr(project, "OUTPUTS", tmp_path.resolve())
    folder = tmp_path / "normal"
    folder.mkdir()
    design = load_design(case)
    spec = expected(design)
    rows, components = [], {}
    for ref, part in spec["parts"].items():
        props = {"Designator": ref, "Add into BOM": "yes"} | part["props"]
        rows.append(dict(props=props, pins=list(part["pins"]), symbol=part["symbol"],
                         pads=part["pads"], pin_names=part["pin_names"], active_nc=[]))
        name = "" if part["symbol_only"] else part["library_name"]
        pins = {i: dict(number=i, name=part["pin_names"][i], net="" if net == "@CASE" else net)
                for i, net in part["pins"].items()}
        components[ref] = dict(props=props | {"DeviceName": name}, pinInfoMap=pins)
    net = dict(version="2.0.0", components=components)
    _write(folder.parent / "design.json", design.model_dump(mode="json"))
    _write(folder.parent / "expected.json", spec)
    _write(folder / "readback.json", rows)
    _write(folder / "netlist.json", net)
    _write(folder / "check.json", check(spec, net, rows))
    result = audit(folder)
    assert result["unmapped"] == result["excluded"] == ["D1"]
    assert result["connection_ok"] and result["material_ok"] and not result["qualified"]
    mapping = {r["ref"]: r for r in result["rows"]}
    d = mapping["D1"]
    assert d["target"] == target and d["lookup"] == lookup and d["symbol_only"]
    assert not d["mpn"] and not d["lcsc"] and not d["footprint"]
    assert mapping["R1"]["value"] == rf and mapping["C1"]["value"] == cf
    assert parasitic in mapping["C1"]["note"]


@pytest.mark.parametrize("fault", [False, True])
def test_distinguish_working_materials_from_disconnected_net(build, fault):
    folder = build(lambda rows, parts: rows.reverse(), fault=fault)
    before = {p: p.read_bytes() for p in folder.parent.rglob("*.json")}
    result = audit(folder)
    assert result["evidence_ok"] and result["material_ok"] and not result["qualified"]
    assert result["connection_ok"] is not fault and result["pins"] == 15 and len(result["nets"]) == 5
    assert result["included"] == ["C1", "J1", "R1"] and result["excluded"] == ["D1", "U1"]
    assert result["pending"] == [] and result["unmapped"] == []
    files = csv_files(result)
    assert set(files) == {"mapping.csv", "bom.csv", "excluded.csv"}
    assert [len(_read(files[name])) for name in ("mapping.csv", "bom.csv", "excluded.csv")] == [5, 3, 2]
    rows = {x["位号"]: x for x in _read(files["mapping.csv"])}
    assert all(r["数量"] == "1" and "合成演示，禁止据此采购或投板" in r["使用限制"] for r in rows.values())
    assert {k: (v["订货号"], v["立创编号"], v["Add into BOM"]) for k, v in rows.items()} == {
        "R1": ("TD03G2203BT", "C667183", "yes"),
        "C1": ("TCC0402COG0R5B500AT", "C5448829", "yes"),
        "J1": ("B-2100S04P-A110", "C124378", "yes"),
        "D1": ("BPW34S-Z", "C67891", "no"),
        "U1": ("OPA365AIDBVR", "C96626", "no"),
    }
    assert rows["C1"]["标称值（含单位）"] == "0.5pF" and rows["C1"]["容差"] == "±0.1 pF"
    assert "非实读" in rows["C1"]["容差来源"] and "寄生 0.1 pF" in rows["C1"]["说明与缺项"]
    assert "负载不装配" in rows["J1"]["说明与缺项"]
    assert "1550 nm" in rows["D1"]["说明与缺项"] and "占位" in rows["U1"]["说明与缺项"]
    assert before == {p: p.read_bytes() for p in folder.parent.rglob("*.json")}


@pytest.mark.parametrize("origin", ["readback", "netlist"])
@pytest.mark.parametrize("ref,key,bad", [
    ("D1", "Add into BOM", "yes"), ("R1", "Add into BOM", "no"), ("J1", "Add into BOM", None),
    ("C1", "Value", "0.6pF"), ("C1", "Value", "0.5nF"), ("R1", "Value", "220Ω"),
    ("C1", "Temperature Coefficient", "X7R"), ("C1", "Tolerance", "±0.25pF"),
    ("R1", "Tolerance", "±1%"), ("U1", "Manufacturer Part", "其他型号"),
    ("J1", "Supplier Part", "无数据"), ("R1", "FootprintName", "R0402"),
    ("U1", "Manufacturer", ""),
])
def test_unverified_parts_are_not_included(build, origin, ref, key, bad):
    def change(rows, parts):
        props = _by_ref(rows if origin == "readback" else parts.values(), ref)["props"]
        if bad is None:
            del props[key]
        else:
            props[key] = bad

    result = audit(build(change))
    assert result["connection_ok"] and not result["material_ok"] and result["pending"] == [ref]
    assert ref not in result["included"] and ref not in result["excluded"]
    assert any(d["field"] == key and d["ref"] == ref for d in result["material_differences"])


@pytest.mark.parametrize("origin", ["readback", "netlist"])
@pytest.mark.parametrize("issue", ["missing", "extra", "duplicate"])
def test_full_union_including_duplicate_and_unexpected_refs(build, origin, issue):
    def change(rows, parts):
        copy = deepcopy(_by_ref(rows if origin == "readback" else parts.values(), "C1"))
        if issue == "extra":
            copy["props"]["Designator"] = "C2"
        if origin == "readback":
            if issue == "missing":
                rows.remove(copy)
            else:
                rows.append(copy)
        elif issue == "missing":
            del parts[next(k for k in parts if parts[k] == copy)]
        else:
            parts["more"] = copy

    result = audit(build(change))
    assert not result["material_ok"] and not result["connection_ok"]
    ref = "C2" if issue == "extra" else "C1"
    assert result["pending"] == [ref]
    row = next(r for r in result["rows"] if r["ref"] == ref)
    assert row["qty"] is None
    if issue == "duplicate":
        assert len(result["duplicates"][ref][origin]) == 2
    if issue == "extra":
        assert result["unmapped"] == ["C2"] and len(result["rows"]) == 6


def test_equivalent_values_preserve_both_originals(build):
    def change(rows, parts):
        _by_ref(rows, "C1")["props"]["Value"] = "500fF"
        _by_ref(parts.values(), "R1")["props"]["Value"] = "220000Ω"
    result = audit(build(change))
    assert result["material_ok"]
    rows = {r["ref"]: r for r in result["rows"]}
    assert rows["C1"]["value"] == "500fF" and rows["C1"]["net_value"] == "0.5pF"
    assert rows["R1"]["net_value"] == "220000Ω" and rows["R1"]["value"] == "220kΩ"


@pytest.mark.parametrize("name,field,value", [
    ("design.json", "rf_ohm", 330e3), ("design.json", "snapshot_sha256", "0" * 64),
    ("expected.json", "digest", "0" * 64), ("expected.json", "case", "S1_base"),
])
def test_design_and_expected_cannot_override_source(build, name, field, value):
    folder = build()
    file = folder.parent / name
    _write(file, read_json(file) | {field: value})
    with pytest.raises(ValueError, match="固定解"):
        audit(folder)


def test_changed_saved_check_forces_diagnostic_only(build):
    folder = build()
    _write(folder / "check.json", {"ok": True})
    result = audit(folder)
    assert not result["evidence_ok"] and not result["material_ok"] and not result["connection_ok"]
    assert result["included"] == [] and len(result["pending"]) == 5
    assert "check.json" in result["warning"]


@pytest.mark.parametrize("file", ["netlist.json", "readback.json", "check.json"])
def test_missing_evidence_stops_audit(build, file):
    folder = build()
    (folder / file).unlink()
    with pytest.raises(FileNotFoundError):
        audit(folder)


def test_untrusted_directories_and_hard_links(build):
    folder = build()
    with pytest.raises(ValueError, match="越界"):
        audit(folder / ".." / "normal")
    (folder / "sibling").hardlink_to(folder / "readback.json")
    with pytest.raises(ValueError, match="独立证据"):
        audit(folder)


def test_csv_is_utf8_and_neutralizes_formula_only():
    assert all(value.startswith(b"\xef\xbb\xbf") and not _read(value)
               for value in csv_files(None).values())
    data = sample()
    for row, raw in zip(data["rows"], (" =1+1", "\t+cmd", "@SUM(A1)", "-1+1", "-0.25 pF"), strict=True):
        row["note"] = raw
    cells = [r["说明与缺项"] for r in _read(csv_files(data)["mapping.csv"])]
    assert all(x.startswith("'") for x in cells[:-1]) and cells[-1] == "-0.25 pF"
