"""阶段 3 真实器件的离线查询、条件设计及验收示例。"""

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from optoeda.devices import FrontendRequest, load_catalog, select_frontend

ROOT = Path(__file__).resolve().parents[1]
MAIN_PIN = "G15553-003C"
MAIN_AMP = "OPA320AIDBVR"


def example(wavelength_nm=1550, *, temperature_k=298.15, fixed=False, **changes):
    """任务书第九节及阶段 2 案例 B 的外部假设，器件参数全部查库。"""
    values = dict(
        wavelength_nm=wavelength_nm, power=dict(minimum=1, maximum=10, unit="uW"),
        target="baseline", target_v=2, node="anode", other_v=5, supply_v=5, reference_v=2.5,
        bandwidth_hz=1e6, load_ohm=10000, load_f=5e-12, temperature_k=temperature_k,
        phase_margin_deg=60, peaking_db=.5, low_hz=10, high_hz=10e6, snr_min_db=50,
        detection_snr=3, dynamic_range_db=30, pcb_f=1e-12, pad_f=1e-12, other_f=0,
        series="E24", rf_ohm=220e3 if fixed else None, max_trials=6,
        feedback=dict(parasitic_f=.1e-12, external_f=.5e-12 if fixed else None,
                      candidates_f=tuple(i * 1e-13 for i in range(1, 16))),
        rf_tolerance=.001, reference_error_v=.002, bias_budget_v=.1e-3, offset_budget_v=.5e-3,
        reference_v_sqrt_hz=1e-9, bias_ohm=10, conditional=True,
        assumptions=(
            "按任务书给定的单电源、对地负载、光功率及目标。参考端和另一电极交流接地。",
            "沿用案例 B 外部假设，PCB 与焊盘各 1 pF，无其他附加输入电容。反馈寄生 0.1 pF，扫描时另列。",
            "外接候选 0.1 至 1.5 pF，每步 0.1 pF，允许不装。E24 自动方案最多查六个相邻阻值。",
            "案例 B 外部预算，Rf ±0.1%，基准 ±2 mV，参考噪声 1 nV/√Hz，偏置电阻 10 Ω，偏流与失调预算 0.1、0.5 mV。",
            "假设环境与元件热平衡。仅以未列反偏的同温度绝对光谱作条件试算，按原厂测量点借用小信号参数。",
            "假设未核实负载的 A0、GBW、输入电容及压摆率可供趋势估算。不能证明对地负载摆幅或实际稳定。",
            "无同偏压微分电阻时采用开路。缺项按核心规则做部分估算，不报告完整噪声或最坏保证。",
        ))
    return FrontendRequest.model_validate(values | changes)


def scenarios():
    cases = {}
    for label, nm in (("A", 1550), ("B", 850)):
        for mode in ("fixed", "auto"):
            cases[f"{label}_{mode}_300K"] = example(nm, fixed=mode == "fixed", temperature_k=300)
            cases[f"{label}_{mode}"] = example(nm, fixed=mode == "fixed")
    one = dict(pins=(MAIN_PIN,), amps=(MAIN_AMP,))
    cases.update(
        C_clarify=example(target=None, **one),
        C_direction=example(node=None, **one),
        C_gap=example(835, pins=("S5971",), amps=(MAIN_AMP,)),
        C_range=example(1800, **one),
        C_reverse=example(other_v=4, **one),
        C_supply=example(supply_v=6, **one),
        C_common=example(reference_v=4, pins=(MAIN_PIN,), amps=("OPA356AIDBVR",)),
        C_feedback=example(feedback=dict(parasitic_f=3e-12, candidates_f=(.1e-12,)), **one),
        C_model=example(pins=(MAIN_PIN,), amps=("OPA858IDSGR",)),
        C_conflict=example(850, other_v=5.8, pins=("S5973",), amps=(MAIN_AMP,)),
        C_strict=example(conditional=False, **one),
    )
    return cases


def sensitivity(auto):
    from optoeda.core.tia import design_tia
    from optoeda.devices.selection import summarize

    sweep = []
    for amp in (MAIN_AMP, "OPA365AIDBVR"):
        row = next(r for r in auto["candidates"] if r["pin"] == MAIN_PIN and r["amp"] == amp)
        m = row["result"]
        for field, values in (
            ("parasitic_f", [v * 1e-12 for v in (.05, .075, .1, .125, .15, .2)]),
            ("cpd_f", [row["inputs"]["capacitance"]["cpd_f"] * v for v in (.9, .95, 1, 1.05, 1.1)]),
        ):
            for value in values:
                x = json.loads(json.dumps(row["inputs"]))
                x["source"] += "，冻结重选阻容，单变量敏感性假设"
                x["rf_ohm"] = m["rf_ohm"]
                x["feedback"]["external_f"] = m["external_f"]
                x["feedback" if field == "parasitic_f" else "capacitance"][field] = value
                r = design_tia(x, alternatives=False)
                sweep.append(dict(amp=amp, parameter=field, value_f=value, inputs=x, **summarize(r)))
    return sweep


def optical_limits(auto):
    """只考察 S5971 读图偏差，冻结外接补偿，另试相邻较低阻值。"""
    from optoeda.core.tia import design_tia
    from optoeda.devices.selection import summarize

    base = next(r for r in auto["candidates"]
                if r["pin"] == "S5971" and r["amp"] == "OPA365AIDBVR")
    rows = []
    for rf in (base["result"]["rf_ohm"], 300e3):
        for delta in (-.02, 0., .02):
            x = json.loads(json.dumps(base["inputs"]))
            x["source"] += "，假设 840 和 860 nm 两点读数同向偏移，非器件公差"
            x["responsivity_a_per_w"] += delta
            x["rf_ohm"] = rf
            x["feedback"]["external_f"] = base["result"]["external_f"]
            r = design_tia(x, alternatives=False)
            rows.append(dict(response=x["responsivity_a_per_w"], inputs=x, **summarize(r)))
    return rows


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8")


def table(path, rows):
    fields = list(dict.fromkeys(key for r in rows for key in r))
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: " / ".join(v) if isinstance(v, list) else v for k, v in row.items()})


def export(out, catalog, runs, sweep):
    parts, fields = [], []
    for device in catalog.records:
        data = device.export()
        for k, e in data.pop("params").items():
            fields.append(dict(part=device.part, field=k, **e, sheet=device.sheet))
        parts.append(data)
    table(out / "inventory.csv", parts)
    table(out / "evidence.csv", fields)
    summary, reasons = [], []
    report = ["# 真实器件筛选结果", "", f"器件版本 {catalog.version}，{len(parts)} 款，{len(fields)} 条参数。",
              "光生电流以有效面功率计。带宽为单主极点电路模型半功率点，未合并探测器速度。",
              "已知 RMS 仅含可算分量。空值为未知。角点仅含已给偏差。", "",
              "| 场景 | 温度 K | 组合 | 直流 | 频响 | 已知噪声 | FAIL | 数据不足 | 合格 |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, run in runs.items():
        dump(out / f"{name}.json", run)
        counts = run["counts"]
        states = counts["by_status"]
        report.append(f"| {name} | {run['request']['temperature_k']:g} | {counts['pairs']} | "
                      f"{counts['dc']} | {counts['ac']} | {counts['noise_partial']} | "
                      f"{states.get('FAIL', 0)} | {states.get('INSUFFICIENT_DATA', 0)} | {len(run['qualified'])} |")
        for row in run["candidates"]:
            pin = run["pins"][row["pin"]]
            label = dict(case=name, pin=row["pin"], amp=row["amp"], stage=row["stage"], status=row["status"])
            summary.append(dict(**label, response=pin.get("response"), **(row["result"] or {})))
            reasons.append(dict(**label, reject=row["reject"], gaps=row["gaps"], advice=row["advice"],
                                clarification=list(run["clarify"].values())))
    table(out / "candidates.csv", summary)
    table(out / "reasons.csv", reasons)
    dump(out / "selection.json", {name: {k: r[k] for k in ("counts", "qualified", "pending", "clarify")}
                                  for name, r in runs.items()})
    if sweep:
        dump(out / "sensitivity.json", sweep)
        table(out / "sensitivity.csv", [{k: v for k, v in row.items() if k != "inputs"} for row in sweep])
    if "B_auto" in runs:
        limits = optical_limits(runs["B_auto"])
        dump(out / "reading.json", limits)
        table(out / "reading.csv", [{k: v for k, v in row.items() if k != "inputs"} for row in limits])
    report.extend(["", "## 条件试算与复核顺序", "",
                   "下列为各场景按排序规则取前五个能算频响且无已知越限的组合。优先核对缺项，不代表通过。"])
    for name, run in runs.items():
        show = [r for r in run["candidates"] if r["result"] and r["result"]["bandwidth_hz"]
                and r["status"] != "FAIL"]
        if not show:
            continue
        report.extend(["", f"### {name}", "", "| PIN | 运放 | Rf kΩ | 外接 pF | MHz | PM ° | 峰化 dB | 已知 µV RMS |",
                       "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
        for r in show[:5]:
            m = r["result"]
            rms = f"{m['known_rms_v']*1e6:.2f}" if m["known_rms_v"] is not None else "缺失"
            report.append(f"| {r['pin']} | {r['amp']} | {m['rf_ohm']/1e3:g} | {m['external_f']*1e12:g} | "
                          f"{m['bandwidth_hz']/1e6:.4f} | {m['pm_deg']:.2f} | {m['peaking_db']:.4f} | {rms} |")
    report.extend(["", "## 如何复算", "",
                   "inventory.csv 与 evidence.csv 给出原值、SI、来源及条件。candidates.csv 与 reasons.csv 按场景和订货号对应。",
                   "各场景 JSON 保留 request、evidence、pins、amps 和 candidates。将非空 inputs 交给 design_tia，并关闭 alternatives。",
                   "仅当参考源耦合等限制使完整调用失败时，noise_error 保存失败输入和错误，另行保留不含噪声的计算。",
                   "未运行 SPICE、EDA 或实物验证。"])
    (out / "report.md").write_text("\n".join(report) + "\n", encoding="utf8")
    return limits if "B_auto" in runs else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--part", help="指定完整订货号，向标准输出给出证据")
    modes.add_argument("--list", action="store_true", help="列出全部订货号")
    modes.add_argument("--case", choices=tuple(scenarios()), help="单独运行一个案例")
    modes.add_argument("--request", type=Path, help="单独运行指定 FrontendRequest JSON")
    modes.add_argument("--plots", action="store_true", help="运行全套案例并绘图")
    args = parser.parse_args()
    catalog = load_catalog(ROOT / "data")
    if args.list:
        for d in catalog.records:
            print(d.kind, d.part, d.package)
        return
    if args.part:
        try:
            print(json.dumps(catalog.get(args.part).export(), ensure_ascii=False, allow_nan=False, indent=2))
        except KeyError:
            parser.error("查无此订货号，请先查看 --list")
        return
    cases = scenarios()
    if args.case:
        cases = {args.case: cases[args.case]}
    if args.request:
        cases = {"custom": FrontendRequest.model_validate_json(args.request.read_bytes())}
    runs = {k: select_frontend(v, catalog) for k, v in cases.items()}
    sweep = sensitivity(runs["A_auto"]) if "A_auto" in runs else []
    base = ROOT / "outputs"
    base.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix=f"frontend-{datetime.now():%Y%m%d-%H%M%S}-", dir=base))
    limits = export(out, catalog, runs, sweep)
    if args.plots:
        if __package__:
            from .frontend_plots import render
        else:
            from frontend_plots import render
        render(out, runs, sweep, limits)
    for k, run in runs.items():
        print(k, run["counts"], "合格", len(run["qualified"]), run["clarify"] or "")
    print(out)


if __name__ == "__main__":
    main()
