"""输入支路互斥、解析估算与适用条件。"""

from math import pi

import pytest

from optoeda.core.tia_compensation import FeedbackNetwork, InputCapacitance, estimate, select_feedback
from optoeda.core.tia_frequency import SmallSignal

PARTS = dict(ac_ground=True, cpd_f=11e-12, cdiff_f=2e-12, ccm_f=1e-12,
             pcb_f=0, pad_f=0, other_f=0)


def test_sboa220b_arithmetic_and_total():
    expected = pytest.approx(14e-12, abs=0, rel=1e-12)
    assert InputCapacitance(**PARTS).total() == expected
    assert InputCapacitance(ac_ground=True, total_f=14e-12).total() == expected
    assert InputCapacitance(**(PARTS | dict(opamp_total_f=3e-12, cdiff_f=None, ccm_f=None))).total() == expected


@pytest.mark.parametrize("change", [dict(total_f=0), dict(opamp_total_f=1e-12), dict(ac_ground=False),
                                    dict(cpd_f=-1e-12), dict(ccm_f=None), dict(other_f=None),
                                    dict(cpd_f=1e308, pcb_f=1e308)])
def test_bad_components(change):
    with pytest.raises(ValueError):
        InputCapacitance(**(PARTS | change))


def test_analytic():
    r = estimate(1e5, 10e-12, 1e6, 100e6/pi)
    assert r.gbw_required_hz == pytest.approx(6283185.307179586, rel=1e-12)
    assert r.butterworth_f == pytest.approx(1e-12, rel=1e-12, abs=0)
    assert r.bandwidth_hz == pytest.approx(2250790.790392765, rel=1e-12)
    assert r.cin_limit_f == pytest.approx(50.66059182116889e-12, rel=1e-12, abs=0)
    assert estimate(1e5, 0, 1e6, None).gbw_required_hz is None
    assert estimate(1e5, 1e-12, None, 1e6).warnings


@pytest.mark.parametrize("args", [(0, 0, 1, 1), (1, -1, 1, 1), (1, 1, 0, 1), (1, 1, 1, -1),
                                  (1, 1, 1e308, 1)])
def test_invalid(args):
    with pytest.raises(ValueError):
        estimate(*args)
    with pytest.raises(ValueError):
        FeedbackNetwork(parasitic_f=0, external_f=-1e-14)


def test_discrete_search_and_parasitic():
    m = SmallSignal(rf_ohm=220e3, cin_f=10e-12, cf_f=0, a0=1e5, gbw_hz=40e6)
    targets = dict(bandwidth_hz=1e6, phase_margin_deg=60, peaking_db=.5)
    network = FeedbackNetwork(parasitic_f=.1e-12, candidates_f=(.4e-12, .5e-12, .6e-12, 1e-12))
    r = select_feedback(m, network, **targets)
    assert r.feasible_external_f == (.5e-12, .6e-12)
    assert r.effective_f == pytest.approx(.6e-12, rel=1e-12, abs=0)
    assert r.trials[0].peaking_db > 10
    assert 1.6e6 < r.analytic.bandwidth_hz < 1.8e6
    r = select_feedback(m, FeedbackNetwork(parasitic_f=2e-12), **targets)
    assert not r.feasible_external_f and r.external_f == 0
    assert "寄生" in r.warnings[0]
    forced = network.model_copy(update={"external_f": 1e-12})
    assert select_feedback(m, forced, **targets).external_f == 1e-12


def test_missing_target():
    m = SmallSignal(rf_ohm=1e5, cin_f=0, cf_f=0, a0=99, gbw_hz=99)
    r = select_feedback(m, FeedbackNetwork(parasitic_f=0), bandwidth_hz=None,
                        phase_margin_deg=None, peaking_db=None)
    assert r.analytic is None and r.trials[0].meets_targets is None and r.warnings
