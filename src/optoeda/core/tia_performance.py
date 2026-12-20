"""F-13 按相对零光的直流变化量计算幅度信噪比、光功率门限及动态范围。"""

from math import hypot, isfinite, log10, sqrt
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeFloat, PositiveFloat, validate_call

from .tia_noise import NoiseAnalysisResult

_SI = ConfigDict(strict=True, allow_inf_nan=False)


class PerformanceResult(BaseModel):
    """仅按输出摆幅求饱和点。噪声不全时 SNR 和动态范围为已知项下的乐观估算。"""

    model_config = ConfigDict(**_SI, extra="forbid", frozen=True)

    signal_min_v: NonNegativeFloat
    signal_max_v: NonNegativeFloat
    noise_min_v: NonNegativeFloat
    noise_max_v: NonNegativeFloat
    snr_min: NonNegativeFloat | None
    snr_max: NonNegativeFloat | None
    snr_min_db: float | None
    snr_max_db: float | None
    detection_snr: PositiveFloat | None
    detection_w: PositiveFloat | None
    saturation_w: NonNegativeFloat | None
    dynamic_range: NonNegativeFloat | None
    dynamic_range_db: float | None
    margin_v: float | None
    missing: tuple[str, ...]
    warnings: tuple[str, ...]
    complete: bool


def _db(ratio: float | None, factor: int) -> float | None:
    return factor * log10(ratio) if ratio else None


def _ratio(value: float, denominator: float) -> float:
    """只在分子为零时接受零比值。"""
    ratio = value / denominator
    if not isfinite(ratio) or (value and not ratio):
        raise ValueError("比值超出浮点范围，请检查信号、门限及电压余量")
    return ratio


@validate_call(config=_SI)
def analyze_performance(
    noise: NoiseAnalysisResult, *,
    power_min_w: NonNegativeFloat,
    power_max_w: NonNegativeFloat,
    zero_v: float | None,
    direction: Literal["in", "out"] | None,
    output_v: tuple[float, float] | None,
    detection_snr: PositiveFloat | None,
) -> PerformanceResult:
    """从暗态方差与光散粒系数重算两端和检测门限，不沿用固定工作点 RMS。"""
    if power_min_w > power_max_w:
        raise ValueError("最小光功率不能大于最大光功率")
    if output_v is not None and output_v[0] >= output_v[1]:
        raise ValueError("输出线性摆幅上限须高于下限")
    missing = list(noise.missing)
    warnings: list[str] = []
    if not noise.complete:
        warnings.append("仅含已知噪声，门限可能偏低，SNR 和动态范围可能偏高。")
    g = noise.dc_gain_ohm * noise.responsivity_a_per_w
    a, b = noise.dark_variance_v2, noise.shot_variance_v2_per_w
    if not isfinite(g) or g == 0:
        raise ValueError("光电压增益超出浮点范围，请检查响应度与直流跨阻")

    def endpoint(power: float) -> tuple[float, float, float | None]:
        signal = g * power
        rms = hypot(sqrt(a), sqrt(power) * sqrt(b))
        if power and (not signal or not rms or not isfinite(signal) or not isfinite(rms)):
            raise ValueError("信号或噪声超出浮点范围，请核对单位")
        if not signal:
            warnings.append("零光端 SNR 不给出 dB，若已知噪声也为零则幅比无定义。")
        return signal, rms, _ratio(signal, rms) if rms else None

    smin, nmin, rmin = endpoint(power_min_w)
    smax, nmax, rmax = endpoint(power_max_w)
    detection = saturation = margin = dr = None
    if detection_snr is None:
        missing.append("detection_snr")
    else:
        scale = _ratio(detection_snr, g)
        root_x = sqrt(b) * scale
        half_x = root_x * (root_x / 2)
        detection = half_x + hypot(half_x, sqrt(a) * scale)
        if not isfinite(detection) or not detection:
            raise ValueError("检测门限超出浮点范围，请检查 SNR 门槛与噪声参数")
    if zero_v is None or direction is None or output_v is None:
        missing.extend(name for name, value in (
            ("zero_v", zero_v), ("direction", direction), ("output_v", output_v)
        ) if value is None)
    else:
        lo, hi = output_v
        headroom = zero_v - lo if direction == "in" else hi - zero_v
        margin = min(zero_v - lo, hi - zero_v, headroom - smax)
        if margin < 0:
            warnings.append("零光或信号端超过输出摆幅，越界点的信号和 SNR 仅为线性外推。")
        if lo <= zero_v <= hi:
            saturation = _ratio(headroom, g)
            if detection is not None:
                dr = _ratio(saturation, detection)
                if dr < 1:
                    warnings.append("达到检测门限前已饱和，没有可用动态范围。")
        else:
            warnings.append("零光基线已越界，无法从零光定义饱和功率和动态范围。")
    return PerformanceResult(
        signal_min_v=smin, signal_max_v=smax, noise_min_v=nmin, noise_max_v=nmax,
        snr_min=rmin, snr_max=rmax, snr_min_db=_db(rmin, 20), snr_max_db=_db(rmax, 20),
        detection_snr=detection_snr, detection_w=detection, saturation_w=saturation,
        dynamic_range=dr, dynamic_range_db=_db(dr, 10), margin_v=margin,
        missing=tuple(missing), warnings=tuple(warnings), complete=not missing and dr is not None,
    )
