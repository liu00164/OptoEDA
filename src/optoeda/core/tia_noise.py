"""F-12 线性 TIA 的单边噪声。核心层只处理 SI 数据，不依赖绘图或文件。"""

from math import pi, sqrt
from typing import Annotated, Literal, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import (
    BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat,
    model_validator, validate_call,
)
from scipy.constants import Boltzmann

from .photodiode import photocurrent, shot_noise_density
from .tia_frequency import SmallSignal, analyze_frequency, transfer

_SI = ConfigDict(strict=True, allow_inf_nan=False)
_Array = NDArray[np.float64]
_Unit = Literal["A/√Hz", "V/√Hz"]


class NoiseParameters(BaseModel):
    """输入白噪声 ASD 和各自的 1/f 拐点。纯白谱须显式给零拐点。"""

    model_config = ConfigDict(**_SI, extra="forbid", frozen=True)

    low_hz: NonNegativeFloat
    high_hz: PositiveFloat
    temperature_k: PositiveFloat | None = None
    en_v_sqrt_hz: NonNegativeFloat | None = None
    in_a_sqrt_hz: NonNegativeFloat | None = None
    en_corner_hz: NonNegativeFloat | None = None
    in_corner_hz: NonNegativeFloat | None = None
    reference_v_sqrt_hz: NonNegativeFloat | None = None
    bias_ohm: NonNegativeFloat | None = None
    plus_a_sqrt_hz: NonNegativeFloat | None = None
    plus_corner_hz: NonNegativeFloat | None = None

    @model_validator(mode="after")
    def _band(self) -> Self:
        if self.low_hz >= self.high_hz:
            raise ValueError("噪声积分上限须高于下限")
        if self.low_hz == 0 and (
            self.en_corner_hz or self.in_corner_hz or (self.bias_ohm and self.plus_corner_hz)
        ):
            raise ValueError("1/f 噪声积分下限必须大于零，请按观测时间给定")
        return self


class NoiseSource(BaseModel):
    """input_asd 在其自身端口定义，电压源不能当作求和节点电流。"""

    model_config = ConfigDict(**_SI, extra="forbid", frozen=True)

    input_unit: _Unit
    input_asd: tuple[float, ...]
    output_asd_v_sqrt_hz: tuple[float, ...]
    rms_v: NonNegativeFloat
    variance_fraction: NonNegativeFloat | None


class NoiseAnalysisResult(BaseModel):
    """complete 只对选定模型成立。缺参时各统计量只含已知项。"""

    model_config = ConfigDict(**_SI, extra="forbid", frozen=True)

    params: NoiseParameters
    power_w: NonNegativeFloat
    responsivity_a_per_w: PositiveFloat
    dc_gain_ohm: PositiveFloat
    sources: dict[str, NoiseSource]
    frequency_hz: tuple[float, ...]
    output_asd_v_sqrt_hz: tuple[float, ...]
    input_asd_a_sqrt_hz: tuple[float, ...]
    nep_w_sqrt_hz: tuple[float, ...]  # 零光
    cumulative_rms_v: tuple[float, ...]
    output_rms_v: NonNegativeFloat
    input_rms_a: NonNegativeFloat  # 逐频折回后积分
    dc_equivalent_rms_a: NonNegativeFloat  # 直流信号的等效输入
    dark_variance_v2: NonNegativeFloat
    shot_variance_v2_per_w: PositiveFloat
    current_enbw_hz: PositiveFloat
    voltage_enbw_hz: PositiveFloat
    current_weight_ohm2_hz: PositiveFloat | None
    voltage_weight_hz: PositiveFloat | None
    integration_error_v: NonNegativeFloat
    dominant: str | None
    advice: str
    missing: tuple[str, ...]
    complete: bool


_ADVICE = {
    "photo_shot": "在信号允许时缩小检测频带。散粒噪声由到达统计决定，换运放不能消除。",
    "dark_shot": "比较低暗流探测器或降温，按新偏压和温度重算结电容、带宽与补偿。",
    "feedback": "增大 Rf 可降低输入等效热噪声，但会抬高输出噪声电压并消耗摆幅和带宽，须重选 Cf。",
    "shunt": "核对实际工作偏压下的并联电导，优先比较更高并联电阻，复查暗流与增益。",
    "inverting": "比较更低电流噪声的运放，同时复核输入电容、GBW 与电压噪声。",
    "voltage": "减小输入寄生或选用更低电压噪声的运放，按新 Cin 和 GBW 重算 Cf 与相位裕度。",
    "reference": "降低基准源噪声或先对基准滤波，确保缓冲后同相端仍为交流低阻。",
    "bias": "减小基准戴维南电阻，复核静态电流、基准驱动能力及参考端极点。",
    "noninverting": "降低参考源阻抗，或选同相电流噪声更低的运放，复核其带宽和补偿。",
}


def _grid(
    params: NoiseParameters, points: int, poles: tuple[tuple[float, float], ...]
) -> _Array:
    """每个频段再等分四份。对弱阻尼极点在中心频率两侧按阻尼宽度加点。"""
    lo, hi = params.low_hz, params.high_hz
    if lo > 0:
        edges = np.geomspace(lo, hi, points)
    else:
        first = min(hi, *(abs(real) / (2 * pi) for real, _ in poles)) / 1000
        edges = np.r_[0.0, np.geomspace(first, hi, points - 1)]
    for real, imag in poles:
        if imag > 0 and -real < 0.2 * imag:
            center, width = imag / (2 * pi), -real / (2 * pi)
            delta = width * np.geomspace(0.01, 1000, 320)
            extra = np.r_[center - delta, center, center + delta]
            edges = np.union1d(edges, extra[(extra > lo) & (extra < hi)])
    grid = np.r_[np.linspace(edges[:-1], edges[1:], 4, endpoint=False, axis=1).ravel(), hi]
    if not np.all(np.diff(grid) > 0):
        raise ValueError("积分频点无法区分，请检查频带和极点阻尼")
    return grid


def _panels(psd: _Array, widths: _Array, *, coarse: bool = False) -> _Array:
    """同一组端点上对 PSD 逐段做两次或一次 Simpson 积分，便于估计离散误差。"""
    ends = psd[:-1:4] + psd[4::4]
    middle = psd[2::4]
    if coarse:
        return widths * (ends + 4 * middle) / 6
    return widths * (ends + 2 * middle + 4 * (psd[1::4] + psd[3::4])) / 12


@validate_call(config=_SI)
def analyze_noise(
    model: SmallSignal, params: NoiseParameters, *,
    responsivity_a_per_w: PositiveFloat,
    power_w: NonNegativeFloat,
    dark_current_a: NonNegativeFloat | None,
    cdiff_f: NonNegativeFloat | None = None,
    points: Annotated[int, Field(ge=33, le=65537)] = 1025,
) -> NoiseAnalysisResult:
    """F-12。points 是基础网格点数。仅支持低阻参考、独立噪声和稳定的线性传递。"""
    if cdiff_f is not None and cdiff_f > model.cin_f:
        raise ValueError("差模电容不能大于反相端总电容")
    # 保守检查已知差模支路，不能据此保证其他同相端寄生都可忽略。
    if params.bias_ohm and cdiff_f and 2 * pi * params.high_hz * params.bias_ohm * cdiff_f > 0.01:
        raise ValueError("参考源阻抗与差模电容耦合不可忽略，请降低源阻抗或改用双节点模型")
    response = analyze_frequency(model, include_curve=False)
    if not response.stable:
        raise ValueError("闭环不稳定，无法计算稳态噪声")
    try:
        with np.errstate(all="raise"):
            f = _grid(params, points, response.poles_rad_s)
            return _integrate(
                model, params, f, responsivity_a_per_w, power_w, dark_current_a, cdiff_f,
                response.dc_gain_ohm,
            )
    except ArithmeticError as exc:
        raise ValueError("噪声计算超出浮点范围，请核对 SI 单位、频带及噪声密度") from exc


def _integrate(
    model: SmallSignal, p: NoiseParameters, f: _Array, response: float, power: float,
    dark: float | None, cdiff: float | None, gain: float,
) -> NoiseAnalysisResult:
    """组装单边谱并分别通过跨阻、电压或参考通路。"""
    tf = transfer(model, f)
    zt, he = abs(tf.zt), abs(tf.en)
    widths = np.diff(f[::4])
    missing: list[str] = []
    # 每项保存输入 ASD、单位及到输出的传递函数幅值。
    paths: dict[str, tuple[_Array, _Unit, _Array]] = {}

    def flat(value: float) -> _Array:
        return np.full_like(f, value)

    def amplifier(
        name: str, white: float | None, corner: float | None, unit: _Unit, h: _Array,
    ) -> float | None:
        if white is None:
            missing.append(name)
        if corner is None:
            missing.append(name + "_corner_hz")
        # 未知拐点时只计可确定的白噪声基底，不给出可用于预算的总权重。
        shape = np.sqrt(1 + corner / f) if corner else flat(1)
        if white is not None:
            paths[name] = (white * shape, unit, h)
        return float(_panels((h * shape) ** 2, widths).sum()) if corner is not None else None

    light = photocurrent(power, response)
    paths["photo_shot"] = (flat(shot_noise_density(light, 0)), "A/√Hz", zt)
    if dark is None:
        missing.append("dark_current_a")
    else:
        paths["dark_shot"] = (flat(shot_noise_density(0, dark)), "A/√Hz", zt)
    if p.temperature_k is None:
        missing.append("temperature_k")
    else:
        # 使用 NumPy 的浮点异常处理，避免极端正温度变成零热噪声。
        four_kt = np.float64(4 * Boltzmann) * p.temperature_k
        paths["feedback"] = (flat(sqrt(four_kt / model.rf_ohm)), "A/√Hz", zt)
        if model.shunt_ohm is not None:
            paths["shunt"] = (flat(sqrt(four_kt / model.shunt_ohm)), "A/√Hz", zt)
    wi = amplifier("inverting", p.in_a_sqrt_hz, p.in_corner_hz, "A/√Hz", zt)
    we = amplifier("voltage", p.en_v_sqrt_hz, p.en_corner_hz, "V/√Hz", he)

    conductance = 1 / model.rf_ohm + (1 / model.shunt_ohm if model.shunt_ohm else 0)
    if p.bias_ohm is None:
        missing.append("bias_ohm")
    if p.reference_v_sqrt_hz is None:
        missing.append("reference_v_sqrt_hz")
    if (p.bias_ohm or p.reference_v_sqrt_hz) and cdiff is None and model.cin_f > 0:
        missing.append("cdiff_f")
    else:
        # 优先在电容上相减，避免主导项相消时把极小的反馈电容一并扣掉。
        hr = zt * np.hypot(conductance, 2 * pi * f * (model.cin_f - (cdiff or 0) + model.cf_f))
        if p.reference_v_sqrt_hz:
            paths["reference"] = (flat(p.reference_v_sqrt_hz), "V/√Hz", hr)
        if p.bias_ohm:
            if p.temperature_k is not None:
                paths["bias"] = (flat(sqrt(four_kt * p.bias_ohm)), "V/√Hz", hr)
            amplifier("noninverting", p.plus_a_sqrt_hz, p.plus_corner_hz, "A/√Hz", p.bias_ohm * hr)

    dark_psd = flat(0)
    variances: dict[str, float] = {}
    for name, (asd, _, h) in paths.items():
        psd = (asd * h) ** 2
        variances[name] = float(_panels(psd, widths).sum())
        # 总噪声收敛不能排除强信号掩盖暗态项的离散误差。
        coarse = sqrt(_panels(psd, widths, coarse=True).sum())
        fine = sqrt(variances[name])
        if abs(coarse - fine) > fine * 1e-6:
            missing.append(f"{name} 积分未收敛，请加密 points")
        if name != "photo_shot":
            dark_psd += psd
    # 单独积分暗态，避免从强光下总功率减去光生项时损失小量。
    z2 = zt**2
    total_psd = dark_psd + (paths["photo_shot"][0] * zt) ** 2
    total = sum(variances.values())
    rms = sqrt(total)
    cumulative = np.r_[0, np.sqrt(np.cumsum(_panels(total_psd, widths)))]
    error = abs(rms - sqrt(_panels(total_psd, widths, coarse=True).sum()))
    dominant = max(variances, key=variances.get) if total else None
    sources = {
        name: NoiseSource(
            input_unit=unit,
            input_asd=tuple(asd[::4]),
            output_asd_v_sqrt_hz=tuple(asd[::4] * h[::4]),
            rms_v=sqrt(variances[name]),
            variance_fraction=variances[name] / total if total else None,
        )
        for name, (asd, unit, h) in paths.items()
    }
    en_dc = gain * conductance
    current_area = float(_panels(z2, widths).sum())
    return NoiseAnalysisResult(
        params=p, power_w=power, responsivity_a_per_w=response, dc_gain_ohm=gain,
        sources=sources, frequency_hz=tuple(f[::4]),
        output_asd_v_sqrt_hz=tuple(np.sqrt(total_psd[::4])),
        input_asd_a_sqrt_hz=tuple(np.sqrt(total_psd[::4]) / zt[::4]),
        nep_w_sqrt_hz=tuple(np.sqrt(dark_psd[::4]) / zt[::4] / response),
        cumulative_rms_v=tuple(cumulative),
        output_rms_v=rms, input_rms_a=sqrt(_panels(total_psd / z2, widths).sum()),
        dc_equivalent_rms_a=rms / gain,
        dark_variance_v2=float(_panels(dark_psd, widths).sum()),
        shot_variance_v2_per_w=shot_noise_density(photocurrent(1, response), 0) ** 2 * current_area,
        current_enbw_hz=current_area / gain**2,
        voltage_enbw_hz=float(_panels(he**2, widths).sum()) / en_dc**2,
        current_weight_ohm2_hz=wi, voltage_weight_hz=we, integration_error_v=error,
        dominant=dominant, advice=_ADVICE[dominant] if dominant else "已知贡献为零，请补齐参数。",
        missing=tuple(missing), complete=not missing,
    )
