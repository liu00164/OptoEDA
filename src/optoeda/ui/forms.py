"""离线输入。装载案例只改变控件值，不创建记录，不调用模型或专业软件。"""

from decimal import Decimal, InvalidOperation
from math import isfinite

import streamlit as st
from pydantic import ValidationError

from examples.frontend import example
from examples.tia_design import case_a, case_b
from optoeda.agent.quantities import Draft


CASES = {
    "光生电流": "photocurrent", "合成 TIA": "tia", "器件选型": "select",
    "良品核查": "check_good", "断脚核查": "check_fault", "历史对照": "history",
}
TARGETS = {
    "baseline": "相对零光变化量上限", "span": "两端差上限",
    "absolute": "对地电压", None: "未确认，请澄清",
}
NODES = {"anode": "阳极接求和端", "cathode": "阴极接求和端", None: "未确认"}
UNITS = ["µW", "nW", "pW", "mW", "W", None]
WORKING_POINT = ("temperature_k", "temperature_c", "wavelength_nm", "node",
                 "reference_v", "other_v", "supply_v")


def defaults(action):
    """从同一来源装载。选型从严格、300 K、全部型号开始，显式选择才放宽。"""
    a = case_a()
    values = dict(minimum=a.power.minimum, maximum=a.power.maximum, unit="µW",
                  responsivity_a_per_w=a.responsivity_a_per_w)
    if action == "photocurrent":
        return values
    b = case_b()
    q = example()
    values.update(
        wavelength_nm=q.wavelength_nm, supply_v=q.supply_v, reference_v=q.reference_v,
        other_v=q.other_v, temperature_k=b.noise.temperature_k, node=q.node,
        target=q.target, target_v=q.target_v, load_ohm=q.load_ohm, load_pf=q.load_f * 1e12,
        bandwidth_hz=q.bandwidth_hz, series=q.series, parasitic_pf=q.feedback.parasitic_f * 1e12,
        phase_margin_deg=q.phase_margin_deg, peaking_db=q.peaking_db, low_hz=q.low_hz,
        high_hz=q.high_hz, detection_snr=q.detection_snr, snr_min_db=q.snr_min_db,
        dynamic_range_db=q.dynamic_range_db, pcb_pf=q.pcb_f * 1e12, pad_pf=q.pad_f * 1e12,
        other_pf=q.other_f * 1e12,
    )
    if action == "select":
        values.pop("responsivity_a_per_w")
    return values


def _number(raw):
    if not raw.strip():
        return None
    try:
        dec = Decimal(raw.strip())
        value = float(dec)
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError("请输入数值，单位按字段标注。") from None
    if not isfinite(value) or (not value and dec):
        raise ValueError("请输入可表示的有限数值。")
    return value


def _draft(action, base, values):
    """合成 B 只提交变更项。缺省时保留案例来源，不把空字段当成零。"""
    p = {k: values[k] for k in ("minimum", "maximum", "unit") if values.get(k) is not None}
    values = {k: v for k, v in values.items() if k not in ("minimum", "maximum", "unit")}
    if action == "tia":
        if len(p) != 3 or any(v is None for k, v in values.items() if k in base):
            raise ValueError("合成 B 的既有条件不可留空。请填完整，或改用器件选型澄清需求。")
        changed = {k: v for k, v in values.items() if v != base.get(k)}
        if any(p[k] != base[k] for k in p):
            changed["power"] = p
        if any(k in changed for k in WORKING_POINT):
            if not values.get("confirm_response"):
                raise ValueError("工作点已改变，请重新核实该工作点的绝对响应度并勾选确认。")
            changed["responsivity_a_per_w"] = values["responsivity_a_per_w"]
        changed.pop("confirm_response", None)
        return {"preset": "synthetic_b", **changed}
    if action == "select":
        values["preset"] = "external_b"
    return {k: v for k, v in dict(power=p, **values).items() if v is not None}


class Fields:
    def __init__(self, action, key):
        self.action = action
        self.key = key + ":"
        self.base = defaults(action)
        self.raw = {}
        self.errors = []
        self.labels = {}

    def number(self, name, label, placeholder="待补充"):
        self.labels[name] = label
        default = self.base.get(name)
        value = st.text_input(label, "" if default is None else f"{default:.12g}",
                              placeholder=placeholder, key=self.key + name, max_chars=32)
        try:
            self.raw[name] = _number(value)
        except ValueError as exc:
            self.raw[name] = None
            self.errors.append(f"{label} · {exc}")
            st.error(str(exc))

    def pair(self, *items):
        for column, args in zip(st.columns(len(items)), items):
            with column:
                self.number(*args)

    def choice(self, name, label, options):
        keys = list(options)
        index = keys.index(self.base[name]) if name in self.base else 0
        self.raw[name] = st.selectbox(label, keys, index=index, key=self.key + name,
                                      format_func=options.__getitem__)

    def optical(self):
        self.pair(("minimum", "功率下限"), ("maximum", "功率上限"))
        left, right = st.columns(2)
        with left:
            self.choice("unit", "功率单位", {u: u or "未确认" for u in UNITS})
        with right:
            if self.action == "photocurrent":
                self.number("responsivity_a_per_w", "响应度 (A/W)")
            else:
                self.number("wavelength_nm", "波长 (nm)")
        if self.action == "photocurrent":
            self.number("wavelength_nm", "真空波长 (nm，可选)", "不校验外量子效率")
            st.caption("输入探测器有效面上的功率和该工作点的绝对响应度。仅估算光生电流，不含暗电流。")

    def conditions(self):
        select = self.action == "select"
        if select:
            st.caption("已加载案例 B 外部约束。按库中原厂证据选型，默认严格匹配。")
        else:
            self.number("responsivity_a_per_w", "响应度 (A/W)")
            st.caption("合成 B 含运放、PIN、噪声与公差假设。修改工况后需重新确认响应度。")
        with st.expander("供电、偏置与输出", expanded=select):
            self.pair(("supply_v", "单电源 (V)"), ("reference_v", "低阻参考 (V)"))
            a, b = st.columns(2)
            with a:
                self.choice("node", "电极方向", NODES)
            with b:
                self.number("other_v", "另一极电压 (V)")
            self.choice("target", "输出基准", TARGETS)
            if self.raw["target"] == "absolute":
                self.choice("absolute_limit", "对地限值", {None: "请选择", "max": "上限", "min": "下限"})
                if not self.raw["absolute_limit"]:
                    self.errors.append("输出基准 · 请指定对地电压上限或下限。")
            self.number("target_v", "目标电压 (V)")
        with st.expander("温度、带宽与负载", expanded=select):
            a, b = st.columns(2)
            with a:
                unit = st.selectbox("温度单位", ["K", "°C"], key=self.key + "temperature_unit")
            with b:
                if unit == "K":
                    self.number("temperature_k", "温度 (K)")
                else:
                    self.number("temperature_c", "温度 (°C)", "需重新输入")
                    if self.raw["temperature_c"] is None:
                        self.errors.append("温度 · 切换单位后请重新填写，25 °C 对应 298.15 K。")
            self.number("bandwidth_hz", "带宽下限 (Hz)")
            self.pair(("load_ohm", "负载 (Ω)"), ("load_pf", "并联负载 (pF)"))
        with st.expander("反馈与输入寄生"):
            st.caption("仅固定值可留空自动选择。所有电容单位均为 pF，1 nF = 1000 pF。")
            self.pair(("rf_ohm", "固定 Rf (Ω)", "自动"), ("external_pf", "外接 Cf (pF)", "自动"))
            self.pair(("rf_min_ohm", "Rf 下限 (Ω)", "无附加限制"), ("rf_max_ohm", "Rf 上限 (Ω)", "无附加限制"))
            self.choice("series", "标准阻值系列", {"E24": "E24", "E96": "E96"})
            self.pair(("parasitic_pf", "反馈寄生 (pF)"), ("pcb_pf", "PCB (pF)"))
            self.pair(("pad_pf", "焊盘 (pF)"), ("other_pf", "其他输入 (pF)"))
        with st.expander("噪声与稳定性"):
            self.pair(("low_hz", "积分下限 (Hz)"), ("high_hz", "积分上限 (Hz)"))
            self.pair(("phase_margin_deg", "相位裕度下限 (°)"), ("peaking_db", "峰化上限 (dB)"))
            self.pair(("snr_min_db", "SNR 下限 (dB)"), ("dynamic_range_db", "动态范围下限 (dB)"))
            self.number("detection_snr", "检测幅比")
        if select:
            for name, label in (("pins", "PIN 订货号"), ("amps", "运放订货号")):
                parts = st.text_input(label, placeholder="留空查全部，多项用逗号分隔",
                                      key=self.key + name, max_chars=1300).strip()
                if parts:
                    self.raw[name] = [part.strip() for part in parts.replace("，", ",").split(",")]
            self.raw["conditional"] = st.checkbox("允许条件试算", key=self.key + "conditional",
                                                   help="仅供评审。温度仍须一致，不等于器件合格。")
            if self.raw["conditional"]:
                for assumption in example().assumptions[4:]:
                    st.caption(assumption)
            for name in ("low_hz", "high_hz", "phase_margin_deg", "peaking_db", "pcb_pf",
                         "pad_pf", "other_pf", "parasitic_pf", "detection_snr", "snr_min_db",
                         "dynamic_range_db"):
                if self.raw[name] is None:
                    self.errors.append(f"{self.labels[name]} · 案例 B 外部约束需明确数值。")
        elif any(self.base.get(k) != self.raw.get(k) for k in WORKING_POINT):
            # 只在同一工作点、同一响应度的重跑中保留确认。K 与 °C 分别绑定。
            point = tuple(self.raw.get(k) for k in (*WORKING_POINT, "responsivity_a_per_w"))
            self.raw["confirm_response"] = st.checkbox("已核实新工作点的响应度",
                                                       key=f"{self.key}confirm:{point}")

    def collect(self):
        self.optical()
        if self.action != "photocurrent":
            self.conditions()
        if self.errors:
            raise ValueError("\n".join(self.errors))
        try:
            draft = _draft(self.action, self.base, self.raw)
            return Draft.model_validate(draft).model_dump(mode="json", exclude_none=True)
        except ValidationError as exc:
            issue = exc.errors(include_input=False, include_url=False)[0]
            field = str(issue["loc"][-1]) if issue["loc"] else "输入条件"
            hint = {"greater_than_equal": "需大于或等于", "greater_than": "需大于",
                    "less_than_equal": "需小于或等于"}.get(issue["type"])
            text = hint + str(next(iter(issue["ctx"].values()))) if hint else issue["msg"]
            raise ValueError(f"{self.labels.get(field, field)} · {text}") from None
