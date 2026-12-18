"""离线核对阶段 0 并联 RC 样件的嘉立创EDA JSON 网表。"""

import argparse
import json
import sys
from pathlib import Path

FIELDS = ("Manufacturer Part", "Supplier Part", "Value")
PARTS = {
    "R1": ("0603WAF2203T5E", "C22961", "220kΩ"),
    "C1": ("CL10C470JB8NNNC", "C1671", "47pF"),
}
NETS = {"1": "RC_IN", "2": "RC_OUT"}


def check_rc(netlist: dict) -> list[str]:
    errors = []
    seen = set()
    if netlist.get("version") != "2.0.0":
        errors.append("Expected netlist version 2.0.0")
    for part in netlist["components"].values():
        props = part["props"]
        ref = props.get("Designator")
        if ref not in PARTS:
            errors.append(f"Unexpected designator: {ref}")
            continue
        if ref in seen:
            errors.append(f"Duplicate designator: {ref}")
        seen.add(ref)
        for field, expected in zip(FIELDS, PARTS[ref], strict=True):
            if props.get(field) != expected:
                errors.append(f"{ref} {field}: expected {expected}, got {props.get(field)}")

        # 该版本的导出以引脚号为键。键、number 和 net 都必须相符。
        pins = part.get("pinInfoMap", {})
        for number, net in NETS.items():
            pin = pins.get(number, {})
            if pin.get("number") != number or pin.get("net") != net:
                errors.append(
                    f"{ref}.{number}: expected {net}, got pin {pin.get('number')} "
                    f"on {pin.get('net')}"
                )
        for number in pins.keys() - NETS.keys():
            errors.append(f"Unexpected pin: {ref}.{number}")
    for ref in PARTS.keys() - seen:
        errors.append(f"Missing designator: {ref}")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("netlist", type=Path)
    args = parser.parse_args()
    try:
        errors = check_rc(json.loads(args.netlist.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(f"Cannot read RC netlist: {exc}")
    if errors:
        print(*errors, sep="\n", file=sys.stderr)
        sys.exit(1)
    print("RC check passed: R1 and C1, 4 pins, RC_IN and RC_OUT")
