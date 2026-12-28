"""无需外部程序、模型和网络的协议及故障隔离检查。"""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from examples.check_spice import compare
from examples.spice import ROOT, options, run
from examples.tia_design import case_b
from optoeda.core.tia import design_tia
from optoeda.simulation import study
from optoeda.simulation.measure import ac, crossings, transient
from optoeda.simulation.netlist import DELAY, EDGE, END, RETURN, freeze_design
from optoeda.simulation.runner import executable, inspect_log, read_raw
from optoeda.simulation.vendor import LocalModel, preflight


def test_touch_is_not_crossing():
    f = np.arange(1., 7.)
    mag = np.array([2., 1., .5, 1., .5, .1])/np.sqrt(2)
    result = crossings(f, mag, -1)
    assert [hit["hz"] for hit in result] == [2.0]
    with pytest.raises(ValueError, match="平台"):
        crossings(f, np.array([2., 1., 1., .5, .5, .1])/np.sqrt(2), -1)


@pytest.mark.parametrize("log", ["AC analysis failed", "Note: Transient op failed",
                                 "Fatal error", "doAnalyses: TRAN: Timestep too small"])
def test_bad_log(log):
    with pytest.raises(ValueError):
        inspect_log("Doing analysis at TEMP = 25\n"+log, 25)


def test_complex_transient_rejected(tmp_path):
    path = tmp_path/"wave.raw"
    path.write_text("Title: test\nPlotname: Transient Analysis\nFlags: complex\n"
                    "No. Variables: 1\nNo. Points: 1\nVariables:\n0 time time\nValues:\n0 0,0\n")
    with pytest.raises(ValueError, match="相量"):
        read_raw(path)


def test_zero_ac(tmp_path):
    f = np.geomspace(10, 1e8, 1401)
    z = np.full(len(f), -.2+0j)
    z[-1] = 0
    with pytest.raises(ValueError, match="dB"):
        ac(tmp_path, {"AC Analysis": {"frequency": f, "v(out)": z}}, None, -2e5, False)


def test_duplicate_time_and_actual_peak(tmp_path):
    r = design_tia(case_b(), alternatives=False)
    t = np.r_[0., np.linspace(0, END, 12001)]
    # 手工采样的有限边沿，不作 SPICE 结果。
    level = np.interp(t, [DELAY, DELAY+EDGE, RETURN, RETURN+EDGE], [0., 1., 1., 0.])
    v = 2.3 - 1.8*level
    v[2050] = .45
    p = {"time": t, "v(out)": v, "i(vsense)": (1+9*level)*.9e-6}
    m = transient(tmp_path, {"Transient Analysis": p}, r, 2.3, .5, True)
    assert m["duplicates"] == 1
    _, e = study._compare(dict(tran=m, tran_coarse=m, zero={"out_v": 2.5}), r, False)
    assert e["transient_peak_v"] == pytest.approx(2.05)
    assert e["transient_margin_v"] == pytest.approx(-.05)
    assert e["transient_exceeds"]


def test_model_port_order_and_digest(tmp_path):
    lib = LocalModel("OPA365AIDBVR", tmp_path/"本地 model.lib")
    assert lib.metadata["dbv"] == [3, 4, 5, 2, 1]
    assert lib.instance == "Xamp ref sum vdd 0 out OPA365"
    with pytest.raises(FileNotFoundError):
        lib.checked_bytes()
    lib.path.write_text(".subckt OPA365 4 3 5 2 1\n")
    with pytest.raises(ValueError, match="端序"):
        lib.checked_bytes()
    lib.path.write_text(".subckt OPA365 3 4 5 2 1\n.include other\n")
    with pytest.raises(ValueError, match="SHA-256"):
        lib.checked_bytes()
    with pytest.raises(ValueError):
        preflight(tmp_path, None, "OPA365AIDBVR", None)
    with pytest.raises(ValueError, match="尚无"):
        LocalModel("unreviewed", lib.path).checked_bytes()


def test_separate_paths_when_dc_fails(monkeypatch, tmp_path):
    called = []

    def fake(path, tool, deck, temp, evaluator, **kwargs):
        called.append(path.name)
        if path.name == "low":
            return {"status": "FAILED", "error": "offline test"}
        return {"status": "OK", "metrics": {"out_v": .5, "zt_ohm": -1e5}}

    monkeypatch.setattr(study, "execute", fake)
    s = study.simulate(tmp_path/"run", None, freeze_design(case_b()), calibrated=False)
    assert called == ["zero", "low", "high", "tf_high"]
    assert s["status"] == "PARTIAL"
    for key in ("ac", "tran", "noise_low", "noise_high", "tf_low"):
        assert key not in s["metrics"] and s["runs"][key].startswith("BLOCKED")


def test_model_fail_does_not_hide_equivalent(monkeypatch, tmp_path):
    monkeypatch.setattr("examples.spice.executable", lambda _: ("tool", "offline"))
    monkeypatch.setattr("examples.spice.calibrate", lambda *a: {"status": "OK"})
    monkeypatch.setattr("examples.spice.simulate", lambda *a, **kw: dict(
        status="PARTIAL", design_status="INSUFFICIENT_DATA", source_status="INSUFFICIENT_DATA",
        metrics={}, engineering={}, runs={"op": "FAILED"}))
    root, code = run(options(["--case", "S1", "--model", "both", "--output", str(tmp_path)]))
    manifest = json.loads((root/"manifest.json").read_text("utf-8"))
    assert code == 1 and len(manifest["results"]) == 2
    assert all(r["model"] == "equivalent" for r in manifest["results"])
    assert all(r["low_rms_v"] is None for r in manifest["results"])
    assert "缺少" in manifest["vendor"]["OPA365AIDBVR"]


def test_replay_mismatch():
    ref = {"Operating Point": {"v(out)": np.array([0.])}}
    with pytest.raises(ValueError):
        compare(ref, {"Operating Point": {"v(out)": np.array([1.])}})


def test_cli_missing_tool_from_outside(tmp_path):
    out = tmp_path/"目录 with spaces"
    result = subprocess.run([sys.executable, "-X", "utf8", str(ROOT/"examples"/"spice.py"),
                             "--spice", str(tmp_path/"no tool"), "--output", str(out)],
                            cwd=tmp_path, capture_output=True)
    assert result.returncode == 1
    manifest = json.loads(next(out.glob("*/manifest.json")).read_text("utf-8"))
    assert manifest["results"] == [] and "tool" in manifest["errors"]
    assert not list(out.rglob("wave.raw"))


def test_gui_and_version(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(ValueError, match="控制台"):
        executable("ngspice.exe")
    monkeypatch.setattr("shutil.which", lambda _: "other.exe")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess([], 0, b"", b""))
    with pytest.raises(ValueError, match="版本"):
        executable(Path("other.exe"))


def test_candidate_resistance_bound():
    x = case_b().model_dump()
    with pytest.raises(ValueError, match="Rf"):
        freeze_design(x | {"rf_ohm": 220e3, "rf_max_ohm": 200e3})
