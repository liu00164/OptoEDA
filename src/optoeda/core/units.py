"""校验探测器有效面上的入射光功率和真空波长，显式换算为 SI 单位。"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator, validate_call

PowerUnit = Literal["W", "mW", "uW", "µW", "μW", "nW", "pW"]
WavelengthUnit = Literal["m", "mm", "um", "µm", "μm", "nm"]

# 用整数作除数，避免先对 1e-9 等比例因子舍入，导致端点波长误判越界。
_PER_WATT = {
    "W": 1, "mW": 10**3, "uW": 10**6, "µW": 10**6, "μW": 10**6,
    "nW": 10**9, "pW": 10**12,
}
_PER_METRE = {
    "m": 1, "mm": 10**3, "um": 10**6, "µm": 10**6, "μm": 10**6, "nm": 10**9,
}


class PowerRange(BaseModel):
    """同一单位下的闭区间，保留输入值和单位，允许零光及单点。"""

    model_config = ConfigDict(strict=True, allow_inf_nan=False, frozen=True, extra="forbid")

    minimum: float = Field(ge=0)
    maximum: float = Field(ge=0)
    unit: PowerUnit

    @model_validator(mode="after")
    def _check_range(self) -> Self:
        if self.maximum < self.minimum:
            raise ValueError("光功率上限 maximum 不能小于下限 minimum")
        low, high = self.watts()
        if self.minimum > 0 and low == 0:
            raise ValueError("minimum 换算为 W 后下溢为零")
        if self.maximum > 0 and high == 0:
            raise ValueError("maximum 换算为 W 后下溢为零")
        return self

    def watts(self) -> tuple[float, float]:
        """返回以 W 为单位的光功率下限和上限。"""
        divisor = _PER_WATT[self.unit]
        return self.minimum / divisor, self.maximum / divisor


@validate_call(config=ConfigDict(strict=True, allow_inf_nan=False))
def wavelength_to_m(value: Annotated[float, Field(gt=0)], unit: WavelengthUnit) -> float:
    """将正的真空波长换算为 m。"""
    metres = value / _PER_METRE[unit]
    if metres == 0:
        raise ValueError("波长 value 换算为 m 后下溢为零")
    return metres
