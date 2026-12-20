"""F-09、F-11。电流流入反相端为正，频率用 Hz，极点用 rad/s。"""

from dataclasses import dataclass
from math import atan, copysign, degrees, isfinite, log10, pi, sqrt

import numpy as np
from numpy.polynomial import polynomial as poly
from numpy.typing import ArrayLike, NDArray
from pydantic import BaseModel, ConfigDict, NonNegativeFloat, PositiveFloat
from scipy.optimize import brentq


class _SI(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, frozen=True, extra="forbid")


class SmallSignal(_SI):
    """低阻参考。Cf 含寄生，Rsh 为工作点微分电阻，None 表示显式开路模型。

    GBW 为 A0 与主极点频率之积，增加极点时也不改这个定义。
    """

    rf_ohm: PositiveFloat
    cin_f: NonNegativeFloat
    cf_f: NonNegativeFloat
    a0: PositiveFloat
    gbw_hz: PositiveFloat
    shunt_ohm: PositiveFloat | None = None
    extra_poles_hz: tuple[PositiveFloat, ...] = ()


@dataclass(frozen=True)
class Transfer:
    """供积分和复算使用的复数相量。开路的 Zin 以掩码表示，导纳 Yi 为零。"""

    zt: NDArray[np.complex128]
    en: NDArray[np.complex128]
    a: NDArray[np.complex128]
    ng: NDArray[np.complex128]
    loop: NDArray[np.complex128]
    zf: NDArray[np.complex128]
    beta: NDArray[np.complex128]
    zin: np.ma.MaskedArray
    yi: NDArray[np.complex128]


class FrequencyCurve(_SI):
    """正频率采样。跨阻用幅值，反相相位从 −180° 连续延伸。"""

    frequency_hz: tuple[float, ...]
    zt_ohm: tuple[float, ...]
    phase_deg: tuple[float, ...]
    open_loop_db: tuple[float, ...]
    noise_gain_db: tuple[float, ...]
    loop_db: tuple[float, ...]
    loop_phase_deg: tuple[float, ...]


class FrequencyResponseResult(_SI):
    """首个下降半功率交点定义带宽。多交越时列出全部裕量，摘要取最小值。"""

    dc_gain_ohm: PositiveFloat
    bandwidth_hz: PositiveFloat
    bandwidth_crossings_hz: tuple[float, ...]
    peaking_db: NonNegativeFloat
    peak_hz: NonNegativeFloat
    unity_gain_hz: PositiveFloat | None
    noise_zero_hz: PositiveFloat | None
    noise_pole_hz: PositiveFloat | None
    crossover_hz: PositiveFloat | None
    phase_margin_deg: float | None
    crossovers_hz: tuple[float, ...]
    phase_margins_deg: tuple[float, ...]
    gain_margin_db: float | None
    phase_crossings_hz: tuple[float, ...]
    gain_margins_db: tuple[float, ...]
    poles_rad_s: tuple[tuple[float, float], ...]
    stable: bool
    warnings: tuple[str, ...]
    curve: FrequencyCurve | None


_RANGE_ERROR = "频响计算超出浮点数范围或遇到奇点，请核对 SI 单位、极点与反馈参数"


def transfer(model: SmallSignal, frequencies_hz: ArrayLike) -> Transfer:
    """在指定非负频点直接解节点方程。en 为运放内部差分电压到输出的增益。"""
    freq = np.asarray(frequencies_hz)
    if isinstance(frequencies_hz, (list, tuple)) and any(
        isinstance(x, (bool, np.bool_)) for x in frequencies_hz
    ):
        raise ValueError("频率不能含布尔值")
    if (freq.dtype.kind not in "iuf" or freq.ndim > 1 or not freq.size
            or not np.isfinite(freq).all() or np.any(freq < 0)):
        raise ValueError("频率必须是非负有限的 Hz 数值或一维数组")
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            f = np.atleast_1d(freq).astype(float)
            s = 2j * pi * f
            gs = 0 if model.shunt_ohm is None else 1 / model.shunt_ohm
            yi = gs + s * model.cin_f
            yf = 1 / model.rf_ohm + s * model.cf_f
            a = model.a0 / (1 + 1j * f * (model.a0 / model.gbw_hz))
            for pole in model.extra_poles_hz:
                a /= 1 + 1j * f / pole
            ng = (yi + yf) / yf
            zt = -a / (yi + (1 + a) * yf)
            en = -zt * (yi + yf)
            zin = np.ma.array(np.divide(1, yi, where=yi != 0, out=np.zeros_like(yi)),
                              mask=yi == 0)
            result = Transfer(zt, en, a, ng, a / ng, 1 / yf, 1 / ng, zin, yi)
            for value in (zt, en, a, ng, result.zf, result.beta, result.loop):
                if np.any(value == 0) or not np.isfinite(value).all():
                    raise ValueError(_RANGE_ERROR)
            return result
    except ArithmeticError as exc:
        raise ValueError(_RANGE_ERROR) from exc


def _positive_roots(a: float, b: float, c: float) -> tuple[float, ...]:
    """求 ax²+bx+c=0 的正根。用根的乘积恢复较小根，避免相消。"""
    if not all(map(isfinite, (a, b, c))):
        raise ValueError(_RANGE_ERROR)
    if a == 0:
        return (-c / b,) if b and -c / b > 0 else ()
    disc = b * b - 4 * a * c
    if disc < 0:
        return ()
    q = -0.5 * (b + copysign(sqrt(disc), b))
    if q == 0:
        return ()
    roots = (q / a,) if disc == 0 else (q / a, c / q)
    return tuple(sorted(x for x in roots if x > 0))


@dataclass(frozen=True)
class _Features:
    bandwidth_hz: float
    half_power: tuple[float, ...]
    peak_hz: float
    peaking_db: float
    unity: float | None
    crossings: tuple[float, ...]
    phase_crossings: tuple[float, ...]
    poles: tuple[complex, ...]  # 这里的根按 s/(2π) 计，输出前再换回 rad/s


def _dominant(a: float, g: float, t: float, u: float, v: float) -> _Features:
    """单极点直接按 f² 求根，覆盖整个正频域。t、u、v 已换算到 Hz。"""
    b = (a * v + u + g * t) / (a + g)
    c = u * t / (a + g)
    if not isfinite(b + c) or b == 0 or (u and c == 0):
        raise ValueError(_RANGE_ERROR)
    peak = db = 0.0
    if c == 0:
        poles = (-1 / b,)
        bw = 1 / b
    else:
        # 以自然频率为标尺，避免将 pF 量级电容多次平方。
        f0 = 1 / sqrt(c)
        r = b * f0  # 1/Q
        bw = f0 * sqrt(_positive_roots(1, r * r - 2, -1)[0])
        if r < sqrt(2):
            peak = f0 * sqrt(1 - r * r / 2)
            db = max(0.0, -20 * log10(r * sqrt(1 - r * r / 4)))
        if r >= 2:
            k = (r + sqrt(r * r - 4)) / 2
            poles = (-k * f0, -f0 / k)
        else:
            p = complex(-r / 2, sqrt(1 - r * r / 4)) * f0
            poles = (p, p.conjugate())
    # (1+t² f²)(g²+u² f²) = A0²(1+v² f²)，解出所有正交越。
    roots = _positive_roots((u * t) ** 2, u ** 2 + (g * t) ** 2 - (a * v) ** 2,
                            (g - a) * (g + a))
    unity = sqrt((a - 1) * (a + 1)) / t if a > 1 else None
    return _Features(bw, (bw,), peak, db, unity, tuple(map(sqrt, roots)), (), poles)


def _power(coeff: NDArray) -> NDArray:
    """实系数 P(jf)P(−jf) 仅保留偶次项，改写为 f² 的多项式。"""
    negative = coeff.copy()
    negative[1::2] *= -1
    out = poly.polymul(coeff, negative)[::2]
    out[1::2] *= -1
    return out


def _frequencies(coeff: NDArray) -> tuple[float, ...]:
    """全域多项式根定位，邻根之间以 Brent 法细化，保留相切根。"""
    raw = poly.polyroots(coeff)
    roots = sorted(z.real for z in raw if z.real > 0 and abs(z.imag) < 1e-8 * z.real)
    refined = []
    for i, root in enumerate(roots):
        lo = (root + roots[i - 1]) / 2 if i else 0
        hi = (root + roots[i + 1]) / 2 if i + 1 < len(roots) else 2 * root
        if np.sign(poly.polyval(lo, coeff)) != np.sign(poly.polyval(hi, coeff)):
            root = brentq(poly.polyval, lo, hi, args=(coeff,), xtol=1e-300, rtol=1e-13)
        refined.append(sqrt(root))
    return tuple(sorted(set(refined)))


def _higher_order(a: float, g: float, t: float, u: float, v: float,
                  extra: tuple[float, ...]) -> _Features:
    """附加实极点的交叉验证路径。用开环分母 P 构造 D=NG分子·P+A0·NG分母。"""
    p = np.array([1.0, t])
    for pole in extra:
        p = poly.polymul(p, [1, 1 / pole])
    den = poly.polymul(p, [g, u])
    num = np.array([a, a * v])
    d = poly.polyadd(den, num)
    poles = tuple(poly.polyroots(d))
    if any(abs(p.real) <= 1e-12 * abs(p) for p in poles):
        raise ValueError("闭环极点位于虚轴数值容限内，无法确定有限峰值，请复核补偿与模型")
    mag = _power(d)
    half = _frequencies(poly.polysub(mag, [2 * d[0] ** 2]))
    maxima = (0.0, *_frequencies(poly.polyder(mag)))
    peak = min(maxima, key=lambda f: abs(poly.polyval(1j * f, d)))
    db = 20 * log10(d[0] / abs(poly.polyval(1j * peak, d)))
    unity = _frequencies(poly.polysub(_power(p), [a ** 2]))
    crossings = _frequencies(poly.polysub(_power(den), _power(num)))
    # 仅保留环路增益在负实轴的交点，不把正实轴或零频算作 −180°。
    mirror = den.copy()
    mirror[1::2] *= -1
    imag = poly.polymul(num, mirror)[1::2]
    imag[1::2] *= -1
    phase = tuple(f for f in _frequencies(imag)
                  if (poly.polyval(1j * f, num) / poly.polyval(1j * f, den)).real < 0)
    if not half or (a > 1 and not unity):
        raise ValueError("高阶频率交点求根失败，请检查极点尺度与增益")
    # 相切并未离开半功率通带，仅将右侧落在带外的首个根记作带宽。
    bw = half[-1]
    for low, high in zip(half, half[1:]):
        if abs(poly.polyval(1j * (low + high) / 2, d)) > sqrt(2) * d[0]:
            bw = low
            break
    return _Features(bw, half, peak, max(db, 0.0), unity[0] if unity else None,
                     crossings, phase, poles)


def _curve(model: SmallSignal, roots: _Features, corners: list[float],
           g: float, u: float, v: float) -> FrequencyCurve:
    """据开闭环极点和全部正特征频率向两端扩展两十倍频程，显式保留峰顶与交点。"""
    marks = [x for x in (*corners, *roots.crossings, *roots.phase_crossings,
                         *roots.half_power, roots.peak_hz, roots.unity) if x]
    lo, hi = min(marks) / 100, max(marks) * 100
    f = np.unique(np.r_[np.geomspace(lo, hi, 1 + int(80 * log10(hi / lo))), marks])
    h = transfer(model, f)
    loop = np.arctan(v * f) - np.arctan(u * f / g)
    for pole in (model.gbw_hz / model.a0, *model.extra_poles_hz):
        loop -= np.arctan(f / pole)
    # 每个因子 1−jf/p 从相位零出发，逐个求角避免窄峰处 unwrap 丢掉整周。
    signal = np.full_like(f, -pi)
    for pole in roots.poles:
        signal -= np.angle(1 - 1j * f / pole)

    def db(values: NDArray) -> tuple[float, ...]:
        return tuple(20 * np.log10(abs(values)))

    return FrequencyCurve(
        frequency_hz=tuple(f), zt_ohm=tuple(abs(h.zt)), phase_deg=tuple(np.degrees(signal)),
        open_loop_db=db(h.a), noise_gain_db=db(h.ng), loop_db=db(h.loop),
        loop_phase_deg=tuple(np.degrees(loop)),
    )


def analyze_frequency(model: SmallSignal, *, include_curve: bool = True) -> FrequencyResponseResult:
    """分析给定线性模型。关闭采样曲线不改变全域极点、峰值和裕量计算。"""
    try:
        with np.errstate(over="raise", divide="raise", invalid="raise"):
            return _analyze(model, include_curve)
    except (ArithmeticError, IndexError, np.linalg.LinAlgError) as exc:
        raise ValueError(_RANGE_ERROR) from exc


def _analyze(m: SmallSignal, include_curve: bool) -> FrequencyResponseResult:
    a = m.a0
    g = 1 if m.shunt_ohm is None else 1 + m.rf_ohm / m.shunt_ohm
    t = a / m.gbw_hz
    u = 2 * pi * m.rf_ohm * (m.cin_f + m.cf_f)
    v = 2 * pi * m.rf_ohm * m.cf_f
    if not isfinite(g + a + t + u + v) or not t or (m.cin_f and not u) or (m.cf_f and not v):
        raise ValueError(_RANGE_ERROR)
    roots = (_higher_order(a, g, t, u, v, m.extra_poles_hz)
             if m.extra_poles_hz else _dominant(a, g, t, u, v))
    if a > g and not roots.crossings:
        raise ValueError(_RANGE_ERROR)
    pm = tuple(180 + degrees(atan(v * f) - atan(u * f / g) - atan(t * f)
                             - sum(atan(f / p) for p in m.extra_poles_hz))
               for f in roots.crossings)
    gm = ()
    if roots.phase_crossings:
        gm = tuple(-20 * log10(abs(x)) for x in transfer(m, roots.phase_crossings).loop)
    worst = pm.index(min(pm)) if pm else None
    warnings = []
    if not pm:
        warnings.append("无正频率单位环路增益交点，不能给出 PM")
    if len(pm) > 1:
        warnings.append("存在多个环路交越，列出全部裕量，请结合闭环极点判断")
    if not gm:
        warnings.append("无有限负实轴相位交点，GM 不给出有限数值")
    if len(roots.half_power) > 1:
        warnings.append("多个半功率交点，带宽取首次下降交点")
    stable = all(p.real < 0 for p in roots.poles)
    if not stable:
        warnings.append("存在非左半平面闭环极点，频响仅为形式值，不能用于稳态设计")
    if any(abs(p.real) < 1e-6 * abs(p) for p in roots.poles) or (pm and min(pm) < 10):
        warnings.append("闭环极点靠近虚轴或 PM 小于 10°，需检查附加极点和模型误差")
    zero = g / u if u else None
    pole = 1 / v if v else None
    corners = [1 / t, *m.extra_poles_hz, *(abs(p) for p in roots.poles)]
    corners.extend(x for x in (zero, pole) if x)
    return FrequencyResponseResult(
        dc_gain_ohm=m.rf_ohm / (1 + g / a),
        bandwidth_hz=roots.bandwidth_hz, bandwidth_crossings_hz=roots.half_power,
        peaking_db=roots.peaking_db, peak_hz=roots.peak_hz, unity_gain_hz=roots.unity,
        noise_zero_hz=zero, noise_pole_hz=pole, crossover_hz=(
            roots.crossings[worst] if worst is not None else None),
        phase_margin_deg=min(pm) if pm else None, crossovers_hz=roots.crossings,
        phase_margins_deg=pm, gain_margin_db=min(gm) if gm else None,
        phase_crossings_hz=roots.phase_crossings, gain_margins_db=gm,
        poles_rad_s=tuple((2 * pi * p.real, 2 * pi * p.imag) for p in roots.poles),
        stable=stable, warnings=tuple(warnings),
        curve=_curve(m, roots, corners, g, u, v) if include_curve else None,
    )
