"""离线原厂证据。原值只存一份，按参数核对量纲后提供 SI 视图。"""

import json
import re
from datetime import date
from decimal import Decimal
from hashlib import sha256
from math import isfinite
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, NonNegativeFloat, PositiveFloat, model_validator

from optoeda.core.photodiode import ResponsivityCurve, quantum_efficiency
from optoeda.core.tia_models import SIModel
from optoeda.core.units import wavelength_to_m

Text = Annotated[str, Field(min_length=1)]
Link = Annotated[str, Field(pattern=r"^https://[\w.-]+/\S+$")]

_PIN = {
    "diameter": "m", "area": "m2", "reverse_max": "V", "wave_min": "m", "wave_max": "m",
    "dark": "A", "cap": "F", "shunt": "ohm", "shunt_diff": "ohm",
    "bandwidth": "Hz", "rise": "s", "resp": "A/W",
}
_AMP = {
    "supply_min": "V", "supply_max": "V", "cm_low": "V", "cm_high": "V",
    "swing_low": "V", "swing_high": "V", "aol": "V/V", "min_gain": "V/V",
    "gbw": "Hz", "unity_freq": "Hz", "cdiff": "F", "ccm": "F", "cin_total": "F",
    "bias": "A", "offset": "V", "slew": "V/s", "drive": "A", "short_current": "A",
    "en": "V/sqrtHz", "in_noise": "A/sqrtHz", "en_corner": "Hz", "in_corner": "Hz", "en_pp": "V",
}
_FACTORS = {
    "m": {"m": 0, "mm": -3, "um": -6, "nm": -9}, "m2": {"mm2": -6, "um2": -12, "m2": 0},
    "s": {"s": 0, "ns": -9, "us": -6, "ps": -12}, "A/W": {"A/W": 0, "mA/W": -3},
    "V": {"V": 0, "mV": -3, "uV": -6, "nV": -9}, "F": {"F": 0, "nF": -9, "pF": -12},
    "A": {"A": 0, "mA": -3, "uA": -6, "nA": -9, "pA": -12, "fA": -15},
    "Hz": {"Hz": 0, "kHz": 3, "MHz": 6, "GHz": 9},
    "ohm": {"ohm": 0, "kohm": 3, "Mohm": 6, "Gohm": 9, "Tohm": 12},
    "V/s": {"V/us": 6, "V/ns": 9, "V/s": 0}, "V/V": {"V/V": 0, "V/mV": 3, "dB": None},
    "A/sqrtHz": {"fA/sqrtHz": -15, "pA/sqrtHz": -12, "A/sqrtHz": 0},
    "V/sqrtHz": {"nV/sqrtHz": -9, "uV/sqrtHz": -6, "V/sqrtHz": 0},
}
_UNITS = {unit: (dim, exp) for dim, units in _FACTORS.items() for unit, exp in units.items()}
_LIMIT_GRADES = {
    "reverse_max": {"max", "rated"},
    "supply_min": {"min", "rated"}, "supply_max": {"max", "rated"},
    "wave_min": {"nominal", "min"}, "wave_max": {"nominal", "max"},
    "min_gain": {"min", "rated"},
    # 共模与摆幅两端可能分别取规格表 MAX 和 MIN 列，也可能由电源轨换算。
    **{key: {"min", "max", "derived", "rated"}
       for key in ("cm_low", "cm_high", "swing_low", "swing_high")},
}


def quantity(key: str) -> str:
    if re.fullmatch(r"resp_\d+(?:_(?:min|max))?", key):
        return "resp"
    if key in _PIN or key in _AMP:
        return key
    return re.sub(r"_(?:min|max|2v5)$", "", key)


class Evidence(SIModel):
    value: float
    unit: Text
    grade: Literal["min", "typ", "max", "rated", "curve", "derived", "nominal"]
    ref: Text
    conditions: Text
    temp_c: float | None = Field(default=None, gt=-273.15)
    bias_v: NonNegativeFloat | None = None
    wavelength_nm: PositiveFloat | None = None
    freq_hz: PositiveFloat | None = None
    supply_v: PositiveFloat | None = None
    vcm_v: float | None = None
    load_ohm: PositiveFloat | None = None
    load_to: Literal["ground", "mid", "other"] | None = None
    segment: Text | None = None
    conflict: bool = False

    @property
    def si(self) -> float:
        if self.unit not in _UNITS:
            raise ValueError(f"未知单位 {self.unit}")
        _, exponent = _UNITS[self.unit]
        try:
            x = (10 ** (self.value / 20) if exponent is None
                 else float(Decimal(str(self.value)).scaleb(exponent)))
        except ArithmeticError as exc:
            raise ValueError("单位换算溢出") from exc
        if not isfinite(x) or (not x and self.value):
            raise ValueError("单位换算超出浮点范围")
        return x

    def export(self) -> dict:
        return self.model_dump(exclude_none=True) | {"si": self.si, "si_unit": _UNITS[self.unit][0]}


class Device(SIModel):
    part: Text
    die: Text
    kind: Literal["si", "ingaas", "quiet", "fast"]
    maker: Text
    package: Text
    pins: Text
    identity: Text
    product: Link
    sheet: Link
    document: Text
    checked: date
    model: Text
    lcsc: Text | None = None
    notes: tuple[Text, ...] = Field(min_length=1)
    feedback: Literal["voltage", "current", "decompensated", "unknown"] | None = None
    params: dict[Text, Evidence] = Field(min_length=1)

    @property
    def is_pin(self) -> bool:
        return self.kind in ("si", "ingaas")

    def curve(self, segment: str) -> ResponsivityCurve:
        samples = [e for e in self.params.values() if e.segment == segment]
        if not samples or len({(e.temp_c, e.bias_v, e.grade, e.freq_hz) for e in samples}) != 1:
            raise ValueError(f"{segment} 曲线测试条件不一致")
        return ResponsivityCurve(
            source=self.sheet, conditions=samples[0].conditions,
            points=tuple((wavelength_to_m(e.wavelength_nm, "nm"), e.si) for e in samples),
        )

    @model_validator(mode="after")
    def check(self) -> Self:
        p = self.params
        if self.is_pin != (self.feedback is None):
            raise ValueError("器件类别与反馈类型不匹配")
        if self.is_pin:
            if not ({"diameter", "area"} & p.keys() and "reverse_max" in p
                    and any(k.startswith("resp_") for k in p)):
                raise ValueError("缺少光敏面、反偏限值或绝对响应度")
        elif not ({"supply_min", "supply_max"} <= p.keys() and {"en", "gbw", "unity_freq"} & p.keys()):
            raise ValueError("缺少供电范围或运放证据")
        if "cin_total" in p and {"ccm", "cdiff"} & p.keys():
            raise ValueError("运放合计电容与分量不能并用")
        for key, item in p.items():
            name = quantity(key)
            if name == "resp" and not re.fullmatch(r"resp_\d+(?:_(?:min|max))?", key):
                raise ValueError(f"{key} 缺少响应度波长")
            if key in _LIMIT_GRADES and item.grade not in _LIMIT_GRADES[key]:
                raise ValueError(f"{key} 不接受 {item.grade} 作为限制条件")
            if key.endswith("_2v5") and (name not in ("cap", "dark", "bandwidth") or item.bias_v != 2.5):
                raise ValueError(f"{key} 需标明 2.5 V 反偏并使用对应字段")
            if (key not in _PIN and key not in _AMP and key.endswith(("_min", "_max"))
                    and key.rsplit("_", 1)[1] != item.grade):
                raise ValueError(f"{key} 参数后缀与语义不符")
            dim = (_PIN if self.is_pin else _AMP).get(name)
            if not dim or item.unit not in _FACTORS[dim]:
                raise ValueError(f"{key} 字段或单位错误 {item.unit}")
            value = item.si
            if name not in ("cm_low", "cm_high", "swing_low", "swing_high", "bias", "offset"):
                if value < 0 or (value == 0 and name not in ("dark", "en_corner", "in_corner", "resp")):
                    raise ValueError(f"{key} 数值越界")
            if name == "resp":
                if not item.wavelength_nm or float(key.split("_")[1]) != item.wavelength_nm:
                    raise ValueError(f"{key} 波长不一致")
                quantum_efficiency(value, wavelength_to_m(item.wavelength_nm, "nm"))
            elif item.segment:
                raise ValueError("仅绝对响应度可声明连续段")
        for lo, hi in (("supply_min", "supply_max"), ("wave_min", "wave_max"),
                       ("cm_low", "cm_high"), ("swing_low", "swing_high")):
            if lo in p and hi in p and p[lo].si >= p[hi].si:
                raise ValueError(f"{lo} 与 {hi} 范围颠倒")
        for key, item in p.items():
            for suffix in ("min", "max"):
                bound = p.get(f"{key}_{suffix}")
                if bound and not (bound.conflict or item.conflict):
                    if bound.grade != suffix or (bound.si > item.si if suffix == "min" else bound.si < item.si):
                        raise ValueError(f"{key} 与 {suffix} 限值矛盾")
        for segment in {v.segment for v in p.values() if v.segment}:
            self.curve(segment)
        return self

    def export(self) -> dict:
        return self.model_dump(mode="json") | {"params": {k: v.export() for k, v in self.params.items()}}


class Catalog(SIModel):
    records: tuple[Device, ...]
    errors: dict[str, str]

    @property
    def version(self) -> str:
        return "v1-" + sha256(self.model_dump_json().encode()).hexdigest()[:16]

    def get(self, part: str) -> Device:
        for row in self.records:
            if row.part == part:
                return row
        raise KeyError(part)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复 JSON 键 {key}")
        result[key] = value
    return result


def load_catalog(path: str | Path, *, strict: bool = True) -> Catalog:
    """显式指定 data 根目录。宽容模式隔离无效条目，重复标识的双方均隔离。"""
    root = Path(path).resolve(strict=True)
    found, errors, seen = {}, {}, {}
    for folder in ("photodiodes", "opamps"):
        if not (root / folder).is_dir():
            raise FileNotFoundError(root / folder)
        for file in sorted((root / folder).glob("*.json")):
            name = file.relative_to(root).as_posix()
            try:
                raw = file.read_text(encoding="utf-8")
                json.loads(raw, object_pairs_hook=_unique)
                device = Device.model_validate_json(raw)
                if device.is_pin != (folder == "photodiodes"):
                    raise ValueError("目录与分类不匹配")
                for key in ("part", "die"):
                    other = seen.setdefault((key, getattr(device, key).casefold()), name)
                    if other != name:
                        errors[name] = errors[other] = f"重复 {key} {getattr(device, key)}"
                found[name] = device
            except (OSError, ValueError) as exc:
                errors[name] = str(exc)
    if strict and (errors or not found):
        raise ValueError(errors or "空器件库")
    return Catalog(records=tuple(d for k, d in found.items() if k not in errors), errors=errors)
