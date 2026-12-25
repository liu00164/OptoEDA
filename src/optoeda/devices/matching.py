"""工作点、证据匹配和 F-15 转换。只在显式授权的条件试算中接受未列反偏的响应度。"""

from math import isclose, isfinite
from typing import Literal, Self

from pydantic import Field, NonNegativeFloat, PositiveFloat, model_validator

from optoeda.core.photodiode import photocurrent, quantum_efficiency
from optoeda.core.tia_compensation import FeedbackNetwork, InputCapacitance
from optoeda.core.tia_models import Fraction, OpAmpParameters, SIModel
from optoeda.core.units import PowerRange, wavelength_to_m

from .catalog import Device, Evidence, Text, quantity


class FrontendRequest(SIModel):
    """单电源、低阻基准、另一端交流接地、负载对地。所有外部假设由调用者提供。"""

    wavelength_nm: PositiveFloat
    power: PowerRange
    supply_v: PositiveFloat
    reference_v: float | None = None
    node: Literal["anode", "cathode"] | None = None
    other_v: float | None = None
    target: Literal["baseline", "span", "absolute"] | None = None
    target_v: float | None = None
    absolute_limit: Literal["min", "max"] | None = None
    load_ohm: PositiveFloat
    load_f: NonNegativeFloat
    temperature_k: PositiveFloat
    low_hz: NonNegativeFloat
    high_hz: PositiveFloat
    bandwidth_hz: PositiveFloat
    phase_margin_deg: float = Field(ge=0, le=180)
    peaking_db: NonNegativeFloat
    detection_snr: PositiveFloat | None = None
    snr_min_db: float | None = None
    dynamic_range_db: NonNegativeFloat | None = None
    pcb_f: NonNegativeFloat
    pad_f: NonNegativeFloat
    other_f: NonNegativeFloat
    feedback: FeedbackNetwork
    rf_ohm: PositiveFloat | None = None
    rf_min_ohm: NonNegativeFloat = 0
    rf_max_ohm: PositiveFloat | None = None
    series: Literal["E24", "E96"] = "E24"
    max_trials: int = Field(default=1, ge=1, le=100)
    rf_tolerance: Fraction | None = None
    reference_error_v: NonNegativeFloat | None = None
    bias_budget_v: NonNegativeFloat | None = None
    offset_budget_v: NonNegativeFloat | None = None
    reference_v_sqrt_hz: NonNegativeFloat | None = None
    bias_ohm: NonNegativeFloat | None = None
    conditional: bool = False
    assumptions: tuple[Text, ...] = ()
    pins: tuple[Text, ...] = ()
    amps: tuple[Text, ...] = ()

    @model_validator(mode="after")
    def validate_request(self) -> Self:
        wavelength_to_m(self.wavelength_nm, "nm")
        if self.reference_v is not None and not 0 <= self.reference_v <= self.supply_v:
            raise ValueError("reference_v 超出电源范围")
        if self.low_hz >= self.high_hz:
            raise ValueError("噪声积分区间为空或颠倒")
        if self.target in ("baseline", "span") and (
            self.absolute_limit or self.target_v is not None and self.target_v <= 0
        ):
            raise ValueError("相对变化量应为正上限")
        if self.rf_max_ohm is not None and self.rf_max_ohm < self.rf_min_ohm:
            raise ValueError("电阻上下限颠倒")
        if self.reverse_v is not None and not isfinite(self.reverse_v):
            raise ValueError("反偏超出范围")
        if self.conditional and not self.assumptions:
            raise ValueError("条件试算需声明假设")
        return self

    @property
    def reverse_v(self) -> float | None:
        if None in (self.reference_v, self.other_v, self.node):
            return None
        return (self.other_v - self.reference_v) * (1 if self.node == "anode" else -1)

    def clarify(self) -> dict:
        fields = {"reference_v": "请给出对地参考电压，以计算反偏和摆幅",
                  "node": "请指定求和节点接阳极还是阴极，以确定光电流方向",
                  "other_v": "请给出 PIN 另一端对地偏置", "target_v": "请给出输出目标电压",
                  "target": "请指定相对零光、两端差或对地电压"}
        if self.target == "absolute":
            fields["absolute_limit"] = "请指定对地电压下限或上限"
        return {k: v for k, v in fields.items() if getattr(self, k) is None}


def same(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and isclose(a, b, rel_tol=1e-12, abs_tol=1e-12)


def _temperature(e: Evidence, q: FrontendRequest) -> bool:
    return e.temp_c is not None and same(e.temp_c + 273.15, q.temperature_k)


def optical(q: FrontendRequest, pin: Device) -> dict:
    p, bias = pin.params, q.reverse_v
    wave = wavelength_to_m(q.wavelength_nm, "nm")
    result = dict(part=pin.part, reject=[], gaps=[], used=[], reverse_v=bias, blocked=False,
                  response=None, current_a=None, qe=None, cap=None, dark=None, shunt=None,
                  speed={k: e.export() for k, e in p.items() if quantity(k) in ("bandwidth", "rise")})
    reject, gaps, used = result["reject"], result["gaps"], result["used"]
    if bias is not None:
        if bias < 0:
            reject.append("反偏为负，超出反偏 PIN 模型")
        if p["reverse_max"].conflict:
            gaps.append("reverse_max 资料冲突")
            result["blocked"] = True
        elif bias > p["reverse_max"].si:
            reject.append("reverse_max 超过反偏额定上限")
    for key in ("wave_min", "wave_max"):
        if key in p and p[key].conflict:
            result["blocked"] = True
            gaps.append(f"{key} 光谱范围资料冲突")
        elif key in p:
            if (wave < p[key].si if key == "wave_min" else wave > p[key].si):
                reject.append(f"{key} 超出厂家声明的光谱范围，禁止外推")
    if reject:
        return result

    def usable(e):
        return (_temperature(e, q) and not e.conflict
                and e.grade in ("typ", "curve", "nominal", "derived"))

    # 单点与连续段分开。遇到冲突不拼接断点两侧。
    samples, segments = [], {}
    for k, e in p.items():
        if quantity(k) != "resp":
            continue
        if e.segment:
            segments.setdefault(e.segment, []).append(k)
        elif same(e.wavelength_nm, q.wavelength_nm):
            samples.append(([k], e.si))
    for segment, keys in segments.items():
        curve = pin.curve(segment)
        if curve.points[0][0] <= wave <= curve.points[-1][0]:
            samples.append((keys, curve.at(wave)))
    matched = []
    for keys, response in samples:
        e = p[keys[0]]
        if any(p[k].conflict for k in keys):
            gaps.append("响应度原厂资料冲突")
            return result
        if not all(usable(p[k]) for k in keys):
            continue
        if same(e.bias_v, bias) or (q.conditional and e.bias_v is None):
            matched.append((keys, response))
    if len(matched) != 1:
        gaps.append("响应度多份证据冲突" if matched else
                    "无相同波长、温度和反偏的绝对响应度，检查曲线断点、偏压和温差")
        return result
    keys, response = matched[0]
    if p[keys[0]].bias_v is None:
        gaps.append("响应度未列反偏，仅按原厂光谱条件试算")
    used.extend(keys)
    result.update(response=response, current_a=[photocurrent(w, response) for w in q.power.watts()],
                  qe=quantum_efficiency(response, wave))
    for name in ("cap", "dark", "shunt_diff"):
        # 表列 Rsh 未必是工作点的局部微分电阻，不能仅凭反偏数值相同而映射。
        related = [(k, e) for k, e in p.items() if quantity(k) == name and same(e.bias_v, bias)
                   and (name != "cap" or same(e.freq_hz, q.bandwidth_hz))]
        conflicts = [f"{k} ({e.ref})" for k, e in related if e.conflict]
        if conflicts:
            gaps.append(f"{name} 测试条件冲突，停用 " + "、".join(conflicts))
            continue
        found = [(k, e) for k, e in related if usable(e)]
        if len(found) == 1:
            key, value = found[0]
            result["shunt" if name == "shunt_diff" else name] = value.si
            used.append(key)
        else:
            gaps.append(f"{name} 无唯一同反偏、温度及相应测试频率的标称数据")
    gaps.append("目标偏压下的线性功率范围和响应度双边公差未确认")
    return result


def amplifier(q: FrontendRequest, amp: Device) -> dict:
    p = amp.params
    result = dict(part=amp.part, reject=[], gaps=[], used=[], model_ok=False, opamp={}, caps={})
    reject, gaps, used = result["reject"], result["gaps"], result["used"]
    if p["supply_min"].conflict or p["supply_max"].conflict:
        gaps.append("供电范围资料冲突")
        return result
    if not p["supply_min"].si <= q.supply_v <= p["supply_max"].si:
        reject.append("供电超出推荐范围")
    if amp.feedback != "voltage" or ("min_gain" in p and p["min_gain"].si > 1):
        gaps.append("反馈类型或最低稳定增益不支持当前单位噪声增益模型")
        return result
    if "min_gain" not in p or p["min_gain"].conflict:
        gaps.append("最低稳定增益未核实")
        return result
    if reject:
        return result
    result["model_ok"] = True

    def take(name: str, *, bounds=False, exact_load=False):
        e = p.get(name)
        if not e or e.conflict:
            gaps.append(f"{name} 缺失或证据冲突")
            return None
        if not bounds and e.grade not in ("typ", "nominal", "curve", "derived"):
            gaps.append(f"{name} 只有单边限值")
            return None
        if not _temperature(e, q) or not same(e.supply_v, q.supply_v):
            gaps.append(f"{name} 温度或测试电源不匹配")
            return None
        if not bounds and e.vcm_v is None:
            gaps.append(f"{name} 共模测试点未指定")
            if not q.conditional:
                return None
        if e.vcm_v is not None and not same(e.vcm_v, q.reference_v):
            gaps.append(f"{name} 测试共模不匹配")
            return None
        if not name.startswith("cm_") and (e.load_to != "ground" or not same(e.load_ohm, q.load_ohm)):
            gaps.append(f"{name} 未核实同一对地负载")
            if exact_load or not q.conditional:
                return None
        used.append(name)
        return e.si

    def interval(prefix):
        lo, hi = (take(f"{prefix}_{k}", bounds=True, exact_load=prefix == "swing")
                  for k in ("low", "high"))
        return (lo, hi) if None not in (lo, hi) else None

    cm = interval("cm")
    if cm and q.reference_v is not None and not cm[0] <= q.reference_v <= cm[1]:
        reject.append("参考电压超出输入共模范围")
    op = OpAmpParameters(a0=take("aol"), gbw_hz=take("gbw"), slew_v_s=take("slew"),
                         common_mode_v=cm, output_v=interval("swing"),
                         drive_a=take("drive", exact_load=True))
    if "cin_total" in p:
        caps = {"opamp_total_f": take("cin_total")}
        gaps.append("合计输入电容未拆分，参考噪声通路受限")
    else:
        caps = dict(cdiff_f=take("cdiff"), ccm_f=take("ccm"))
    gaps.extend(["偏流及失调缺少已核实方向，保留原幅值，缺项不设为零",
                 "未核实全带白谱与闪烁拐点，单频噪声只供查阅",
                 "单主极点未计入输出负载极点及实际开环相位"])
    result.update(opamp=op.model_dump(mode="json"), caps=caps)
    return result


def capacitance(q: FrontendRequest, pin: dict, amp: dict) -> InputCapacitance | None:
    if pin["cap"] is None or not amp["caps"] or None in amp["caps"].values():
        return None
    return InputCapacitance(ac_ground=True, cpd_f=pin["cap"], pcb_f=q.pcb_f,
                            pad_f=q.pad_f, other_f=q.other_f, **amp["caps"])
