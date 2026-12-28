"""F-17、F-18。计算只使用当前波形、当前 DC 与明确的理论基准。"""

from math import isclose, sqrt

import numpy as np
from scipy.constants import Boltzmann
from scipy.integrate import cumulative_trapezoid
from scipy.signal import find_peaks

from optoeda.core.photodiode import photocurrent
from optoeda.core.tia_frequency import transfer
from optoeda.core.tia_noise import analyze_noise

from .netlist import AC_A, DELAY, EDGE, END, RETURN, WINDOW


def save(path, **columns):
    matrix = np.column_stack(list(columns.values()))
    if not np.isfinite(matrix).all():
        raise ValueError("导出数据含非有限值")
    np.savetxt(path / "data.csv", matrix, delimiter=",", fmt="%.16e",
               comments="", header=",".join(columns))


def scalar(v):
    if len(v) != 1 or np.iscomplexobj(v) or not np.isfinite(v[0]):
        raise ValueError("预期实数单点")
    return float(v[0])


def axis(f, low, high, density):
    if (np.any(f.imag != 0) or len(f) < 3 or not np.isfinite(f).all()
            or not isclose(f.real[0], low, rel_tol=1e-8)
            or not isclose(f.real[-1], high, rel_tol=1e-8)
            or np.any(f.real <= 0) or np.any(np.diff(f.real) <= 0)
            or np.max(np.diff(np.log10(f.real))) > 1.01 / density):
        raise ValueError("频率轴非递增、截断或分辨率不足")
    return f.real


def op(path, plots, r, point):
    p = plots["Operating Point"]
    out, node, vdd, ref, supply_i, photo = [scalar(p[key]) for key in
        ("v(out)", "v(sum)", "v(vdd)", "v(ref)", "i(vdd)", "i(vsense)")]
    x, dc = r.inputs, r.dc
    power = (0, *x.power.watts())[point]
    expected = (dc.zero_v, dc.v_min_v, dc.v_max_v)[point]
    if (not isclose(vdd, x.supply_v[1], abs_tol=1e-7)
            or not isclose(ref, x.reference_v, abs_tol=1e-7)
            or not isclose(photo, photocurrent(power, x.responsivity_a_per_w), abs_tol=1e-14)):
        raise ValueError("电源、参考或激励与请求不符")
    feedback = (node-out)/x.rf_ohm
    drive = out/x.load_ohm - feedback
    a = x.opamp
    if (not 0 < node < vdd or not 0 < out < vdd
            or a.common_mode_v and not a.common_mode_v[0] <= node <= a.common_mode_v[1]
            or a.output_v and not a.output_v[0] <= out <= a.output_v[1]
            or a.drive_a and abs(drive) > a.drive_a):
        raise ValueError("反偏、共模、摆幅或驱动越界")
    m = dict(power_w=power, photo_a=photo, vdd_v=vdd, reference_v=ref, sum_v=node,
             reverse_v=vdd-node, out_v=out, from_supply_a=-supply_i, feedback_a=feedback,
             load_a=out/x.load_ohm, drive_a=drive, theory_v=expected, error_v=out-expected)
    save(path, **m)
    return m | dict(swing_limit_supplied=a.output_v is not None, drive_limit_supplied=a.drive_a is not None)


def dc_gain(plots):
    z0 = scalar(plots["Transfer Function"]["v(transfer_function)"])
    if z0 >= 0:
        raise ValueError("低频跨阻极性不符")
    return dict(zt_ohm=z0)


def phase(z):
    angle = np.unwrap(np.angle(z)) * 180 / np.pi
    return angle - 360 * round((angle[0] + 180) / 360)


def crossings(f, mag, z0):
    if not np.isfinite(mag).all() or np.any(mag <= 0) or not abs(z0):
        raise ValueError("增益不支持 dB 计量")
    y = 20*np.log10(sqrt(2)*mag/abs(z0))
    hits = []
    # 跳过阈值上的点看两侧符号，排除相切。连续等值区没有唯一交点。
    nonzero = np.flatnonzero(abs(y) > 1e-12)
    for j, k in zip(nonzero[:-1], nonzero[1:], strict=True):
        if (y[j] < 0) == (y[k] < 0):
            continue
        if k-j > 2:
            raise ValueError("半功率平台，交点不唯一")
        t = y[j] / (y[j]-y[k])
        hz = f[j+1] if k-j == 2 else f[j]*(f[k]/f[j])**t
        hits.append(dict(hz=float(hz), down=bool(y[k] < 0),
                         lower_hz=float(f[j]), upper_hz=float(f[k])))
    if not hits or not hits[0]["down"] or y[-1] > -3:
        raise ValueError("无首次下降交点或衰减段不足")
    return hits


def ac(path, plots, r, z0, fine):
    p = plots["AC Analysis"]
    f = axis(p["frequency"], 10, 1e8, 1000 if fine else 200)
    z = p["v(out)"]/AC_A
    if not np.iscomplexobj(z) or z[0].real >= 0 or abs(z[0]/z0-1) > .001:
        raise ValueError("缺相量、符号不符或低频未逼近 .tf")
    mag = abs(z)
    hits = crossings(f, mag, z0)
    angle = phase(z)
    theory = transfer(r.model, f).zt
    delta = (angle - phase(theory) + 180) % 360 - 180
    save(path, frequency_hz=f, real_ohm=z.real, imag_ohm=z.imag, magnitude_ohm=mag,
         db_ohm=20*np.log10(mag), phase_deg=angle, theory_ohm=abs(theory),
         theory_phase_deg=phase(theory), phase_error_deg=delta)
    peak = int(mag.argmax())
    target = r.inputs.bandwidth_hz
    bracket = hits[0]
    return dict(crossings=hits, bandwidth_hz=bracket["hz"],
                bandwidth_relative=bracket["hz"]/r.frequency.bandwidth_hz-1,
                bandwidth_met=True if bracket["lower_hz"] >= target else
                False if bracket["upper_hz"] < target else None,
                peak_hz=f[peak] if mag[peak] > abs(z0) else 0,
                peaking_db=20*np.log10(max(1, mag[peak]/abs(z0))),
                gain_relative=abs(z0)/r.frequency.dc_gain_ohm-1,
                max_phase_error_deg=float(abs(delta).max()),
                max_complex_relative=float(abs(z/theory-1).max()),
                low_gain_ohm=float(z[0].real), pm_deg=None, gm_db=None, points=len(f))


def edge(t, y, start, stop, va, vb):
    if va == vb:
        raise ValueError("零步幅")
    mask = (t >= start-1e-15) & (t < stop)
    time = t[mask] - start
    x = (y[mask]-va)/(vb-va)
    if len(x) < 3 or time[-1] < stop-start-WINDOW/2:
        raise ValueError("未覆盖稳态窗口")
    times = []
    for level in (.1, .9):
        idx = np.flatnonzero((x[1:] >= level) & (x[:-1] < level))
        if not idx.size:
            raise ValueError(f"未过 {level:g} 阈值")
        j = idx[0]
        times.append(time[j] + (time[j+1]-time[j])*(level-x[j])/(x[j+1]-x[j]))
    bad = np.flatnonzero(abs(x-1) > .01)
    if not bad.size or bad[-1]+1 >= len(x) or time[bad[-1]+1] > stop-start-WINDOW:
        raise ValueError("未在 ±1% 带内持续建立")
    tail = abs(y[mask][time >= stop-start-WINDOW]-vb)
    after = np.flatnonzero(x >= 1)
    peaks = []
    if after.size:
        for sign in (-1, 1):
            indices = find_peaks(sign*x, prominence=1e-4)[0]
            peaks.extend(int(i) for i in indices if i >= after[0] and sign*(x[i]-1) > 1e-4)
    return dict(t10_s=times[0], t90_s=times[1], duration_s=times[1]-times[0],
                settling_s=time[bad[-1]+1], overshoot_v=max(0, x.max()-1)*abs(vb-va),
                ringing_extrema_s=[time[i] for i in sorted(peaks)],
                steady_error_v=float(tail.max()))


def transient(path, plots, r, low, high, fine):
    p = plots["Transient Analysis"]
    t, y, i = p["time"], p["v(out)"], p["i(vsense)"]
    dt = np.diff(t)
    step = 1e-9 if fine else 2e-9
    if (len(t) < 3 or t[0] != 0 or not isclose(t[-1], END) or np.any(dt < 0)
            or np.max(dt) > step*1.001):
        raise ValueError("时间轴或最大步长不符")
    # 同一时刻采用最后一条收敛解，原文件完整保留。
    keep = np.r_[dt > 0, True]
    t, y, i = t[keep], y[keep], i[keep]
    power = i/r.inputs.responsivity_a_per_w
    save(path, time_s=t, power_w=power, current_a=i, out_v=y)
    lo, hi = r.inputs.power.watts()
    expected = np.interp(t, [DELAY, DELAY+EDGE, RETURN, RETURN+EDGE], [lo, hi, hi, lo])
    if not np.allclose(power, expected, atol=1e-15, rtol=1e-7) or high >= low:
        raise ValueError("瞬态光激励或输出方向异常")
    left, right = r.inputs.opamp.output_v or r.inputs.supply_v
    if y.min() <= left or y.max() >= right:
        raise ValueError("触及电源或已知摆幅，疑似削顶")
    return dict(fall=edge(t, y, DELAY, RETURN, low, high),
                rise=edge(t, y, RETURN, END, high, low),
                initial_error_v=float(abs(y[(t >= DELAY-WINDOW) & (t < DELAY)]-low).max()),
                start_s=DELAY, return_s=RETURN, edge_s=EDGE, max_step_s=step, end_s=END,
                window_s=WINDOW, settling_fraction=.01, duplicates=int((~keep).sum()),
                min_v=float(y.min()), max_v=float(y.max()))


def integrate(f, asd):
    if np.any(asd < 0) or not np.isfinite(asd).all() or np.any(np.diff(f) <= 0):
        raise ValueError("ASD 或积分坐标无效")
    return np.sqrt(cumulative_trapezoid(asd**2, f, initial=0))


def noise(path, plots, r=None, *, high=False, fine=True, gain=None, macro=False):
    p = plots["Noise Spectral Density Curves"]
    q = plots["Integrated Noise"]
    n = r.inputs.noise if r else None
    f = axis(p["frequency"], n.low_hz if n else 10, n.high_hz if n else 1e7,
             (1600 if fine else 400) if r else 200)
    v, i = p["onoise_spectrum"], p["inoise_spectrum"]
    cumulative = integrate(f, v)
    rms, irms = cumulative[-1], integrate(f, i)[-1]
    total, itotal = scalar(q["v(onoise_total)"]), scalar(q["i(inoise_total)"])
    if min(total, itotal) <= 0 or abs(rms/total-1) > .02 or abs(irms/itotal-1) > .02:
        raise ValueError("谱积分与工具积分不符")
    save(path, frequency_hz=f, asd_v_sqrt_hz=v, psd_v2_hz=v**2,
         input_asd_a_sqrt_hz=i, cumulative_v=cumulative)
    info = dict(rms_v=rms, tool_v=total, input_rms_a=irms, tool_a=itotal,
                integral_relative=rms/total-1, input_integral_relative=irms/itotal-1,
                dc_equivalent_a=rms/abs(gain) if gain else None,
                points=len(f))
    if not r:
        expected = sqrt(4*Boltzmann*300*1e5*(1e7-10))
        if abs(rms/expected-1) > 1e-4 or not np.allclose(v/1e5, i, atol=0, rtol=1e-6):
            raise ValueError("电阻热噪声标定失败")
        return info | dict(expected_v=expected, relative=rms/expected-1)
    x = r.inputs
    power = x.power.watts()[int(high)]
    info.update(power_w=power, same_sources=not macro)
    if macro:
        return info
    kwargs = dict(responsivity_a_per_w=x.responsivity_a_per_w, power_w=power,
                  dark_current_a=x.dark_current_a, cdiff_f=x.capacitance.cdiff_f)
    white = n.model_copy(update={k: 0 for k in ("en_corner_hz", "in_corner_hz", "plus_corner_hz")
                                 if getattr(n, k) is not None})
    matched = analyze_noise(r.model, white, **kwargs)
    full = analyze_noise(r.model, n, **kwargs)
    flicker = max(0, full.output_rms_v**2-matched.output_rms_v**2)
    return info | dict(theory_white_v=matched.output_rms_v, theory_known_v=full.output_rms_v,
                       noise_relative=rms/matched.output_rms_v-1,
                       white_sources_v={k: s.rms_v for k, s in matched.sources.items()},
                       missing=full.missing, theory_flicker_v2=flicker,
                       hybrid_known_v=sqrt(rms**2+flicker))
