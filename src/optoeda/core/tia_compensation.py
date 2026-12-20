"""F-08、F-10。低阻参考与固定反偏下的输入电容和 Butterworth 初选。"""

from math import fsum, pi, sqrt
from typing import Self

from pydantic import NonNegativeFloat, PositiveFloat, model_validator, validate_call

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
