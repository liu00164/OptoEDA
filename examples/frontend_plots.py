"""阶段 3 验收图。只读选型结果与单变量复算行，不补齐缺测值。"""

from pathlib import Path

import matplotlib as mpl
import numpy as np
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

INK = "#152F48"
MUTED = "#4E6475"
TEAL = "#00796E"
BLUE = "#285FAB"
RED = "#B94D23"


def _panel(title, subtitle):
    fig = Figure(figsize=(14, 8))
    fig.text(.055, .93, title, fontsize=21, weight="bold", color=INK)
    fig.text(.055, .881, subtitle, fontsize=12, color=MUTED)
    return fig


def _sensitivity(out, sweep):
    fig = _panel("1550 nm   电容偏差对带宽和相位裕度的影响",
                 "G15553-003C    /    反偏 2.5 V    /    25 °C    /    固定各自的反馈电阻和外接电容，每次只改变一项")
    axes = fig.subplots(2, 2, sharex="col", sharey="row")
    fig.subplots_adjust(left=.10, right=.96, top=.746, bottom=.185, hspace=.18, wspace=.14)
    amps = sorted({r["amp"] for r in sweep})
    metrics = [("bandwidth_hz", 1e-6, "半功率带宽 / MHz", 1),
               ("pm_deg", 1, "相位裕度 / °", 60)]
    for col, (variable, label, baseline) in enumerate([
        ("parasitic_f", "反馈寄生电容 / pF", .1),
        ("cpd_f", "PIN 端电容 / pF", 6.1),
    ]):
        axes[1, col].set_xlabel(label, labelpad=7)
        for row, (metric, factor, ylabel, limit) in enumerate(metrics):
            ax = axes[row, col]
            if not col:
                ax.set_ylabel(ylabel, labelpad=10)
            ax.grid(axis="y", color="#DFE7EC")
            ax.axhline(limit, color=RED, lw=1.4, ls="--", label="目标下限")
            ax.axvline(baseline, color="#8798A4", lw=1.4, ls=":", label="标称值")
            for amp, color, marker in zip(amps, (TEAL, BLUE), ("o", "s"), strict=True):
                pts = sorted((r for r in sweep if r["amp"] == amp and r["parameter"] == variable),
                             key=lambda r: r["value_f"])
                x = [r["value_f"] * 1e12 for r in pts]
                y = [r[metric] * factor if r[metric] is not None else np.nan for r in pts]
                rf, cf = pts[0]["rf_ohm"] / 1e3, pts[0]["external_f"] * 1e12
                ax.plot(x, y, color=color, marker=marker, lw=2.3, markeredgecolor="white",
                        markersize=8, label=f"{amp}    {rf:g} kΩ / {cf:g} pF")
                ax.set_xticks(x, [f"{v:g}" for v in x])
            ax.margins(y=.14)
    lines, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(lines[2:] + lines[:2], labels[2:] + labels[:2], loc="center",
               bbox_to_anchor=(.51, .813), ncol=4, columnspacing=2.5, frameon=False)
    fig.text(.055, .05, "来源  Hamamatsu KIRD1140E01、TI 原厂数据及阶段 3 复算。"
             "扫描范围为工程假设。单主极点模型未验证负载极点、制造公差和实物稳定性。", color=MUTED)
    fig.savefig(out / "sensitivity.png")


def _comparison(out, runs):
    fig = _panel("两种波长下的 TIA 带宽与已知噪声",
                 "25 °C    /    单电源 5 V    /    反偏 2.5 V    /    各组合独立重选反馈阻容，保留未达到设计目标的结果")
    cases = [runs["A_auto"], runs["B_auto"]]
    rows = {(r["pin"], r["amp"]): r["result"] for case in cases for r in case["candidates"]
            if r["result"] and r["result"]["bandwidth_hz"] is not None}
    amps = sorted({amp for _, amp in rows})
    pins = [(case["request"]["wavelength_nm"], pin) for case in cases
            for pin, values in sorted(case["pins"].items()) if values.get("response")]
    axes = fig.subplots(1, 2)
    fig.subplots_adjust(left=.18, right=.966, top=.761, bottom=.19, wspace=.08)
    for index, (key, factor, title, color) in enumerate([
        ("bandwidth_hz", 1e-6, "半功率带宽 / MHz", TEAL),
        ("known_rms_v", 1e6, "已知输出噪声 / µV RMS", BLUE),
    ]):
        ax = axes[index]
        values = np.array([[rows.get((pin, amp), {}).get(key) for amp in amps]
                           for _, pin in pins], dtype=float) * factor
        cmap = LinearSegmentedColormap.from_list("scale", ["#F1F6FA", color])
        cmap = cmap.with_extremes(bad="#EAECEF")
        mesh = ax.imshow(values, cmap=cmap, aspect="auto", vmin=0, interpolation="nearest")
        ax.set_title(title, weight="bold", fontsize=14, color=INK, pad=32)
        ax.set_xticks(range(len(amps)), [cases[0]["evidence"][amp]["die"] for amp in amps])
        ax.xaxis.tick_top()
        ax.tick_params(length=0, pad=7, labelsize=9.5)
        if not index:
            ax.set_yticks(range(len(pins)), [f"{w:g} nm    {pin}" for w, pin in pins])
        else:
            ax.set_yticks([])
        ax.spines[:].set_visible(False)
        for i, j in np.ndindex(values.shape):
            v = values[i, j]
            label = "—" if np.isnan(v) else (f"{v:.3f}" if not index else f"{v:.1f}")
            ax.text(j, i, label, ha="center", va="center",
                    color="white" if mesh.norm(v) > .67 else INK, fontsize=10.5)
        for i in range(1, len(pins)):
            ax.axhline(i - .5, color="white", lw=4 if pins[i][0] != pins[i-1][0] else .9)
        for j in range(1, len(amps)):
            ax.axvline(j - .5, color="white", lw=.9)
    fig.text(.055, .117, "各图颜色越深，数值越大。灰格表示缺少结果。"
             "仅展示有频响结果的运放。噪声按 1 µW、10 Hz–10 MHz 积分，未计入完整运放噪声，不能据此判定 SNR。", color=MUTED)
    fig.text(.055, .065, "来源  Hamamatsu、TI、Analog Devices 原厂资料和 A_auto、B_auto 复算。"
             "器件参数含典型值与读图值。单主极点结果仅描述电路模型。", color=MUTED)
    fig.savefig(out / "comparison.png")


def _response(out, auto, reading):
    fig = _panel("850 nm   响应度读图偏差与输出余量",
                 "S5971    /    OPA365AIDBVR    /    25 °C    /    假设同一条典型曲线两端读数同向偏移，固定外接电容 0.5 pF")
    left, right = fig.subplots(1, 2)
    fig.subplots_adjust(left=.10, right=.955, top=.77, bottom=.235, wspace=.32)
    p = auto["evidence"]["S5971"]["params"]
    y = [p["resp_840"]["si"], auto["pins"]["S5971"]["response"], p["resp_860"]["si"]]
    left.plot([840, 850, 860], y, lw=2, color=TEAL)
    left.errorbar([840, 860], [y[0], y[2]], yerr=.02, capsize=6, color=TEAL,
                  fmt="o", markersize=9, label="原图读数及估读范围")
    left.scatter([850], [y[1]], color=RED, s=95, zorder=4, label="线性插值")
    left.annotate(f"{y[1]:.3f} A/W", (850, y[1]), xytext=(0, 17),
                  textcoords="offset points", ha="center", color=RED, fontsize=12)
    left.set(xticks=[840, 850, 860], xlim=(836, 864), ylim=(.575, .644),
             xlabel="波长 / nm", ylabel="绝对响应度 / (A/W)")
    left.set_title("原厂绝对光谱的局部连续段", color=INK, pad=15)
    right.axhline(0, color=RED, ls="--", lw=1.4)
    for rf, color in ((330000, BLUE), (300000, TEAL)):
        pts = [row for row in reading if row["rf_ohm"] == rf]
        x = [row["response"] for row in pts]
        margins = [row["margin_v"] * 1000 for row in pts]
        right.plot(x, margins, "o-", lw=2, markersize=8, color=color, label=f"{rf/1000:g} kΩ")
        for xv, mv in zip(x, margins, strict=True):
            right.annotate(f"{mv:+.1f}", (xv, mv), xytext=(0, 10),
                           textcoords="offset points", ha="center", color=color)
    right.set(xticks=x, xlim=(.58, .63), ylim=(-90, 328),
              xlabel="850 nm 响应度 / (A/W)", ylabel="相对 2 V 上限的余量 / mV")
    right.set_title("最大入射功率 10 µW，正值表示未越限", color=INK, pad=15)
    for ax in (left, right):
        ax.grid(axis="y", color="#DFE7EC")
        ax.legend(loc="upper center", frameon=False, ncol=2)
    fig.text(.055, .11, "来源  Hamamatsu KPIN1025E10 第 2 页、TI SBOS365G 和阶段 3 计算。"
             "仅在 840–860 nm 插值，±0.02 A/W 表示读图估计，未覆盖批次差异。", color=MUTED)
    fig.text(.055, .06, "输出变化量以零光为基准，反偏约 2.5 V，典型谱未给反偏。"
             "图中余量只含单项读图偏移，未合并器件和外部电路公差。", color=MUTED)
    fig.savefig(out / "response.png")


def render(out: Path, runs: dict, sweep: list, reading: list) -> None:
    """以项目支持的中文字体绘制验收示例，保留调用程序的全局样式。"""
    available = font_manager.get_font_names()
    fonts = ["Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "SimHei", "PingFang SC"]
    font = next((name for name in fonts if name in available), None)
    if not font:
        raise RuntimeError("请安装 Noto Sans CJK SC 等中文字体后重新运行绘图示例")
    with mpl.rc_context({
        "font.family": [font, "DejaVu Sans"], "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#BCCBD5", "axes.labelcolor": INK, "axes.labelsize": 11,
        "xtick.color": MUTED, "ytick.color": MUTED, "axes.axisbelow": True, "savefig.dpi": 150,
    }):
        _sensitivity(out, sweep)
        _comparison(out, runs)
        _response(out, runs["B_auto"], reading)
