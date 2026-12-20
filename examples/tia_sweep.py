"""案例 C。冻结案例 B 选定的阻容，每次只改变一个输入，导出数据与理论曲线。"""

import csv
import json
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib import font_manager
from matplotlib.figure import Figure

if __package__:
    from .tia_design import case_b, design_tia, new_output
else:
    from tia_design import case_b, design_tia, new_output


# 路径、展示名称、从原始值到横轴的倍率。光功率保持案例 B 的 µW 输入单位。
INPUTS = {
    "rf_ohm": ("Rf / kΩ", 1e-3),
    "feedback.external_f": ("外接 Cf / pF", 1e12),
    "capacitance.cpd_f": ("Cpd / pF", 1e12),
    "capacitance.pcb_f": ("PCB / pF", 1e12),
    "opamp.gbw_hz": ("GBW / MHz", 1e-6),
    "noise.en_v_sqrt_hz": ("en / nV/√Hz", 1e9),
    "noise.in_a_sqrt_hz": ("in / pA/√Hz", 1e12),
    "power.minimum": ("光功率 / µW", 1),
}
METRICS = {
    "dc_gain_ohm": ("直流跨阻 / kΩ", 1e-3),
    "bandwidth_hz": ("带宽 / MHz", 1e-6),
    "peaking_db": ("峰化 / dB", 1),
    "phase_margin_deg": ("相位裕度 / °", 1),
    "output_rms_v": ("输出噪声 / µV", 1e6),
    "snr_min_db": ("SNR / dB", 1),
    "dynamic_range_db": ("光动态范围 / dB", 1),
}
BLUE, TEAL, RED = "#214F89", "#007D73", "#C44518"


def sweep(request, base) -> tuple[list[dict], list[dict]]:
    """重新校验每个输入并调用完整分析，保留所有失败项以及 Cf 对比曲线。"""
    if request.power.unit != "uW":
        raise ValueError("案例 C 沿用案例 B 的 uW 单位")
    rows, curves = [], []
    for path, (label, scale) in INPUTS.items():
        data = request.model_dump()
        data["rf_ohm"] = base.dc.rf_ohm
        data["feedback"]["external_f"] = base.feedback.external_f
        prefix, _, key = path.rpartition(".")
        block = data[prefix] if prefix else data
        nominal = block[key]
        values = [nominal * f for f in (0.25, 0.5, 0.75, 1, 1.25, 1.5, 2)]
        if path == "rf_ohm":
            values = [100e3, 130e3, 160e3, 180e3, 200e3, 210e3, nominal]
        elif path == "feedback.external_f":
            values[0] = 0.0  # 只保留反馈寄生
        elif path == "power.minimum":
            values = list(range(1, 11))

        for value in values:
            block[key] = value
            result = design_tia(type(request).model_validate(data), alternatives=False)
            ac, perf = result.frequency, result.performance
            rows.append({
                "parameter": path, "label": label, "x": value * scale, "baseline": value == nominal,
                "power_w": result.noise.power_w, "v_out_v": result.dc.v_min_v,
                "zero_v": result.dc.zero_v,
                "rf_ohm": result.dc.rf_ohm, "cin_f": result.cin_f,
                "external_f": result.feedback.external_f, "effective_f": result.feedback.effective_f,
                "dc_gain_ohm": ac.dc_gain_ohm, "bandwidth_hz": ac.bandwidth_hz,
                "peaking_db": ac.peaking_db, "phase_margin_deg": ac.phase_margin_deg,
                "output_rms_v": result.noise.output_rms_v, "snr_min_db": perf.snr_min_db,
                "dynamic_range_db": perf.dynamic_range_db, "margin_v": perf.margin_v,
                "failed": ", ".join(c.name for c in result.checks if c.status == "FAIL"),
                "unknown": ", ".join(c.name for c in result.checks if c.status == "INSUFFICIENT_DATA"),
                "warnings": ", ".join(c.name for c in result.checks if c.status == "WARNING"),
            })
            if path == "feedback.external_f":
                curves.extend({
                    "external_f": value, "effective_f": result.feedback.effective_f,
                    "baseline": value == nominal, "frequency_hz": f, "zt_ohm": z,
                } for f, z in zip(ac.curve.frequency_hz, ac.curve.zt_ohm, strict=True))
    return rows, curves


def save_data(folder: Path, request, base, rows: list[dict], curves: list[dict]) -> None:
    """保存基准的完整输入和频响、分源噪声、全部扫描结果及补偿曲线。"""
    payload = {
        "note": "合成单极点模型。x 单位见 label。输出、噪声和 SNR 取功率下限，最大功率固定。",
        "input": request.model_dump(mode="json"), "base": base.model_dump(mode="json"),
        "sweep": rows,
    }
    (folder / "sweep.json").write_text(
        json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8",
    )
    for name, records in (("sweep", rows), ("feedback", curves)):
        with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(records[0]))
            writer.writeheader()
            writer.writerows(records)


def panel(title: str, height: float = 4.3, width: float = 12) -> Figure:
    fig = Figure(figsize=(width, height), layout="constrained")
    fig.suptitle(f"{title}    ·    合成参数，单主极点理论模型", fontsize=14, fontweight="bold")
    return fig


def frequency_plots(folder: Path, request, ac, curves: list[dict]) -> None:
    """按同一模型的交越和半功率频率标注，不从绘图采样点重估。"""
    c = ac.curve
    f = np.asarray(c.frequency_hz)
    cross, bw = ac.crossover_hz, ac.bandwidth_hz
    fig = panel("跨阻频率响应与环路交越", 8)
    (mag, phase), (gains, compare) = fig.subplots(2, 2)
    mag.semilogx(f, np.asarray(c.zt_ohm) * 1e-3, color=BLUE)
    mag.axvline(request.bandwidth_hz, ls=":", color=TEAL,
                label=f"目标 {request.bandwidth_hz / 1e6:g} MHz")
    mag.axvline(bw, ls="--", color=RED, label=f"半功率 {bw / 1e6:.3f} MHz")
    mag.set(ylabel="|Zt| / kΩ", title=f"幅频响应    峰化 {ac.peaking_db:.4g} dB（{ac.peak_hz / 1e3:.2f} kHz）")
    phase.semilogx(f, c.phase_deg, color=BLUE)
    phase.axvline(bw, ls="--", color=RED)
    phase.set(ylabel="相位 / °", title="跨阻相频响应（含反相）")
    gains.semilogx(f, c.open_loop_db, label="开环增益 A", color=BLUE)
    gains.semilogx(f, c.noise_gain_db, label="噪声增益 NG", color=TEAL)
    gains.axvline(cross, ls="--", color=RED, label=f"交越 {cross / 1e6:.3f} MHz")
    gains.set(ylabel="幅值 / dB", title="开环增益与噪声增益")
    for cf in sorted({r["external_f"] for r in curves}):
        values = [r for r in curves if r["external_f"] == cf]
        ref = values[0]["baseline"]
        label = f'{values[0]["effective_f"] * 1e12:.3g} pF'
        compare.semilogx([r["frequency_hz"] for r in values], [r["zt_ohm"] / 1e3 for r in values],
                         lw=2.4 if ref else 1.4, label=label + ("（B）" if ref else ""))
    compare.set(ylabel="|Zt| / kΩ", title="有效反馈电容 Cf（含寄生）")
    for ax in fig.axes:
        ax.set(xlabel="频率 / Hz", xlim=(bw / 100, bw * 100))
        if ax is not phase:
            ax.legend()
    fig.savefig(folder / "frequency.png")

    fig = panel("环路增益 Bode 图", 7, 9)
    gain, phase = fig.subplots(2, 1, sharex=True)
    gain.semilogx(f, c.loop_db, color=BLUE)
    gain.axhline(0, ls=":", color=TEAL)
    gain.scatter(cross, 0, color=RED, zorder=3)
    gain.set(ylabel="|T| / dB", title=f"单位增益交越 {cross / 1e6:.3f} MHz")
    phase.semilogx(f, c.loop_phase_deg, color=BLUE)
    phase.axhline(-180, ls=":", color=TEAL)
    phase.annotate("", (cross, -180 + ac.phase_margin_deg), (cross, -180),
                   arrowprops={"arrowstyle": "<->", "color": RED, "lw": 2})
    phase.set(xlabel="频率 / Hz", ylabel="环路相位 / °",
              title=f"相位裕度 {ac.phase_margin_deg:.2f}°    目标 ≥ {request.phase_margin_deg:g}°")
    for ax in fig.axes:
        ax.axvline(cross, color=RED, ls="--", lw=1)
    fig.savefig(folder / "loop.png")


def noise_plots(folder: Path, noise) -> None:
    names = {
        "photo_shot": "光生散粒", "dark_shot": "暗电流散粒", "feedback": "反馈电阻",
        "shunt": "并联电阻", "inverting": "反相电流", "voltage": "运放电压",
        "reference": "参考源", "bias": "偏置网络", "noninverting": "同相电流",
    }
    fig = panel(f"噪声分析    {noise.power_w * 1e6:g} µW", 5.4)
    spectrum, rms = fig.subplots(1, 2)
    f = noise.frequency_hz
    for key, source in noise.sources.items():
        if source.rms_v > 0:
            spectrum.loglog(f, np.asarray(source.output_asd_v_sqrt_hz) * 1e9,
                            label=f"{names[key]}  {100 * source.variance_fraction:.3g}%", lw=1.4)
    spectrum.loglog(f, np.asarray(noise.output_asd_v_sqrt_hz) * 1e9, color="black", label="总计")
    spectrum.set(title="单边输出噪声谱", xlabel="频率 / Hz", ylabel="ASD / nV/√Hz")
    fig.legend(ncols=5, loc="outside lower center", title="占输出总方差的比例")
    rms.semilogx(f, np.asarray(noise.cumulative_rms_v) * 1e6, color=TEAL)
    rms.scatter(f[-1], noise.output_rms_v * 1e6, color=RED)
    rms.set(xlabel="积分上限 / Hz", ylabel="累计 RMS / µV",
            title=f"从 {f[0]:g} Hz 积分至 {f[-1] / 1e6:g} MHz    {noise.output_rms_v * 1e6:.2f} µV")
    fig.savefig(folder / "noise.png")


def sweep_plots(folder: Path, request, rows: list[dict]) -> None:
    groups = {path: [r for r in rows if r["parameter"] == path] for path in INPUTS}
    fig = panel("带宽、补偿与光功率", 7.5)
    (bw, peak), (voltage, snr) = fig.subplots(2, 2)
    pd = groups["capacitance.cpd_f"]
    bw.plot([r["cin_f"] * 1e12 for r in pd], [r["bandwidth_hz"] / 1e6 for r in pd], "o-", color=BLUE)
    bw.axhline(request.bandwidth_hz / 1e6, ls="--", color=RED,
               label=f"目标下限 {request.bandwidth_hz / 1e6:g} MHz")
    bw.set(xlabel="Cin / pF", ylabel="带宽 / MHz", title="仅改变结电容，保持反馈网络不变")
    bw.legend(loc="center right")
    cf = groups["feedback.external_f"]
    peak.plot([r["effective_f"] * 1e12 for r in cf], [r["peaking_db"] for r in cf], "o-", color=BLUE)
    peak.axhline(request.peaking_db, ls="--", color=RED, label=f"峰化上限 {request.peaking_db:g} dB")
    peak.set(xlabel="有效 Cf / pF", ylabel="峰化 / dB", title="仅改变外接反馈电容")
    peak.legend()
    power = groups["power.minimum"]
    x = [r["x"] for r in power]
    voltage.plot(x, [r["v_out_v"] for r in power], "o-", color=BLUE)
    bound = power[0]["zero_v"] + (-1 if request.direction == "in" else 1) * request.target_v
    voltage.axhline(bound, ls="--", color=RED, label=f"距零光 {request.target_v:g} V 的边界")
    voltage.legend(loc="upper right")
    voltage.set(xlabel="光功率 / µW", ylabel="输出 / V", title="对地输出电压")
    snr.plot(x, [r["snr_min_db"] for r in power], "o-", color=TEAL)
    snr.set(xlabel="光功率 / µW", ylabel="SNR / dB", title="直流信号与积分噪声之比")
    fig.savefig(folder / "tradeoffs.png")

    fig = panel("单变量扫描    每格独立纵轴，橙点为案例 B 的工作点", 14, 21)
    axes = fig.subplots(len(INPUTS), len(METRICS))
    for i, (path, values) in enumerate(groups.items()):
        x = [r["x"] for r in values]
        idx = next(k for k, r in enumerate(values) if r["baseline"])
        for j, (metric, (label, scale)) in enumerate(METRICS.items()):
            ax = axes[i, j]
            y = [r[metric] * scale for r in values]
            ax.plot(x, y, ".-", color=BLUE)
            ax.scatter(x[idx], y[idx], color=RED, zorder=3)
            ax.set_xticks([min(x), max(x)], [f"{v:.3g}" for v in (min(x), max(x))])
            ticks = sorted(set(y)) if min(y) == max(y) else [min(y), max(y)]
            ax.set_yticks(ticks, [f"{v:.4g}" for v in ticks])
            ax.tick_params(labelsize=9)
            if i == 0:
                ax.set_title(label)
            if j == 0:
                ax.set_ylabel(INPUTS[path][0], fontweight="bold")
    fig.savefig(folder / "sweep.png")


def main() -> None:
    request = case_b()
    base = design_tia(request, alternatives=False)
    rows, curves = sweep(request, base)
    folder = new_output("sweep")
    save_data(folder, request, base, rows, curves)
    print(f"{len(rows)} 组理论分析数据已写入 {folder}")
    available = font_manager.get_font_names()
    fonts = ["Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "SimHei", "PingFang SC"]
    font = next((name for name in fonts if name in available), None)
    if not font:
        raise RuntimeError("请安装 Noto Sans CJK SC 等中文字体后重新运行绘图示例")
    with mpl.rc_context({
        "font.family": [font, "DejaVu Sans"], "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
        "grid.alpha": 0.25, "legend.fontsize": 9, "savefig.dpi": 150,
    }):
        frequency_plots(folder, request, base.frequency, curves)
        noise_plots(folder, base.noise)
        sweep_plots(folder, request, rows)
    print("已生成 5 张图。扫描中的约束失败见 sweep.csv 的 failed 列。")


if __name__ == "__main__":
    main()
