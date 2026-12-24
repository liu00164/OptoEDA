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
