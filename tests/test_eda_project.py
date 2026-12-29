"""F5 工程隔离及预期端子表。磁盘样本仅供解析器测试，无真实 EDA 会话。"""

import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import pytest

from optoeda.eda import project, topology
from optoeda.eda.design import load_design


def record(kind, **fields):
    return json.dumps({"type": kind}) + "||" + json.dumps(fields) + "|\n"


@pytest.fixture
def blank(tmp_path, monkeypatch):
    outputs = tmp_path.resolve() / "测试 输出"
    monkeypatch.setattr(project, "OUTPUTS", outputs)
    entry = outputs / "空白 模板" / "blank.eprj3"
    page = entry.parent / "sch/Schematic1/P1.esch2"
    page.parent.mkdir(parents=True)
    entry.write_bytes(b"test")
    page.with_name("Schematic1.ecfg").write_text(
        record("DOCHEAD", docType="SCH", uuid="test-sheet"), encoding="utf-8-sig")
    page.write_text(record("DOCHEAD", docType="SCH_PAGE", uuid="test-page") +
                    record("META") + record("CANVAS"), encoding="utf-8")
    return entry


def test_clone_is_independent_and_never_overwrites(blank):
    client = Mock()
    client.call.return_value = [{"status": "closed", "path": str(blank)},
                                {"status": "alive", "path": None}]
    intro = blank.parent / "eprj3-intro.md"
    intro.write_text("测试", encoding="utf-8")
    original = project.tree(blank)
    assert original[blank.name] == sha256(b"test").hexdigest()
    dest = project.clone(client, blank, project.OUTPUTS, "副本 A", blank=True)
    client.call.assert_called_once_with("session", "list")
    assert dest == project.OUTPUTS / "副本 A" / "副本 A.eprj3"
    assert project.identity(dest, True) == {"sheetId": "test-sheet", "pageId": "test-page"}
    copied = project.tree(dest)
    copied[blank.name] = copied.pop(dest.name)
    assert copied == original
    project.page_file(dest).write_text("modified", encoding="utf-8")
    with pytest.raises(FileExistsError):
        project.clone(client, blank, project.OUTPUTS, "副本 A", blank=True)
    assert project.page_file(dest).read_text("utf-8") == "modified"
    assert project.tree(blank) == original


@pytest.mark.parametrize("issue", ["outside", "traversal", "root", "suffix", "directory"])
def test_entry_boundary(blank, issue):
    paths = {"outside": project.OUTPUTS.parent / "outside.eprj3",
             "traversal": blank.parent / ".." / blank.parent.name / blank.name,
             "root": project.OUTPUTS / "top.eprj3",
             "suffix": project.page_file(blank), "directory": blank.parent / "dir.eprj3"}
    if issue == "directory":
        paths[issue].mkdir()
    elif issue in ("outside", "root"):
        paths[issue].touch()
    with pytest.raises(ValueError, match="越界|独立工程"):
        project.tree(paths[issue])


@pytest.mark.parametrize("issue", ["extra", "nested", "second", "hardlink", "missing"])
def test_mixed_or_incomplete_source_rejected_before_session_lookup(blank, issue):
    page = project.page_file(blank)
    if issue == "extra":
        page.with_name("P2.esch2").touch()
    elif issue == "nested":
        (blank.parent / "unrelated").mkdir()
    elif issue == "second":
        blank.with_name("another.eprj3").touch()
    elif issue == "hardlink":
        (project.OUTPUTS / "link").hardlink_to(page)
    else:
        page.unlink()
    client = Mock()
    with pytest.raises(ValueError, match="混合目录|非独立工程文件|缺少"):
        project.clone(client, blank, project.OUTPUTS, "clone", blank=True)
    client.call.assert_not_called()
    assert not (project.OUTPUTS / "clone").exists()


@pytest.mark.parametrize("test", ["is_symlink", "is_junction"])
def test_link_check_includes_ancestor_directories(blank, monkeypatch, test):
    # 无需管理员权限或创建实际目录联接。
    original = getattr(Path, test)
    monkeypatch.setattr(Path, test, lambda path: path == blank.parent or original(path))
    with pytest.raises(ValueError, match="链接"):
        project.safe(project.page_file(blank))


@pytest.mark.parametrize("relative", ["pcb/PCB1.epcb2", "panel/Panel1.epan2"])
def test_empty_board_allowed_but_layout_rejected(blank, relative):
    file = blank.parent / relative
    file.parent.mkdir()
    file.write_text(record("META") + record("CANVAS"), encoding="utf-8")
    assert relative in project.tree(blank)
    file.write_text(record("COMPONENT"), encoding="utf-8")
    with pytest.raises(ValueError, match="已有设计"):
        project.tree(blank)


@pytest.mark.parametrize("extra", [record("WIRE"), record("TEXT"), record("COMPONENT") * 2])
def test_blank_filter_only_applies_to_blank_mode(blank, extra):
    page = project.page_file(blank)
    page.write_text(page.read_text("utf-8") + extra, encoding="utf-8")
    assert project.identity(blank)["pageId"] == "test-page"
    with pytest.raises(ValueError, match="空白"):
        project.identity(blank, blank=True)


@pytest.mark.parametrize("body", [
    "invalid",
    record("DOCHEAD", docType="SCH", uuid="wrong"),
    record("DOCHEAD", docType="SCH_PAGE", uuid=""),
    record("DOCHEAD", docType="SCH_PAGE", uuid="duplicate") * 2,
])
def test_malformed_or_ambiguous_page_identity(blank, body):
    project.page_file(blank).write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match="格式|唯一"):
        project.identity(blank)


@pytest.mark.parametrize("name", ["", ".", "..", "../target", "a/b", "recursive"])
def test_clone_forbids_recursion_and_invalid_name(blank, name):
    folder = blank.parent if name == "recursive" else project.OUTPUTS
    client = Mock()
    with pytest.raises(ValueError, match="递归|非法"):
        project.clone(client, blank, folder, name)
    client.call.assert_not_called()


def test_open_source_never_copied_or_closed(blank):
    client = Mock()
    client.call.return_value = [{"status": "alive", "origin": "user", "path": blank.as_posix()}]
    with pytest.raises(RuntimeError, match="未关闭"):
        project.clone(client, blank, project.OUTPUTS, "copy")
    client.call.assert_called_once_with("session", "list")
    assert not (project.OUTPUTS / "copy").exists()


@pytest.mark.parametrize("tamper_source", [False, True])
def test_copy_compares_source_and_destination_against_original(blank, monkeypatch, tamper_source):
    client = Mock()
    client.call.return_value = []
    copy = project.shutil.copy2

    def corrupt(src, dst):
        copy(src, dst)
        if src == blank:
            (src if tamper_source else dst).write_bytes(b"changed")

    monkeypatch.setattr(project.shutil, "copy2", corrupt)
    with pytest.raises(RuntimeError, match="源工程发生变化|不完整"):
        project.clone(client, blank, project.OUTPUTS, "copy")


@pytest.fixture(scope="module")
def designs():
    return {case: load_design(case) for case in ("S0", "S1_base", "S1_parasitic", "S3_300")}


@pytest.mark.parametrize("case,rf,resistor,cf,capacitor", [
    ("S0", "220kΩ", "C667183", "0.5pF", "C5448829"),
    ("S1_base", "180kΩ", "C667174", "0.7pF", "C344021"),
    ("S1_parasitic", "180kΩ", "C667174", "0.7pF", "C344021"),
    ("S3_300", "300kΩ", "C2989095", "0.5pF", "C5448829"),
])
def test_exact_design_replacement_and_terminal_map(designs, case, rf, resistor, cf, capacitor):
    design = designs[case]
    spec = topology.expected(design)
    parts = spec["parts"]
    assert spec["digest"] == design.snapshot_sha256 and spec["qualified"] is False
    assert set(parts) == {"R1", "C1", "D1", "U1", "J1"}
    for ref, value, code, footprint in (("R1", rf, resistor, "R0603"),
                                        ("C1", cf, capacitor, "C0402")):
        part = parts[ref]
        assert part["props"]["Value"] == value
        assert part["lookup"] == part["props"]["Supplier Part"] == code
        assert part["props"]["FootprintName"] == footprint
        assert part["library_name"] == part["props"]["Manufacturer Part"]
        assert part["pins"] == {"1": "SUM", "2": "OUT"}
    assert parts["C1"]["props"]["Temperature Coefficient"] == "C0G"
    assert parts["U1"]["props"]["Manufacturer Part"] == "OPA365AIDBVR"
    assert parts["U1"]["pins"] == {"1": "OUT", "2": "GND", "3": "VREF", "4": "SUM", "5": "VDD"}
    assert parts["J1"]["pins"] == {"1": "VDD", "2": "VREF", "3": "GND", "4": "OUT"}
    assert "10 kΩ" in spec["load"] and "5 pF" in spec["load"]
    s3 = case == "S3_300"
    nets = {
        "SUM": ["C1.1", "D1.3" if s3 else "D1.1", "R1.1", "U1.4"],
        "OUT": ["C1.2", "J1.4", "R1.2", "U1.1"],
        "VREF": ["J1.2", "U1.3"], "GND": ["J1.3", "U1.2"],
        "VDD": ["D1.1" if s3 else "D1.2", "J1.1", "U1.5"],
    }
    if s3:
        nets["@CASE"] = ["D1.2"]
    assert spec["nets"] == nets
    assert parts["D1"]["props"]["Add into BOM"] == "no"
    if case == "S0":
        assert parts["U1"]["props"]["Add into BOM"] == "no"
    else:
        assert parts["D1"]["symbol_only"]
        for key in ("Supplier Part", "Manufacturer Part", "FootprintName"):
            assert not parts["D1"]["props"][key]


def test_parasitic_only_changes_design_evidence_not_physical_parts(designs):
    base, variant = (topology.expected(designs[k]) for k in ("S1_base", "S1_parasitic"))
    assert base["digest"] != variant["digest"]
    assert base["nets"] == variant["nets"] and base["parts"] == variant["parts"]
    base["parts"]["C1"]["props"]["Value"] = "0.9pF"
    assert topology.expected(designs["S1_base"])["parts"] == variant["parts"]


def test_catalog_value_conflict_rejected(designs, monkeypatch):
    resistor = topology._RESISTORS[220e3]
    monkeypatch.setitem(topology._RESISTORS, 220e3, (*resistor[:-1], "180kΩ"))
    with pytest.raises(ValueError, match="固定解"):
        topology.expected(designs["S0"])
