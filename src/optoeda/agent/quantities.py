"""对话草稿与字段级更新。正式计算前才构造 PowerRange、TIA 或选型请求。"""

from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, NonNegativeFloat, PositiveFloat, model_validator

from examples.tia_design import case_b
from optoeda.core.tia_models import SIModel
from optoeda.core.units import PowerRange, PowerUnit


class PowerDraft(SIModel):
    minimum: NonNegativeFloat | None = None
    maximum: NonNegativeFloat | None = None
    unit: PowerUnit | None = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.minimum is not None and self.maximum is not None:
            if self.maximum < self.minimum:
                raise ValueError("光功率上限不能小于下限")
            if self.unit:
                PowerRange.model_validate(self.model_dump())
        return self


Part = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9+._-]{0,63}$")]
Parts = Annotated[tuple[Part, ...], Field(min_length=1, max_length=20),
                  BeforeValidator(lambda x: tuple(x) if isinstance(x, list) else x)]


class Draft(SIModel):
    """仅保存已提出的值和明确选用的预设名。单位为字段名后缀，原话另存。"""

    preset: Literal["external_b", "synthetic_b"] | None = None
    power: PowerDraft | None = None
    wavelength_nm: PositiveFloat | None = None
    responsivity_a_per_w: NonNegativeFloat | None = None
    temperature_k: PositiveFloat | None = None
    temperature_c: float | None = Field(default=None, gt=-273.15)
    supply_v: PositiveFloat | None = None
    reference_v: float | None = None
    node: Literal["anode", "cathode"] | None = None
    other_v: float | None = None
    target: Literal["baseline", "span", "absolute"] | None = None
    target_v: float | None = None
    absolute_limit: Literal["min", "max"] | None = None
    load_ohm: PositiveFloat | None = None
    load_pf: NonNegativeFloat | None = None
    bandwidth_hz: PositiveFloat | None = None
    low_hz: NonNegativeFloat | None = None
    high_hz: PositiveFloat | None = None
    phase_margin_deg: float | None = Field(default=None, ge=0, le=180)
    peaking_db: NonNegativeFloat | None = None
    detection_snr: PositiveFloat | None = None
    snr_min_db: float | None = None
    dynamic_range_db: NonNegativeFloat | None = None
    pcb_pf: NonNegativeFloat | None = None
    pad_pf: NonNegativeFloat | None = None
    other_pf: NonNegativeFloat | None = None
    parasitic_pf: NonNegativeFloat | None = None
    external_pf: NonNegativeFloat | None = None
    rf_ohm: PositiveFloat | None = None
    rf_min_ohm: NonNegativeFloat | None = None
    rf_max_ohm: PositiveFloat | None = None
    series: Literal["E24", "E96"] | None = None
    pins: Parts | None = None
    amps: Parts | None = None
    conditional: bool | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.temperature_k is not None and self.temperature_c is not None:
            raise ValueError("温度只能指定 K 或 °C 中的一种")
        if self.target in ("baseline", "span") and (
            self.absolute_limit or self.target_v is not None and self.target_v <= 0
        ):
            raise ValueError("相对变化量是正上限，不使用 absolute_limit")
        if self.reference_v is not None and self.supply_v is not None:
            if not 0 <= self.reference_v <= self.supply_v:
                raise ValueError("单电源参考电压越界")
        if self.low_hz is not None and self.high_hz is not None and self.low_hz >= self.high_hz:
            raise ValueError("噪声积分区间为空或颠倒")
        if self.rf_min_ohm is not None and self.rf_max_ohm is not None:
            if self.rf_min_ohm > self.rf_max_ohm:
                raise ValueError("反馈电阻范围颠倒")
        for parts in (self.pins, self.amps):
            if parts and len(set(parts)) != len(parts):
                raise ValueError("请去除重复订货号")
        return self

    def kelvin(self) -> float | None:
        if self.temperature_c is not None:
            return float(Decimal(str(self.temperature_c)) + Decimal("273.15"))
        return self.temperature_k


def merge(draft: Draft, patch: dict) -> Draft:
    """一次校验整个补丁。替换整组功率时可以更换单位，改一个端点时保留另一个。"""
    if not isinstance(patch, dict):
        raise ValueError("patch 必须为对象")
    values = draft.model_dump(exclude_none=True)
    update = patch.copy()
    if isinstance(patch.get("power"), dict):
        old = values.get("power", {})
        if not old and draft.preset == "synthetic_b":
            old = case_b().power.model_dump()
        new = patch["power"]
        micro = ("uW", "µW", "μW")
        if (old.get("unit") and new.get("unit") and new["unit"] != old["unit"]
                and not (old["unit"] in micro and new["unit"] in micro)
                and not {"minimum", "maximum"} <= new.keys()):
            raise ValueError("更换功率单位时须同时给出两个端点")
        update["power"] = old | new
    for current, previous in (("temperature_k", "temperature_c"), ("temperature_c", "temperature_k")):
        if update.get(current) is not None:
            values.pop(previous, None)
    if "target" in update and update["target"] != draft.target:
        values.pop("absolute_limit", None)
    # 用户提供的响应度只属于当时的 PIN 和工作点。波长等改变后需重新确认。
    changed = Draft.model_validate(values | update)
    optical = ("wavelength_nm", "reference_v", "other_v", "node", "pins")
    moved = any(getattr(draft, k) is not None and getattr(draft, k) != getattr(changed, k)
                for k in optical) or draft.kelvin() is not None and draft.kelvin() != changed.kelvin()
    if moved and "responsivity_a_per_w" not in update:
        return changed.model_copy(update={"responsivity_a_per_w": None})
    return changed


def is_s0(draft: Draft) -> bool:
    """仅完整且未经覆盖的合成 B 允许进一步申请 S0 实机操作。"""
    return draft.model_dump(exclude_none=True) == {"preset": "synthetic_b"}
