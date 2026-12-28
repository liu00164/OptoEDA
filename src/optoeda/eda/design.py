"""只向本地 F5 模板提供已复核的固定解。离线重放不会调用 ngspice 或 EDA。"""

import json
import re
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Literal

from pydantic import PositiveFloat

from examples.spice import row_for
from examples.spice_cases import cases
from examples.tia_design import case_b
from optoeda.core.tia import design_tia
from optoeda.core.tia_models import SIModel
from optoeda.devices import load_catalog
from optoeda.simulation.binding import _same, verify_candidate
from optoeda.simulation.netlist import AC_A, EDGE, deck, freeze_design
from optoeda.simulation.study import _compare

ROOT = Path(__file__).resolve().parents[3]
CASES = ("S0", "S1_base", "S1_parasitic", "S3_300")
NODES = {"ground": "0", "reference": "ref", "supply": "vdd", "inverting": "sum",
         "output": "out", "feedback": ["sum", "out"], "load": ["out", "0"]}

# 独立准入条件。取值来自任务书及 docs/spice-validation.md，不能用此表替代选型与复算。
# PIN、运放、波长 m、温度 K、响应度 A/W、Rf Ω、外接 F、寄生 F。
_REVIEWED = {
    "S0": (None, None, 1550e-9, 300., .9, 220e3, .5e-12, .1e-12),
    "S1_base": ("G15553-003C", "OPA365AIDBVR", 1550e-9, 298.15, 1.1, 180e3, .7e-12, .1e-12),
    "S1_parasitic": ("G15553-003C", "OPA365AIDBVR", 1550e-9, 298.15, 1.1, 180e3, .7e-12, .2e-12),
    "S3_300": ("S5971", "OPA365AIDBVR", 850e-9, 298.15, .605, 300e3, .5e-12, .1e-12),
    "S3_300_high": ("S5971", "OPA365AIDBVR", 850e-9, 298.15, .625, 300e3, .5e-12, .1e-12),
}
_HISTORY = {
    "S0": "20 ns 瞬态超限约 57.649 mV，仅合成基准",
    "S1_base": "20 ns 瞬态超限约 31.647 mV",
    "S1_parasitic": "20 ns 瞬态余量约 5.403 mV，寄生不可当作可采购电容",
    "S3_300": "S3_300_high 响应度读图上偏 0.020 A/W 时瞬态余量约 49.162 mV，非公差界限",
}


class SimulationEvidence(SIModel):
    """仅记录指定历史轮次的等效分析。直流及瞬态余量相互独立。"""

    case: str
    version: str
    status: str
    response_a_per_w: PositiveFloat
    margin_v: float
    transient_margin_v: float
    transient_exceeds: bool
    edge_s: PositiveFloat
    bandwidth_hz: PositiveFloat


class Design(SIModel):
    case: Literal["S0", "S1_base", "S1_parasitic", "S3_300"]
    detector: str
    opamp: str
    rf_ohm: PositiveFloat
    cf_f: PositiveFloat  # 只装外接电容
    parasitic_f: PositiveFloat
    wavelength_m: PositiveFloat
    temperature_k: PositiveFloat
    responsivity_a_per_w: PositiveFloat
    power_w: tuple[float, float]
    photo_a: tuple[float, float]
    ideal_rf_ohm: PositiveFloat
    ideal_abs_delta_v: tuple[float, float]
    target: Literal["baseline"]
    target_v: PositiveFloat
    direction: Literal["in"]
    supply_v: tuple[float, float]
    reference_v: PositiveFloat
    load_ohm: PositiveFloat
    load_f: PositiveFloat
    status: str
    source_status: str
    catalog_version: str | None
    source: str
    snapshot_sha256: str
    file_sha256: dict[str, str]
    simulations: tuple[SimulationEvidence, ...]
    risks: tuple[str, ...]
    qualified: Literal[False] = False
    schema_version: Literal["F5.1"] = "F5.1"


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"重复字段 {key}")
        obj[key] = value
    return obj


def _finite(value, field):
    if isinstance(value, float) and not isfinite(value):
        raise ValueError(f"{field} 非有限数")
    if isinstance(value, (dict, list)):
        for k, item in (value.items() if isinstance(value, dict) else enumerate(value)):
            _finite(item, f"{field}.{k}")


def _read(root, relative, hashes):
    path = root / relative
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"{relative} 非本轮独立文件")
    content = path.read_bytes()
    hashes[relative] = sha256(content).hexdigest()
    try:
        data = json.loads(content.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(data, dict):
            raise ValueError("需要 JSON 对象")
        _finite(data, relative)
    except ValueError as exc:
        raise ValueError(f"{relative} 无效，{exc}") from exc
    return data


def _replay(case):
    if case == "S0":
        return {case: freeze_design(case_b())}
    if case not in CASES and case != "S4" and not case.startswith("S4_"):
        raise ValueError(f"case={case!r} 不在 F5 允许列表 {CASES}")
    cat = load_catalog(ROOT / "data")
    _same("v1-13d8f3d37a458405", cat.version, "catalog_version，变更后须重新评审")
    # cases 调用 freeze_candidate。只重放代码内固定请求，不执行外来快照中的请求。
    rows = dict(cases(case[:2], cat))
    if case.startswith("S4"):
        errors = []
        for name, item in rows.items():
            if case in ("S4", name):
                row = verify_candidate(item, cat)
                fields = ", ".join(row["clarify"]) or "fixed_inputs"
                errors.append(f"{name} {fields} 无可用解，{'，'.join(row['blocked'][:2])}")
        raise ValueError("S4 阻断，" + ("。".join(errors) or "未知拒绝案例"))
    names = (case, "S3_300_high") if case == "S3_300" else (case,)
    return {name: verify_candidate(rows[name], cat) for name in names}


def _fixed(name, snap):
    if snap.get("blocked") or not snap["fixed_inputs"]:
        raise ValueError(f"{name}.fixed_inputs 无可用解 {snap.get('blocked')}")
    result = design_tia(snap["fixed_inputs"], alternatives=False)
    _verify_deck(result)
    _same(result.model_dump(mode="json"), snap["theory"], f"{name}.theory")
    x = result.inputs
    _same(_REVIEWED[name], (snap["pin"], snap["amp"], x.wavelength_m, x.noise.temperature_k,
                            x.responsivity_a_per_w, x.rf_ohm, x.feedback.external_f,
                            x.feedback.parasitic_f), f"{name} 型号、波长、温度、响应度、阻容")
    _same(((0., 5.), 2.5, 1e4, 5e-12, "in", "baseline", 2., (1e-6, 10e-6)),
          (x.supply_v, x.reference_v, x.load_ohm, x.load_f, x.direction, x.target, x.target_v,
           x.power.watts()), f"{name} 供电、参考、负载、方向、基准、功率")
    return result


def _verify_deck(result):
    """deck 内含仿真准入校验。即使没有旧快照也检查本次生成的端点，不调用求解器。"""
    x = result.inputs
    lines = [line.split() for line in deck(result, "op").splitlines()[1:] if not line.startswith(".")]
    for name, nodes in (
        ("Iph", "vdd light"), ("Vsense", "light sum"), ("Cpd", "sum vdd"),
        ("Cdiff", "sum ref"), ("Gpole", "0 pole intp sum"), ("Ebuf", "out 0 pole 0"),
        ("Vdd", "vdd 0"), ("Vref", "quiet 0"), ("Rf", "sum out"), ("Cext", "sum out"),
        ("Cpar", "sum out"), ("Rload", "out 0"), ("Cload", "out 0"),
    ):
        pins = nodes.split()
        matches = [row[1:1+len(pins)] for row in lines if row[0] == name]
        _same([pins], matches, f"deck.{name}")
    values = {row[0]: row[-1] for row in lines}
    for name, value in dict(Rf=x.rf_ohm, Cext=x.feedback.external_f,
                            Cpar=x.feedback.parasitic_f, Rload=x.load_ohm, Cload=x.load_f).items():
        _same(value, float(values[name]), f"deck.{name}.value")


def _verify_model(model, snap, result):
    """与 study.simulate 的等效模型独立对照，禁止接入厂商子电路端序。"""
    x, dc = result.inputs, result.dc
    expected = dict(
        nodes=NODES, pin="PIN 等效，K=vdd，A=sum，光从 vdd 流入 sum，参考与阴极交流低阻",
        amp="F-09 单极点，理想输出，无电源电流及限幅模型",
        package_pins=({k: v["pins"] for k, v in snap["evidence"].items()} if snap["pin"] else None),
        case_pin="2 Case 独立，未建模，屏蔽接法待复核" if snap["pin"] == "S5971" else None,
        temp_c=x.noise.temperature_k-273.15, temp_k=x.noise.temperature_k,
        theory_parameters=snap["theory"]["model"], feedback=snap["fixed_inputs"]["feedback"],
        capacitance=snap["fixed_inputs"]["capacitance"], nominal_pole_hz=x.opamp.gbw_hz/x.opamp.a0,
        stimulus=dict(power_w=list(x.power.watts()), photo_a=[dc.i_min_a, dc.i_max_a], ac_a=AC_A),
    )
    for key, value in expected.items():
        _same(value, model[key], f"model.{key}")


def _historical(root, name, snap, result, manifest, hashes):
    base = f"{name}/equivalent/"
    _same(snap, _read(root, base+"design.json", hashes), f"{name}.design")
    _verify_model(_read(root, base+"model.json", hashes), snap, result)
    s = _read(root, base+"summary.json", hashes)
    version = re.search(r"ngspice-\d+", manifest["version"])
    if not version or manifest["calibration"] != "OK":
        raise ValueError("manifest.version 或 calibration 未确认")
    if name != "S0":
        _same(snap["catalog_version"], manifest["catalog_version"], "manifest.catalog_version")
    rows = [r for r in manifest["results"] if r["case"] == name and r["model"] == "equivalent"]
    if len(rows) != 1:
        raise ValueError(f"manifest.results 缺少唯一 {name}/equivalent")
    status = snap.get("variant_status", snap["status"])
    for key, value in dict(status="OK", model="equivalent", source_status=snap["status"],
                           design_status=status, qualified=False).items():
        _same(value, s[key], f"summary.{key}")
    metrics = s["metrics"]
    runs = ("zero low high tf_low tf_high ac ac_coarse tran tran_coarse "
            "noise_low noise_low_coarse noise_high noise_high_coarse").split()
    _same(dict.fromkeys(runs, "OK"), s["runs"], "summary.runs")
    if set(metrics) != set(runs):
        raise ValueError("summary.metrics 与运行项目不符")
    _same(EDGE, metrics["tran"]["edge_s"], "summary.metrics.tran.edge_s")
    checks, e = _compare(metrics, result, False)
    _same(checks, s["software"], "summary.software")
    _same(e, s["engineering"], "summary.engineering")
    if not all(checks.values()):
        raise ValueError("summary.software 未通过复算")
    _same(row_for(name, "equivalent", snap, s), rows[0], "manifest.results")
    return SimulationEvidence(case=name, version=version.group(), status=status, edge_s=EDGE,
                              response_a_per_w=result.inputs.responsivity_a_per_w,
                              margin_v=e["margin_v"], transient_margin_v=e["transient_margin_v"],
                              transient_exceeds=e["transient_exceeds"], bandwidth_hz=e["bandwidth_hz"])


def load_design(case: str, run: Path | None = None) -> Design:
    """run 是含 manifest.json 的单轮阶段 4 根目录。显式给出后证据缺失即拒绝。"""
    if not isinstance(case, str):
        raise ValueError("case 必须是字符串")
    snapshots = _replay(case)
    fixed = {name: _fixed(name, item) for name, item in snapshots.items()}
    snap, result = snapshots[case], fixed[case]
    x, dc = result.inputs, result.dc
    hashes, simulations = {}, []
    source = "examples/tia_design.py::case_b" if case == "S0" else "examples/spice_cases.py::cases"
    source += "，已重放固定解并核对等效网表端点"
    if run is not None:
        root = Path(run).resolve(strict=True)
        manifest = _read(root, "manifest.json", hashes)
        for name, item in snapshots.items():
            try:
                simulations.append(_historical(root, name, item, fixed[name], manifest, hashes))
            except (KeyError, TypeError, AttributeError, ArithmeticError, IndexError) as exc:
                raise ValueError(f"{name} 阶段 4 文件缺项或结构异常 {exc}") from exc
        source += f"，已核对 {root.name}/{case}/equivalent、模型、摘要和清单"
    else:
        source += "，未读取本轮仿真"
    canonical = json.dumps(snap, sort_keys=True, allow_nan=False, separators=(",", ":"))
    risks = [f"docs/spice-validation.md 历史记录，{_HISTORY[case]}", *snap.get("gaps", ())]
    return Design(
        case=case, detector=snap["pin"] or "SYNTHETIC", opamp=snap["amp"] or "SYNTHETIC",
        rf_ohm=x.rf_ohm, cf_f=x.feedback.external_f, parasitic_f=x.feedback.parasitic_f,
        temperature_k=x.noise.temperature_k, wavelength_m=x.wavelength_m,
        responsivity_a_per_w=x.responsivity_a_per_w, power_w=x.power.watts(),
        photo_a=(dc.i_min_a, dc.i_max_a), ideal_rf_ohm=dc.ideal_rf_ohm,
        ideal_abs_delta_v=(dc.i_min_a*x.rf_ohm, dc.i_max_a*x.rf_ohm),
        target=x.target, target_v=x.target_v, direction=x.direction, supply_v=x.supply_v,
        reference_v=x.reference_v, load_ohm=x.load_ohm, load_f=x.load_f,
        status=snap.get("variant_status", snap["status"]), source_status=snap["status"],
        catalog_version=snap.get("catalog_version"), source=source,
        snapshot_sha256=sha256(canonical.encode()).hexdigest(), file_sha256=hashes,
        simulations=tuple(simulations), risks=tuple(risks),
    )
