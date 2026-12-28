"""F5 固定设计边界。仅用离线协议夹具，不运行 EDA、ngspice 或网络。"""

import json
from hashlib import sha256

import pytest

from examples.spice import row_for
from examples.spice_cases import cases
from examples.tia_design import case_b
from optoeda.devices import load_catalog
from optoeda.eda import design
from optoeda.eda.design import ROOT, Design, load_design
from optoeda.simulation import study
from optoeda.simulation.netlist import freeze_design
from optoeda.simulation.runner import dump


def test_synthetic_b_hand_calculation_and_boundary():
    d = load_design("S0")
    assert d.detector == d.opamp == "SYNTHETIC"
    assert d.status == d.source_status == "PASS" and not d.qualified
    assert d.simulations == () and d.file_sha256 == {} and "历史记录" in d.risks[0]
    assert d.power_w == (1e-6, 10e-6) and d.responsivity_a_per_w == .9
    assert d.photo_a == (.9e-6, 9e-6) and d.ideal_rf_ohm == pytest.approx(222222.222222)
    assert d.ideal_abs_delta_v == pytest.approx((.198, 1.98))
    assert (d.rf_ohm, d.cf_f, d.parasitic_f) == (220e3, .5e-12, .1e-12)
    assert (d.direction, d.target, d.target_v, d.temperature_k) == ("in", "baseline", 2, 300)
    assert d.supply_v == (0., 5.) and d.reference_v == 2.5
    assert (d.load_ohm, d.load_f) == (10e3, 5e-12)
    assert Design.model_validate_json(d.model_dump_json()) == d
    with pytest.raises(ValueError, match="frozen"):
        d.cf_f = .6e-12


def test_same_physical_branch_two_conditions():
    a, b = (load_design(c) for c in ("S1_base", "S1_parasitic"))
    for d in (a, b):
        assert d.status == d.source_status == "INSUFFICIENT_DATA" and not d.qualified
        assert (d.detector, d.opamp) == ("G15553-003C", "OPA365AIDBVR")
        assert (d.temperature_k, d.wavelength_m) == (298.15, 1550e-9)
        assert (d.rf_ohm, d.cf_f) == (180e3, .7e-12)
    assert a.snapshot_sha256 != b.snapshot_sha256 and a.catalog_version == b.catalog_version
    assert (a.parasitic_f, b.parasitic_f) == (.1e-12, .2e-12)
    assert "超限" in a.risks[0] and "余量" in b.risks[0]


@pytest.mark.parametrize("original,changed", [
    ("Vsense light sum", "Vsense light vdd"),
    ("Gpole 0 pole intp sum", "Gpole 0 pole sum intp"),
    ("Cext sum out 4.99", "Cext sum out 5.99"),
])
def test_replay_rejects_changed_deck_without_history(monkeypatch, original, changed):
    deck = design.deck
    monkeypatch.setattr(design, "deck", lambda *a: deck(*a).replace(original, changed))
    with pytest.raises(ValueError, match=f"deck.{original.split()[0]}"):
        load_design("S0")


@pytest.mark.parametrize("case,reason", [
    ("S4_A_auto_300K", "温度"), ("S4_B_auto_300K", "温度"),
    ("S4_C_strict", "反偏"), ("S4_C_clarify", "target"),
    ("S4", "无可用解"), ("S3_330", "允许列表"), ("S3_300_high", "允许列表"),
    ("S2_base", "允许列表"), ("../S0", "允许列表"), (None, "字符串"),
])
def test_blocked_before_open(case, reason, tmp_path):
    with pytest.raises(ValueError, match=reason):
        load_design(case, tmp_path)
    assert not list(tmp_path.iterdir())


def _offline_metrics(path, tool, deck, temp, evaluator, **kwargs):
    """构造 study.simulate 协议测试用的人工数值，不作电气证据。"""
    key = path.name.removesuffix("_coarse")
    if key in ("zero", "low", "high"):
        metrics = dict(out_v={"zero": 2.5, "low": 2.3, "high": .52}[key], error_v=0.)
    elif key.startswith("tf_"):
        metrics = dict(zt_ohm=-220e3)
    elif key == "ac":
        metrics = dict(bandwidth_hz=1.5e6, bandwidth_met=True, peaking_db=.1, crossings=[],
                       gain_relative=0., bandwidth_relative=0., max_complex_relative=0.)
    elif key == "tran":
        edge = dict(steady_error_v=0., duration_s=1e-7, overshoot_v=.1)
        metrics = dict(min_v=.42, max_v=2.4, initial_error_v=0., fall=edge, rise=edge, edge_s=20e-9)
    else:
        assert key in ("noise_low", "noise_high")
        metrics = dict(rms_v=1e-4, noise_relative=0.)
    return dict(status="OK", metrics=metrics)


def _fixture(root, monkeypatch, group="S0"):
    monkeypatch.setattr(study, "execute", _offline_metrics)
    cat = load_catalog(ROOT/"data")
    selected = {"S0": freeze_design(case_b())} if group == "S0" else dict(cases(group, cat))
    rows = []
    for name, snap in selected.items():
        if name.startswith("S3_330"):
            continue
        summary = study.simulate(root/name/"equivalent", None, snap, calibrated=True, catalog=cat)
        rows.append(row_for(name, "equivalent", snap, summary))
    dump(root/"manifest.json", dict(version="ngspice-0 fixture", calibration="OK",
                                    catalog_version=cat.version, results=rows))


def test_s3_300_and_reading_offset_in_same_run(tmp_path, monkeypatch):
    root = tmp_path/"独立 副本"
    _fixture(root, monkeypatch, "S3")
    d = load_design("S3_300", root)
    assert d.detector == "S5971" and d.opamp == "OPA365AIDBVR"
    assert (d.rf_ohm, d.cf_f, d.parasitic_f) == (300e3, .5e-12, .1e-12)
    assert d.wavelength_m == 850e-9 and d.temperature_k == 298.15
    assert d.status == "INSUFFICIENT_DATA" and not d.qualified
    assert [(s.case, s.response_a_per_w) for s in d.simulations] == [
        ("S3_300", .605), ("S3_300_high", .625)]
    assert len(d.file_sha256) == 7
    for name, digest in d.file_sha256.items():
        assert sha256((root/name).read_bytes()).hexdigest() == digest
    high = root/"S3_300_high/equivalent/model.json"
    high.unlink()
    with pytest.raises(FileNotFoundError, match="S3_300_high"):
        load_design("S3_300", root)


def test_1550_refuses_swapped_snapshot_and_catalog(tmp_path, monkeypatch):
    _fixture(tmp_path, monkeypatch, "S1")
    target = tmp_path/"S1_base/equivalent/design.json"
    saved = json.loads(target.read_bytes())
    for field in ("catalog_version", "pin", "amp"):
        dump(target, saved | {field: "未知"})
        with pytest.raises(ValueError, match=f"design.{field}"):
            load_design("S1_base", tmp_path)
    target.write_bytes((tmp_path/"S1_parasitic/equivalent/design.json").read_bytes())
    with pytest.raises(ValueError, match="不一致|字段不符"):
        load_design("S1_base", tmp_path)


@pytest.fixture(scope="module")
def offline_s0(tmp_path_factory):
    root = tmp_path_factory.mktemp("S0")
    with pytest.MonkeyPatch.context() as monkeypatch:
        _fixture(root, monkeypatch)
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*.json")}


@pytest.fixture
def run(offline_s0, tmp_path):
    for name, content in offline_s0.items():
        path = tmp_path/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return tmp_path


def test_dc_and_tran_are_independent(run):
    d = load_design("S0", run)
    assert d.snapshot_sha256 == load_design("S0").snapshot_sha256
    sim, = d.simulations
    assert sim.edge_s == 20e-9 and sim.margin_v > 0
    assert sim.transient_exceeds and sim.transient_margin_v == pytest.approx(-.08)
    assert not d.qualified


def test_non_finite_in_fixed_inputs(run):
    path = run/"S0/equivalent/design.json"
    data = json.loads(path.read_bytes())
    data["fixed_inputs"]["feedback"]["external_f"] = float("nan")
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="fixed_inputs.feedback.external_f 非有限数"):
        load_design("S0", run)


@pytest.mark.parametrize("file,field,value", [
    ("design", "fixed_inputs.rf_ohm", -1.), ("design", "fixed_inputs.target", None),
    ("design", "fixed_inputs.feedback.external_f", .6e-12),
    ("design", "fixed_inputs.feedback.external_f", .5e-9),
    ("design", "inputs.power.unit", "MW"), ("design", "theory.dc.delta_max_v", 1.98),
    ("model", "temp_k", 298.15), ("model", "feedback.parasitic_f", .2e-12),
    ("model", "nodes.reference", "0"), ("model", "pin", "A=vdd，K=sum"),
    ("summary", "qualified", True), ("summary", "engineering.transient_exceeds", False),
    ("summary", "runs.tran", "FAILED"), ("summary", "metrics.tran.edge_s", 2e-9),
    ("summary", "metrics.tran.min_v", .6),
])
def test_tampered_case(run, file, field, value):
    path = run/"S0/equivalent"/f"{file}.json"
    data = json.loads(path.read_bytes())
    row = data
    *prefix, key = field.split(".")
    for k in prefix:
        row = row[k]
    row[key] = value
    dump(path, data)
    with pytest.raises(ValueError, match=key if key != "min_v" else "transient_peak_v"):
        load_design("S0", run)


@pytest.mark.parametrize("bad", ['{"a":1,"a":2}', '{"a":1e999}', '{"a":NaN}', '[]', ''])
def test_invalid_manifest(run, bad):
    (run/"manifest.json").write_text(bad, encoding="utf-8")
    with pytest.raises(ValueError, match="manifest.json"):
        load_design("S0", run)


def test_same_run_has_one_consistent_row(run):
    path = run/"manifest.json"
    data = json.loads(path.read_bytes())
    dump(path, data | {"results": data["results"] * 2})
    with pytest.raises(ValueError, match="唯一"):
        load_design("S0", run)
    data["results"][0]["transient_margin_v"] = .08
    dump(path, data)
    with pytest.raises(ValueError, match="transient_margin_v"):
        load_design("S0", run)
