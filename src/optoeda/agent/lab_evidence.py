"""从阶段 4/5 的产物提取有限的可公开字段。日志和导入文字均不作为指令。"""

import json
import re
from hashlib import sha256
from pathlib import Path

from optoeda.eda import project, workflow
from optoeda.eda.check import check, is_rf_fault, read_json, value_si
from optoeda.eda.design import ROOT, load_design
from optoeda.eda.topology import expected


class EvidenceError(ValueError):
    """仅用于本模块定义的错误，禁止拼入外部原文。"""


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def _code(value):
    require(re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", value), "未知诊断代码")
    return value


def _version(value):
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:\.[a-f0-9]+)?", value), "客户端版本不详")
    return value


def _run_record(folder, version):
    record = read_json(folder / "run.json")
    require(record["version"] == version and record["status"] == "OK" and
            record["returncode"] == 0 and record["warnings"] == [],
            "求解状态、版本、进程退出码或警告异常")
    for name, key in (("wave.raw", "wave_sha256"), ("circuit.cir", "netlist_sha256")):
        content = (folder / name).read_bytes()
        require(content and sha256(content).hexdigest() == record[key], "原始波形或网表缺失、变化")
    return record


def simulation(run: Path):
    # load_design 重做固定解、端点、13 项分析、软件容限、工程判据及 manifest 对照。
    design = load_design("S0", run)
    sim, = design.simulations
    manifest = read_json(run / "manifest.json")
    require(manifest["groups"] == "S0" and manifest["errors"] == {}
            and len(manifest["results"]) == 1 and manifest["qualified"] == [],
            "不是单轮 S0 等效分析或存在异常")
    version = manifest["version"]
    _run_record(run / "calibration", version)
    directory = run / "S0/equivalent"
    summary = read_json(directory / "summary.json")
    for name, metrics in summary["metrics"].items():
        record = _run_record(directory / name, version)
        require(record["metrics"] == metrics, "单项求解与汇总读数不符")
    row, = manifest["results"]
    fields = ("zero_v", "low_v", "high_v", "delta_v", "transient_peak_v", "theory_hz",
              "bandwidth_relative", "low_rms_v", "high_rms_v", "output_met", "bandwidth_met")
    return dict(snapshot_sha256=design.snapshot_sha256,
                solver=summary["status"], design_status=summary["design_status"],
                model="equivalent", analyses=len(summary["runs"]), calibration=manifest["calibration"],
                software=summary["software"], **sim.model_dump(mode="json", exclude={"status"}),
                **{k: row[k] for k in fields},
                tolerances="DC 与稳态误差 ≤1 mV，AC 相对误差 ≤1%，粗细边沿差 ≤2 ns、过冲差 ≤1 mV。"
                           "工程限值不加容差，见 src/optoeda/simulation/study.py::_compare",
                warning="20 ns 边沿超限，禁止按稳态结论放行" if sim.transient_exceeds
                else "仅本次等效分析，未验证真实器件")


def connection(folder: Path, broken: bool):
    """严格区分正常与唯一指定断点。未导出脚、附加差异、异常文本不作为命中。"""
    report = read_json(folder / "check.json")
    differences = read_json(folder / "differences.json")
    require(report["case"] == "S0" and report["pins"] == 15 and report["readback"] is True
            and differences == report["differences"] and len(report["nets"]) == 5,
            "网表、逐脚差异或回读证据不完整")
    if broken:
        require(is_rf_fault(report) and differences[0]["actual"] == ""
                and differences[0]["reason"] == "连接不符，空网名", "未确认唯一 R1.1 空网名")
    else:
        require(report["ok"] is True and not differences, "预期良品出现差异")
    return dict(netlist_ok=report["ok"], pins=report["pins"], nets=len(report["nets"]),
                devices=len(report["normalized"]), differences=len(differences),
                diagnostic=[workflow.diagnostic(d) for d in differences],
                feedback={ref: report["normalized"][ref]["pins"] for ref in ("R1", "C1")})


def _sessions(folder, action):
    rows = [json.loads(line) for line in (folder / "cli.jsonl").read_text(encoding="utf-8").splitlines()]
    require(all(r["ok"] is True and r["exit"] == 0 and r.get("business_ok", True) is True
                for r in rows), "CLI 进程或业务异常")
    count = 3 if action == "create" else 4
    for command in ("open", "session close", "doctor", "mode query"):
        require(sum(r["command"] == command for r in rows) == count, "会话开关或预检记录不完整")
    doctors = [r for r in rows if r["command"] == "doctor"]
    versions = {_version(r["bridgeVersion"]) for r in doctors}
    require(all(r["mode"] == "HALF_OFFLINE" for r in rows if r["command"] == "mode query")
            and all(r["connected"] is True and r["versionMatch"] is True for r in doctors)
            and len(versions) == 1, "模式或连接版本不一致")
    writes = [r["action"] for r in rows if r.get("persisted") is True]
    require(writes == ["place" if action == "create" else "fault"], "未确认唯一写入")
    return dict(bridge_version=versions.pop(), sessions_closed=count, mode="HALF_OFFLINE")


def _page(folder, spec):
    broken = folder.name == "fault"
    state = connection(folder, broken)
    summary = read_json(folder / "summary.json")
    fmt = read_json(folder / "format.json")
    drc = read_json(folder / "drc.json")
    reopen = read_json(folder / "reopen.json")
    name = "TIA-S0-fault" if broken else "TIA-S0"
    source = folder.parent / "normal" if folder.name == "recheck" else folder
    entry = source / name / f"{name}.eprj3"
    require(summary["project"] == entry.relative_to(project.OUTPUTS).as_posix()
            and summary["case"] == "S0" and summary["version"] == spec["version"]
            and summary["qualified"] is False and summary["human_review"] == "待复核"
            and all(reopen[k] == v for k, v in project.identity(entry).items())
            and reopen["ok"] is True and reopen["sync"]["ok"] is True
            and summary["texts_ok"] is True and sorted(reopen["texts"]) == sorted(spec["texts"].values()),
            "重开工程、图页、标注或评审状态不一致")
    require(fmt["ok"] is True and fmt["summary"] == summary["format"] and fmt["summary"]["error"] == 0
            and summary["drc"] is drc["strict"] and summary["issues"] == [i["rule"] for i in drc["issues"]]
            and (workflow._fault_drc(drc) if broken else drc["strict"] is True and not drc["issues"]),
            "格式或严格 DRC 异常")
    preview = (folder / "preview.png").read_bytes()
    require(preview.startswith(b"\x89PNG\r\n\x1a\n") and preview.endswith(b"IEND\xaeB`\x82"),
            "原始预览异常")
    report = check(spec, read_json(folder / "netlist.json"), read_json(folder / "readback.json"))
    require(report == read_json(folder / "check.json") and
            all(summary[k] == state[k] for k in ("pins", "netlist_ok", "differences")),
            "网表、重开属性、逐脚报告不一致")
    fmt_summary = fmt["summary"]
    return dict(**state, project=entry.relative_to(folder.parent.parent).as_posix(),
                preview=(folder / "preview.png").relative_to(folder.parent.parent).as_posix(),
                page="Schematic1 / P1", texts_ok=True, text_count=len(reopen["texts"]),
                runtime=_version(reopen["runtime"]), drc=drc["strict"],
                issues=[_code(i) for i in summary["issues"]],
                format={k: int(fmt_summary[k]) for k in ("error", "warning", "info")},
                format_codes=[_code(c) for c in fmt_summary["byCode"]],
                values={r: report["normalized"][r]["props"]["Value"] for r in ("R1", "C1")})


def eda(folder: Path, run: Path, action: str):
    design = load_design("S0", run)
    spec = expected(design)
    require(design.model_dump(mode="json") == read_json(folder / "design.json")
            and spec == read_json(folder / "expected.json"), "设计与本轮仿真不一致")
    result = dict(snapshot_sha256=design.snapshot_sha256, human_review="待复核",
                  warning=spec["texts"]["warning"], template=spec["version"],
                  transient_exceeds=design.simulations[0].transient_exceeds,
                  **_sessions(folder, action))
    if action == "create":
        return result | _page(folder / "normal", spec)
    proof = read_json(folder / "fault-check.json")
    require(all(proof[k] is True for k in ("ok", "isolated_drc", "detected", "good_unchanged"))
            and all(proof[k] == read_json(folder / k / "summary.json") for k in ("fault", "recheck")),
            "独立断脚或复查未完成")
    return result | {k: _page(folder / k, spec) for k in ("normal", "fault", "recheck")}


def history():
    """只读随源码分发的阶段 5 验收表，逐行核对固定解。绝不从历史文本提取操作。"""
    source = ROOT / "docs/eda-validation.md"
    require(source.resolve(strict=True) == source and source.stat().st_nlink == 1, "历史资料路径异常")
    text = source.read_text(encoding="utf-8")
    rows = [tuple(v.strip() for v in line.split("|")[1:-1])
            for line in text.splitlines() if line.startswith("| TIA-")]
    issues = re.search(r"候选 D1 均报 `(MISSDEVICE)` .*?`(MISSFOOTPRINT)` .*?S3 多一项 `(CHECKFLOATPIN)`", text)
    require(issues and "依次 1、1、1" in text, "阶段 5 诊断记录缺失")
    cases = {}
    for case in ("S1_base", "S1_parasitic", "S3_300"):
        item, = [r for r in rows if r[0] == "TIA-" + case and len(r) == 9]
        d = load_design(case)
        r, c = item[2].split(" / ")
        pins, differences = (int(v) for v in item[4].split(" / "))
        shell = case == "S3_300"
        target = cases["S1_base"]["detector"] if case == "S1_parasitic" and item[1].startswith("同上") else item[1]
        require(d.detector in target and float(value_si(r, "Ω")) == d.rf_ohm
                and float(value_si(c, "F")) == d.cf_f and float(value_si(item[3], "F")) == d.parasitic_f
                and pins == (16 if shell else 15) and differences == 0 and "缺器件和封装" in item[5]
                and ("Case 浮脚" in item[5]) is shell and item[8] == "待复核", "历史表与固定解不一致")
        cases[case] = dict(detector=d.detector, opamp=d.opamp, rf_ohm=d.rf_ohm,
                           external_f=d.cf_f, parasitic_f=d.parasitic_f,
                           pins=pins, differences=differences, drc=False, create_exit=1,
                           issues=list(issues.groups()[:3 if shell else 2]),
                           case_pin="D1.2 Case 独立待核，不能接地或标 NC" if shell else None)
    return dict(source="docs/eda-validation.md", historical=True, cases=cases, human_review="待复核",
                warning="仅解读阶段 5 历史验收表并重放固定解，未执行新仿真或写图。保留评审图，不补封装。")
