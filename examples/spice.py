"""阶段 4 公开入口。只接受固定案例和逐件核对的模型。"""

import argparse
import csv
import subprocess
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from optoeda.devices import load_catalog
from optoeda.simulation.binding import verify_candidate
from optoeda.simulation.netlist import freeze_design
from optoeda.simulation.runner import dump, executable, execute
from optoeda.simulation.study import calibrate, simulate
from optoeda.simulation.vendor import preflight

if __package__:
    from .spice_cases import cases
    from .tia_design import case_b
else:
    from spice_cases import cases
    from tia_design import case_b

ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("S0", "S1", "S2", "S3", "S4")
FAILURE = """OptoEDA intentional missing subcircuit
.temp 2.5e1
X1 out 0 optoeda_missing
R1 out 0 1e3
.op
.end
"""


def new_root(parent):
    parent.mkdir(parents=True, exist_ok=True)
    return Path(mkdtemp(prefix=f"spice-{datetime.now():%Y%m%d-%H%M%S}-", dir=parent.resolve()))


def controlled_failure(root, tool):
    folder = root/"S4_failure"
    rec = execute(folder, tool, FAILURE, 25, lambda plots: {})
    log = folder/"run.log"
    diagnostic = log.read_text(errors="replace") if log.exists() else ""
    # 不能把程序启动失败或超时误算为模型缺失反例通过。
    return dict(status="EXPECTED_FAILURE" if rec["status"] == "FAILED"
                and rec["returncode"] is not None and "optoeda_missing" in diagnostic.lower()
                and "unknown subckt" in diagnostic.lower() else "FAILED",
                error=rec.get("error"), exit=rec["returncode"], diagnostic=diagnostic[:1000])


def row_for(name, model, snap, s):
    x, t = snap["fixed_inputs"], snap["theory"]
    m, e = s["metrics"], s["engineering"]
    return dict(case=name, model=model, status=s["status"], original=s["source_status"],
                design=s["design_status"], pin=snap["pin"], amp=snap["amp"],
                temperature_k=x["noise"]["temperature_k"], response_a_w=x["responsivity_a_per_w"],
                rf_ohm=x["rf_ohm"], external_f=x["feedback"]["external_f"],
                parasitic_f=x["feedback"]["parasitic_f"], cin_theory_f=t["cin_f"],
                zero_v=m.get("zero", {}).get("out_v"), low_v=m.get("low", {}).get("out_v"),
                high_v=m.get("high", {}).get("out_v"), delta_v=e.get("delta_max_v"),
                span_v=e.get("span_v"), margin_v=e.get("margin_v"),
                transient_peak_v=e.get("transient_peak_v"), transient_margin_v=e.get("transient_margin_v"),
                theory_delta_v=-t["dc"]["delta_max_v"], delta_error_v=e.get("delta_error_v"),
                theory_hz=t["frequency"]["bandwidth_hz"], bandwidth_hz=e.get("bandwidth_hz"),
                bandwidth_relative=m.get("ac", {}).get("bandwidth_relative"),
                peaking_db=m.get("ac", {}).get("peaking_db"),
                theory_pm_deg=t["frequency"]["phase_margin_deg"], spice_pm_deg=None,
                fall_s=m.get("tran", {}).get("fall", {}).get("duration_s"),
                rise_s=m.get("tran", {}).get("rise", {}).get("duration_s"),
                low_rms_v=m.get("noise_low", {}).get("rms_v"),
                high_rms_v=m.get("noise_high", {}).get("rms_v"),
                theory_same_v=m.get("noise_low", {}).get("theory_white_v"),
                noise_relative=m.get("noise_low", {}).get("noise_relative"),
                bandwidth_met=e.get("bandwidth_met"), output_met=e.get("output_met"),
                peaking_met=e.get("peaking_met"))


def report(root, manifest):
    rows = manifest["results"]
    if rows:
        with (root/"comparison.csv").open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    lines = ["# 光电探测前端仿真", "",
             "各项均为合成基准或条件诊断。OK 仅表示软件检查通过。没有工程合格项。",
             "共同条件为 0–5 V、参考 2.5 V、阴极 5 V、10 kΩ ∥ 5 pF 对地、光功率 1–10 µW。",
             "直流余量按零光至 10 µW 的变化量对照 2 V。另列 20 ns 边沿的瞬态峰值余量，负值提示过冲风险。",
             "带宽为 1 µW 电跨阻半功率点，目标 ≥1 MHz。",
             "噪声为 10 Hz–10 MHz 原生输出积分。等效仅计已知白谱，真实器件缺完整噪声。"
             "PM 仅列理论值，仿真 PM、完整 SNR、动态范围与硬件均未验证。空项以 — 表示。", "",
             "| 案例 / 模型 | 设计原判 → 变体 | 软件 | 直流余量 mV | 瞬态余量 mV | 理论 MHz | 仿真 MHz | 理论 PM ° | 低端 µV RMS |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|"]

    def fmt(v, scale=1):
        return "—" if v is None else f"{v*scale:.6f}"

    for r in rows:
        k = r["case"] + "/" + r["model"]
        lines.append(f'| [{k}]({k}/summary.json) | {r["original"]} → {r["design"]} | {r["status"]} | '
                     f'{fmt(r["margin_v"], 1e3)} | {fmt(r["transient_margin_v"], 1e3)} | '
                     f'{fmt(r["theory_hz"], 1e-6)} | '
                     f'{fmt(r["bandwidth_hz"], 1e-6)} | {fmt(r["theory_pm_deg"])} | '
                     f'{fmt(r["low_rms_v"], 1e6)} |')
    lines += ["", "## 拦截与诊断", "", f'电阻噪声标定 {manifest["calibration"]}。'
              f'原厂运放验证 {manifest["vendor"]}。双方原厂模型未验证。']
    for key, issue in manifest["blocked"].items():
        lines.append(f"- {key}　{issue}")
    if "failure" in manifest:
        lines.append(f'- [受控缺模型](S4_failure/run.log)　{manifest["failure"]["status"]}')
    for key, issue in manifest["errors"].items():
        lines.append(f"- {key}　{issue}")
    lines += ["", "## 本次图表", ""] + [f"- [{p}]({p})" for p in manifest["plots"]]
    (root/"report.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    dump(root/"manifest.json", manifest)


def run(args):
    root = new_root(args.output)
    print(root, flush=True)
    manifest = dict(groups=args.case, calibration="未运行", results=[], blocked={}, errors={},
                    plots=[], vendor="未请求", qualified=[])
    errors = manifest["errors"]
    tool = None
    try:
        tool = executable(args.spice)
        manifest["version"] = tool[1]
        manifest["program"] = tool[0]
        manifest["calibration"] = calibrate(root, tool)["status"]
        if manifest["calibration"] != "OK":
            errors["calibration"] = "噪声标定失败，详见 calibration/run.json"
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        errors["tool"] = str(exc)
    catalog, libraries = None, {}
    libfiles = {"OPA365AIDBVR": args.opa365, "OPA320AIDBVR": args.opa320}
    if args.model != "equivalent":
        manifest["vendor"] = {}
    groups = GROUPS if args.case == "all" else [args.case]
    for group in groups:
        try:
            if group == "S0":
                entries = [("S0", freeze_design(case_b()))]
            else:
                if catalog is None:
                    catalog = load_catalog(ROOT/"data")
                    manifest["catalog_version"] = catalog.version
                entries = cases(group, catalog)
            for name, snap in entries:
                if snap.get("blocked"):
                    verify_candidate(snap, catalog)
                    (root/name).mkdir()
                    dump(root/name/"blocked.json", snap)
                    manifest["blocked"][name] = "，".join(snap["blocked"])
                    if group != "S4":
                        errors[name] = "缺少可复算的工作点"
                    continue
                if group == "S4":
                    errors[name] = "条件变化，需复核原拒绝案例"
                    continue
                if not tool:
                    (root/name).mkdir()
                    dump(root/name/"design.json", snap)
                    continue
                modes = ["equivalent", "TI"] if args.model == "both" else [args.model]
                if group == "S0":
                    modes = ["equivalent"]
                for mode in modes:
                    key = name + "/" + mode
                    try:
                        lib = None
                        if mode == "TI":
                            if root.is_relative_to(ROOT) and not root.is_relative_to(ROOT/"outputs"):
                                raise ValueError("模型只可用于仓库外或已忽略的 outputs 目录")
                            part = snap["amp"]
                            if part not in libraries:
                                try:
                                    libraries[part] = preflight(root, tool, part, libfiles[part])
                                    manifest["vendor"][part] = "跟随器通过，TIA 结果另列"
                                except (ValueError, OSError) as exc:
                                    libraries[part] = None
                                    manifest["vendor"][part] = str(exc)
                            lib = libraries[part]
                            if not lib:
                                (root/key).mkdir(parents=True)
                                dump(root/key/"blocked.json", dict(reason=manifest["vendor"][part],
                                                                   design=snap))
                                raise ValueError(manifest["vendor"][part])
                        s = simulate(root/key, tool, snap, catalog=catalog, library=lib,
                                     calibrated=manifest["calibration"] == "OK")
                        manifest["results"].append(row_for(name, mode, snap, s))
                        print(key, s["status"], s["design_status"], flush=True)
                        if s["status"] != "OK":
                            errors[key] = str({k: v for k, v in s["runs"].items() if v != "OK"}
                                              or s["software"])
                    except (ValueError, KeyError, ArithmeticError, OSError) as exc:
                        errors[key] = str(exc)
        except (ValueError, KeyError, ArithmeticError, OSError) as exc:
            errors[group] = str(exc)
    if "S4" in groups and tool:
        manifest["failure"] = controlled_failure(root, tool)
        if manifest["failure"]["status"] != "EXPECTED_FAILURE":
            errors["S4_failure"] = "未复现指定的缺模型故障"
    if args.plots:
        try:
            if __package__:
                from .spice_plots import render
            else:
                from spice_plots import render
            manifest["plots"] = render(root)
        except (ImportError, ValueError, RuntimeError, OSError, Warning) as exc:
            errors["plots"] = str(exc)
    report(root, manifest)
    for key, issue in errors.items():
        print(key, issue)
    return root, int(bool(errors))


def options(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=(*GROUPS, "all"), default="S0")
    parser.add_argument("--model", choices=("equivalent", "TI", "both"), default="equivalent")
    parser.add_argument("--spice", type=Path, help="ngspice 控制台程序路径")
    parser.add_argument("--output", type=Path, default=ROOT/"outputs", help="新建独立目录的父路径")
    parser.add_argument("--plots", action="store_true")
    parser.add_argument("--opa365", type=Path, help="本人已核实许可的本地原件")
    parser.add_argument("--opa320", type=Path, help="预留，未审核版本拒绝加载")
    args = parser.parse_args(argv)
    if args.case in ("S0", "S4") and args.model != "equivalent":
        parser.error("S0 是合成例，S4 是拒绝例，请用 S1–S3 或 all 选择厂家模型")
    return args


if __name__ == "__main__":
    raise SystemExit(run(options())[1])
