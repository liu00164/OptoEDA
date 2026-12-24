"""组合筛选与有限离散复算。结果只保留复算所需输入、标量、检查和证据。"""

import json
from collections import Counter
from itertools import product

from optoeda.core.tia import TIADesignInput, TIADesignResult, design_tia
from optoeda.core.units import wavelength_to_m

from .catalog import Catalog
from .matching import FrontendRequest, amplifier, capacitance, optical

UNKNOWN = "INSUFFICIENT_DATA"


def _input(q: FrontendRequest, pin: dict, amp: dict) -> TIADesignInput:
    return TIADesignInput(
        source=f"{pin['part']} + {amp['part']}，{q.temperature_k:g} K，仅作条件分析",
        power=q.power, wavelength_m=wavelength_to_m(q.wavelength_nm, "nm"),
        responsivity_a_per_w=pin["response"], dark_current_a=pin["dark"],
        shunt_ohm=pin["shunt"], reference_v=q.reference_v, supply_v=(0, q.supply_v),
        direction="in" if q.node == "anode" else "out", target=q.target, target_v=q.target_v,
        absolute_limit=q.absolute_limit, rf_ohm=q.rf_ohm, rf_min_ohm=q.rf_min_ohm,
        rf_max_ohm=q.rf_max_ohm, series=q.series,
        opamp={k: tuple(v) if isinstance(v, list) else v for k, v in amp["opamp"].items()},
        tolerance=dict(rf=q.rf_tolerance, reference_v=q.reference_error_v),
        capacitance=capacitance(q, pin, amp), feedback=q.feedback,
        bandwidth_hz=q.bandwidth_hz, phase_margin_deg=q.phase_margin_deg, peaking_db=q.peaking_db,
        noise=dict(low_hz=q.low_hz, high_hz=q.high_hz, temperature_k=q.temperature_k,
                   reference_v_sqrt_hz=q.reference_v_sqrt_hz, bias_ohm=q.bias_ohm),
        load_ohm=q.load_ohm, load_f=q.load_f, detection_snr=q.detection_snr,
        snr_min_db=q.snr_min_db, dynamic_range_db=q.dynamic_range_db,
        bias_budget_v=q.bias_budget_v, offset_budget_v=q.offset_budget_v,
    )


def summarize(r: TIADesignResult) -> dict:
    dc, fb, ac, n = r.dc, r.feedback, r.frequency, r.noise
    known = {c.name: c.status for c in r.checks}
    return dict(
        rf_ohm=dc.rf_ohm, external_f=fb.external_f if fb else r.inputs.feedback.external_f,
        effective_f=fb.effective_f if fb else None, cin_f=r.cin_f,
        gain_ohm=ac.dc_gain_ohm if ac else None,
        zero_v=dc.zero_v, low_light_v=dc.v_min_v, high_light_v=dc.v_max_v,
        delta_max_v=dc.delta_max_v, margin_v=dc.target_margin_v,
        known_corner_margin_v=dc.worst_target_margin_v,
        worst_margin_v=dc.worst_target_margin_v if known["worst_output"] != UNKNOWN else None,
        bandwidth_hz=ac.bandwidth_hz if ac else None, peaking_db=ac.peaking_db if ac else None,
        pm_deg=ac.phase_margin_deg if ac else None,
        known_rms_v=n.output_rms_v if n else None, noise_complete=bool(n and n.complete),
        snr_db=r.performance.snr_min_db if known["snr"] != UNKNOWN else None,
        dynamic_range_db=r.performance.dynamic_range_db if known["dynamic_range"] != UNKNOWN else None,
        core_verdict=r.verdict, failed=[k for k, status in known.items() if status == "FAIL"],
    )


def _failed(r: TIADesignResult) -> bool:
    return r.verdict == "FAIL" or r.dc.worst_target_margin_v < 0


def _solve(q, pin, amp):
    x = _input(q, pin, amp)
    noise_error = None
    try:
        initial = design_tia(x, alternatives=False)
    except ValueError as exc:
        # 只有移除噪声分析后确实能算的部分才保留。原始错误与失败输入同时交付。
        initial = design_tia(x.model_copy(update={"noise": None}), alternatives=False)
        noise_error = {"reason": str(exc), "inputs": x.model_dump(mode="json")}
    tried = [summarize(initial)]
    selected = initial
    # 按跨阻从大到小，最多试声明的数量。无解时保留最高增益诊断点。
    if (q.rf_ohm is None and _failed(initial)
            and initial.dc.nominal.feasible):
        for resistance in initial.dc.nominal.candidates[1:q.max_trials]:
            trial = design_tia(initial.inputs.model_copy(update={"rf_ohm": resistance}),
                               alternatives=False)
            tried.append(summarize(trial))
            if not _failed(trial):
                selected = trial
                break
    return selected, tried, noise_error


def _pair(q, pin, amp, clarify):
    gaps = pin["gaps"] + amp["gaps"]
    reject = pin["reject"] + amp["reject"]
    row = dict(pin=pin["part"], amp=amp["part"], gaps=gaps, reject=reject,
               model_ok=amp["model_ok"], evidence=UNKNOWN, status=UNKNOWN, stage="evidence",
               inputs=None, result=None, trials=[], checks=[], warnings=[], advice=[])
    if reject:
        row.update(status="FAIL", stage="limits",
                   advice=["更换范围匹配的器件，复核波长、反偏、电源与共模。"])
        return row
    if clarify or not amp["model_ok"] or not pin["response"] or pin.get("blocked"):
        row["stage"] = "clarify" if clarify else "model" if not amp["model_ok"] else "spectrum"
        row["advice"] = list(clarify.values()) or ["核对绝对光谱及反馈拓扑，补齐同条件原厂数据。"]
        return row
    r, trials, noise_error = _solve(q, pin, amp)
    if noise_error:
        gaps.append(noise_error["reason"])
        row["noise_error"] = noise_error
    metrics = summarize(r)
    gaps.extend(r.dc.missing)
    if r.noise:
        gaps.extend(r.noise.missing)
    if not r.frequency:
        gaps.append("无法计算频响，需同条件 A0、GBW 及完整输入电容")
    if q.snr_min_db is None and not q.rf_min_ohm:
        gaps.append("无最低增益或 SNR，设计目标不唯一")
    if r.verdict == "FAIL":
        reject.extend(metrics["failed"])
    if r.dc.worst_target_margin_v < 0 and "worst_output" not in reject:
        reject.append("已知偏差角点越过输出目标")
    row.update(stage="theory", trials=trials, inputs=r.inputs.model_dump(mode="json"),
               result=metrics, checks=[c.model_dump() for c in r.checks],
               warnings=list(r.warnings), evidence=UNKNOWN if gaps else "PASS",
               status="FAIL" if reject else UNKNOWN if gaps else r.verdict,
               advice=list(dict.fromkeys(c.advice for c in r.checks if c.status != "PASS")),
               noise_sources_v={k: v.rms_v for k, v in r.noise.sources.items()} if r.noise else {},
               feedback=r.feedback.model_dump(mode="json") if r.feedback else None)
    return row


def _rank(row):
    m = row["result"] or {}
    return ({"PASS": 0, "WARNING": 1, UNKNOWN: 2, "FAIL": 3}[row["status"]],
            not m.get("noise_complete"), not bool(m.get("bandwidth_hz")), not bool(m),
            len(row["gaps"]), -(m.get("gain_ohm") or 0), -m.get("margin_v", 0),
            row["pin"], row["amp"])


def select_frontend(request: FrontendRequest | dict, catalog: Catalog) -> dict:
    """查询结果含全量条件、字段证据和选中输入。缺失值用 JSON null 表示。"""
    if isinstance(request, FrontendRequest):
        q = FrontendRequest.model_validate(request.model_dump())
    else:
        q = FrontendRequest.model_validate_json(json.dumps(request, allow_nan=False))
    clarify = q.clarify()
    pins, amps, evidence = {}, {}, {}
    for device in catalog.records:
        is_pin, name = device.is_pin, device.part
        names = q.pins if is_pin else q.amps
        if names and name not in names:
            continue
        data = pins if is_pin else amps
        try:
            evidence[name] = device.export()
            data[name] = (optical if is_pin else amplifier)(q, device)
        except (ArithmeticError, ValueError) as exc:
            data[name] = dict(part=name, reject=[], gaps=[str(exc)], used=[], response=None, model_ok=False)
    absent = (set(q.pins) - pins.keys()) | (set(q.amps) - amps.keys())
    if absent and (not pins or not amps):
        raise ValueError(f"未知、无效或分类错误的订货号 {sorted(absent)}")
    errors = catalog.errors | {name: "未知、无效或分类错误的订货号" for name in sorted(absent)}
    rows = []
    for pin, amp in product(pins.values(), amps.values()):
        try:
            rows.append(_pair(q, pin, amp, clarify))
        except (ArithmeticError, ValueError) as exc:
            rows.append(dict(pin=pin["part"], amp=amp["part"], stage="error", gaps=[str(exc)],
                             reject=[], model_ok=False, evidence=UNKNOWN, status=UNKNOWN, inputs=None,
                             result=None, trials=[], checks=[], warnings=[], advice=["核对计算输入与单位。"]))
    rows.sort(key=_rank)
    counts = dict(pins=len(pins), amps=len(amps), pairs=len(rows), invalid=len(errors),
                  optical=sum(bool(x.get("response")) for x in pins.values()),
                  by_stage=dict(Counter(r["stage"] for r in rows)),
                  by_status=dict(Counter(r["status"] for r in rows)),
                  dc=sum(r["result"] is not None for r in rows),
                  ac=sum(bool((r["result"] or {}).get("bandwidth_hz")) for r in rows),
                  noise_partial=sum(bool(r.get("noise_sources_v")) for r in rows),
                  noise_complete=sum(bool((r["result"] or {}).get("noise_complete")) for r in rows))
    return dict(request=q.model_dump(mode="json"), catalog_version=catalog.version,
                errors=errors, clarify=clarify, evidence=evidence, counts=counts,
                pins=pins, amps=amps, candidates=rows,
                qualified=[[r["pin"], r["amp"]] for r in rows if r["status"] == "PASS"],
                pending=[[r["pin"], r["amp"]] for r in rows if r["status"] in (UNKNOWN, "WARNING")],
                ranking="状态、完整噪声、频响、直流、缺项数、跨阻、输出余量、订货号。待核顺序不代表合格。")
