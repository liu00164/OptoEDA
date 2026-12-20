"""F-07、F-14。候选运放预算和统一约束判定，所有量保持 SI。"""

from math import pi, sqrt
from typing import Literal

from pydantic import Field, NonNegativeFloat, PositiveFloat

from .tia_compensation import Estimate, FeedbackNetwork, FeedbackResult, InputCapacitance
from .tia_dc import DCResult
from .tia_frequency import FrequencyResponseResult
from .tia_models import DCDesignInput, SIModel
from .tia_noise import NoiseAnalysisResult, NoiseParameters
from .tia_performance import PerformanceResult


class TIADesignInput(DCDesignInput):
    """噪声密度随测量条件存放在 noise 中；预算为各自允许的输出误差。"""

    capacitance: InputCapacitance | None = None
    feedback: FeedbackNetwork | None = None
    bandwidth_hz: PositiveFloat | None = None
    phase_margin_deg: float | None = Field(default=None, ge=0, le=180)
    peaking_db: NonNegativeFloat | None = None
    noise: NoiseParameters | None = None
    detection_snr: PositiveFloat | None = None
    snr_min_db: float | None = None
    dynamic_range_db: NonNegativeFloat | None = None
    bias_budget_v: NonNegativeFloat | None = None
    offset_budget_v: NonNegativeFloat | None = None
    load_ohm: PositiveFloat | None = None
    load_f: NonNegativeFloat | None = None


Status = Literal["PASS", "FAIL", "INSUFFICIENT_DATA", "WARNING"]


class ConstraintCheckResult(SIModel):
    """正余量表示满足，近似初筛不能替代精确模型。"""

    name: str
    target: float | None
    actual: float | None
    unit: str
    margin: float | None
    status: Status
    basis: str
    reason: str
    advice: str


def check_design(
    x: TIADesignInput, dc: DCResult, est: Estimate | None, fb: FeedbackResult | None,
    ac: FrequencyResponseResult | None, noise: NoiseAnalysisResult | None,
    perf: PerformanceResult | None,
) -> tuple[ConstraintCheckResult, ...]:
    """生成可复核的目标、实值、有符号余量和处置建议。"""
    rows = []
    amp = x.opamp
    rf = dc.rf_ohm
    p1, p2 = x.power.watts()
    exact_dc = not {"a0", "bias_a", "offset_v", "dark_current_a"}.intersection(dc.missing)
    dc_errors = [k for k in dc.missing if k.startswith("tolerance.")]
    full = noise is not None and noise.complete
    in_range = (exact_dc and dc.saturation_margin_v is not None and dc.saturation_margin_v >= 0
                and dc.common_mode_margin_v is not None and dc.common_mode_margin_v >= 0)

    def add(name: str, target: float | None, actual: float | None, unit: str, basis: str,
            advice: str, *, upper=False, known=True, screen=False, reason="") -> None:
        margin = None
        if target is not None and actual is not None:
            margin = (target - actual) if upper else (actual - target)
        if margin is None or not known:
            status = "INSUFFICIENT_DATA"
            reason = reason or "缺少指标、候选参数或有效线性工作点"
        elif margin < 0:
            status = "WARNING" if screen else "FAIL"
            reason = reason or ("超过近似预算，需复核" if screen else "超出指定约束")
        else:
            status = "PASS"
            reason = ""
        rows.append(ConstraintCheckResult(
            name=name, target=target, actual=actual, unit=unit, margin=margin, status=status,
            basis=basis + ("，要求实际值 ≤ 目标" if upper else "，要求实际值 ≥ 目标"),
            reason=reason, advice=advice,
        ))

    add("power", 0, p2 - p1, "W", "F-01 非负功率区间宽度", "检查有效面功率和单位。")
    add("rf", 1, int(dc.nominal.feasible and rf >= dc.nominal.minimum and
                    (dc.nominal.maximum is None or rf <= dc.nominal.maximum)), "bool",
        "F-06 电阻位于约束交集", "核对负载摆幅和输出基准，改选区间内标称值。")
    delta = {"baseline": dc.delta_max_v, "span": dc.span_v, "absolute": dc.v_max_v}[x.target]
    add("output", x.target_v, delta, "V", f"F-06 {x.target}，缺参时为理想估算",
        "调整 Rf，减小可释放输出余量，但会降低信号增益。", upper=x.absolute_limit != "min",
        known=exact_dc or x.target != "absolute")
    known_delta = (not dc_errors and exact_dc) if x.target == "absolute" else (
        x.tolerance.rf is not None and x.tolerance.responsivity is not None)
    add("worst_output", 0, dc.worst_target_margin_v, "V", "F-07 同角点目标余量",
        "补齐偏差，改选 worst.candidates 中的标称值。", known=known_delta)
    for name, val, worst, advice in (
        ("saturation", dc.saturation_margin_v, dc.worst_saturation_margin_v,
         "按实际负载复核摆幅；减小 Rf 或沿反方向移动基线。"),
        ("common_mode", dc.common_mode_margin_v, dc.worst_common_mode_margin_v,
         "移动参考电压并复核反偏、输出余量和输入电容。"),
        ("supply", dc.supply_margin_v, dc.worst_supply_margin_v,
         "核对参考和电源轨，调整基线并重算全量程。"),
    ):
        add(name, 0, val, "V", "F-06 零光及端点余量", advice, known=exact_dc)
        add("worst_" + name, 0, worst, "V", "F-07 独立误差顶点", advice,
            known=not dc_errors and exact_dc)
    g = 1 + (rf / x.shunt_ohm if x.shunt_ohm else 0)
    den = 1 + g / amp.a0 if amp.a0 else None
    for name, unit, budget, factor, value in (
        ("bias", "A", x.bias_budget_v, rf, amp.bias_a),
        ("offset", "V", x.offset_budget_v, g, amp.offset_v),
    ):
        bound = budget * den / factor if budget is not None and den else None
        add(name, bound, abs(value) if value is not None else None, unit, "F-07 分项误差预算",
            "核对误差分配，选择低偏流或低失调输入级并复核噪声。", upper=True)
    sr = pi * x.bandwidth_hz * dc.span_v if x.bandwidth_hz else None
    add("slew", sr, amp.slew_v_s, "V/s", "F-07 全摆幅正弦初筛",
        "提高压摆率或减小大信号幅度，同时复核带宽。")
    drive = static_drive = None
    if x.load_ohm and exact_dc and dc.zero_v is not None:
        outputs = [dc.zero_v, dc.v_min_v, dc.v_max_v]
        summing = [x.reference_v + amp.offset_v - v / amp.a0 for v in outputs]
        load = max(abs(v) for v in outputs) / x.load_ohm
        feedback = max(abs(v - n) for v, n in zip(outputs, summing, strict=True)) / rf
        # 目标正弦下 |d(vout-v-)/dt| = |1+1/A(jω)| SR。
        static_drive = max(abs(v / x.load_ohm + (v - n) / rf)
                           for v, n in zip(outputs, summing, strict=True))
        if amp.gbw_hz and sr is not None and x.load_f is not None and fb:
            inverse = complex(1 / amp.a0, x.bandwidth_hz / amp.gbw_hz)
            for pole in amp.extra_poles_hz:
                inverse *= 1 + 1j * x.bandwidth_hz / pole
            drive = load + feedback + sr * (x.load_f + abs(1 + inverse) * fb.effective_f)
    add("drive", static_drive, amp.drive_a, "A", "F-07 直流输出电流绝对值最大值",
        "提高负载电阻或加缓冲，另核容性负载引起的附加极点。")
    add("ac_drive", drive, amp.drive_a, "A", "F-07 对地负载和反馈支路峰值保守预算",
        "分支峰值未必同时发生，复核相位及负载下输出摆幅。", screen=True)
    adjust = "降低 Rf 或 Cin、增大 GBW、重选 Cf。比较复算后的增益、带宽、噪声和 PM。"
    add("gbw", est.gbw_required_hz if est else None, amp.gbw_hz, "Hz", "F-10 平坦响应初筛",
        adjust, screen=True)
    add("cin", est.cin_limit_f if est else None, x.capacitance.total() if x.capacitance else None,
        "F", "F-10 平坦响应输入电容预算", adjust, upper=True, screen=True)
    add("compensation", 1, int(fb.external_f in fb.feasible_external_f) if fb else None,
        "bool", "F-10 固定或选中值同时符合三个频域目标且稳定",
        "核对寄生，按合格候选重选外接值；过大损失带宽，过小增加峰化。",
        known=bool(fb and ac and ac.phase_margin_deg is not None and fb.trials[0].meets_targets is not None))
    add("stable", 1, int(ac.stable) if ac else None, "bool", "F-11 闭环极点全部位于左半面",
        "调整 Cf，检查附加极点，失稳时停止使用稳态噪声。")
    for name, unit, target, key in (
        ("bandwidth", "Hz", x.bandwidth_hz, "bandwidth_hz"),
        ("phase_margin", "°", x.phase_margin_deg, "phase_margin_deg"),
        ("peaking", "dB", x.peaking_db, "peaking_db"),
    ):
        add(name, target, getattr(ac, key, None), unit, "F-11 线性模型", adjust,
            upper=name == "peaking", known=bool(ac and (ac.stable or name == "phase_margin")))
    add("noise", 1, int(full) if noise else None, "bool", "F-12 分源完整和积分收敛",
        "补充温度、频带、白谱、拐点及参考源数据。", known=full,
        reason="、".join(noise.missing) if noise else "缺少噪声输入或稳定模型")
    snr = perf.snr_min_db if perf else None
    # 零光的幅比为零，不能把 -∞ 放入 JSON。
    if perf and perf.snr_min == 0:
        add("snr", 10 ** (x.snr_min_db / 20) if x.snr_min_db is not None else None,
            0, "V/V", "F-13 零光信号", "将最小信号与零光基线分开。", known=full and in_range)
    else:
        add("snr", x.snr_min_db, snr, "dB", "F-13 最低光功率相对零光",
            noise.advice if noise else "补齐噪声数据。", known=full and in_range)
    add("dynamic_range", x.dynamic_range_db, perf.dynamic_range_db if perf else None,
        "dB", "F-13 光功率比，仅按摆幅", "降低噪声或扩大线性摆幅，重新核对灵敏度。",
        known=full and in_range)
    for name, key, density, unit, weight in (
        ("en", "voltage", "en_v_sqrt_hz", "V/√Hz", "voltage_weight_hz"),
        ("in", "inverting", "in_a_sqrt_hz", "A/√Hz", "current_weight_ohm2_hz"),
    ):
        bound = None
        if full and x.snr_min_db is not None:
            allowed = dc.delta_min_v * 10 ** (-x.snr_min_db / 20)
            rest = sum(s.rms_v ** 2 for k, s in noise.sources.items() if k != key)
            if allowed ** 2 < rest:
                add(name, 0, allowed ** 2 - rest, "V²", "F-14 扣除其他贡献后的允许方差",
                    "即使此源为零仍超预算，需联合降低其他噪声或缩小积分带宽。",
                    reason="其他贡献已超总预算，无单项可用上限")
                continue
            bound = sqrt((allowed ** 2 - rest) / getattr(noise, weight))
        add(name, bound, getattr(x.noise, density, None), unit, "F-14 其他贡献及拐点保持不变",
            "降低此项白谱并复查其他源；其他项已超预算时须联合调整。", upper=True)
    missing = list(dc.missing)
    missing.extend(k for k in ("bandwidth_hz", "phase_margin_deg", "peaking_db", "load_ohm",
                               "load_f", "detection_snr", "snr_min_db", "dynamic_range_db",
                               "capacitance", "feedback", "noise", "bias_budget_v", "offset_budget_v")
                   if getattr(x, k) is None)
    missing.extend(k for k in ("gbw_hz", "drive_a", "slew_v_s") if getattr(amp, k) is None)
    if noise:
        missing.extend(noise.missing)
    add("data", 0, len(missing), "项", "缺失项目数", "按 reason 中的字段补齐后复算。",
        known=not missing, upper=True, reason="、".join(missing))
    return tuple(rows)
