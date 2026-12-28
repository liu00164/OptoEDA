"""F-06、08、09、16。端点和控制指令均固定，外部数据仅作有限实数。"""

from math import isfinite, pi, sqrt

from scipy.constants import Boltzmann

from optoeda.core.photodiode import photocurrent, shot_noise_density
from optoeda.core.tia import TIADesignResult, design_tia

AC_A = 1e-6
DELAY, EDGE, WIDTH, END = 2e-6, 20e-9, 5e-6, 12e-6
RETURN = DELAY + EDGE + WIDTH
WINDOW = 0.5e-6
CALIBRATION = """OptoEDA 100k thermal
.temp 2.685e1
Iph 0 out DC 1e-6 AC 1e-6
Rf out 0 1e5
.noise v(out) Iph dec 200 1e1 1e7
.end
"""


def num(value):
    if isinstance(value, bool) or not isfinite(value):
        raise ValueError("需要有限 SI 数值")
    return f"{value:.16e}"


def freeze_design(request):
    """明确采用阶段 2 的合成假设。真实选型还须独立验证器件和库指纹。"""
    result = design_tia(request, alternatives=False)
    if result.feedback is None:
        raise ValueError("未取得反馈解")
    x = result.inputs.model_dump(mode="json")
    fixed = x | {"rf_ohm": result.dc.rf_ohm, "feedback": x["feedback"] | {
        "external_f": result.feedback.external_f}}
    r = design_tia(fixed, alternatives=False)
    if r.model != result.model or r.dc.rf_ohm != result.dc.rf_ohm:
        raise ValueError("冻结阻容后与原解不一致")
    validate(r)
    return dict(inputs=x, fixed_inputs=fixed, status=result.verdict,
                theory=r.model_dump(mode="json"), diagnostic=True, pin=None, amp=None)


def validate(r: TIADesignResult):
    x = r.inputs
    if (not x.supply_v or x.supply_v[0] != 0 or x.reference_v is None
            or not 0 < x.reference_v < x.supply_v[1] or x.direction != "in"
            or x.target != "baseline" or not x.load_ohm or x.load_f is None
            or x.dark_current_a is None or not x.noise or not x.noise.temperature_k
            or not x.noise.low_hz or not r.model or not r.frequency.stable
            or x.opamp.extra_poles_hz or x.rf_ohm is None or x.feedback.external_f is None
            or x.capacitance.cdiff_f is None or not x.bandwidth_hz):
        raise ValueError("要求单电源、阳极求和、阴极接正轨、零光基准及完整单极点工作条件")
    if x.rf_ohm < x.rf_min_ohm or (x.rf_max_ohm is not None and x.rf_ohm > x.rf_max_ohm):
        raise ValueError("固定 Rf 超出指定阻值范围")
    lo, hi = x.power.watts()
    if hi <= lo or not lo:
        raise ValueError("阶跃需要两个不同的正功率")
    for margin in (r.dc.common_mode_margin_v, r.dc.saturation_margin_v, r.dc.supply_margin_v):
        if margin is not None and margin < 0:
            raise ValueError("共模、线性范围或供电越界")
    if any(c.name == "drive" and c.status == "FAIL" for c in r.checks):
        raise ValueError("静态驱动越界")


def _white(lines, name, terminals, density, temp, *, current=False):
    """独立热噪声转换器。电流并联注入，电压串联，均不在 DC 注入。"""
    if not density:
        if not current:
            lines.append(f"V{name} {terminals} 0")
        return
    gain = density / sqrt(4 * Boltzmann * temp * 1000)
    lines.extend((f"Rn{name} n{name} 0 1e3",
                  f"{'G' if current else 'E'}{name} {terminals} n{name} 0 {num(gain)}"))


def deck(r, analysis, *, high=False, dark=False, fine=True, library=None):
    validate(r)
    x = r.inputs
    m, n, c, a = r.model, x.noise, x.capacitance, x.opamp
    t = n.temperature_k
    lo, hi = [photocurrent(p, x.responsivity_a_per_w) for p in x.power.watts()]
    photo = 0 if dark else hi if high else lo
    stimulus = f"DC {num(photo)} AC {num(AC_A)}"
    if analysis == "tran":
        stimulus += " PULSE(" + " ".join(map(num, (lo, hi, DELAY, EDGE, EDGE, WIDTH, 2*END))) + ")"
    lines = ["OptoEDA PIN TIA", f".temp {num(t - 273.15)}",
             ".options reltol=1e-6 vntol=1e-9 abstol=1e-14",
             f"Vdd vdd 0 {num(x.supply_v[1])}", f"Vref quiet 0 {num(x.reference_v)}",
             f"Iph vdd light {stimulus}", "Vsense light sum 0",
             f"Idark vdd sum {num(x.dark_current_a)}",
             f"Rf sum out {num(m.rf_ohm)}", f"Rload out 0 {num(x.load_ohm)}"]
    if m.shunt_ohm:
        lines.append(f"Rsh sum quiet {num(m.shunt_ohm)}")
    caps = {"pd sum vdd": c.cpd_f, "pcb sum 0": c.pcb_f, "pad sum 0": c.pad_f,
            "other sum 0": c.other_f, "ext sum out": x.feedback.external_f,
            "par sum out": x.feedback.parasitic_f, "load out 0": x.load_f}
    # 电压源链保持低阻。信号与噪声分析使用相同的 DC 工作点。
    rb = n.bias_ohm
    _white(lines, "refn", "ref1 quiet", n.reference_v_sqrt_hz, t)
    _white(lines, "rb", "ref2 ref1", sqrt(4*Boltzmann*t*rb) if rb else None, t)
    _white(lines, "plus", "ref ref2",
           n.plus_a_sqrt_hz * rb if not library and rb and n.plus_a_sqrt_hz else None, t)
    _white(lines, "shot", "0 sum", shot_noise_density(photo, 0), t, current=True)
    _white(lines, "darkn", "0 sum", shot_noise_density(0, x.dark_current_a), t, current=True)
    if library:
        lines.extend((".include model.lib", library.instance))
    else:
        caps.update({"diff sum ref": c.cdiff_f, "cm sum 0": c.ccm_f,
                     "pole pole 0": a.a0 / (2*pi*a.gbw_hz*1000)})
        _white(lines, "inv", "0 sum", n.in_a_sqrt_hz, t, current=True)
        _white(lines, "en", "intp vos", n.en_v_sqrt_hz, t)
        lines.extend((f"Vos vos ref {num(a.offset_v or 0)}", f"Ibias sum 0 {num(a.bias_a or 0)}",
                      f"Gpole 0 pole intp sum {num(a.a0/1000)}", "Rpole pole 0 1e3 noisy=0",
                      "Ebuf out 0 pole 0 1e0"))
    lines.extend(f"C{name} {num(value)}" for name, value in caps.items() if value)
    step = num(1e-9 if fine else 2e-9)
    commands = {
        "op": ".save v(out) v(sum) v(vdd) v(ref) i(vdd) i(vsense)" + "\n.op",
        "tf": ".tf v(out) Iph",
        "ac": f".save v(out)\n.ac dec {1000 if fine else 200} 1e1 1e8",
        "tran": f".save v(out) i(vsense)\n.tran {step} {num(END)} 0 {step}",
        "noise": f".noise v(out) Iph dec {1600 if fine else 400} {num(n.low_hz)} {num(n.high_hz)}",
    }
    return "\n".join([*lines, commands[analysis], ".end", ""])
