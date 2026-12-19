"""无内部倍增 PIN 的线性模型。SI 输入，电流用非负大小，推导见 docs/formulas.md。"""

from bisect import bisect_left
from math import hypot, isfinite, sqrt
from operator import itemgetter
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeFloat,
    PositiveFloat,
    model_validator,
    validate_call,
)
from scipy.constants import c, elementary_charge, h

_SI = ConfigDict(strict=True, allow_inf_nan=False)
_HC_OVER_Q = h * c / elementary_charge  # V·m


def _checked(value: float, *, zero_expected: bool) -> float:
    """防止有限输入经乘除后变为无穷，或把数值下溢误报为零信号。"""
    if not isfinite(value) or (value == 0 and not zero_expected):
        raise ValueError("计算结果超出浮点数表示范围，请检查输入数值及 SI 单位")
    return value


@validate_call(config=_SI)
def photocurrent(power_w: NonNegativeFloat, responsivity_a_per_w: NonNegativeFloat) -> float:
    """F-01 有效面入射功率对应的光生电流（A），不含暗电流。"""
    return _checked(
        power_w * responsivity_a_per_w,
        zero_expected=power_w == 0 or responsivity_a_per_w == 0,
    )


@validate_call(config=_SI)
def responsivity(photocurrent_a: NonNegativeFloat, power_w: PositiveFloat) -> float:
    """F-01 用已扣除暗电流的测量值反求响应度（A/W）。"""
    return _checked(photocurrent_a / power_w, zero_expected=photocurrent_a == 0)


@validate_call(config=_SI)
def responsivity_from_qe(
    quantum_efficiency: Annotated[float, Field(ge=0, le=1)], wavelength_m: PositiveFloat
) -> float:
    """F-02 由外量子效率（0 至 1）和真空波长求响应度（A/W）。"""
    limit = wavelength_m / _HC_OVER_Q
    return _checked(quantum_efficiency * limit, zero_expected=quantum_efficiency == 0)


@validate_call(config=_SI)
def quantum_efficiency(
    responsivity_a_per_w: NonNegativeFloat, wavelength_m: PositiveFloat
) -> float:
    """F-02 返回外量子效率比例。正反计算使用相同的 100% 响应度上限。"""
    limit = _checked(wavelength_m / _HC_OVER_Q, zero_expected=False)
    if responsivity_a_per_w > limit:
        raise ValueError(
            f"在 {wavelength_m:g} m 下 responsivity_a_per_w 超过 {limit:g} A/W，"
            "外量子效率大于 1，请检查单位、波长或内部增益"
        )
    return _checked(responsivity_a_per_w / limit, zero_expected=responsivity_a_per_w == 0)


class ResponsivityCurve(BaseModel):
    """F-04 同一组条件下连续覆盖的 (真空波长 m, 绝对响应度 A/W) 采样点。"""

    model_config = ConfigDict(**_SI, extra="forbid", frozen=True, str_strip_whitespace=True)

    source: str = Field(min_length=1)
    conditions: str = Field(min_length=1)
    points: tuple[tuple[PositiveFloat, NonNegativeFloat], ...] = Field(min_length=2)

    @model_validator(mode="after")
    def _check_points(self) -> Self:
        previous = 0.0
        for index, (wavelength_m, response) in enumerate(self.points):
            if wavelength_m <= previous:
                raise ValueError(f"points[{index}] 波长必须严格递增，不允许重复")
            quantum_efficiency(response, wavelength_m)
            previous = wavelength_m
        return self

    @validate_call(config=_SI)
    def at(self, wavelength_m: PositiveFloat) -> float:
        """查表或在相邻点间线性插值，禁止向两端外推。"""
        low, high = self.points[0][0], self.points[-1][0]
        if not low <= wavelength_m <= high:
            raise ValueError(
                f"wavelength_m={wavelength_m} 超出曲线范围 [{low}, {high}] m，禁止外推"
            )
        right = bisect_left(self.points, wavelength_m, key=itemgetter(0))
        x1, y1 = self.points[right]
        if wavelength_m == x1:
            return y1
        x0, y0 = self.points[right - 1]
        t = (wavelength_m - x0) / (x1 - x0)
        response = _checked((1 - t) * y0 + t * y1, zero_expected=y0 == y1 == 0)
        # 两端已验证，PIN 上限随波长线性变化，凸组合只可能因舍入越过上限。
        return min(response, wavelength_m / _HC_OVER_Q)


@validate_call(config=_SI)
def shot_noise_density(
    photocurrent_a: NonNegativeFloat, dark_current_a: NonNegativeFloat
) -> float:
    """F-05 光生和反偏暗电流的单边散粒噪声幅度谱密度（A/√Hz）。"""
    # 分开开方，避免先求极小电流与元电荷的乘积而下溢。
    return sqrt(2 * elementary_charge) * hypot(sqrt(photocurrent_a), sqrt(dark_current_a))


@validate_call(config=_SI)
def shot_noise_rms(
    photocurrent_a: NonNegativeFloat, dark_current_a: NonNegativeFloat, enbw_hz: PositiveFloat
) -> float:
    """F-05 输入等效散粒噪声有效值（A）。enbw_hz 是单边等效噪声带宽。"""
    density = shot_noise_density(photocurrent_a, dark_current_a)
    return _checked(density * sqrt(enbw_hz), zero_expected=density == 0)
