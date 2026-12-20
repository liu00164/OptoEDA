"""离线案例 A、B 和 D。所有器件参数均为合成测试输入。"""

import csv
import json
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp

from pydantic import ValidationError

from optoeda.core.tia import TIADesignInput, TIADesignResult, design_tia
from optoeda.core.units import wavelength_to_m


def new_output(name: str) -> Path:
    root = Path(__file__).resolve().parents[1] / "outputs"
    root.mkdir(exist_ok=True)
    return Path(mkdtemp(prefix=f"tia-{name}-{datetime.now():%Y%m%d-%H%M%S}-", dir=root))


def case_a(**changes) -> TIADesignInput:
    data = dict(source="案例 A 手算，仅理想直流", power=dict(minimum=1, maximum=10, unit="uW"),
                responsivity_a_per_w=.9, target="baseline", target_v=2)
    return TIADesignInput.model_validate(data | changes)


def case_b() -> TIADesignInput:
    """假设 PIN 反偏约 2.5 V，另一端接 5 V。参考电压已经含同相端直流偏流效应。"""
    return case_a(
        source="案例 B 全部为合成测试数据，300 K，固定反偏约 2.5 V，阻容负载对地",
        wavelength_m=wavelength_to_m(1550, "nm"), direction="in", supply_v=(0, 5),
        reference_v=2.5, dark_current_a=1e-9, shunt_ohm=1e10,
        opamp=dict(a0=1e5, gbw_hz=40e6, bias_a=50e-12, offset_v=.2e-3,
                   common_mode_v=(.2, 4.8), output_v=(.15, 4.85), drive_a=.01, slew_v_s=20e6),
        tolerance=dict(rf=.001, responsivity=.005, dark_a=.5e-9, bias_a=25e-12,
                       offset_v=.1e-3, reference_v=.002),
        capacitance=dict(ac_ground=True, cpd_f=5e-12, cdiff_f=2e-12, ccm_f=1e-12,
                         pcb_f=1e-12, pad_f=1e-12, other_f=0),
        feedback=dict(parasitic_f=.1e-12, candidates_f=tuple(i * 1e-13 for i in range(1, 16))),
        bandwidth_hz=1e6, phase_margin_deg=60, peaking_db=.5, load_ohm=10e3, load_f=5e-12,
        bias_budget_v=.1e-3, offset_budget_v=.5e-3, detection_snr=3, snr_min_db=50,
        dynamic_range_db=30,
        noise=dict(low_hz=10, high_hz=10e6, temperature_k=300,
                   en_v_sqrt_hz=5e-9, in_a_sqrt_hz=.5e-12, en_corner_hz=100, in_corner_hz=50,
                   reference_v_sqrt_hz=1e-9, bias_ohm=10, plus_a_sqrt_hz=.5e-12, plus_corner_hz=50),
    )


def case_d() -> list[dict]:
    """只改动所列字段。检查失败、数据不足和非法输入分别保存。"""
    variants = [
        ("负光功率", "power.minimum", -1, "拒绝光学输入，请换算成非负入射功率。"),
        ("上下限颠倒", "power.minimum", 11, "无法确定端点，请核对大小和单位。"),
        ("非法响应度", "responsivity_a_per_w", -1, "无法转换光电流，请核对响应度及波长。"),
        ("零电阻", "rf_ohm", 0, "反馈短路，请给正阻值。"),
        ("负电阻", "rf_ohm", -1, "无源模型不支持，请给正阻值。"),
        ("负电容", "capacitance.cpd_f", -1e-12, "检查反偏下的结电容和 F 单位。"),
        ("电容重复", "capacitance.total_f", 1e-11, "无法确定 Cin，总值和分量只留一种。"),
        ("零带宽", "bandwidth_hz", 0, "无法估算 GBW，请指定正带宽。"),
        ("负带宽", "bandwidth_hz", -1, "检查 Hz 单位及带宽定义。"),
        ("电源颠倒", "supply_v", (5, 0), "无法检查摆幅，请按低轨、高轨给出。"),
        ("参考越界", "reference_v", 6, "无法建立工作点，请将基准置于供电内并复核共模。"),
        ("饱和", "rf_ohm", 330e3, "输出越界，降低反馈电阻，复查灵敏度。"),
        ("GBW 不足", "opamp.gbw_hz", 2e6, "带宽不足，比较更高 GBW 或更低 Cin。"),
        ("过补偿", "feedback.external_f", 2e-12, "反馈极点过低，减小外接电容。"),
        ("相位裕度不足", "feedback.external_f", 0, "峰化大，按复算候选增加补偿。"),
        ("无单位交点", "opamp.a0", .5, "PM 无定义，核实低频开环增益和量纲。"),
        ("缺运放参数", "opamp.gbw_hz", None, "不能计算频响，补充候选的主极点积。"),
        ("缺电压噪声", "noise.en_v_sqrt_hz", None, "仅部分估算，补全电压噪声谱。"),
        ("非数值", "reference_v", float("nan"), "拒绝 NaN，核实参考源。"),
        ("无穷", "opamp.a0", float("inf"), "需用有限的开环线性倍数。"),
        ("数值溢出", "bandwidth_hz", 1e300, "频率平方无法表示，核对 Hz 数量级。"),
        ("约束冲突", "rf_min_ohm", 330e3, "电阻下限与摆幅、变化量冲突，放宽下限后复算。"),
    ]
    rows = []
    for name, path, value, action in variants:
        data = case_b().model_dump()
        prefix, _, key = path.rpartition(".")
        (data[prefix] if prefix else data)[key] = value
        row = dict(case=name, field=path, value=repr(value), action=action)
        try:
            result = design_tia(TIADesignInput.model_validate(data))
        except ValidationError as exc:
            error = exc.errors()[0]
            row.update(status="REJECTED", error=error["msg"])
        except ValueError as exc:
            row.update(status="REJECTED", error=str(exc))
        else:
            row.update(status=result.verdict, checks=[c.model_dump() for c in result.checks
                                                       if c.status != "PASS"],
                       warnings=result.warnings,
                       alternatives=[a.model_dump() for a in result.alternatives])
        rows.append(row)
    return rows


def save_csv(folder: Path, r: TIADesignResult) -> None:
    f, n = r.frequency.curve, r.noise
    columns = dict(frequency_hz=n.frequency_hz, input_asd_a_sqrt_hz=n.input_asd_a_sqrt_hz,
                   output_asd_v_sqrt_hz=n.output_asd_v_sqrt_hz, cumulative_rms_v=n.cumulative_rms_v,
                   nep_w_sqrt_hz=n.nep_w_sqrt_hz)
    for key, item in n.sources.items():
        columns[key + "_out_v_sqrt_hz"] = item.output_asd_v_sqrt_hz
    for name, data in (("noise", columns), ("frequency", f.model_dump())):
        with (folder / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file)
            writer.writerow(data)
            writer.writerows(zip(*data.values(), strict=True))
    with (folder / "checks.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=list(r.checks[0].model_dump()))
        writer.writeheader()
        writer.writerows(c.model_dump() for c in r.checks)


def main() -> None:
    folder = new_output("design")
    a = {
        "baseline": case_a(), "span": case_a(target="span"),
        "in": case_a(reference_v=2.5, direction="in"),
        "out": case_a(reference_v=2.5, direction="out"),
        "tolerance": case_a(tolerance=dict(rf=.01, responsivity=.01)),
    }
    results = {k: design_tia(v).model_dump() for k, v in a.items()}
    r = design_tia(case_b())
    faults = case_d()
    for name, data in (("A", results), ("B", r.model_dump()), ("D", faults)):
        (folder / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    save_csv(folder, r)
    print("合成参数，理论模型。结果目录", folder)
    for name, result in results.items():
        dc = result["dc"]
        print(f"A {name}  理想 {dc['ideal_rf_ohm']/1e3:.5f} kΩ，选用 {dc['rf_ohm']/1e3:g} kΩ，"
              f"最大变化量 {dc['delta_max_v']:.6g} V，端点差 {dc['span_v']:.6g} V，{result['verdict']}")
    print(f"B {r.verdict}  Rf {r.dc.rf_ohm/1e3:g} kΩ，Cin {r.cin_f*1e12:g} pF，"
          f"有效 Cf {r.feedback.effective_f*1e12:g} pF，带宽 {r.frequency.bandwidth_hz/1e6:.6f} MHz，"
          f"PM {r.frequency.phase_margin_deg:.3f}°")
    print(f"最低光功率下 {r.noise.output_rms_v*1e6:.3f} µV RMS，"
          f"SNR {r.performance.snr_min_db:.3f} dB，光动态范围 {r.performance.dynamic_range_db:.3f} dB")
    for row in faults:
        print(f"D {row['case']}  {row['status']}  {row['action']}")


if __name__ == "__main__":
    main()
