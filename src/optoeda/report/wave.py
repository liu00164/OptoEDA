"""读取指定 S0 的原始波形，生成可离线阅读的 SVG。这里不运行或重算仿真。"""

import json
import math
import re
from pathlib import Path

import numpy as np

from optoeda.eda.project import safe
from optoeda.simulation import measure, runner


def _file(path: Path) -> Path:
    p = safe(path)
    if not p.is_file() or p.stat().st_nlink != 1:
        raise ValueError("波形文件不是独立文件")
    return p


def _read(path):
    return json.loads(_file(path).read_text(encoding="utf-8"))


def _envelope(x, y, bins=400):
    """等索引分段，按采样顺序保留每段最大、最小和两端点。"""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if (x.ndim != 1 or x.size < 2 or x.shape != y.shape or not np.isfinite([x, y]).all()
            or np.any(np.diff(x) <= 0)):
        raise ValueError("绘图要求有限的同长度向量和严格递增的横轴")
    indices = {0, len(x) - 1}
    block = math.ceil(len(x) / bins)
    for start in range(0, len(x), block):
        column = y[start:start + block]
        indices.update((start + int(column.argmax()), start + int(column.argmin())))
    return [[float(x[i]), float(y[i])] for i in sorted(indices)]


def _raw(folder, plot, temperature):
    log = _file(folder / "run.log").read_text(encoding="utf-8", errors="replace")
    run = _read(folder / "run.json")
    if (runner.inspect_log(log, temperature) or run["status"] != "OK" or run["returncode"] != 0
            or run["temperature_c"] != temperature):
        raise ValueError("求解记录与本轮温度或状态不符")
    return runner.read_raw(_file(folder / "wave.raw"))[plot]


def extract(root: Path, simulation: dict) -> dict:
    """仅用于已经过记录完整性校验的成功动作。传入同轮 tool.result。"""
    if simulation.get("status") != "ok":
        return {}
    if (simulation.get("model") != "equivalent" or simulation.get("case") != "S0"
            or not re.fullmatch(r"simulate/spice-[a-z0-9_-]+", simulation.get("run", ""))):
        raise ValueError("仅接受 S0 本轮等效分析")
    base = safe(root / simulation["run"] / "S0/equivalent")
    receipt = _read(root / "simulate/receipt.json")
    if (receipt["owner"] != root.name or receipt["action"] != "simulate"
            or receipt["result"]["run"] != simulation["run"]
            or receipt["result"]["snapshot_sha256"] != simulation["snapshot_sha256"]):
        raise ValueError("波形与设计快照来源不一致")
    summary = _read(base / "summary.json")
    model = _read(base / "model.json")
    inputs = _read(base / "design.json")["fixed_inputs"]
    m = summary["metrics"]
    if (summary["status"] != "OK" or inputs["target"] != "baseline"
            or model["stimulus"]["ac_a"] != measure.AC_A):
        raise ValueError("波形分析状态、输出基准或激励不符")
    temp = model["temp_c"]
    ac = _raw(base / "ac", "AC Analysis", temp)
    f = measure.axis(ac["frequency"], 10, 1e8, 1000)
    z = abs(ac["v(out)"] / measure.AC_A)
    half = measure.crossings(f, z, m["tf_low"]["zt_ohm"])[0]["hz"]
    transient = _raw(base / "tran", "Transient Analysis", temp)
    # 与 F-18 相同，同一时刻仅保留最后一个收敛解。
    keep = np.r_[np.diff(transient["time"]) != 0, True]
    time = transient["time"][keep]
    out = transient["v(out)"][keep]
    zero = m["zero"]["out_v"]
    delta = abs(out - zero)
    if (zero != simulation["zero_v"] or not math.isclose(half, simulation["bandwidth_hz"], rel_tol=1e-12)
            or delta.max() != simulation["transient_peak_v"]
            or out.min() != m["tran"]["min_v"] or out.max() != m["tran"]["max_v"]
            or m["tran"]["edge_s"] != simulation["edge_s"]):
        raise ValueError("原始波形、摘要及回执读数不符")
    return dict(tran=_envelope(time, delta), ac=_envelope(f, z), tran_points=len(time),
                ac_points=len(f), bandwidth_hz=simulation["bandwidth_hz"],
                limit_v=inputs["target_v"], zero_v=zero, ac_a=model["stimulus"]["ac_a"],
                peaking_db=m["ac"]["peaking_db"], span_v=abs(summary["engineering"]["span_v"]),
                edge_s=m["tran"]["edge_s"], temp_c=temp, start_s=m["tran"]["start_s"],
                return_s=m["tran"]["return_s"], source=simulation["run"] + "/S0/equivalent")


def _plot(points, *, limit=None, bandwidth=None, theory=False):
    """横轴为 µs 或 log10(Hz)。所有 SVG 文本都来自固定标签或数字格式化。"""
    time = limit is not None
    xs, ys = zip(*points, strict=True)
    x = [float(t) * 1e6 if time else math.log10(float(t)) for t in xs]
    y = [float(v) if time else float(v) / 1e3 for v in ys]
    if not all(map(math.isfinite, x + y)) or min(y) < 0 or x[-1] <= x[0]:
        raise ValueError("绘图范围异常")
    top = max(max(y), float(limit or 0)) * 1.15
    if not math.isfinite(top) or top <= 0:
        raise ValueError("无有效波形量程")

    def px(a):
        return 80 + 712 * (a - x[0]) / (x[-1] - x[0])

    def py(b):
        return 248 - 180 * b / top

    def label(a, b, value, anchor="middle", color="#365471"):
        return (f'<text x="{a:.2f}" y="{b:.2f}" fill="{color}" text-anchor="{anchor}">'
                f'{value}</text>')

    title = ("等效瞬态 · |Vout − V零光| / V" if time else
             ("理论" if theory else "等效交流") + " · 跨阻幅值 / kΩ")
    pieces = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 316" role="img" '
        f'aria-label="{title}" style="width:100%;max-width:900px;height:auto;'
        'font:15px Microsoft YaHei,PingFang SC,sans-serif">',
        '<rect width="840" height="316" fill="#f4f8fc" rx="12"/>',
        label(24, 34, title, "start", "#13304e"),
        label(436, 302, "时间 / µs" if time else "频率 / Hz（对数轴）"),
    ]
    for i in range(5):
        v = top * i / 4
        pieces += [f'<path d="M80 {py(v):.2f}h712" stroke="#cedce8"/>',
                   label(72, py(v) + 5, f"{v:.3g}", "end")]
    if time:
        ticks = [(t, f"{t:.3g}") for t in np.linspace(x[0], x[-1], 7)]
    else:
        step = max(1, math.ceil((x[-1] - x[0]) / 9))
        ticks = [(t, f"1e{t}") for t in range(math.ceil(x[0]), math.floor(x[-1] + 1e-8) + 1, step)]
    for t, name in ticks:
        pieces += [label(px(t), 272, name), f'<path d="M{px(t):.2f} 68v180" stroke="#dae4ef"/>']
    coords = " ".join(f"{px(a):.2f},{py(b):.2f}" for a, b in zip(x, y, strict=True))
    pieces.append(f'<polyline points="{coords}" fill="none" stroke="#006e7a" stroke-width="2.5"/>')
    if time:
        peak, bound = max(y), float(limit)
        color = "#aa3026" if peak > bound else "#365471"
        pieces += [f'<path d="M80 {py(bound):.2f}h712" stroke-dasharray="7 4" stroke="#b13324" stroke-width="2"/>',
                   f'<circle cx="{px(x[y.index(peak)]):.2f}" cy="{py(peak):.2f}" r="5" fill="{color}"/>',
                   label(806, 34, f"峰值 {peak:.6f} V　虚线为上限 {bound:g} V", "end", color)]
    elif bandwidth:
        hz = float(bandwidth)
        pieces += [f'<path d="M{px(math.log10(hz)):.2f} 68v180" stroke-dasharray="5 4" stroke="#55607b"/>',
                   label(806, 34, f"首次下降半功率点 {hz / 1e6:.6f} MHz", "end")]
    return "".join(pieces) + "</svg>"


def charts(wave: dict) -> list[str]:
    if not wave:
        return []
    return [_plot(wave["tran"], limit=wave["limit_v"]),
            _plot(wave["ac"], bandwidth=wave["bandwidth_hz"])]


def theoretical(detail: dict) -> str:
    """只读理论计算明细，缺少原始序列时不以摘要拟合曲线。"""
    frequency = detail.get("frequency") or {}
    curve = frequency.get("curve") or {}
    if not curve.get("frequency_hz") or not curve.get("zt_ohm"):
        return ""
    return _plot(_envelope(curve["frequency_hz"], curve["zt_ohm"]),
                 bandwidth=frequency.get("bandwidth_hz"), theory=True)
