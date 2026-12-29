"""F5.1 的手审端子表。独立于布局、坐标、导出器及 EDA 会话。"""

from collections import defaultdict

from .check import value_si
from .design import Design

VERSION = "F5.1"
# 立创编号、订货号、厂家、库封装、标称值。C99 开头的社区条目不能作采购依据。
_RESISTORS = {
    220e3: ("C667183", "TD03G2203BT", "FH(风华)", "R0603", "220kΩ"),
    180e3: ("C667174", "TD03G1803BT", "FH(风华)", "R0603", "180kΩ"),
    300e3: ("C2989095", "TC0325B3003T5F", "UNI-ROYAL(厚声)", "R0603", "300kΩ"),
}
_CAPACITORS = {
    .5e-12: ("C5448829", "TCC0402COG0R5B500AT", "CCTC(三环)", "C0402", "0.5pF"),
    .7e-12: ("C344021", "GJM1555C1HR70CB01D", "muRata(村田)", "C0402", "0.7pF"),
}
_HEADER = ("C124378", "B-2100S04P-A110", "Ckmtw(灿科盟)", "HDR-TH_4P-P2.54-V-M")
_AMP = ("C96626", "OPA365AIDBVR", "TI(德州仪器)", "SOT-23-5_L3.0-W1.7-P0.95-LS2.8-BR")
_PIN = ("C67891", "BPW34S-Z", "OSRAM(欧司朗)", "SENSOR-TH_BPW34S-Z")
_CASE = ("C9900155491", "S5971", "", "TO-46-3_BD5.5-P1.27-L")


def _part(device, nets, names=None, *, role="库器件", symbol_only=False, omit_bom=False):
    code, model, maker, footprint, *value = device
    props = {"Supplier Part": code, "Manufacturer Part": model, "Manufacturer": maker,
             "FootprintName": footprint}
    if symbol_only:
        props = dict.fromkeys(props, "")
        props["Name"] = "PIN / REVIEW"
    if value:
        props["Value"], = value
    if omit_bom or symbol_only:
        props["Add into BOM"] = "no"
    pins = {str(i): net for i, net in enumerate(nets, 1)}
    return dict(role=role, lookup=code, library_name=model, symbol_only=symbol_only,
                props=props, pins=pins, pin_names=dict(zip(pins, names or pins, strict=True)))


def expected(design: Design) -> dict:
    """调用方只从 load_design 传入经重放的设计。返回不带任何布线坐标的快照。"""
    s0, s3 = design.case == "S0", design.case == "S3_300"
    r = _part(_RESISTORS[design.rf_ohm], ("SUM", "OUT"), role="Rf")
    c = _part(_CAPACITORS[design.cf_f], ("SUM", "OUT"), role="外接 Cf")
    r["props"]["Tolerance"] = "±0.1%"
    c["props"]["Temperature Coefficient"] = "C0G"
    c["tolerance_pf"] = "±0.1" if design.cf_f == .5e-12 else "±0.25"
    if (float(value_si(r["props"]["Value"], "Ω")) != design.rf_ohm or
            float(value_si(c["props"]["Value"], "F")) != design.cf_f):
        raise ValueError("物料表与固定解不一致")
    amp = _part(_AMP, ("OUT", "GND", "VREF", "SUM", "VDD"),
                ("OUT", "VS-", "IN+", "IN-", "VS+"), omit_bom=s0,
                role="合成运放几何占位" if s0 else "DBV 条件候选")
    if s3:
        pin = _part(_CASE, ("VDD", "@CASE", "SUM"), ("K", "2", "A"),
                    role="社区符号，Case 与封装待核，禁采购", symbol_only=True)
    else:
        pin = _part(_PIN, ("SUM", "VDD"), ("A", "C"), symbol_only=not s0,
                    role="仅演示极性，不能探测 1550 nm" if s0 else "仅借图形，目标封装和焊盘待核",
                    omit_bom=True)
    header = _part(_HEADER, ("VDD", "VREF", "GND", "OUT"), role="外部供电、参考、地、输出")
    parts = {"D1": pin, "U1": amp, "R1": r, "C1": c, "J1": header}
    # 系统库局部坐标，单位 mil。以焊盘号为键，方向与出处见 docs/eda-sources.md。
    pad_rows = {
        "R1": [(-29.66, 0), (29.66, 0)],
        "C1": [(-16.54, 0), (16.54, 0)],
        "D1": [(-120.08, 0), (120.08, 0)] if s0 else [],
        "J1": [(-150, 0), (-50, 0), (50, 0), (150, 0)],
        "U1": [(51.185, -37.4), (51.185, 0), (51.185, 37.4),
               (-51.185, 37.4), (-51.185, -37.4)],
    }
    for ref, rows in pad_rows.items():
        part = parts[ref]
        part["pads"] = {str(i): list(point) for i, point in enumerate(rows, 1)}
        part["symbol"] = "Header-Male-2.54_1x4" if ref == "J1" else part["library_name"]
    nets = defaultdict(list)
    for ref, part in parts.items():
        for number, net in part["pins"].items():
            nets[net].append(f"{ref}.{number}")
    title = ("S0    /    合成案例 B    /    300 K" if s0 else
             "S3_300    /    850 nm    /    25 °C" if s3 else
             f"{design.case}    /    1550 nm    /    25 °C")
    warning = ("合成验证    D1、U1 仅用于连通演示。BPW34S-Z 不适用于 1550 nm。" if s0 else
               "条件评审    目标 S5971。外壳屏蔽接法及 TO-18 封装待核，禁止投板。" if s3 else
               "条件评审    目标 G15553-003C。D1 为通用符号，端号由项目定义，封装待核。")
    texts = {
        "title": "OptoEDA    /    PIN 跨阻放大器      " + title,
        "warning": warning, "input": "01    光电输入",
        "direction": "光电流 K → A，光增强时输出下降",
        "polarity": "1 K     3 A     2 Case 待核" if s3 else "2 K (C)                 1 A",
        "feedback": "02    反馈支路", "branch": "C1 只装外接 Cf，R1 为 Rf",
        "parasitic": f"寄生 {design.parasitic_f * 1e12:g} pF 仅用于模型",
        "supply": "VDD   +5 V        VREF   低阻 2.5 V        GND   0 V",
        "load": "OUT 对地外接 10 kΩ ∥ 5 pF，仅加载一次",
        "limit": "零光基准    |Vout − Vdark| ≤ 2 V，瞬态另核",
        "header": "03    外部接口  J1", "power": "1   +5 V         2   VREF",
        "output": "3   GND          4   OUT",
    }
    return dict(version=VERSION, case=design.case, digest=design.snapshot_sha256, texts=texts,
                qualified=False, parts=parts, nets={k: sorted(v) for k, v in nets.items()},
                load="J1.4 至 J1.3 外接一次 10 kΩ ∥ 5 pF")
