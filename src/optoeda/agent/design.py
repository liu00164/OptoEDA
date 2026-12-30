"""只读计算工具。决策由调用方选择，正式输入和结论分别由阶段 1–3 验证。"""

from collections import Counter
from decimal import Decimal
from pathlib import Path

from examples.frontend import example
from examples.tia_design import case_b
from optoeda.core.photodiode import photocurrent, quantum_efficiency
from optoeda.core.tia import TIADesignInput, design_tia
from optoeda.core.units import PowerRange, wavelength_to_m
from optoeda.devices import FrontendRequest, load_catalog, select_frontend
from optoeda.devices.selection import summarize

from .quantities import Draft, is_s0, merge

__all__ = ["Draft", "merge", "is_s0", "evaluate"]
DATA = Path(__file__).resolve().parents[3] / "data"

_OUTPUT = {
    "target": "输出约束是相对零光变化量上限、两端差上限，还是最大入射光下对地限值？",
    "target_v": "输出约束值是多少 V？",
    "reference_v": "低阻参考的对地电压是多少 V？",
    "node": "求和节点接阳极还是阴极？",
    "other_v": "交流接地的另一电极偏置是多少 V？",
}
_REQUIRED = {
    "wavelength_nm": "请给出真空波长及单位。",
    "supply_v": "请给出单电源电压。",
    "temperature_k": "请给出工作温度和单位。",
    "load_ohm": "请给出对地负载电阻。",
    "load_pf": "请给出并联负载电容，若忽略请明确为 0 pF。",
    "bandwidth_hz": "请给出电跨阻半功率带宽下限。",
}
_EXTERNAL = {
    "low_hz": "噪声积分下限", "high_hz": "噪声积分上限",
    "phase_margin_deg": "相位裕度下限", "peaking_db": "峰化上限",
    "pcb_pf": "PCB 电容", "pad_pf": "焊盘电容", "other_pf": "其余输入电容",
    "parasitic_pf": "反馈寄生", "external_pf": "固定外接电容（不装请填 0）",
}
_GOALS = ("power", "target", "target_v", "absolute_limit", "reference_v", "load_ohm",
          "bandwidth_hz", "phase_margin_deg", "peaking_db", "detection_snr", "snr_min_db",
          "dynamic_range_db", "rf_ohm", "rf_min_ohm", "rf_max_ohm", "series")


def _farads(pf: float) -> float:
    value = float(Decimal(str(pf)).scaleb(-12))
    if pf and not value:
        raise ValueError("pF 换算至 F 下溢，请核对单位")
    return value


def _power_missing(d: Draft) -> dict:
    return {"power." + k: f"请给出探测器有效面入射光功率的{label}。"
            for k, label in (("minimum", "下限"), ("maximum", "上限"), ("unit", "单位"))
            if d.power is None or getattr(d.power, k) is None}


def _output_missing(d: Draft, *, relative_only=False) -> dict:
    missing = {k: msg for k, msg in _OUTPUT.items() if getattr(d, k) is None}
    if relative_only:
        missing.pop("other_v", None)
        if d.target != "absolute":
            missing.pop("reference_v", None)
            missing.pop("node", None)
    if d.target == "absolute" and not d.absolute_limit:
        missing["absolute_limit"] = "请指定对地电压下限或上限。"
    return missing


def _external(d: Draft) -> dict:
    """按白名单提取外部约束，不继承 example() 的工作点、型号或条件试算开关。"""
    values = {}
    if d.preset == "external_b":
        fields = {"low_hz", "high_hz", "phase_margin_deg", "peaking_db", "detection_snr",
                  "snr_min_db", "dynamic_range_db", "pcb_f", "pad_f", "other_f", "feedback",
                  "series", "max_trials", "rf_tolerance", "reference_error_v", "bias_budget_v",
                  "offset_budget_v", "reference_v_sqrt_hz", "bias_ohm"}
        values = example().model_dump(include=fields)
        values["assumptions"] = ("采用案例 B 外部约束，以请求中逐项覆盖后的值为准。",)
    if d.conditional:
        # 只采用阶段 3 条件假设，跳过描述固定电容、候选及预算的场景文本。
        values["assumptions"] = (*values.get("assumptions", ()), *example().assumptions[4:])
    return values


def _overrides(d: Draft) -> dict:
    values = d.model_dump(include=set(_GOALS), exclude_none=True)
    if d.load_pf is not None:
        values["load_f"] = _farads(d.load_pf)
    return values


def _feedback(d: Draft, base: dict) -> dict:
    values = base.copy()
    if d.parasitic_pf is not None:
        values["parasitic_f"] = _farads(d.parasitic_pf)
    if d.external_pf is not None:
        values["external_f"] = _farads(d.external_pf)
    return values


def _catalog():
    """只从仓库固定数据树取记录。避免库错误把任意原始属性送回模型。"""
    try:
        for path in (DATA, DATA / "photodiodes", DATA / "opamps"):
            if path.is_symlink() or path.is_junction() or not path.is_dir():
                raise ValueError
            for file in path.glob("*.json"):
                if file.is_symlink() or file.is_junction() or not file.is_file():
                    raise ValueError
        return load_catalog(DATA)
    except (OSError, ValueError):
        raise ValueError("器件库路径或原始记录校验失败，请检查仓库 data 目录") from None


def _selection(d: Draft, *, clarify_only: bool) -> dict:
    if d.preset == "synthetic_b" or d.responsivity_a_per_w is not None:
        return dict(status="blocked", reason="真实选型须按库中同条件证据查询，不能把指定响应度或合成模型当作器件实测。")
    missing = _power_missing(d)
    for key, msg in _REQUIRED.items():
        if (d.kelvin() if key == "temperature_k" else getattr(d, key)) is None:
            missing[key] = msg
    if d.preset != "external_b":
        missing.update({k: f"请指定{label}，或确认采用案例 B 外部约束。"
                        for k, label in _EXTERNAL.items() if getattr(d, k) is None})
    if missing:
        return dict(status="clarify", missing=_output_missing(d) | missing)

    values = _external(d) | _overrides(d)
    values.update(wavelength_nm=d.wavelength_nm, supply_v=d.supply_v, temperature_k=d.kelvin(),
                  node=d.node, other_v=d.other_v, conditional=bool(d.conditional),
                  pins=d.pins or (), amps=d.amps or (),
                  feedback=_feedback(d, values.get("feedback", {})))
    for key in ("low_hz", "high_hz"):
        if getattr(d, key) is not None:
            values[key] = getattr(d, key)
    for key in ("pcb", "pad", "other"):
        pf = getattr(d, f"{key}_pf")
        if pf is not None:
            values[f"{key}_f"] = _farads(pf)
    q = FrontendRequest.model_validate(values)
    if questions := q.clarify():
        return dict(status="clarify", missing=questions)
    if clarify_only:
        return dict(status="ok", missing={}, request=q.model_dump(mode="json"))

    catalog = _catalog()
    for parts, is_pin in ((q.pins, True), (q.amps, False)):
        for part in parts:
            if not any(r.part == part and r.is_pin == is_pin for r in catalog.records):
                return dict(status="blocked", reason=f"未知或分类错误的订货号 {part}")
    report = select_frontend(q, catalog)
    candidates = []
    for row in report["candidates"][:3]:
        pin = report["pins"][row["pin"]]
        candidates.append({key: row[key] for key in ("pin", "amp", "stage", "status", "reject", "gaps", "result")}
                          | dict(response_a_per_w=pin.get("response"), current_a=pin.get("current_a")))
    rejected = Counter(reason for row in report["candidates"] for reason in row["reject"])
    return dict(status="ok", request=report["request"], catalog_version=report["catalog_version"],
                counts=report["counts"], qualified=report["qualified"], pending=report["pending"],
                candidates=candidates, rejected=dict(rejected), reverse_v=q.reverse_v,
                ranking=report["ranking"], detail=report)


def _optical(d: Draft, *, tia: bool) -> dict:
    """合成 B 仅在预设工作点提供响应度。换波长、温度或偏置时不外推。"""
    b = case_b() if d.preset == "synthetic_b" else None
    missing = {} if b and d.power is None else _power_missing(d)
    if tia and not b:
        missing.update(_output_missing(d, relative_only=True))
    if b and d.target == "absolute" and not d.absolute_limit:
        missing["absolute_limit"] = "请指定对地电压下限或上限。"
    response = d.responsivity_a_per_w
    source = "用户给定"
    wave = wavelength_to_m(d.wavelength_nm, "nm") if d.wavelength_nm else None
    if b:
        wave = wave or b.wavelength_m
        if (response is None and wave == b.wavelength_m and d.kelvin() in (None, b.noise.temperature_k)
                and d.node in (None, "anode") and d.reference_v in (None, b.reference_v)
                and d.other_v in (None, b.supply_v[1]) and d.supply_v in (None, b.supply_v[1])):
            response, source = b.responsivity_a_per_w, "案例 B 合成输入"
    if response is None:
        missing["responsivity_a_per_w"] = "请给出此工作点的绝对响应度 A/W 和来源，不能按波长猜测。"
    if missing:
        return dict(status="clarify", missing=missing)
    power = PowerRange.model_validate(d.power.model_dump()) if d.power else b.power
    if wave:
        quantum_efficiency(response, wave)
    if tia:
        return _tia(d, b, wave, power, response)
    return dict(status="ok", source=source, power_w=list(power.watts()), responsivity_a_per_w=response,
                current_a=[photocurrent(p, response) for p in power.watts()])


def _tia(d: Draft, b: TIADesignInput | None, wave: float | None, power: PowerRange,
         response: float) -> dict:
    if d.pins or d.amps or d.conditional or d.preset == "external_b":
        return dict(status="blocked", reason="指定真实器件或外部选型预设时请使用 select，不能套入合成模型。")
    values = b.model_dump() if b else {"source": "用户给定响应度，限理想直流估算"}
    values.update(_overrides(d), power=power, wavelength_m=wave, responsivity_a_per_w=response)
    if d.node:
        values["direction"] = "in" if d.node == "anode" else "out"
    if d.supply_v:
        values["supply_v"] = (0., d.supply_v)
    other = d.other_v if d.other_v is not None else b.supply_v[1] if b else None
    if other is not None and values.get("reference_v") is not None and values.get("direction"):
        if ((values["direction"] == "in" and other < values["reference_v"])
                or (values["direction"] == "out" and other > values["reference_v"])):
            return dict(status="blocked", reason="反偏为负，超出反偏 PIN 模型")
    if b:
        if not is_s0(d):
            values["source"] = "合成 B 变体，沿用未覆盖的合成参数，不能复用 S0 仿真和图纸"
        for key in ("low_hz", "high_hz"):
            if getattr(d, key) is not None:
                values["noise"][key] = getattr(d, key)
        if d.kelvin() is not None:
            values["noise"]["temperature_k"] = d.kelvin()
        for key in ("pcb", "pad", "other"):
            pf = getattr(d, f"{key}_pf")
            if pf is not None:
                values["capacitance"][f"{key}_f"] = _farads(pf)
        values["feedback"] = _feedback(d, values["feedback"])
    r = design_tia(TIADesignInput.model_validate(values))
    dc = r.dc
    current = [dc.i_min_a, dc.i_max_a]
    metrics = summarize(r) if b else dict(
        rf_ohm=dc.rf_ohm, core_verdict=r.verdict, delta_max_v=dc.delta_max_v,
        margin_v=dc.target_margin_v, bandwidth_hz=None, known_rms_v=None)
    metrics.update(ideal_rf_ohm=dc.ideal_rf_ohm, ideal_abs_delta_v=[i * dc.rf_ohm for i in current],
                   nominal_feasible=dc.nominal.feasible, span_v=dc.span_v,
                   parasitic_f=r.inputs.feedback.parasitic_f if b else None)
    conditions = r.inputs.model_dump(mode="json", exclude={"opamp", "tolerance", "capacitance"})
    conditions["other_v"] = other
    return dict(status="ok", source=r.inputs.source, conditions=conditions, metrics=metrics,
                current_a=current, power_w=list(power.watts()), warnings=list(r.warnings),
                failed=[c.model_dump() for c in r.checks if c.status == "FAIL"],
                detail=r.model_dump(mode="json"))


def evaluate(draft: Draft, action: str) -> dict:
    """status 描述这次工具调用。工程结论须另查 core_verdict、qualified 与缺项。"""
    try:
        if action in ("clarify", "select"):
            return _selection(draft, clarify_only=action == "clarify")
        if action in ("photocurrent", "tia"):
            return _optical(draft, tia=action == "tia")
        return dict(status="blocked", reason="未登记的计算动作")
    except (ValueError, ArithmeticError) as exc:
        return dict(status="blocked", reason=str(exc))
