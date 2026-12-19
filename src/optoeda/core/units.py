"""校验探测器有效面上的入射光功率和真空波长，显式换算为 SI 单位。"""

from decimal import Decimal, localcontext
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator, validate_call

PowerUnit = Literal["W", "mW", "uW", "µW", "μW", "nW", "pW"]
WavelengthUnit = Literal["m", "mm", "um", "µm", "μm", "nm"]

_POWER_EXPONENT = {
    "W": 0, "mW": -3, "uW": -6, "µW": -6, "μW": -6, "nW": -9, "pW": -12,
}
_WAVELENGTH_EXPONENT = {
    "m": 0, "mm": -3, "um": -6, "µm": -6, "μm": -6, "nm": -9,
}


def _scale(value: float, exponent: int) -> float:
    # 十进制移位后再舍入到 float，避免 1.6 µm 比 1600 nm 多一个浮点间隔。
    with localcontext(prec=28):
        return float(Decimal(str(value)).scaleb(exponent))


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
        exponent = _POWER_EXPONENT[self.unit]
        return _scale(self.minimum, exponent), _scale(self.maximum, exponent)


@validate_call(config=ConfigDict(strict=True, allow_inf_nan=False))
def wavelength_to_m(value: Annotated[float, Field(gt=0)], unit: WavelengthUnit) -> float:
    """将正的真空波长换算为 m。"""
    metres = _scale(value, _WAVELENGTH_EXPONENT[unit])
    if metres == 0:
        raise ValueError("波长 value 换算为 m 后下溢为零")
    return metres
