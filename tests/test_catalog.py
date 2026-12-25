"""从厂家表值独立核对换算，异常只修改测试副本。"""

import json
from pathlib import Path

import pytest

from optoeda.devices.catalog import Device, Evidence, load_catalog

DATA = Path(__file__).resolve().parents[1] / "data"


def raw(part="G15553-003C"):
    return load_catalog(DATA).get(part).model_dump(mode="json", exclude_none=True)


def validate(row):
    return Device.model_validate_json(json.dumps(row))


@pytest.mark.parametrize("value,unit,expected", [
    (5, "pF", 5e-12), (.1, "nA", 1e-10), (.05, "pA/sqrtHz", 5e-14),
    (100, "V/mV", 100000), (100, "dB", 100000), (132, "dB", 3981071.70553497),
    (.6, "fA/sqrtHz", 6e-16), (10, "V/us", 1e7), (0, "pA", 0),
])
def test_conversion(value, unit, expected):
    point = Evidence(value=value, unit=unit, ref="test", conditions="fixture", grade="typ")
    assert point.si == pytest.approx(expected, abs=0, rel=1e-12)


def test_source_pages_and_units(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cat = load_catalog(DATA)
    p, a = cat.get("G15553-003C"), cat.get("OPA320AIDBVR")
    assert p.params["resp_1550_min"].grade == "min"
    assert p.params["resp_1550"].si == 1.1
    assert p.params["dark"].si == 1e-10 and p.params["dark"].bias_v == 5
    assert p.params["cap_2v5"].si == 6.1e-12
    assert p.params["cap"].si == 5e-12 and p.params["cap"].freq_hz == 1e6
    assert p.params["shunt"].bias_v == .01
    assert a.params["aol"].load_to == "mid" and a.params["aol"].value == 132
    assert a.params["gbw"].si == 2e7
    assert a.params["cdiff"].si + a.params["ccm"].si == pytest.approx(9e-12, abs=0)
    assert a.export()["params"]["in_noise"]["si"] == 6e-16
    assert cat.version == load_catalog(DATA).version
    with pytest.raises(KeyError):
        cat.get("OPA320")


@pytest.mark.parametrize("key,fields", [
    ("resp_1550", {"unit": "%"}), ("resp_1550", {"value": 1.6}),
    ("resp_1550", {"wavelength_nm": 850}), ("wave_min", {"value": 1.8}),
    ("cap", {"value": float("inf")}), ("cap", {"value": float("nan")}),
    ("cap", {"value": "5"}), ("cap", {"value": True}), ("cap", {"value": 0}),
    ("cap", {"value": 1e-320}), ("cap", {"unit": "Hz"}), ("cap", {"ref": "  "}),
    ("dark", {"value": -1}), ("dark_max", {"value": .01}),
    ("dark_max", {"grade": "typ"}), ("dark", {"conditions": ""}),
])
def test_invalid_data(key, fields):
    row = raw()
    row["params"][key].update(fields)
    with pytest.raises(ValueError):
        validate(row)


def test_unique_cap_and_limits():
    row = raw("OPA320AIDBVR")
    p = row["params"]
    p["cin_total"] = p["cdiff"]
    with pytest.raises(ValueError, match="合计"):
        validate(row)
    del p["cdiff"], p["ccm"]
    validate(row)
    p["supply_max"]["value"] = 1
    with pytest.raises(ValueError, match="范围"):
        validate(row)


def test_isolation(tmp_path):
    pin = tmp_path / "photodiodes"
    amp = tmp_path / "opamps"
    pin.mkdir()
    amp.mkdir()
    (pin / "bad.json").write_text('{"part":"A","part":"B"}', encoding="utf8")
    (pin / "ok.json").write_text(json.dumps(raw()), encoding="utf8")
    (amp / "a.json").write_text(json.dumps(raw("OPA320AIDBVR")), encoding="utf8")
    (amp / "b.json").write_text(json.dumps(raw("OPA320AIDBVR") | {"part": "other"}), encoding="utf8")
    with pytest.raises(ValueError, match="重复"):
        load_catalog(tmp_path)
    c = load_catalog(tmp_path, strict=False)
    assert len(c.errors) == 3
    assert [d.part for d in c.records] == ["G15553-003C"]


def test_release_inventory():
    c = load_catalog(DATA)
    assert len(c.records) == len({d.die for d in c.records}) == 20
    assert {k: sum(d.kind == k for d in c.records) for k in ("si", "ingaas", "quiet", "fast")} == {
        "si": 5, "ingaas": 5, "quiet": 5, "fast": 5,
    }
    for d in c.records:
        assert len(d.params) >= 10 and d.product != d.sheet
        assert all(e.ref and e.conditions for e in d.params.values())
        if d.is_pin:
            assert d.params["cap_2v5"].bias_v == d.params["dark_2v5"].bias_v == 2.5
        else:
            assert "en" in d.params and "bias" in d.params
    json.dumps([d.export() for d in c.records], allow_nan=False)


def test_other_original_tables():
    c = load_catalog(DATA)
    assert c.get("AD8615AUJZ-REEL7").params["aol"].si == 1.5e6
    chopper = c.get("ADA4528-1ARMZ").params
    assert (chopper["gbw"].si, chopper["unity_freq"].si) == (3.4e6, 4e6)
    assert "gbw" not in c.get("ADA4805-1ARJZ-R7").params
    assert c.get("OPA858IDSGR").params["min_gain"].si == 7
    assert c.get("S5973").params["cap"].conflict
    assert c.get("S5971").params["dark_2v5"].si == 21e-12
    assert c.get("G12180-020A").params["cap_2v5"].si == 205e-12


def test_malformed_response_suffix_is_isolated():
    row = raw()
    p = row["params"]
    p["resp"] = p.pop("resp_1550")
    with pytest.raises(ValueError):
        validate(row)
    del p["resp"]
    p["resp_1550_min"]["grade"] = "typ"
    with pytest.raises(ValueError):
        validate(row)


@pytest.mark.parametrize("key,grade", [
    ("reverse_max", "typ"), ("wave_min", "curve"), ("supply_max", "typ"),
    ("supply_min", "max"), ("min_gain", "typ"), ("cm_high", "typ"), ("swing_low", "curve"),
])
def test_hard_bounds_require_limit_evidence(key, grade):
    row = raw() if key in ("reverse_max", "wave_min") else raw("OPA320AIDBVR")
    row["params"][key]["grade"] = grade
    with pytest.raises(ValueError, match="限制条件"):
        validate(row)


@pytest.mark.parametrize("key", ["cap_2v5", "dark_2v5", "bandwidth_2v5"])
def test_bias_label_matches_conditions(key):
    row = raw("S5971")
    row["params"][key]["bias_v"] = 3
    with pytest.raises(ValueError, match="2.5 V"):
        validate(row)
