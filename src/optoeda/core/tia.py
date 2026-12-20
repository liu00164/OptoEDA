"""阶段 2 单次调用入口。只依赖本地确定性物理计算。"""

import json
from typing import Literal

from .tia_compensation import Estimate, FeedbackResult, estimate, select_feedback
from .tia_constraints import ConstraintCheckResult, TIADesignInput, check_design
from .tia_dc import DCResult, design_dc
from .tia_frequency import FrequencyResponseResult, SmallSignal, analyze_frequency
from .tia_models import SIModel
from .tia_noise import NoiseAnalysisResult, analyze_noise
from .tia_performance import PerformanceResult, analyze_performance


class Alternative(SIModel):
    """一次真实复算的指标，可与原设计逐项对照。"""

    change: str
    inputs: TIADesignInput
    gain_ohm: float | None
    effective_f: float | None
    bandwidth_hz: float | None
    peaking_db: float | None
    phase_margin_deg: float | None
    output_rms_v: float | None
    snr_db: float | None
    dynamic_range_db: float | None
    failed: tuple[str, ...]
    verdict: str


class TIADesignResult(SIModel):
    inputs: TIADesignInput
    dc: DCResult
    cin_f: float | None
    estimate: Estimate | None
    feedback: FeedbackResult | None
    model: SmallSignal | None
    frequency: FrequencyResponseResult | None
    noise: NoiseAnalysisResult | None
    performance: PerformanceResult | None
    checks: tuple[ConstraintCheckResult, ...]
    verdict: Literal["PASS", "FAIL", "INSUFFICIENT_DATA", "WARNING"]
    warnings: tuple[str, ...]
    alternatives: tuple[Alternative, ...] = ()


def _solve(x: TIADesignInput) -> TIADesignResult:
    dc = design_dc(x)
    amp = x.opamp
    cin = x.capacitance.total() if x.capacitance else None
    est = fb = model = ac = noise = perf = None
    warnings = ["仅为给定线性模型计算，频响与噪声按标称参数；未核实真实器件或负载极点。"]
    if dc.missing:
        warnings.extend(dc.assumptions)
    if cin is not None:
        est = estimate(dc.rf_ohm, cin, x.bandwidth_hz, amp.gbw_hz)
        warnings.extend(est.warnings)
    if cin is not None and amp.gbw_hz and amp.a0 and x.feedback:
        base = SmallSignal(rf_ohm=dc.rf_ohm, cin_f=cin, cf_f=x.feedback.parasitic_f,
                           a0=amp.a0, gbw_hz=amp.gbw_hz, shunt_ohm=x.shunt_ohm,
                           extra_poles_hz=amp.extra_poles_hz)
        fb = select_feedback(base, x.feedback, bandwidth_hz=x.bandwidth_hz,
                             phase_margin_deg=x.phase_margin_deg, peaking_db=x.peaking_db)
        model = base.model_copy(update={"cf_f": fb.effective_f})
        ac = analyze_frequency(model)
        warnings.extend((*fb.warnings, *ac.warnings))
        if x.noise and ac.stable:
            lo, hi = x.power.watts()
            noise = analyze_noise(model, x.noise, responsivity_a_per_w=x.responsivity_a_per_w,
                                  power_w=lo, dark_current_a=x.dark_current_a,
                                  cdiff_f=x.capacitance.cdiff_f)
            baseline = None if {"bias_a", "offset_v", "dark_current_a"}.intersection(dc.missing) else dc.zero_v
            perf = analyze_performance(noise, power_min_w=lo, power_max_w=hi, zero_v=baseline,
                                       direction=x.direction, output_v=amp.output_v,
                                       detection_snr=x.detection_snr)
            warnings.extend(perf.warnings)
    checks = check_design(x, dc, est, fb, ac, noise, perf)
    states = {c.status for c in checks}
    verdict = next(s for s in ("FAIL", "INSUFFICIENT_DATA", "WARNING", "PASS") if s in states)
    return TIADesignResult(
        inputs=x, dc=dc, cin_f=cin, estimate=est, feedback=fb, model=model, frequency=ac,
        noise=noise, performance=perf, checks=checks, warnings=tuple(warnings), verdict=verdict,
    )


def _compare(r: TIADesignResult) -> tuple[Alternative, ...]:
    """局部离散试算。新运放或电容条件均为假设，不能据此声称市场有对应器件。"""
    options = []
    x, dc = r.inputs, r.dc
    data = x.model_dump()

    def trial(label: str, **changes) -> None:
        values = data | changes
        if x.feedback and "feedback" not in changes:
            values["feedback"] = data["feedback"] | {"external_f": None}
        try:
            item = _solve(TIADesignInput.model_validate(values))
        except (ArithmeticError, ValueError):
            # 只列出能完成计算的备选，原设计的校验错误不在此处处理。
            return
        ac, perf = item.frequency, item.performance
        options.append(Alternative(
            change=label, inputs=item.inputs, gain_ohm=ac.dc_gain_ohm if ac else None,
            effective_f=item.feedback.effective_f if item.feedback else None,
            bandwidth_hz=ac.bandwidth_hz if ac else None, peaking_db=ac.peaking_db if ac else None,
            phase_margin_deg=ac.phase_margin_deg if ac else None,
            output_rms_v=item.noise.output_rms_v if item.noise else None,
            snr_db=perf.snr_min_db if perf else None,
            dynamic_range_db=perf.dynamic_range_db if perf else None,
            failed=tuple(c.name for c in item.checks if c.status == "FAIL"), verdict=item.verdict,
        ))

    if r.feedback and x.feedback.external_f is not None:
        trial("解除外接电容固定值，重新筛选")
    smaller = next((v for v in dc.worst.candidates if v < dc.rf_ohm), None)
    if smaller:
        trial("降低反馈阻值并重选补偿", rf_ohm=smaller)
    if x.opamp.gbw_hz:
        trial("假设 GBW 加倍并重选补偿", opamp=data["opamp"] | {"gbw_hz": 2 * x.opamp.gbw_hz})
    cap = x.capacitance
    if cap and r.cin_f:
        key = "total_f" if cap.total_f else "pcb_f" if cap.pcb_f else "cpd_f"
        if getattr(cap, key):
            trial(f"假设 {key} 减半并重选补偿",
                  capacitance=data["capacitance"] | {key: getattr(cap, key) / 2})
    if x.noise:
        for key in ("en_v_sqrt_hz", "in_a_sqrt_hz"):
            if getattr(x.noise, key):
                trial(f"假设 {key} 减半并重选补偿",
                      noise=data["noise"] | {key: getattr(x.noise, key) / 2})
    return tuple(options)


def design_tia(request: TIADesignInput | dict, *, alternatives: bool = True) -> TIADesignResult:
    """单次设计。失败时保留违反的约束及局部复算；结构或数值无效则抛 ValueError。"""
    try:
        if isinstance(request, TIADesignInput):
            x = TIADesignInput.model_validate(request.model_dump())
        else:
            x = TIADesignInput.model_validate_json(json.dumps(request, allow_nan=False))
        result = _solve(x)
        if alternatives and result.verdict in ("FAIL", "WARNING"):
            return result.model_copy(update={"alternatives": _compare(result)})
        return result
    except ArithmeticError as exc:
        raise ValueError("TIA 计算超出浮点范围，请检查单位和数量级") from exc
