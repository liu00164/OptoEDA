"""TIA 的 SI 输入边界。None 表示未知，不能据此签发保证值。"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, PositiveFloat, model_validator

from .photodiode import quantum_efficiency
from .units import PowerRange

Fraction = Annotated[float, Field(ge=0, lt=1)]
Limits = tuple[float, float]


class SIModel(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", allow_inf_nan=False,
                              str_strip_whitespace=True)


class OpAmpParameters(SIModel):
    """输入偏流正向流入运放，失调加在同相端。摆幅须对应给定负载。"""

    a0: PositiveFloat | None = None
    gbw_hz: PositiveFloat | None = None
    bias_a: float | None = None
    offset_v: float | None = None
    output_v: Limits | None = None
    common_mode_v: Limits | None = None
    slew_v_s: PositiveFloat | None = None
    drive_a: PositiveFloat | None = None
    extra_poles_hz: tuple[PositiveFloat, ...] = ()

    @model_validator(mode="after")
    def ranges(self) -> Self:
        for bounds in (self.output_v, self.common_mode_v):
            if bounds and bounds[0] >= bounds[1]:
                raise ValueError("输出和共模上限必须高于下限")
        return self


class Tolerances(SIModel):
    """独立的对称最坏偏差。暗电流下界截到零。"""

    rf: Fraction | None = None
    responsivity: Fraction | None = None
    dark_a: NonNegativeFloat | None = None
    bias_a: NonNegativeFloat | None = None
    offset_v: NonNegativeFloat | None = None
    reference_v: NonNegativeFloat | None = None


class DCDesignInput(SIModel):
    """绝对电压针对最大光功率，min/max 为下限/上限。相对量均为上限。"""

    source: str = Field(min_length=1)
    power: PowerRange
    responsivity_a_per_w: PositiveFloat
    wavelength_m: PositiveFloat | None = None
    dark_current_a: NonNegativeFloat | None = None
    shunt_ohm: PositiveFloat | None = None
    reference_v: float | None = None
    supply_v: Limits | None = None
    direction: Literal["in", "out"] | None = None
    target: Literal["baseline", "span", "absolute"]
    target_v: float
    absolute_limit: Literal["min", "max"] | None = None
    rf_ohm: PositiveFloat | None = None
    rf_min_ohm: NonNegativeFloat = 0
    rf_max_ohm: PositiveFloat | None = None
    series: Literal["E24", "E96"] = "E24"
    opamp: OpAmpParameters = OpAmpParameters()
    tolerance: Tolerances = Tolerances()

    @model_validator(mode="after")
    def conditions(self) -> Self:
        if self.target == "absolute":
            if self.absolute_limit is None or self.reference_v is None or not self.direction:
                raise ValueError("对地目标需要 absolute_limit、参考电压和方向")
        elif self.target_v <= 0 or self.absolute_limit is not None:
            raise ValueError("相对目标须为正且不使用 absolute_limit")
        if self.rf_max_ohm is not None and self.rf_max_ohm < self.rf_min_ohm:
            raise ValueError("Rf 范围颠倒")
        if self.wavelength_m is not None:
            quantum_efficiency(self.responsivity_a_per_w * (1 + (self.tolerance.responsivity or 0)),
                               self.wavelength_m)
        if self.supply_v:
            lo, hi = self.supply_v
            if lo >= hi:
                raise ValueError("电源上轨必须高于下轨")
            if self.reference_v is not None and not lo <= self.reference_v <= hi:
                raise ValueError("参考电压超出电源范围")
            if self.opamp.output_v and not lo <= self.opamp.output_v[0] < self.opamp.output_v[1] <= hi:
                raise ValueError("线性输出范围不能超出电源轨")
        return self
