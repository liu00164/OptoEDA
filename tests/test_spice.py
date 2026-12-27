"""离线最小样本。原始工具运行单独验收。"""

import json
import subprocess
from pathlib import Path
from runpy import run_path

import numpy as np
import pytest

from optoeda.core.tia import design_tia
from optoeda.simulation.measure import axis, crossings, edge, integrate, phase
from optoeda.simulation.netlist import deck, freeze_design, num
from optoeda.simulation.runner import dump, executable, execute, inspect_log, read_raw

case_b = run_path(str(Path(__file__).resolve().parents[1]/"examples"/"tia_design.py"))["case_b"]


@pytest.fixture(scope="module")
def fixed():
    return freeze_design(case_b())


def test_freeze(fixed, tmp_path):
    dump(tmp_path/"s.json", fixed)
    x = json.loads((tmp_path/"s.json").read_text("utf-8"))
    assert x == fixed and x["inputs"]["rf_ohm"] is None
    r = design_tia(x["fixed_inputs"], alternatives=False)
    text = deck(r, "op")
    values = {line.split()[0]: line.split() for line in text.splitlines()}
    assert float(values[".temp"][1]) == pytest.approx(26.85)
    assert float(values["Rf"][3]) == 220000
    assert values["Cdiff"][1:3] == ["sum", "ref"]
    assert float(values["Cpole"][3]) == pytest.approx(3.978873577e-7, abs=0, rel=1e-9)
    assert values["Rpole"][-1] == "noisy=0"
    assert sum(float(values[k][3]) for k in ("Cpar", "Cext")) == pytest.approx(6e-13, abs=0)
    assert values["Gpole"][1:5] == ["0", "pole", "intp", "sum"]
    assert values["Rsh"][1:3] == ["sum", "quiet"]
    assert float(values["Iph"][4]) == pytest.approx(.9e-6)
    assert "Gshot" in text and "Gdarkn" in text and "Ginv" in text


def test_no_external_cap_or_text_injection():
    x = case_b().model_dump()
    x["source"] = "source\n.include unsafe"
    x["feedback"]["external_f"] = 0
    x["power"] = {"minimum": 1e-6, "maximum": 10e-6, "unit": "W"}
    r = design_tia(freeze_design(x)["fixed_inputs"], alternatives=False)
    text = deck(r, "ac")
    assert "Cext" not in text and text.count("Cpar") == 1 and "unsafe" not in text
    assert "Cpd sum vdd" in text and "Iph vdd light" in text


@pytest.mark.parametrize("changes", [
    {"direction": None}, {"direction": "out"}, {"load_f": None}, {"reference_v": 5},
    {"dark_current_a": None}, {"rf_ohm": 330e3}, {"supply_v": (-1, 5)}, {"noise": None},
    {"load_ohm": True}, {"power": {"minimum": 1, "maximum": 10, "unit": "MW"}},
])
def test_refuse(changes):
    with pytest.raises(ValueError):
        freeze_design(case_b().model_dump() | changes)


@pytest.mark.parametrize("value", [np.inf, np.nan, True])
def test_bad_number(value):
    with pytest.raises(ValueError):
        num(value)


def test_strict_output(tmp_path):
    with pytest.raises(ValueError):
        dump(tmp_path/"invalid.json", {"rms": np.nan})


def test_phase_and_three_crossings():
    np.testing.assert_allclose(phase(np.exp(1j*np.deg2rad([-179, 175, 65, -20]))),
                               [-179, -185, -295, -380])
    mag = 10**(np.array([1., -1., 1., -6.])/20)/np.sqrt(2)
    hits = crossings(np.array([1., 2., 4., 8.]), mag, -1)
    assert [h["down"] for h in hits] == [True, False, True]
    assert hits[0]["hz"] == pytest.approx(np.sqrt(2))


@pytest.mark.parametrize("m", [[1, .9, .8], [1, .6, .6], [1, .5, 0]])
def test_unresolved(m):
    with pytest.raises(ValueError):
        crossings(np.arange(1, 4), np.array(m), -1)


@pytest.mark.parametrize("f", [[1, 2, 2], [1, 2, 3], [1, 0, 4], [1, 2, 4]])
def test_frequency_grid(f):
    with pytest.raises(ValueError):
        axis(np.array(f), 1, 4, 200)


def test_falling():
    t = np.linspace(0, 1e-6, 1001)
    v = 2 - np.minimum(t/1e-7, 1)
    assert edge(t, v, 0, 1e-6, 2, 1)["duration_s"] == pytest.approx(80e-9, abs=1e-16)
    with pytest.raises(ValueError, match="阈值"):
        edge(t, v, 0, 1e-6, 2, 0)
    with pytest.raises(ValueError, match="建立"):
        edge(t, v+.02, 0, 1e-6, 2, 1)


def test_asd():
    f = np.array([1, 2, 10])
    assert integrate(f, np.full(3, 2e-9))[-1] == pytest.approx(6e-9, rel=1e-14, abs=0)
    assert integrate(f, np.array([1., 3., 2.]))[-1] == pytest.approx(np.sqrt(57))
    with pytest.raises(ValueError):
        integrate(f, np.array([-1., 0., 1.]))


RAW = """Title: test
Plotname: AC Analysis
Flags: complex
No. Variables: 2
No. Points: 1
Variables:
0 frequency frequency
1 v(out) voltage
Values:
0 10,0
-0.2,0.02
"""


def test_raw(tmp_path):
    file = tmp_path / "raw"
    file.write_text(RAW)
    assert read_raw(file)["AC Analysis"]["v(out)"][0] == -.2+.02j


@pytest.mark.parametrize("change", [("1 v(out)", "2 v(out)"), ("-0.2", "NaN"),
                                    ("voltage", "current"), ("0.02", "inf"), ("Points: 1", "Points: 2"),
                                    (",0.02", ""), ("-0.2,0.02", "")])
def test_bad_raw(change, tmp_path):
    file = tmp_path / "raw"
    file.write_text(RAW.replace(*change))
    with pytest.raises(ValueError):
        read_raw(file)


def test_tool_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        executable(tmp_path/"missing")
    with pytest.raises(ValueError):
        inspect_log("Doing analysis at TEMP = 25.0", 26.85)


@pytest.mark.parametrize("fault", ["timeout", "exit", "Error: bad", "singular matrix",
                                   "Warning: ignored", "empty", "missing", "start"])
def test_failures(monkeypatch, tmp_path, fault):
    def fake(cmd, cwd, **kwargs):
        assert isinstance(cmd, list) and kwargs.get("shell") is None
        if fault == "timeout":
            raise subprocess.TimeoutExpired(cmd, 1)
        if fault == "start":
            raise OSError("cannot start")
        (cwd/"run.log").write_text("Doing analysis at TEMP = 25\n" + fault)
        if fault != "missing":
            (cwd/"wave.raw").write_text("" if fault == "empty" else RAW)
        return subprocess.CompletedProcess(cmd, int(fault == "exit"), b"", b"")

    monkeypatch.setattr(subprocess, "run", fake)
    path = tmp_path/"中文 test 1"
    out = execute(path, ("ngspice", "offline"), "test", 25, lambda x: {})
    assert out["status"] == "FAILED" and out["error"]
    with pytest.raises(FileExistsError):
        execute(path, ("ngspice", "offline"), "test", 25, lambda x: {})
