"""阶段 1 离线算例。默认用 0.9 A/W 和 1 至 10 uW 计算 PIN 光生电流。"""

import argparse
from math import isfinite

from pydantic import ValidationError

from optoeda.core.photodiode import (
    ResponsivityCurve,
    photocurrent,
    quantum_efficiency,
    shot_noise_density,
    shot_noise_rms,
)
from optoeda.core.units import PowerRange, wavelength_to_m


def calculate(args: argparse.Namespace) -> list[str]:
    power = PowerRange(minimum=args.power_uw[0], maximum=args.power_uw[1], unit="uW")
    lines = [f"有效面入射功率 {power.minimum:g} 至 {power.maximum:g} uW"]
    response = args.responsivity
    if args.demo_curve_nm is not None:
        curve = ResponsivityCurve(
            source="F-04 合成示例，未绑定真实器件",
            conditions="假定温度和偏压恒定",
            points=((1500e-9, 0.8), (1600e-9, 1.0)),
        )
        wavelength = wavelength_to_m(value=args.demo_curve_nm, unit="nm")
        response = curve.at(wavelength)
        qe = quantum_efficiency(response, wavelength)
        lines.append(f"{curve.source}，{curve.conditions}")
        lines.append(f"波长 {args.demo_curve_nm:g} nm，外量子效率 {qe:.4%}")

    currents = [photocurrent(p, responsivity_a_per_w=response) for p in power.watts()]
    low, high = (i * 1e6 for i in currents)
    unit = "uA"
    if not isfinite(high):
        low, high = currents
        unit = "A"
    lines.append(f"响应度 {response:.8g} A/W，光生电流 {low:.8g} 至 {high:.8g} {unit}")

    if args.dark_current_a is not None:
        lines.append(f"假设反偏暗电流 {args.dark_current_a:g} A，仅计算探测器散粒噪声")
        for label, current in zip(("下限", "上限"), currents, strict=True):
            density = shot_noise_density(current, dark_current_a=args.dark_current_a)
            line = f"功率{label}的单边幅度谱密度 {density:.8g} A/sqrt(Hz)"
            if args.enbw_hz is not None:
                rms = shot_noise_rms(current, args.dark_current_a, enbw_hz=args.enbw_hz)
                line += f"，ENBW {args.enbw_hz:g} Hz 下为 {rms:.8g} A RMS"
            lines.append(line)
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--power-uw", type=float, nargs=2, default=(1, 10), metavar=("MIN", "MAX"),
        help="有效面入射光功率的上下限，单位 uW",
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--responsivity", type=float, default=0.9, help="已知响应度，单位 A/W")
    source.add_argument("--demo-curve-nm", type=float, help="按合成曲线插值，范围 1500 至 1600 nm")
    parser.add_argument("--dark-current-a", type=float, help="计算单边散粒噪声时指定暗电流，单位 A")
    parser.add_argument("--enbw-hz", type=float, help="计算 RMS 时指定等效噪声带宽，单位 Hz")
    args = parser.parse_args()
    if args.enbw_hz is not None and args.dark_current_a is None:
        parser.error("计算 RMS 需要显式指定 --dark-current-a")
    try:
        lines = calculate(args)
    except ValidationError as exc:
        error = exc.errors()[0]
        field = ".".join(map(str, error["loc"])) or exc.title
        reason = {
            "greater_than_equal": "不能为负数",
            "greater_than": "必须大于零",
            "finite_number": "必须为有限数值",
        }.get(error["type"], error["msg"])
        parser.error(f"{field} {reason}")
    except ValueError as exc:
        parser.error(str(exc))
    print(*lines, sep="\n")


if __name__ == "__main__":
    main()
