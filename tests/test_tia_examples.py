"""离线示例的输入、结构化输出和反例分类。绘图为独立可选验证。"""

from collections import Counter
from pathlib import Path
from runpy import run_path

import pytest

from optoeda.core.tia import design_tia

demo = run_path(str(Path(__file__).resolve().parents[1] / "examples" / "tia_design.py"))


def test_dc_case_has_no_implied_amplifier():
    a = design_tia(demo["case_a"]())
    assert a.dc.rf_ohm == 220000 and a.verdict == "INSUFFICIENT_DATA"
    assert a.frequency is a.noise is a.performance is None
    r = design_tia(demo["case_a"](tolerance=dict(rf=.01, responsivity=.01)))
    assert r.verdict == "FAIL"
    assert r.alternatives[0].inputs.rf_ohm == 200e3


def test_b_synthetic_case():
    r = design_tia(demo["case_b"]())
    assert r.verdict == "PASS" and all(c.status == "PASS" for c in r.checks)
    assert r.inputs.wavelength_m == pytest.approx(1550e-9, rel=1e-15, abs=0)
    assert r.feedback.effective_range_f == pytest.approx((.6e-12, .9e-12), rel=1e-12, abs=0)
    assert r.cin_f == pytest.approx(1e-11, rel=1e-12, abs=0)
    assert 1.6e6 < r.frequency.bandwidth_hz < 1.7e6
    assert 65 < r.frequency.phase_margin_deg < 66
    assert len(r.noise.sources) == 9
    assert r.performance.signal_min_v == pytest.approx(0.198 / (1 + 1.000022 / 1e5))
    assert r.performance.snr_max > r.performance.snr_min > 10 ** (50 / 20)
    assert r.performance.dynamic_range > 1000


def test_d_classifies_all_cases():
    rows = demo["case_d"]()
    assert Counter(row["status"] for row in rows) == {
        "REJECTED": 14, "FAIL": 6, "INSUFFICIENT_DATA": 2,
    }
    assert all(row["action"] and (row.get("error") or row.get("checks")) for row in rows)
    for row in rows:
        if row["case"] in ("相位裕度不足", "过补偿", "饱和"):
            assert row["alternatives"][0]["verdict"] == "PASS"
