"""F5 证据与副本编排。每次导出必须经全新的会话，保留失败现场。"""

import base64
import json
import tempfile
from datetime import datetime
from pathlib import Path

from .check import check, is_rf_fault, read_json
from .design import ROOT, load_design
from .project import OUTPUTS, clone, identity, page_file, safe, tree
from .session import Client
from .topology import expected


def save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")


def new_run():
    OUTPUTS.mkdir(exist_ok=True)
    safe(OUTPUTS)
    return Path(tempfile.mkdtemp(prefix=datetime.now().strftime("eda-%Y%m%d-%H%M%S-"), dir=OUTPUTS))


def diagnostic(diff):
    actual = json.dumps(diff["actual"], ensure_ascii=False)
    return (f"{diff['case']} {diff['ref']}.{diff['field']} 预期 {diff['expected']}，"
            f"实际 {actual}，{diff['reason']} [{diff['source']}]")


def compare(folder, spec, netlist, readback=None):
    rows = read_json(readback) if readback is not None else None
    if readback is not None and (not isinstance(rows, list) or not rows):
        raise ValueError("指定的 readback 必须是非空器件列表")
    data = check(spec, read_json(netlist), rows)
    save(folder / "normalized.json", data["normalized"])
    save(folder / "differences.json", data["differences"])
    save(folder / "check.json", data)
    lines = [f"{data['case']} 导出 {data['pins']} 脚，差异 {len(data['differences'])} 项"]
    lines.extend(diagnostic(d) for d in data["differences"])
    for net, pins in data["nets"].items():
        lines.append(f"{net}  {' '.join(pins)}")
    (folder / "核查.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(*lines[:1+len(data["differences"])], sep="\n", flush=True)
    return data


def validate(client, project, folder):
    result = client.call("format", "validate", "--file", page_file(project).as_posix())
    save(folder / "format.json", result)
    if result.get("ok") is not True or result["summary"]["error"]:
        raise RuntimeError(f"format validate 未通过 {result.get('problems')}")
    return result["summary"]


def _check_texts(expected_texts, texts):
    if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
        raise ValueError("未导出图页标注")
    if sorted(texts) != sorted(expected_texts.values()):
        missing = [k for k, v in expected_texts.items() if v not in texts]
        raise ValueError(f"重开标注不符，缺失或变动 {missing}，实际 {len(texts)} 条")


def _stable_parts(rows, *, edited=False):
    """同一良品的派生副本只允许两处等值修改。忽略跨工程库引用与实例标识。"""
    internal = {"Device", "Footprint", "Symbol", "3D Model", "Unique ID", "Group ID", "Channel ID"}
    parts = {}
    for row in rows:
        props = row["props"]
        ref = props["Designator"]
        omit = internal | ({"Value"} if edited and ref in {"R1", "C1"} else set())
        parts[ref] = {k: row.get(k) for k in ("x", "y", "rotation", "mirror", "symbol", "pads")}
        parts[ref]["props"] = {k: v for k, v in props.items() if k not in omit}
    return parts


def export(client, project, folder, spec):
    fmt = validate(client, project, folder)
    info = client.run(project, identity(project) | dict(action="export"))
    png = base64.b64decode(info.pop("png"), validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or not png.endswith(b"IEND\xaeB\x60\x82"):
        raise ValueError("预览缺失或格式错误")
    (folder / "preview.png").write_bytes(png)
    (folder / "netlist.json").write_text(info.pop("netlist"), encoding="utf-8")
    rows = info.pop("readback", None)
    if not isinstance(rows, list) or not rows:
        raise ValueError("缺少独立重开读数 readback")
    save(folder / "readback.json", rows)
    drc = info.pop("drc")
    save(folder / "drc.json", drc)
    save(folder / "reopen.json", info)
    report = compare(folder, spec, folder / "netlist.json", folder / "readback.json")
    _check_texts(spec["texts"], info.get("texts"))
    if folder.name in {"edited", "restored", "fault", "recheck"}:
        base = read_json(folder.parent / "normal/readback.json")
        edited = folder.name == "edited"
        if _stable_parts(base, edited=edited) != _stable_parts(rows, edited=edited):
            raise RuntimeError("派生副本重开后出现意外属性或版面变化")
    summary = dict(texts_ok=True, case=spec["case"], version=spec["version"], project=project.relative_to(OUTPUTS).as_posix(),
                   netlist_ok=report["ok"], pins=report["pins"], differences=len(report["differences"]),
                   drc=drc["strict"], issues=[i["rule"] for i in drc["issues"]], format=fmt,
                   severities=[i["type"] for i in drc["issues"]],
                   qualified=False, mapping="几何演示" if spec["case"] == "S0" else "D1 封装与实物待核",
                   human_review="待复核", preview="preview.png")
    save(folder / "summary.json", summary)
    print(f"严格 DRC {summary['drc']} {summary['issues']}，格式 {fmt}", flush=True)
    return report, summary


def ensure_values(folder, want):
    rows = read_json(folder / "readback.json")
    got = {r["props"]["Designator"]: r["props"].get("Value") for r in rows}
    net = read_json(folder / "normalized.json")
    for ref, value in want.items():
        if got.get(ref) != value or net[ref]["props"].get("Value") != value:
            raise RuntimeError(f"{ref}.Value 重开原文应为 {value}，回读 {got.get(ref)}，网表 "
                               f"{net[ref]['props'].get('Value')}")


def _success(result):
    report, summary = result
    return report["ok"] and summary["drc"] is True and not summary["issues"]


def _folder(root, name):
    path = root / name
    path.mkdir()
    return path


def _write(client, project, folder, spec, action):
    before = tree(project)
    result = client.run(project, identity(project, action == "place") | dict(spec=spec, action=action))
    save(folder / f"{action}.json", result)
    after = tree(project)
    page = page_file(project).relative_to(project.parent).as_posix()
    if before[page] == after[page]:
        raise RuntimeError(f"{action} 返回成功但磁盘页未变")
    save(folder / "files.json", after)


def _fault_drc(drc):
    if not drc["issues"]:
        return drc["strict"] is True
    if len(drc["issues"]) != 1:
        return False
    issue, = drc["issues"]
    return (issue["type"] == "warn" and issue["rule"] == "CHECKFLOATPIN" and
            [(p.get("designator"), p.get("name")) for p in issue["primitives"]] == [("R1", "1")])


def _exercise(client, source, root, spec, *, edit):
    """来源已在本轮重开检查，故障及编辑各自从合格副本复制。"""
    if edit:
        changed = _folder(root, "edited")
        copy = clone(client, source, changed, "TIA-S0-edit")
        _write(client, copy, changed, spec, "edit")
        edited, edit_summary = export(client, copy, changed, spec)
        ensure_values(changed, {"R1":"220000Ω", "C1":"500fF"})
        # 等值表达可能触发库编码匹配警告，原文保留。恢复后必须重新严格通过。
        advisory = (edit_summary["issues"] == ["ATTRMATCHCODE"] and
                    edit_summary["severities"] == ["warn"])
        if not edited["ok"] or (not _success((edited, edit_summary)) and not advisory):
            raise RuntimeError("等值改写后属性或网络异常")
        restored = _folder(root, "restored")
        copy = clone(client, copy, restored, "TIA-S0-restore")
        _write(client, copy, restored, spec, "restore")
        result = export(client, copy, restored, spec)
        ensure_values(restored, {"R1":"220kΩ", "C1":"0.5pF"})
        if not _success(result):
            raise RuntimeError("恢复验证失败")
        save(root / "edit-check.json", {"edit":edit_summary, "restore":result[1]})
    fault = _folder(root, "fault")
    broken = clone(client, source, fault, "TIA-S0-fault")
    original = tree(source)
    try:
        _write(client, broken, fault, spec, "fault")
        detection, evidence = export(client, broken, fault, spec)
    finally:
        unchanged = tree(source) == original
        recheck = export(client, source, _folder(root, "recheck"), spec)
    isolated = _fault_drc(read_json(fault / "drc.json"))
    passed = is_rf_fault(detection) and isolated and unchanged and _success(recheck)
    save(root / "fault-check.json", dict(detected=is_rf_fault(detection), isolated_drc=isolated,
                                         good_unchanged=unchanged,
                                         fault=evidence, recheck=recheck[1], ok=passed))
    if not passed:
        raise RuntimeError("未单独检出 R1.1 开路、DRC 有额外问题或原良品复查失败")
    print("反例通过，原良品复查通过", flush=True)


def execute(root, action, case, *, run=None, project=None, netlist=None, readback=None, exercise=False):
    """用户数据只经过固定案例重放。所有真实写入仅针对本次新建副本。"""
    design = load_design(case, run)
    spec = expected(design)
    if (exercise or action == "fault") and case != "S0":
        raise ValueError("故障与等值编辑测试只接受 S0")
    save(root / "design.json", design.model_dump(mode="json"))
    save(root / "expected.json", spec)
    if action == "expect":
        print(spec["nets"])
        return 0
    if action == "check":
        return 0 if compare(root, spec, netlist, readback)["ok"] else 1
    if action not in {"create","verify","fault"}:
        raise ValueError("未知操作")
    client = Client(ROOT / "examples/eda/tia.js", root / "cli.jsonl")
    normal = _folder(root, "normal")
    copy = clone(client, project, normal, "TIA-" + case, blank=action == "create")
    print(copy, flush=True)
    if action == "create":
        blank = _folder(root, "blank")
        validate(client, copy, blank)
        save(blank / "blank.json", client.run(copy, identity(copy, True) | {"action":"blank"}))
        _write(client, copy, normal, spec, "place")
    result = export(client, copy, normal, spec)
    if not result[0]["ok"]:
        return 1
    if action != "verify":
        ensure_values(normal, {ref:spec["parts"][ref]["props"]["Value"] for ref in ("R1","C1")})
    if not _success(result):
        return 1
    if exercise or action == "fault":
        _exercise(client, copy, root, spec, edit=exercise)
    return 0
