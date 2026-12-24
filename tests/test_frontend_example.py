"""实际运行可复用的 CLI 和导出函数。绘图另在验收环节运行。"""

import csv
import json
import subprocess
import sys

import pytest

from examples import frontend
from optoeda.core.tia import design_tia
from optoeda.devices import load_catalog, select_frontend
from optoeda.devices.selection import summarize


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def test_lookup_outside_project(tmp_path):
    cmd = [sys.executable, "-X", "utf8", str(frontend.ROOT / "examples" / "frontend.py")]
    def run(*args):
        return subprocess.run(cmd + list(args), cwd=tmp_path, encoding="utf8",
                              capture_output=True, check=True).stdout
    assert len(run("--list").splitlines()) == 20
    doc = json.loads(run("--part", frontend.MAIN_PIN))
    assert doc["params"]["cap_2v5"]["si"] == 6.1e-12


@pytest.fixture(scope="module")
def suite():
    c = load_catalog(frontend.ROOT / "data")
    runs = {k: select_frontend(v, c) for k, v in frontend.scenarios().items()}
    return c, runs


def test_cases(suite):
    _, runs = suite
    for key in ("A", "B"):
        for mode in ("auto", "fixed"):
            r = runs[f"{key}_{mode}"]
            counts = r["counts"]
            assert (counts["pairs"], counts["dc"], counts["ac"]) == (100, 45, 30)
            assert counts["noise_partial"] == 25 and not counts["noise_complete"]
            assert not r["qualified"] and "error" not in counts["by_stage"]
            assert runs[f"{key}_{mode}_300K"]["counts"]["dc"] == 0
    assert "target" in runs["C_clarify"]["clarify"]
    assert "node" in runs["C_direction"]["clarify"]
    for key in ("range", "supply", "common", "feedback"):
        assert runs["C_" + key]["candidates"][0]["status"] == "FAIL"
    assert runs["C_conflict"]["candidates"][0]["inputs"]["capacitance"] is None


def test_exports_and_replay(suite, tmp_path):
    c, runs = suite
    samples = frontend.sensitivity(runs["A_auto"])
    frontend.export(tmp_path, c, runs, samples)
    for f in tmp_path.glob("*.json"):
        json.loads(f.read_text(encoding="utf8"), parse_constant=pytest.fail)
    assert len(read(tmp_path / "inventory.csv")) == 20
    assert len(read(tmp_path / "evidence.csv")) == sum(len(d.params) for d in c.records)
    rows = read(tmp_path / "candidates.csv")
    assert len(rows) == len(read(tmp_path / "reasons.csv")) == sum(len(r["candidates"]) for r in runs.values())
    index = {(k, x["pin"], x["amp"]): x for k, r in runs.items() for x in r["candidates"]}
    for row in rows:
        x = index[row["case"], row["pin"], row["amp"]]
        assert x["status"] == row["status"]
        for k, v in (x["result"] or {}).items():
            if isinstance(v, float):
                assert float(row[k]) == v
            if v is None:
                assert not row[k]
    reading = json.loads((tmp_path / "reading.json").read_text(encoding="utf8"))
    assert len(reading) == 6 and len(samples) == 22
    assert reading[2]["margin_v"] < -.062 and reading[-1]["margin_v"] > .125
    assert samples[2]["bandwidth_hz"] > 1e6 > samples[3]["bandwidth_hz"]
    for row in samples + reading:
        result = summarize(design_tia(row["inputs"], alternatives=False))
        assert result == {k: row[k] for k in result}
