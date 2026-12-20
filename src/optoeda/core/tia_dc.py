"""F-06、F-07。用线性不等式筛选标称值，独立误差逐顶点检查。"""

from decimal import Decimal
from itertools import product
from math import floor, isfinite, log10
from typing import Literal, NamedTuple

from pydantic import NonNegativeFloat, PositiveFloat, validate_call

from .photodiode import photocurrent
from .tia_models import DCDesignInput, SIModel

# Vishay Dale 31001 第一页。首数统一放大到三位整数。
_E24 = (100, 110, 120, 130, 150, 160, 180, 200, 220, 240, 270, 300,
        330, 360, 390, 430, 470, 510, 560, 620, 680, 750, 820, 910)
_E96 = (
    100, 102, 105, 107, 110, 113, 115, 118, 121, 124, 127, 130, 133, 137, 140, 143,
    147, 150, 154, 158, 162, 165, 169, 174, 178, 182, 187, 191, 196, 200, 205, 210,
    215, 221, 226, 232, 237, 243, 249, 255, 261, 267, 274, 280, 287, 294, 301, 309,
    316, 324, 332, 340, 348, 357, 365, 374, 383, 392, 402, 412, 422, 432, 442, 453,
    464, 475, 487, 499, 511, 523, 536, 549, 562, 576, 590, 604, 619, 634, 649, 665,
    681, 698, 715, 732, 750, 768, 787, 806, 825, 845, 866, 887, 909, 931, 953, 976,
)


@validate_call(config={"strict": True, "allow_inf_nan": False})
def standard_resistors(low: NonNegativeFloat, high: PositiveFloat,
                       series: Literal["E24", "E96"]) -> tuple[float, ...]:
    """输出闭区间内降序候选。下界为 0 时只取上界附近两个十进制区间。"""
    if high < low:
        raise ValueError("阻值区间颠倒")
    top = floor(log10(high))
    bottom = floor(log10(low)) if low else top - 1
    values = _E24 if series == "E24" else _E96
    return tuple(r for k in range(top, bottom - 1, -1) for n in reversed(values)
                 if low <= (r := float(f"{n}e{k-2}")) <= high and r > 0)


class ResistanceRange(SIModel):
    minimum: float
    maximum: float | None
    feasible: bool
    candidates: tuple[float, ...]


class DCResult(SIModel):
    ideal_rf_ohm: float | None
    nominal: ResistanceRange
    worst: ResistanceRange
    rf_ohm: PositiveFloat
    i_min_a: float
    i_max_a: float
    zero_v: float | None
    v_min_v: float | None
    v_max_v: float | None
    delta_min_v: float
    delta_max_v: float
    span_v: float
    target_margin_v: float
    worst_target_margin_v: float
    worst_output_v: tuple[float, float] | None
    saturation_margin_v: float | None
    supply_margin_v: float | None
    common_mode_margin_v: float | None
    worst_saturation_margin_v: float | None
    worst_common_mode_margin_v: float | None
    worst_supply_margin_v: float | None
    missing: tuple[str, ...]
    assumptions: tuple[str, ...]


class _Point(NamedTuple):
    factor: float
    s: float
    dark: float
    bias: float
    offset: float
    ref: float


def _corners(x: DCDesignInput, nominal: _Point) -> list[_Point]:
    t = x.tolerance
    deviations = (t.rf, nominal.s * (t.responsivity or 0), t.dark_a,
                  t.bias_a, t.offset_v, t.reference_v)
    axes = [(v - e, v + e) if e else (v,) for v, e in zip(nominal, deviations, strict=True)]
    axes[2] = tuple(max(0, i) for i in axes[2])
    return [_Point(*p) for p in product(*axes)]


def _finite(value: float) -> float:
    if not isfinite(value):
        raise ValueError("直流计算超出浮点数范围，请核对 SI 单位")
    return value


def _current(power: float, response: float) -> float:
    """按阶段 1 校验，在十进制标称值恰好触及 E 系列边界时消除乘法舍入。"""
    value = photocurrent(power, response)
    rounded = float(Decimal(str(power)) * Decimal(str(response)))
    return rounded if abs(rounded - value) <= 5e-16 * value else value


def design_dc(x: DCDesignInput) -> DCResult:
    """同一角点计算零光、低光、高光。缺失直流项时明确降级为理想估算。"""
    amp, t = x.opamp, x.tolerance
    p1, p2 = x.power.watts()
    a = _finite(1 / amp.a0) if amp.a0 else 0.0
    gs = _finite(1 / x.shunt_ohm) if x.shunt_ohm else 0.0
    d = 1 if x.direction == "in" else -1
    ref = x.reference_v or 0.0
    absolute = x.reference_v is not None and x.direction is not None
    point = _Point(1, x.responsivity_a_per_w, x.dark_current_a or 0, amp.bias_a or 0,
                   amp.offset_v or 0, ref)
    corners = _corners(x, point)
    span = float(Decimal(str(p2)) - Decimal(str(p1)))
    dp = span if x.target == "span" else p2
    imax = _current(p2, point.s)
    imin = _current(p1, point.s)
    ideal = None
    if x.target == "absolute":
        if imax:
            r = (ref - x.target_v) / (d * imax)
            ideal = r if r > 0 else None
    elif dp:
        ideal = float(Decimal(str(x.target_v)) / Decimal(str(_current(dp, point.s))))

    def numerator(c: _Point, power: float) -> tuple[float, float]:
        e = c.ref + c.offset
        current = d * (_current(power, c.s) + c.dark) - c.bias
        return e, _finite(c.factor * (gs * (e - ref) - current))

    def bounds(points: list[_Point]) -> ResistanceRange:
        lo, hi = x.rf_min_ohm, x.rf_max_ohm
        possible = True

        def restrict(m: float, b: float) -> None:
            # 始终化为 m R <= b，包括净电流为零的常数条件。
            nonlocal lo, hi, possible
            _finite(m)
            _finite(b)
            if m:
                bound = _finite(float(Decimal(str(b)) / Decimal(str(m))))
                if m > 0:
                    hi = bound if hi is None else min(hi, bound)
                else:
                    lo = max(lo, bound)
            elif b < 0:
                possible = False

        for c in points:
            slope = c.factor * a * gs
            if x.target != "absolute":
                restrict(c.factor * _current(dp, c.s) - x.target_v * slope,
                         x.target_v * (1 + a))
            if absolute:
                for power in (0, p1, p2):
                    e, k = numerator(c, power)
                    for limits in (amp.output_v, x.supply_v):
                        if limits:
                            low, high = limits
                            restrict(low * slope - k, e - low * (1 + a))
                            restrict(k - high * slope, high * (1 + a) - e)
                    if power == p2 and x.target == "absolute":
                        sign = 1 if x.absolute_limit == "max" else -1
                        restrict(sign * (k - x.target_v * slope),
                                 sign * (x.target_v * (1 + a) - e))
        ok = possible and (hi is None or hi >= lo and hi > 0)
        candidates = standard_resistors(lo, hi, x.series) if ok and hi is not None else ()
        return ResistanceRange(minimum=lo, maximum=hi, feasible=ok, candidates=candidates)

    nominal, worst = bounds([point]), bounds(corners)
    rf = x.rf_ohm
    if rf is None:
        if nominal.candidates:
            rf = nominal.candidates[0]
        elif nominal.feasible and nominal.maximum is None and nominal.minimum > 0:
            rf = standard_resistors(nominal.minimum, 10 * nominal.minimum, x.series)[-1]
        elif ideal:
            rf = standard_resistors(0, ideal, x.series)[0]  # 保留冲突的诊断工作点
        else:
            raise ValueError("无法从目标确定正电阻，请提供 rf_ohm 或可行的输出目标")

    def evaluate(c: _Point):
        actual = _finite(rf * c.factor)
        den = _finite(1 + a * (1 + actual * gs))
        gain = actual / den
        if gain <= 0:
            raise ValueError("直流增益下溢")
        changes = tuple(float(Decimal(str(gain)) * Decimal(str(_current(p, c.s))))
                        for p in (p1, p2, span))
        if any(p and not v for p, v in zip((p1, p2, span), changes, strict=True)):
            raise ValueError("直流信号下溢")
        e, k = numerator(c, 0)
        zero = _finite((e + rf * k) / den)
        out = (zero, zero - d * changes[0], zero - d * changes[1])
        inputs = (c.ref, *(e - a * v for v in out))

        def margin(limits, values):
            if absolute and limits:
                return min(min(values) - limits[0], limits[1] - max(values))
            return None

        if x.target == "absolute":
            target = (out[2] - x.target_v) * (1 if x.absolute_limit == "min" else -1)
        else:
            target = x.target_v - changes[2 if x.target == "span" else 1]
        return (out, changes, target, margin(amp.output_v, out),
                margin(amp.common_mode_v, inputs), margin(x.supply_v, out + (c.ref,)))

    out, delta, target, swing, cm, supply = evaluate(point)
    rows = [evaluate(c) for c in corners]
    extrema = [v for row in rows for v in row[0]]
    missing = [key for key, value in {
        "a0": amp.a0, "bias_a": amp.bias_a, "offset_v": amp.offset_v,
        "dark_current_a": x.dark_current_a, "direction": x.direction,
        "reference_v": x.reference_v, "supply_v": x.supply_v,
        "output_v": amp.output_v, "common_mode_v": amp.common_mode_v,
    }.items() if value is None]
    missing.extend(f"tolerance.{n}" for n, v in t.model_dump().items() if v is None)
    return DCResult(
        ideal_rf_ohm=ideal, nominal=nominal, worst=worst, rf_ohm=rf, i_min_a=imin, i_max_a=imax,
        zero_v=out[0] if absolute else None, v_min_v=out[1] if absolute else None,
        v_max_v=out[2] if absolute else None, delta_min_v=delta[0], delta_max_v=delta[1],
        span_v=delta[2], target_margin_v=target, worst_target_margin_v=min(r[2] for r in rows),
        worst_output_v=(min(extrema), max(extrema)) if absolute else None,
        saturation_margin_v=swing, common_mode_margin_v=cm, supply_margin_v=supply,
        worst_saturation_margin_v=min(r[3] for r in rows) if swing is not None else None,
        worst_common_mode_margin_v=min(r[4] for r in rows) if cm is not None else None,
        worst_supply_margin_v=min(r[5] for r in rows) if supply is not None else None,
        missing=tuple(missing), assumptions=(
            "未给 A0 时仅作理想直流估算，未给暗流、偏流或失调时忽略相应项。",
            "未列误差保持标称，worst 仅涵盖已知独立偏差；未给并联电阻采用开路模型。",
            "自动取标称可行上限内最大标准值；若无解，保留理想候选诊断，须检查 feasible。",
        ),
    )
