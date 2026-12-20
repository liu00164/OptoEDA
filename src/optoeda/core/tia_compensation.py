"""F-08、F-10。低阻参考与固定反偏下的输入电容和 Butterworth 初选。"""

from math import fsum, pi, sqrt
from typing import Self

from pydantic import NonNegativeFloat, PositiveFloat, model_validator, validate_call

from .tia_frequency import SmallSignal, analyze_frequency
from .tia_models import SIModel


class InputCapacitance(SIModel):
    """分量模式下须明确各项，未接的支路填 0；总值模式不能混用分量。"""

    ac_ground: bool
    total_f: NonNegativeFloat | None = None
    cpd_f: NonNegativeFloat | None = None
    cdiff_f: NonNegativeFloat | None = None
    ccm_f: NonNegativeFloat | None = None
    opamp_total_f: NonNegativeFloat | None = None
    pcb_f: NonNegativeFloat | None = None
    pad_f: NonNegativeFloat | None = None
    other_f: NonNegativeFloat | None = None

    @model_validator(mode="after")
    def components(self) -> Self:
        if not self.ac_ground:
            raise ValueError("参考端及另一电极需为交流地，否则必须另建双节点模型")
        parts = (self.cpd_f, self.pcb_f, self.pad_f, self.other_f)
        inputs = (self.cdiff_f, self.ccm_f)
        if self.total_f is not None:
            if any(v is not None for v in (*parts, *inputs, self.opamp_total_f)):
                raise ValueError("总电容与分量重复计入")
        elif any(v is None for v in parts):
            raise ValueError("须给出节点总电容或完整分量，忽略项请显式填 0")
        elif self.opamp_total_f is not None:
            if any(v is not None for v in inputs):
                raise ValueError("运放总输入电容与差模或共模分量重复计入")
        elif None in inputs:
            raise ValueError("缺少差模或反相端共模输入电容")
        self.total()
        return self

    def total(self) -> float:
        """返回反相输入端对交流地的电容，不含反馈支路。"""
        try:
            return fsum(v for k, v in self.model_dump().items() if k.endswith("_f") and v is not None)
        except OverflowError as exc:
            raise ValueError("输入电容总和溢出，请核对 F 单位") from exc


class FeedbackNetwork(SIModel):
    """用户提供可实现的外接值清单。0 表示不装外接电容。"""

    parasitic_f: NonNegativeFloat
    external_f: NonNegativeFloat | None = None
    candidates_f: tuple[NonNegativeFloat, ...] = ()


class Estimate(SIModel):
    gbw_required_hz: PositiveFloat | None
    bandwidth_hz: PositiveFloat | None
    butterworth_f: PositiveFloat | None
    cin_limit_f: PositiveFloat | None
    gbw_margin_hz: float | None
    warnings: tuple[str, ...]


@validate_call(config={"strict": True, "allow_inf_nan": False})
def estimate(rf_ohm: PositiveFloat, cin_f: NonNegativeFloat, bandwidth_hz: PositiveFloat | None,
             gbw_hz: PositiveFloat | None) -> Estimate:
    """F-10 平坦响应近似。检查实际带宽仍需代入开环模型和有效反馈电容。"""
    warnings = []
    required = available = cf = limit = margin = None
    try:
        k = 2 * pi * rf_ohm
        if not cin_f:
            warnings.append("Cin 为零，不能套用输入电容主导的近似")
        if bandwidth_hz:
            if cin_f:
                required = k * cin_f * bandwidth_hz ** 2
            if gbw_hz:
                limit = gbw_hz / (k * bandwidth_hz ** 2)
        if gbw_hz and cin_f:
            available = sqrt(gbw_hz / (k * cin_f))
            cf = sqrt(2 * cin_f / (k * gbw_hz))
            if cf > cin_f / 10:
                warnings.append("Cf 超过 Cin 的 10%，忽略反馈电容的近似可能偏差较大")
            if required:
                margin = gbw_hz - required
    except ArithmeticError as exc:
        raise ValueError("GBW 初估超出浮点范围") from exc
    return Estimate(gbw_required_hz=required, bandwidth_hz=available, butterworth_f=cf,
                    cin_limit_f=limit, gbw_margin_hz=margin, warnings=tuple(warnings))


class Trial(SIModel):
    effective_f: NonNegativeFloat
    bandwidth_hz: PositiveFloat
    phase_margin_deg: float | None
    peaking_db: NonNegativeFloat
    stable: bool
    meets_targets: bool | None


class FeedbackResult(SIModel):
    external_f: NonNegativeFloat
    effective_f: NonNegativeFloat
    parasitic_f: NonNegativeFloat
    analytic: Trial | None
    trials: tuple[Trial, ...]
    feasible_external_f: tuple[float, ...]
    effective_range_f: tuple[float, float] | None
    warnings: tuple[str, ...]


@validate_call(config={"strict": True, "allow_inf_nan": False})
def select_feedback(model: SmallSignal, network: FeedbackNetwork, *,
                    bandwidth_hz: PositiveFloat | None, phase_margin_deg: NonNegativeFloat | None,
                    peaking_db: NonNegativeFloat | None) -> FeedbackResult:
    """替换 model.cf_f。逐一求解可装配候选，固定外接值优先，冲突时保留诊断点。"""
    cf = estimate(model.rf_ohm, model.cin_f, bandwidth_hz, model.gbw_hz).butterworth_f
    warnings = []
    targets = None not in (bandwidth_hz, phase_margin_deg, peaking_db)

    def evaluate(total: float) -> Trial:
        m = SmallSignal(**(model.model_dump() | {"cf_f": total}))
        r = analyze_frequency(m, include_curve=False)
        ok = None
        if targets:
            ok = (r.stable and r.phase_margin_deg is not None
                  and r.phase_margin_deg >= phase_margin_deg
                  and r.bandwidth_hz >= bandwidth_hz and r.peaking_db <= peaking_db)
        return Trial(effective_f=total, bandwidth_hz=r.bandwidth_hz, peaking_db=r.peaking_db,
                     stable=r.stable, phase_margin_deg=r.phase_margin_deg, meets_targets=ok)

    parasitic = network.parasitic_f
    def attempt(total: float) -> Trial | None:
        try:
            return evaluate(total)
        except ValueError as error:
            warnings.append(f"未采用有效电容 {total:g} F，{error}")
            return None

    analytic = attempt(cf) if cf is not None else None
    if cf is not None and cf < parasitic:
        warnings.append("解析 Cf 低于反馈寄生，先检查不装电容的响应及寄生不确定度")
    candidates = set(network.candidates_f)
    if network.external_f is not None:
        candidates.add(network.external_f)
    if not candidates:
        warnings.append("未给外接候选，仅分析不装电容的寄生工作点")
    candidates.add(0.0)
    trials = {ext: trial for ext in sorted(candidates)
              if (trial := attempt(ext + parasitic)) is not None}
    if not trials or (network.external_f is not None and network.external_f not in trials):
        raise ValueError("指定补偿或全部候选无法计算。" + "。".join(warnings))
    passed = tuple(ext for ext, r in trials.items() if r.meets_targets)
    if not targets:
        warnings.append("缺少带宽、峰化或 PM 目标，不能判定补偿范围")
    elif not passed:
        warnings.append("已查候选均不能同时满足频响与稳定性要求，保留诊断点")
    selected = network.external_f
    if selected is None:
        # 可行集合中优先靠近 Butterworth 估值，若无估值选最小外接值。
        stable = tuple(ext for ext, r in trials.items() if r.stable)
        selected = min(passed or stable or tuple(trials),
                       key=lambda ext: abs(ext + parasitic - (cf or 0)))
    return FeedbackResult(
        external_f=selected, effective_f=selected + parasitic, parasitic_f=parasitic,
        analytic=analytic, trials=tuple(trials.values()), feasible_external_f=passed,
        effective_range_f=(passed[0] + parasitic, passed[-1] + parasitic) if passed else None,
        warnings=tuple(warnings),
    )
