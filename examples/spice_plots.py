"""仅读取本轮通过分析检查的波形。缺失项不画替代曲线。"""

import json
from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib import font_manager
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

INK, MUTED, LIMIT = "#17344C", "#526B7F", "#B44326"
MODELS = {"equivalent": ("等效 SPICE", "#007C71"), "TI": ("TI 运放 + 等效 PIN", "#8250A0")}
LABELS = {"ac": "交流", "tran": "瞬态", "noise_low": "低端噪声"}


def _read(folder):
    design, runs = None, {}
    for model in MODELS:
        path = folder / model
        if not (path / "summary.json").is_file() or not (path / "design.json").is_file():
            continue
        summary = json.loads((path / "summary.json").read_text(encoding="utf-8"))
        if not summary.get("metrics") or summary.get("model") != model:
            continue
        current = json.loads((path / "design.json").read_text(encoding="utf-8"))
        if design and current["fixed_inputs"] != design["fixed_inputs"]:
            raise ValueError(f"{folder.name} 模型间输入不一致，拒绝叠图")
        design = current
        runs[model] = summary
    return design, runs


def _frame(title, conditions, runs, *, wide=False):
    fig = Figure(figsize=(16 if wide else 13, 8 if wide else 6))
    fig.text(.05, .933, title, color=INK, fontsize=19, weight="bold")
    fig.text(.05, .874, conditions, fontsize=11.5, color=MUTED)
    keys = [Line2D([], [], marker="o", ls="", mfc="white", color=INK, label="理论参考")]
    for model, (label, color) in MODELS.items():
        if model in runs:
            keys.append(Line2D([], [], color=color, lw=2.4, label=label))
    keys.append(Line2D([], [], ls="--", color=LIMIT, label="门限"))
    fig.legend(handles=keys, bbox_to_anchor=(.95, .965), loc="upper right", ncol=len(keys),
               frameon=False, columnspacing=1.6)
    return fig


def _markers(ax, x, y):
    ix = np.linspace(0, len(y)-1, 37, dtype=int)
    ax.plot(np.asarray(x)[ix], np.asarray(y)[ix], "o", ms=4.6, mfc="white", mec=INK, zorder=4)


def _response(folder, design, runs):
    x, theory = design["fixed_inputs"], design["theory"]
    identity = f'{design["pin"]}  /  {design["amp"]}' if design["pin"] else "合成基准 B"
    fb = x["feedback"]
    title = f"{folder.name}    {identity}"
    conditions = (f'{x["noise"]["temperature_k"]:g} K     ·     参考 {x["reference_v"]:g} V'
                  f'     ·     负载 {x["load_ohm"]/1e3:g} kΩ ∥ {x["load_f"]*1e12:g} pF'
                  f'     ·     Rf {x["rf_ohm"]/1e3:g} kΩ'
                  f'     ·     外接 {fb["external_f"]*1e12:g} pF + 寄生 {fb["parasitic_f"]*1e12:g} pF'
                  f'     ·     响应度 {x["responsivity_a_per_w"]:g} A/W')
    fig = _frame(title, conditions, runs, wide=True)
    axes = fig.subplots(2, 3, sharex="col")
    fig.subplots_adjust(left=.065, right=.972, top=.76, bottom=.185, wspace=.27, hspace=.19)
    (gain, light, asd), (phase, out, rms) = axes
    low = theory["noise"]["power_w"]*1e6
    for ax, label in zip(axes[0], [f"跨阻幅相   /   {low:g} µW", "光阶跃与对地输出",
                                   f"输出噪声   /   {low:g} µW"], strict=True):
        ax.set_title(label, color=INK, fontsize=13, weight="bold", pad=14)
    for ax, label in zip(axes.flat, ("跨阻 / dBΩ", "光功率 / µW", "ASD / (nV/√Hz)",
                                     "连续相位 / °", "输出 / V", "累计 RMS / µV"), strict=True):
        ax.set_ylabel(label)
    for ax in (phase, rms):
        ax.set_xscale("log")
        ax.set_xlabel("频率 / Hz")
    out.set_xlabel("时间 / µs")
    target = x["bandwidth_hz"]
    gain.axvline(target, ls="--", color=LIMIT, lw=1.4)
    out.axhline(theory["dc"]["zero_v"]-x["target_v"], ls="--", color=LIMIT, lw=1.4)
    shown, missing = set(), []
    for model, result in runs.items():
        name, color = MODELS[model]
        for kind, label in LABELS.items():
            path = folder / model / kind / "data.csv"
            if result["runs"].get(kind) != "OK" or not path.is_file():
                missing.append(f"{name} {label}")
                continue
            d = np.genfromtxt(path, delimiter=",", names=True)
            if kind == "ac":
                f = d["frequency_hz"]
                gain.plot(f, d["db_ohm"], color=color)
                phase.plot(f, d["phase_deg"], color=color)
                if kind not in shown:
                    _markers(gain, f, 20*np.log10(d["theory_ohm"]))
                    _markers(phase, f, d["theory_phase_deg"])
                bw = result["engineering"].get("bandwidth_hz")
                if bw:
                    level = 20*np.log10(abs(result["metrics"]["tf_low"]["zt_ohm"])/np.sqrt(2))
                    gain.plot(bw, level, "D", color=color, ms=7, zorder=5)
            elif kind == "tran":
                t = d["time_s"]*1e6
                light.plot(t, d["power_w"]*1e6, color=color)
                out.plot(t, d["out_v"], color=color)
                if kind not in shown:
                    dc = theory["dc"]
                    out.plot([t[0], result["metrics"]["tran"]["return_s"]*1e6, t[-1]],
                             [dc["v_min_v"], dc["v_max_v"], dc["v_min_v"]],
                             "o", ms=6, color=INK, mfc="white", zorder=4)
            else:
                asd.plot(d["frequency_hz"], d["asd_v_sqrt_hz"]*1e9, color=color)
                rms.plot(d["frequency_hz"], d["cumulative_v"]*1e6, color=color)
                if kind not in shown:
                    noise = theory["noise"]
                    _markers(asd, noise["frequency_hz"], np.array(noise["output_asd_v_sqrt_hz"])*1e9)
                    _markers(rms, noise["frequency_hz"], np.array(noise["cumulative_rms_v"])*1e6)
            shown.add(kind)
    if not shown:
        return False
    for col, kind in enumerate(LABELS):
        if kind not in shown:
            for ax in axes[:, col]:
                ax.set_axis_off()
                ax.text(.5, .5, "无有效数据", transform=ax.transAxes, ha="center", color=MUTED)
    note = (f"菱形为相对直流的首个半功率下降点，带宽门限 {target/1e6:g} MHz。闭环相位不用于判定 PM。"
            f'输出参考线为理论零光电压减 {x["target_v"]:g} V，瞬态越线单列，空心点为理论稳态值。')
    if design["amp"] and "TI" not in runs:
        missing.append("TI 宏模型")
    gap = "   缺少 " + "、".join(missing) if missing else ""
    fig.text(.05, .075, note, color=MUTED)
    noise_note = ("噪声理论含 1/f，等效仿真仅含白噪声。"
                  if not design["amp"] else
                  "噪声理论及等效仿真仅计已知项。宏模型源覆盖另核，不能据此确认 SNR。")
    fig.text(.05, .031, noise_note + "   缺项详见各模型摘要。" + gap, color=MUTED)
    fig.savefig(folder / "response.png")
    return True


def _comparison(root, cases, *, margin):
    if margin:
        groups = [["S3_330", "S3_300"], ["S3_330_high", "S3_300_high"]]
        title = "850 nm    降低反馈电阻后的输出余量"
        subtitle = "S5971   /   OPA365AIDBVR   /   298.15 K   /   零光到 10 µW   /   相对 2 V 限值"
        key, xlabel, ylabel = "margin_v", "反馈电阻 / kΩ", "输出余量 / mV"
        unit, factor, limit = "mV", 1e3, 0
        note = "负值表示越限。上偏来自同一次读图偏移，未覆盖器件公差。"
        filename = "margin.png"
    else:
        groups = [["S1_base", "S1_parasitic"], ["S2_base", "S2_parasitic"]]
        title = "1550 nm    反馈寄生与半功率带宽"
        subtitle = "G15553-003C   /   298.15 K   /   1 µW   /   标称反偏 2.5 V   /   负载 10 kΩ ∥ 5 pF"
        key, xlabel, ylabel = "bandwidth_hz", "反馈寄生 / pF", "半功率带宽 / MHz"
        unit, factor, limit = "MHz", 1e-6, 1
        note = "两栏纵轴独立。门限按跨阻电带宽判定，未包含光响应带宽。"
        filename = "parasitic.png"
    groups = [[k for k in group if k in cases] for group in groups]
    groups = [group for group in groups if len(group) == 2]
    if not groups:
        return
    models = {model for group in groups for k in group for model in cases[k][1]}
    fig = _frame(title, subtitle, models)
    axes = fig.subplots(1, len(groups), squeeze=False)[0]
    fig.subplots_adjust(left=.1, right=.95, bottom=.23, top=.72, wspace=.26)
    for ax, group in zip(axes, groups, strict=True):
        design = cases[group[0]][0]
        x = design["fixed_inputs"]
        ax.set_title(f'{x["responsivity_a_per_w"]:g} A/W' if margin else
                     f'{design["amp"]}    {x["rf_ohm"]/1e3:g} kΩ    外接 {x["feedback"]["external_f"]*1e12:g} pF',
                     color=INK, pad=16, weight="bold")
        ax.axhline(limit, ls="--", color=LIMIT, lw=1.5)
        ax.set(xlabel=xlabel, ylabel=ylabel)
        positions, theory = [], []
        for case in group:
            design, runs = cases[case]
            x, t = design["fixed_inputs"], design["theory"]
            positions.append(x["rf_ohm"]/1e3 if margin else x["feedback"]["parasitic_f"]*1e12)
            theory.append((t["dc"]["target_margin_v"] if margin else t["frequency"][key])*factor)
        ax.set_xticks(positions, [f"{v:g}" for v in positions])
        for model, (_, color) in MODELS.items():
            if model not in models:
                continue
            values = [cases[k][1].get(model, {}).get("engineering", {}).get(key) for k in group]
            values = np.array(values, dtype=float)*factor
            ax.plot(positions, values, "o" if model == "equivalent" else "s", color=color,
                    ms=11 if model == "equivalent" else 14, zorder=2 if model == "equivalent" else 1.8)
            for pos, val in zip(positions, values, strict=True):
                text = (f"{val:+.2f}" if margin else f"{val:.4f}") + f" {unit}"
                if np.isfinite(val):
                    ax.annotate(text, (pos, val), xytext=(0, 14 if model == "equivalent" else -23),
                                textcoords="offset points", color=color, ha="center", weight="bold")
        ax.plot(positions, theory, "o", color=INK, mfc="white", ms=6, zorder=3)
        ax.margins(x=.28, y=.26)
    gap = "未取得 TI 宏模型结果。" if "TI" not in models else "缺失的测点不绘制。"
    fig.text(.05, .058, note + "   " + gap + "各点均为条件试算，不作工程合格认定。", color=MUTED)
    fig.savefig(root / filename)
    return filename


def render(root: Path) -> list[str]:
    """按案例返回本次生成的相对图名，不读取其他运行目录。"""
    fonts = ["Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "SimHei", "PingFang SC"]
    installed = font_manager.get_font_names()
    font = next((f for f in fonts if f in installed), None)
    if not font:
        raise RuntimeError("请安装 Noto Sans CJK SC 等中文字体后重新运行绘图示例")
    with mpl.rc_context({
        "font.family": [font, "DejaVu Sans"], "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#BCCBD5", "axes.labelcolor": INK, "axes.labelsize": 11,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.axisbelow": True, "savefig.dpi": 140,
        "axes.grid": True, "grid.color": "#E3EBEF", "lines.linewidth": 2,
    }):
        images, cases = [], {}
        for folder in sorted(root.glob("S*")):
            design, runs = _read(folder)
            if design:
                cases[folder.name] = design, runs
                if _response(folder, design, runs):
                    images.append(f"{folder.name}/response.png")
        for margin in (False, True):
            name = _comparison(root, cases, margin=margin)
            if name:
                images.append(name)
        return images
