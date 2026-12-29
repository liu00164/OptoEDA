"""独立比较冻结的物料/脚位表、JLCEDA Pro 原生网表及重开属性。不调用编辑器。"""

import json
import math
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


def read_json(path):
    """禁止 JSON 解码器后写覆盖同名器件或引脚，以及 NaN、Infinity、浮点溢出。"""
    def unique(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError(f"JSON 重复键 {key!r}")
            obj[key] = value
        return obj

    def finite(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError(f"JSON 非有限数 {token}")
        return value

    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_float=finite, parse_constant=finite)


_PREFIX = {"": 0, "k": 3, "M": 6, "m": -3, "µ": -6, "μ": -6, "u": -6,
           "n": -9, "p": -12, "f": -15}


def value_si(raw: str, unit: str) -> Decimal:
    """只接受带明确 Ω 或 F 的正十进制数，按十进制位移精确比较。"""
    if not isinstance(raw, str) or unit not in ("Ω", "F"):
        raise ValueError(f"无效标称值或量纲 {raw!r} {unit}")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?) *(k|M|m|µ|μ|u|n|p|f)?" + unit, raw)
    if not match or Decimal(match[1]) <= 0:
        raise ValueError(f"要求正数与明确的 {unit} 单位，收到 {raw!r}")
    # Decimal.scaleb 可能按当前上下文舍入，直接构造指数保留全部有效数字。
    return Decimal(f"{match[1]}e{_PREFIX[match[2] or '']}")


def _object(value, where):
    if not isinstance(value, dict):
        raise ValueError(f"{where} 必须为 JSON 对象")
    return value


def _nets(parts):
    result = defaultdict(list)
    for ref, part in parts.items():
        for number, net in part["pins"].items():
            if net:
                result[net].append(f"{ref}.{number}")
    return {name: sorted(pins) for name, pins in sorted(result.items())}


def _properties(ref, wanted, props, source, difference):
    for key, expected in wanted.items():
        actual = props.get(key)
        if key == "Value" and ref.startswith(("R", "C")):
            unit = "Ω" if ref.startswith("R") else "F"
            nominal = value_si(expected, unit)
            try:
                if value_si(actual, unit) == nominal:
                    continue
            except ValueError as exc:
                difference(ref, key, expected, actual, str(exc), source)
                continue
        elif props.get(key, "") == expected:
            continue
        difference(ref, key, expected, actual, "属性缺失或不符", source)


def _index(rows, parts, source, difference):
    """仅接受当前模板的单单元器件。拒绝同位号多实例，不能用后一个覆盖前一个。"""
    index = {}
    for row in rows:
        props = _object(_object(row, source).get("props"), f"{source}.props")
        ref = props.get("Designator")
        if not isinstance(ref, str) or not ref.strip():
            raise ValueError(f"{source} 缺少有效 Designator")
        if ref in index:
            difference(ref, "Designator", "唯一", ref, "重复位号或多单元器件", source)
            continue
        index[ref] = row
        if ref not in parts:
            difference(ref, "Designator", None, ref, "额外器件", source)
        else:
            _properties(ref, parts[ref]["props"], props, source, difference)
    for ref in sorted(parts.keys() - index.keys()):
        difference(ref, "Designator", ref, None, "缺少器件", source)
    return index


def _readback(rows, parts, difference):
    if rows is None:
        return {}
    if not isinstance(rows, list):
        raise ValueError("重开读数应为器件列表")
    index = _index(rows, parts, "readback", difference)
    for ref, row in index.items():
        pins = row.get("pins")
        if not isinstance(pins, list) or not all(isinstance(p, str) and p for p in pins):
            raise ValueError(f"{ref} 回读引脚应为脚号字符串列表")
        if ref in parts and sorted(pins) != sorted(parts[ref]["pins"]):
            difference(ref, "pins", sorted(parts[ref]["pins"]), sorted(pins),
                       "回读缺脚、多脚或脚号重复", "readback")
        part = parts.get(ref, {})
        if "symbol" in part:
            for key in ("symbol", "pads"):
                if row.get(key) != part[key]:
                    difference(ref, key, part[key], row.get(key), "符号或焊盘不符", "readback")
            if "active_nc" not in row or "pin_names" not in row:
                raise ValueError(f"{ref} 缺少主动 NC 状态或引脚名")
        if "pin_names" in row:
            names = _object(row["pin_names"], f"{ref}.pin_names")
            for number, wanted in parts.get(ref, {}).get("pin_names", {}).items():
                if names.get(number) != wanted:
                    difference(ref, number, wanted, names.get(number), "引脚名不符", "readback")
        # 仅由独立编辑器证据明确给出主动 NC。不能从空网名推断。
        nc = row.get("active_nc", [])
        if not isinstance(nc, list) or any(p not in pins for p in nc):
            raise ValueError(f"{ref} 主动 NC 不对应回读脚号")
    return index


def _parse(index, parts, difference):
    normalized = {}
    for ref, row in index.items():
        spec = parts.get(ref, {})
        props = row["props"]
        if "library_name" in spec:
            wanted = "" if spec["symbol_only"] else spec["library_name"]
            if props.get("DeviceName") != wanted:
                difference(ref, "DeviceName", wanted, props.get("DeviceName"), "器件库名称不符")
        pins = {}
        for number, raw in _object(row.get("pinInfoMap"), f"{ref}.pinInfoMap").items():
            path = f"{ref}.{number}"
            pin = _object(raw, path)
            declared = _object(pin.get("props", {}), f"{path}.props").get("Pin Number", number)
            if pin.get("number") != number or declared != number:
                difference(ref, number, number, [pin.get("number"), declared], "脚号与索引不符")
            names = spec.get("pin_names", {})
            if number in names and names[number] != pin.get("name"):
                difference(ref, number, names[number], pin.get("name"), "引脚名不符")
            net = pin.get("net")
            if "net" in pin and (not isinstance(net, str) or net != net.strip()):
                raise ValueError(f"{path} 的 net 类型或首尾空白异常")
            pins[number] = net
            if number not in spec.get("pins", {}):
                difference(ref, number, None, net, "额外引脚")
        normalized[ref] = {"props": {k: props.get(k) for k in spec.get("props", {})},
                           "pins": pins}
    return normalized


def check(expected: dict, netlist: dict, readback: list[dict] | None = None) -> dict:
    """用独立预期表检查连接。格式损坏抛 ValueError，业务差异保留两端原文。"""
    if _object(netlist, "网表").get("version") != "2.0.0":
        raise ValueError("只支持 JLCEDA Pro JSON 网表 2.0.0")
    case, parts = expected["case"], expected["parts"]
    if not parts:
        raise ValueError("预期器件表为空")
    differences = []

    def difference(ref, field, wanted, actual, reason, source="netlist"):
        differences.append(dict(case=case, ref=ref, field=field, expected=wanted,
                                actual=actual, reason=reason, source=source))

    components = _object(netlist.get("components"), "components")
    editor = _readback(readback, parts, difference)
    normalized = _parse(_index(components.values(), parts, "netlist", difference), parts, difference)
    nets, targets = _nets(normalized), _nets(parts)
    anonymous = set(expected.get("anonymous", []))
    if anonymous & {"SUM", "OUT", "VDD", "VREF", "GND", "@NC", "@CASE"}:
        raise ValueError("指定网络、NC 与待核外壳脚不得声明为匿名")
    status = {}
    for ref, part in parts.items():
        pins = normalized.get(ref, {}).get("pins", {})
        for number, wanted in part["pins"].items():
            actual = pins.get(number)
            if number not in pins:
                state = "未导出引脚"
            elif actual is None:
                state = "缺少 net 字段"
            elif actual == "":
                state = "空网名"
            elif len(nets[actual]) == 1:
                state = "单脚网"
            else:
                state = "多脚网"
            active = number in editor.get(ref, {}).get("active_nc", [])
            status[f"{ref}.{number}"] = "主动 NC" if active else state
            if wanted == "@NC":
                if not active or actual != "":
                    difference(ref, number, wanted, actual, f"主动 NC 未确认或已接线，{state}")
            elif active:
                difference(ref, number, wanted, "NC", "意外主动 NC", "readback")
            elif wanted == "@CASE":
                if actual != "":
                    difference(ref, number, wanted, actual, f"待核外壳脚应独立留空，{state}")
            elif wanted in anonymous:
                if actual in targets.keys() - anonymous or nets.get(actual) != targets[wanted]:
                    difference(ref, number, wanted, actual, "匿名网引脚集合或名称隔离不符")
            elif actual != wanted:
                difference(ref, number, wanted, actual, f"连接不符，{state}")
    return dict(ok=not differences, case=case, differences=differences,
                pins=sum(len(p["pins"]) for p in normalized.values()), nets=nets,
                normalized=normalized, pin_status=status, readback=readback is not None)


def is_rf_fault(result: dict) -> bool:
    """只有 S0 其余属性及引脚均正常、R1.1 确认断开时才接受反例。"""
    if result["ok"] or result["case"] != "S0" or len(result["differences"]) != 1:
        return False
    diff, = result["differences"]
    if (diff["ref"], diff["field"], diff["expected"], diff["source"]) != (
            "R1", "1", "SUM", "netlist"):
        return False
    nets = result["nets"]
    if "C1.1" not in nets.get("SUM", []) or not {"C1.2", "R1.2"} <= set(nets.get("OUT", [])):
        return False
    state = result["pin_status"]["R1.1"]
    return state == "空网名" or (state == "未导出引脚" and result["readback"])
