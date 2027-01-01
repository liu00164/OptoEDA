"""只读核对 F5.1 物料与逐脚证据。清单按位号保留，绝不合并或推断采购资格。"""

import csv
import io
import json
import re
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from optoeda.eda import project
from optoeda.eda.check import check, read_json
from optoeda.eda.design import ROOT, Design, load_design
from optoeda.eda.topology import expected

_ADD = "Add into BOM"
# 旧核查记录只保存预期字段，未覆盖正向纳入等属性。锁定已审核的完整 JSON，
# 允许换行和缩进差异。样本变更须单独评审兼容性，不能用新读数解释旧记录。
_SAMPLE_SHA256 = {
    "tia_good.json": "6b8f4fbeed25aee855f2d5585c91c182a379e65d36d990bfa91358e485f4bfb7",
    "tia_fault.json": "8e6283768af06a809728a08f74ed881945032627aa4c5e5e119d85ccd7289911",
    "tia_readback.json": "79863df79ac21621b6661c63f8a28b693c45af917609e352ad2568c687612f39",
}
_FIELDS = {"value": "Value", "manufacturer": "Manufacturer", "mpn": "Manufacturer Part",
           "lcsc": "Supplier Part", "footprint": "FootprintName", "add": _ADD,
           "tolerance": "Tolerance", "coefficient": "Temperature Coefficient"}
_COLUMNS = {
    "ref": "位号", "qty": "数量", "role": "功能及限制", "value": "标称值（含单位）",
    "tolerance": "容差", "tolerance_source": "容差来源", "manufacturer": "厂家",
    "mpn": "订货号", "lcsc": "立创编号", "footprint": "封装", "add": _ADD,
    "status": "归类", "evidence": "证据", "note": "说明与缺项", "target": "设计目标型号",
    "symbol": "回读符号", "symbol_only": "仅符号", "lookup": "库查询编号（非采购依据）",
    "expected_value": "设计标称", "net_value": "网表标称", "expected_add": "预期纳入",
    "net_add": "网表纳入", "net_mpn": "网表订货号", "net_lcsc": "网表立创编号",
    "net_footprint": "网表封装", "read_count": "回读实例数", "net_count": "网表实例数",
    "source": "来源", "warning": "使用限制",
}


def _json(path):
    if not path.is_file() or path.stat().st_nlink != 1 or path.resolve(strict=True) != path:
        raise ValueError(f"{path.name} 并非独立证据文件")
    return read_json(path)


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def _bind(root):
    data = _json(project.safe(root / "design.json"))
    design = Design.model_validate_json(_canonical(data))
    # 重放仅作为参照，既不从外来字段构造请求，也不把重放值冒充历史读数。
    fixed = load_design(design.case)
    cross_run = {"source", "simulations", "file_sha256"}
    if (_canonical({k: v for k, v in data.items() if k not in cross_run}) !=
            _canonical(fixed.model_dump(mode="json", exclude=cross_run))):
        raise ValueError("design.json 与固定解不符")
    spec = _json(project.safe(root / "expected.json"))
    if _canonical(spec) != _canonical(expected(fixed)):
        raise ValueError("expected.json 与固定解不符")
    return design, spec


def audit(folder: Path) -> dict:
    """folder 是指定动作下的 normal、fault 或 recheck 等重开目录。上游另验会话摘要。"""
    folder = project.safe(folder)
    if folder.name not in {"normal", "fault", "recheck", "edited", "restored"}:
        raise ValueError("需要本轮明确的重开回读目录")
    design, spec = _bind(folder.parent)
    net = _json(project.safe(folder / "netlist.json"))
    rows = _json(project.safe(folder / "readback.json"))
    saved = _json(project.safe(folder / "check.json"))
    if not isinstance(saved, dict) or not isinstance(rows, list) or not rows:
        raise ValueError("缺少有效的重开读数或逐脚检查")
    return _build(design, spec, net, rows, saved)


def _sample_data(name):
    data = _json(ROOT / "tests" / "fixtures" / name)
    if sha256(_canonical(data).encode("utf-8")).hexdigest() != _SAMPLE_SHA256[name]:
        raise ValueError(f"公开样本 {name} 与已审核版本不符，请使用该记录对应的源码和样本复核")
    return data


def sample(fault: bool = False, *, folder: Path | None = None) -> dict:
    """脱敏夹具没有完整的纳入标记，不能根据期望填充。只读固定的公开样本。"""
    net = _sample_data("tia_fault.json" if fault else "tia_good.json")
    rows = _sample_data("tia_readback.json")
    if folder is None:
        design = load_design("S0")
        spec = expected(design)
        saved = check(spec, net, rows)
    else:
        folder = project.safe(folder)
        if not re.fullmatch(("check_fault" if fault else "check_good") + r"-[a-z0-9_]+", folder.name):
            raise ValueError("样本核查目录与动作不符")
        design, spec = _bind(folder)
        saved = _json(project.safe(folder / "check.json"))
        if design.case != "S0" or _canonical(check(spec, net, rows)) != _canonical(saved):
            raise ValueError("当前样本与原记录核查结果不符")
    return _build(design, spec, net, rows, saved, fixture=True)


def _index(rows):
    by_ref = defaultdict(list)
    for row in rows:
        by_ref[row["props"]["Designator"]].append(row)
    return by_ref


def _properties(row):
    return {key: row["props"].get(field) for key, field in _FIELDS.items()}


def _build(design, spec, net, rows, saved, *, fixture=False):
    # check 独立调用 value_si 精确比较阻容，校验脚、身份、封装以及明确排除的标志。
    result = check(spec, net, rows)
    evidence_ok = _canonical(result) == _canonical(saved)
    source = "离线样本" if fixture else "工程重开回读与原生网表"
    parts = spec["parts"]
    editor, native = _index(rows), _index(net["components"].values())
    differences = list(result["differences"])
    material = defaultdict(list)
    connection = []
    for diff in differences:
        field = diff["field"]
        prop = field in {*_FIELDS.values(), "DeviceName", "Name", "pads", "symbol", "Designator"}
        if not prop or field == "Designator":
            connection.append(diff)
        if prop:
            material[diff["ref"]].append(diff)

    def mismatch(ref, field, wanted, actual, reason, origin):
        d = dict(case=design.case, ref=ref, field=field, expected=wanted,
                 actual=actual, reason=reason, source=origin)
        material[ref].append(d)
        differences.append(d)

    mapping = []
    duplicates = {}
    for ref in sorted(parts.keys() | editor.keys() | native.keys()):
        spec_part = parts.get(ref, {})
        wanted = spec_part.get("props", {})
        # F5 中只对排除项写明 no。正向纳入必须在两份原始记录中读到 yes。
        expected_add = wanted.get(_ADD, "yes") if spec_part else None
        row = editor[ref][0] if len(editor[ref]) == 1 else {"props": {}}
        read = _properties(row)
        exported = _properties(native[ref][0]) if len(native[ref]) == 1 else {}
        for origin, instances in (("readback", editor[ref]), ("netlist", native[ref])):
            if len(instances) > 1:
                duplicates.setdefault(ref, {})[origin] = [_properties(x) for x in instances]
            if expected_add == "yes" and len(instances) == 1:
                actual = instances[0]["props"].get(_ADD)
                if actual != expected_add:
                    mismatch(ref, _ADD, expected_add, actual, "纳入标记缺失或不符", origin)
        if len(editor[ref]) == len(native[ref]) == 1:
            for key in ("tolerance", "coefficient"):
                if _FIELDS[key] not in wanted and read[key] != exported[key]:
                    mismatch(ref, _FIELDS[key], read[key], exported[key],
                             "网表与回读属性不一致", "netlist")
        tolerance_source = source if read["tolerance"] else "未提供"
        if "tolerance_pf" in spec_part and read["mpn"] == wanted["Manufacturer Part"]:
            limit = spec_part["tolerance_pf"] + " pF"
            if read["tolerance"] and read["tolerance"].replace(" ", "") != limit.replace(" ", ""):
                mismatch(ref, "Tolerance", limit, read["tolerance"], "与器件资料不符", "readback")
            if not read["tolerance"]:
                read["tolerance"] = limit
                tolerance_source = "原厂资料，见 docs/eda-sources.md，非实读"

        role = spec_part.get("role", "额外位号，未映射")
        if not evidence_ok or ref in material:
            status = "待核"
        elif read["add"] == "no":
            status = "排除"
        else:
            status = "纳入"
        notes = [f"{d['source']}.{d['field']} {d['reason']}" for d in material.get(ref, [])]
        if not evidence_ok:
            notes.append("check.json 与重新核查结果不符")
        if read["add"] == "no":
            notes.append(role)
        if spec_part.get("symbol_only"):
            notes.append("未映射订货号、立创编号及封装")
        if ref == "C1":
            notes.append(spec["texts"]["parasitic"])
        if ref == "J1":
            notes.append(spec["load"] + "，负载不装配")
        target = {"D1": design.detector, "U1": design.opamp}.get(ref, wanted.get("Manufacturer Part"))
        mapping.append(dict(
            **read, ref=ref, qty=1 if len(editor[ref]) == len(native[ref]) == 1 else None,
            read_count=len(editor[ref]), net_count=len(native[ref]), role=role, status=status,
            tolerance_source=tolerance_source, evidence=source if status != "待核" else "证据不足或冲突",
            symbol=row.get("symbol"), symbol_only=spec_part.get("symbol_only"),
            lookup=spec_part.get("lookup"), target=target, note="。".join(notes) or "限评审",
            expected_value=wanted.get("Value"), expected_add=expected_add,
            net_value=exported.get("value"), net_mpn=exported.get("mpn"), net_lcsc=exported.get("lcsc"),
            net_add=exported.get("add"), net_footprint=exported.get("footprint"),
        ))

    def refs(label):
        return [r["ref"] for r in mapping if r["status"] == label]

    warning = "合成演示，禁止据此采购或投板" if design.case == "S0" else "条件评审，禁止据此采购或投板"
    if fixture:
        warning = "离线样本，未执行 DRC。" + warning
    if not evidence_ok:
        warning += "。check.json 与重新核查结果不符，仅供诊断"
    if connection:
        warning += "。连接异常，见逐脚差异"
    if material:
        warning += "。物料缺证或不符"
    return dict(case=design.case, source=source, warning=warning, evidence_ok=evidence_ok,
                material_ok=evidence_ok and not material, connection_ok=evidence_ok and not connection,
                qualified=False, rows=mapping, included=refs("纳入"), excluded=refs("排除"),
                pending=refs("待核"), differences=differences, duplicates=duplicates,
                connection_differences=connection,
                material_differences=[d for group in material.values() for d in group],
                unmapped=[r["ref"] for r in mapping if r["symbol_only"] or r["ref"] not in parts],
                pins=result["pins"], nets=result["nets"], snapshot_sha256=design.snapshot_sha256)


def _cell(value):
    if value is None or value == "":
        return "未提供"
    if isinstance(value, bool):
        return "是" if value else "否"
    raw = str(value)
    # 允许负的数值和常用物理单位。其他可触发电子表格公式的首字符按文本输出。
    token = raw.lstrip().lstrip("\ufeff").lstrip()
    if token.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) and not re.fullmatch(
            r"-\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?: *[a-zA-ZµμΩ°%]+)?", token):
        return "'" + raw
    return raw


def csv_files(bom: dict | None) -> dict[str, bytes]:
    """无工程时只给表头。excluded.csv 同时列出待核行，二者由归类区分。"""
    files = {}
    for name, states in (("mapping", {"纳入", "排除", "待核"}), ("bom", {"纳入"}),
                         ("excluded", {"排除", "待核"})):
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(_COLUMNS.values())
        if bom:
            for row in bom["rows"]:
                if row["status"] in states:
                    data = row | {"warning": bom["warning"], "source": bom["source"]}
                    writer.writerow([_cell(data[key]) for key in _COLUMNS])
        files[name + ".csv"] = stream.getvalue().encode("utf-8-sig")
    return files
