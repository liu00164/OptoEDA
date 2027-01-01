"""从同一版已校验设计生成中文报告和界面指标。无脚本、外链或外部字体。"""

from html import escape
from math import isfinite

from .wave import charts, theoretical

NA = "未计算"
_STATES = {"PASS": "通过", "FAIL": "不满足", "INSUFFICIENT_DATA": "证据不足",
           "WARNING": "有警告", "ok": "工具完成", "blocked": "已阻止",
           "clarify": "待补充", "failed": "调用失败"}
_LABELS = {"photocurrent": "光生电流", "tia": "跨阻放大器设计", "select": "器件筛选",
           "simulate": "等效仿真", "create": "合成原理图", "fault": "断脚反例",
           "check_good": "离线样本 · 良品", "check_fault": "离线样本 · 故障",
           "history": "历史图纸摘要", "clarify": "需求核对"}


def _state(key):
    return _STATES.get(key, key or "待核")


def _fmt(value, scale=1):
    if value is None:
        return NA
    if isinstance(value, (list, tuple)):
        return " → ".join(_fmt(v, scale) for v in value)
    if not isinstance(value, (float, int)):
        return str(value)
    if not isfinite(value) or not isfinite(value * scale):
        raise ValueError("报告数值或显示单位超出范围")
    return f"{value * scale:.8g}"


def _last(record, *actions):
    return next((item for item in reversed(record["tools"])
                 if item["action"] in actions and item["result"]["status"] == "ok"), {})


def _result(item):
    return item.get("result") or {}


def _context(record):
    """选型时指标只引用第一对，完整列表见同版明细。禁止跨候选拼接指标。"""
    item = _last(record, "tia", "select") or _last(record, "photocurrent")
    r = _result(item)
    detail = item.get("detail") or {}
    c = r.get("conditions") or r.get("request") or {}
    if item.get("action") == "select":
        row = (r.get("candidates") or [{}])[0]
        detail = (detail.get("candidates") or [{}])[0]
        return item, c, row.get("result") or {}, row.get("current_a"), detail
    return item, c, r.get("metrics") or {}, r.get("current_a"), detail


def metrics(record: dict) -> list[dict[str, str]]:
    """要求与结果在同一行使用相同单位。判定引用计算层检查，未提供项不赋零。"""
    item, c, m, current, detail = _context(record)
    if not item:
        return []
    sim = _last(record, "simulate")
    s = _result(sim)
    wave = record.get("wave") or {}
    rows = []
    checks = {check["name"]: check for check in detail.get("checks", [])}
    ref = f"#{item['index']}"
    if sim:
        ref += f" / #{sim['index']}"

    def add(name, value, *, scale=1, requirement=None, test="", measured=None, verdict=""):
        if not verdict:
            check = checks.get(test, {})
            verdict = ("理论" + _state(check["status"]) if check else
                       ("仅列值" if value is not None else "待核"))
        rows.append({"指标": name, "要求": requirement or "—", "理论": _fmt(value, scale),
                     "等效仿真": _fmt(measured, scale) if s else "未运行",
                     "厂商模型": "未验证", "实物": "未测", "判定": verdict, "证据": ref})

    def target(key, sign="≥", scale=1):
        return sign + _fmt(c[key], scale) if c.get(key) is not None else "未指定"

    add("光生电流 / µA", current, scale=1e6, verdict="估算" if current else "缺响应度")
    if not m:
        return rows
    add("反馈电阻 / kΩ", m.get("rf_ohm"), scale=.001, test="rf")
    add("外接 Cf / pF", m.get("external_f"), scale=1e12)
    add("反馈寄生 / pF", m.get("parasitic_f", (c.get("feedback") or {}).get("parasitic_f")), scale=1e12)
    add("有效 Cf / pF", m.get("effective_f"), scale=1e12)
    add("输入总电容 / pF", m.get("cin_f"), scale=1e12, test="cin")
    gbw = checks.get("gbw", {})
    add("运放 GBW 初筛 / MHz", gbw.get("actual"), scale=1e-6, test="gbw",
        requirement="≥" + _fmt(gbw["target"], 1e-6) if gbw.get("target") is not None else None)
    basis = c.get("target")
    for key, sim_key, label in (("zero_v", "zero_v", "零光"), ("low_light_v", "low_v", "弱光"),
                               ("high_light_v", "high_v", "强光")):
        absolute = basis == "absolute" and key == "high_light_v"
        add(label + "对地 / V", m.get(key), measured=s.get(sim_key),
            requirement=target("target_v", "≥" if c.get("absolute_limit") == "min" else "≤") if absolute else None,
            test="output" if absolute else "")
    add("强光相对零光 |ΔV| / V", m.get("delta_max_v"),
        requirement=target("target_v", "≤") if basis == "baseline" else None,
        test="output" if basis == "baseline" else "",
        measured=abs(s["delta_v"]) if s.get("delta_v") is not None else None,
        verdict=_flag(s.get("output_met"), "仿真") if s else "")
    add("端点差绝对值 / V", m.get("span_v"), measured=wave.get("span_v"),
        requirement=target("target_v", "≤") if basis == "span" else None,
        test="output" if basis == "span" else "")
    add("直流目标余量 / mV", m.get("margin_v"), scale=1e3, requirement="≥0",
        test="output", measured=s.get("margin_v"))
    add("最坏目标余量 / mV", m.get("worst_margin_v"), scale=1e3,
        requirement="≥0", test="worst_output")
    add("瞬态 |ΔV| 峰值 / V", None, measured=s.get("transient_peak_v"),
        requirement=target("target_v", "≤") if basis == "baseline" else None,
        verdict={True: "越限", False: "仿真通过"}.get(s.get("transient_exceeds"), "待核"))
    add("−3 dB 带宽 / MHz", m.get("bandwidth_hz"), scale=1e-6,
        requirement=target("bandwidth_hz", scale=1e-6), test="bandwidth", measured=s.get("bandwidth_hz"),
        verdict=_flag(s.get("bandwidth_met"), "仿真") if s else "")
    add("峰化 / dB", m.get("peaking_db"), test="peaking",
        requirement=target("peaking_db", "≤"), measured=wave.get("peaking_db"))
    add("相位裕度 / °", m.get("pm_deg"), test="phase_margin", requirement=target("phase_margin_deg"))
    add("闭环极点", _state(checks.get("stable", {}).get("status")), test="stable", requirement="均在左半面")
    add("弱光输出 RMS / µV", m.get("known_rms_v"), measured=s.get("low_rms_v"), scale=1e6,
        verdict="仅已知项" if not m.get("noise_complete") else "模型内完整")
    add("强光输出 RMS / µV", (detail.get("performance") or {}).get("noise_max_v"),
        measured=s.get("high_rms_v"), scale=1e6)
    add("弱光 SNR / dB", m.get("snr_db"), requirement=target("snr_min_db"), test="snr")
    add("光动态范围 / dB", m.get("dynamic_range_db"), requirement=target("dynamic_range_db"),
        test="dynamic_range")
    return rows


def _flag(value, prefix=""):
    return prefix + {True: "通过", False: "未通过"}.get(value, "待核")


def _e(value):
    return escape(str(value) if value is not None else "未提供")


def _table(headers, rows, css=""):
    head = "".join(f"<th>{_e(k)}</th>" for k in headers)
    body = "".join("<tr>" + "".join(f"<td>{_e(v)}</td>" for v in row) + "</tr>" for row in rows)
    if not body:
        return ""
    tag = f'<table class="{css}">' if css else "<table>"
    return f'<div class="grid">{tag}<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _list(lines, style=""):
    values = "".join("<li>" + _e(x) + "</li>" for x in lines if x)
    return f'<ul class="{style}">{values}</ul>' if values else ""


def _summary(record):
    item, c, m, current, detail = _context(record)
    r = _result(item)
    if item.get("action") == "select":
        count = r["counts"]
        by = count["by_status"]
        yield (f"筛选 {count['pairs']} 对，淘汰 {by.get('FAIL', 0)} 对，"
               f"缺证 {by.get('INSUFFICIENT_DATA', 0)} 对，确认合格 {len(r['qualified'])} 对。"
               "应先核对温度与偏压下的绝对响应度、实际负载、完整噪声和封装。")
        if r["candidates"]:
            first = r["candidates"][0]
            mode = "条件试算" if c.get("conditional") else "严格匹配"
            yield f"{mode}。首对为 {first['pin']} 与 {first['amp']}，仅供检查。"
    if current:
        yield f"有效面光生电流 {_fmt(current, 1e6)} µA，按功率下限至上限排列。"
    if m:
        yield (f"理论判定为{_state(m.get('core_verdict'))}。Rf {_fmt(m.get('rf_ohm'), .001)} kΩ，"
               f"外接 Cf {_fmt(m.get('external_f'), 1e12)} pF，带宽 {_fmt(m.get('bandwidth_hz'), 1e-6)} MHz。")
        for check in detail.get("checks", []):
            if check.get("status") == "FAIL":
                yield f"{check['name']} 未通过。{check.get('reason', '')} {check.get('advice', '')}"
    s = _result(_last(record, "simulate"))
    if s:
        yield (f"等效模型直流{_flag(s['output_met'])}，余量 {s['margin_v'] * 1e3:+.3f} mV。"
               f"带宽{_flag(s['bandwidth_met'])}。{s['edge_s'] * 1e9:g} ns 边沿 |ΔV| 峰值 "
               f"{s['transient_peak_v']:.6f} V，余量 {s['transient_margin_v'] * 1e3:+.3f} mV。"
               + ("瞬态越限。需检查补偿、增益和实际激励后重新验证。" if s["transient_exceeds"] else s["warning"]))
    elif m:
        yield "本版无可用等效仿真。不能从静态结果推断瞬态合格。"
        if item.get("draft") == {"preset": "synthetic_b"}:
            yield "合成 B 历史等效分析有 20 ns 边沿越限风险。该提示来自阶段 4，不属于本版仿真结果。"
    create = _result(_last(record, "create"))
    if create:
        yield (f"原图重开后逐脚核对{_flag(create['netlist_ok'])}，差异 {create['differences']} 处，"
               f"严格 DRC {_flag(create['drc'])}。")
    if record.get("bom"):
        yield record["bom"]["warning"]
        if record["bom"]["case"] == "S0":
            yield "BPW34S-Z 不能证明 1550 nm 探测能力。D1、U1 仅作连通演示。"
    else:
        yield "无可核实工程物料。候选器件与理论值不能直接用于采购或投板。"
    for t in record["tools"]:
        result = t["result"]
        for issue in result.get("diagnostic", []):
            yield f"{_LABELS.get(t['action'], '核查')}，{issue}"
        if result.get("fault"):
            for issue in result["fault"].get("diagnostic", []):
                yield f"独立断脚副本，{issue}"
        if result["status"] != "ok":
            yield f"#{t['index']} {_state(result['status'])}。{result.get('reason', '')}"
            yield from (result.get("missing") or {}).values()
    for turn in record.get("rounds", record.get("turns", [])):
        if turn.get("unfulfilled"):
            yield f"第 {turn['turn']} 轮未完成的动作包括 " + "、".join(turn["unfulfilled"])
        if turn.get("stop") in {"failed", "blocked", "corrected", "no_call", "incomplete"}:
            yield f"第 {turn['turn']} 轮结束状态为 {turn['stop']}，请查看本地会话及操作回执。"
    if not record["tools"]:
        yield "本版没有工具结果，需补充请求并核实会话结束原因。"
    yield "未获工程签核。厂商模型、实物和人工复核尚无本版通过证据。"


def _inputs(record):
    item, c, m, _, detail = _context(record)
    r = _result(item)
    draft = (item or (record["tools"] or [{}])[-1]).get("draft") or {}
    merged = draft | c
    power = merged.get("power") or {}
    noise = c.get("noise") or {}
    node = merged.get("node") or {"in": "anode", "out": "cathode"}.get(c.get("direction"))
    basis = {"absolute": "强光对地 " + str(c.get("absolute_limit") or ""),
             "baseline": "相对零光变化量上限", "span": "端点差上限"}
    preset = {"external_b": "案例 B 外部约束，显式值优先",
              "synthetic_b": "合成 B，显式值优先"}.get(draft.get("preset"), "未采用")
    rows = [("已确认预设", preset), ("响应度依据", r.get("source") or (
        "按器件库条件核对，见下表" if item.get("action") == "select" else "未指定"))]
    if power:
        rows.append(("入射功率", f"{_fmt(power.get('minimum'))} → {_fmt(power.get('maximum'))} "
                              + str(power.get("unit") or "单位待补")))
    for label, value, unit, scale in (
        ("工作波长", merged.get("wavelength_nm"), "nm", 1),
        ("工作波长", c.get("wavelength_m") if "wavelength_nm" not in merged else None, "nm", 1e9),
        ("绝对响应度", merged.get("responsivity_a_per_w", r.get("responsivity_a_per_w")), "A/W", 1),
        ("工作温度", merged.get("temperature_k", noise.get("temperature_k")), "K", 1),
        ("输入温度", draft.get("temperature_c"), "°C", 1),
        ("对地供电", merged.get("supply_v"), "V", 1),
        ("低阻参考", merged.get("reference_v"), "V", 1),
        ("另一电极", merged.get("other_v"), "V", 1),
        ("反偏", r.get("reverse_v"), "V", 1),
        ("测试负载电阻", merged.get("load_ohm"), "kΩ", .001),
        ("测试负载电容", c.get("load_f"), "pF", 1e12),
        ("反馈电阻理想上限或边界", m.get("ideal_rf_ohm"), "kΩ", .001),
        ("最小检测幅比", c.get("detection_snr"), "", 1),
        ("已知角点目标余量", m.get("known_corner_margin_v"), "mV", 1e3),
    ):
        if value is not None:
            rows.append((label, _fmt(value, scale) + " " + unit))
    if node:
        rows.append(("求和端", {"anode": "阳极，光增强时输出下降",
                             "cathode": "阴极，光增强时输出上升"}.get(node, "待核")))
    if merged.get("target_v") is not None:
        rows.append(("输出约束", basis.get(merged.get("target"), "基准待核") +
                     " " + _fmt(merged["target_v"]) + " V"))
    if c.get("series"):
        rows.append(("电阻系列", c["series"]))
    return (_table(("设计条件", "本版依据"), rows) + _list(c.get("assumptions", []))
            + _list(r.get("warnings", [])))


def _selection(record):
    item = _last(record, "select")
    if not item:
        return ""
    r, detail = item["result"], item.get("detail") or {}
    mode = "条件试算" if r["request"].get("conditional") else "严格匹配"
    rows = detail.get("candidates") or r["candidates"]
    out = f"<h2>器件筛选 · {mode}</h2><p>库版本 {_e(r['catalog_version'])}。{_e(r['ranking'])}</p>"
    out += _table(("PIN", "运放", "判定", "Rf / kΩ", "Cf / pF", "带宽 / MHz", "首项淘汰或缺证原因"), (
        (c["pin"], c["amp"], _state(c["status"]), _fmt((c["result"] or {}).get("rf_ohm"), .001),
         _fmt((c["result"] or {}).get("external_f"), 1e12),
         _fmt((c["result"] or {}).get("bandwidth_hz"), 1e-6),
         (c["reject"] or c["gaps"] or ["—"])[0]) for c in rows))
    if not rows:
        return out + "<p>没有候选结果。</p>"
    out += "<h3>指标表引用第一对候选，排序不构成推荐</h3>"
    for part, group in ((rows[0]["pin"], "pins"), (rows[0]["amp"], "amps")):
        info = detail.get("evidence", {}).get(part) or {}
        model = detail.get(group, {}).get(part) or {}
        out += f"<p><b>{_e(part)}</b>　{_e(info.get('maker'))} · {_e(info.get('document'))} · {_e(info.get('identity'))}</p>"
        if model.get("response") is not None:
            out += f'<p>本工作点响应度 {_e(_fmt(model["response"]))} A/W</p>'
        data = info.get("params") or {}
        out += _table(("使用项", "原始值", "等级", "测试条件", "手册位置"), (
            (key, f"{data[key]['value']} {data[key]['unit']}", data[key].get("grade"),
             data[key].get("conditions"), data[key].get("ref")) for key in model.get("used", []) if key in data))
    return out + _list(rows[0]["reject"] + rows[0]["gaps"])


def _performance(record):
    rows = metrics(record)
    if not rows:
        return "<p>缺少本版光学或电气计算结果。</p>"
    section = _table(rows[0], (row.values() for row in rows))
    item, c, m, _, detail = _context(record)
    if not m:
        return section
    section += ("<p>相位裕度取理论环路交点。闭环交流分析不能单独证明环路稳定性。"
                "最坏余量仅在误差数据可用时给出。单一指标通过不能替代整体签核。</p>")
    noise = c.get("noise") or c
    sources = {key: src["rms_v"] for key, src in
               (detail.get("noise") or {}).get("sources", {}).items()} or detail.get("noise_sources_v")
    if sources:
        names = {"bias": "偏置电阻", "dark_shot": "暗电流散粒", "feedback": "反馈电阻",
                 "photo_shot": "光生散粒", "reference": "参考源", "shunt": "并联电阻",
                 "voltage": "输入电压", "inverting": "反相端电流", "noninverting": "同相端电流"}
        section += (f"<h3>弱光输出噪声 · 理论分源</h3><p>单边积分范围 "
                    f"{_e(_fmt(noise.get('low_hz')))} 至 {_e(_fmt(noise.get('high_hz')))} Hz。"
                    "未列源不可视作零。等效仿真只含已知白谱，1/f 项保留在理论中。</p>")
        section += _table(("噪声源", "输出 RMS / µV"), (
            (names.get(k, k), _fmt(v, 1e6)) for k, v in sources.items()))
    if item["action"] == "tia" and not record.get("wave"):
        section += theoretical(detail)
    return section


def _simulation(record):
    sim = _result(_last(record, "simulate"))
    if not sim:
        return ""
    wave = record.get("wave") or {}
    out = (f"<h2>等效电路 · {_e(sim['version'])}</h2><p>求解状态 {_e(sim['solver'])}，"
           f"标定 {_e(sim['calibration'])}，共 {_e(sim['analyses'])} 项分析。"
           "PIN 等效支路与单极点运放，理想缓冲器未模拟电源电流或限幅。"
           f"{_e(sim['tolerances'])}</p>")
    if not wave:
        return out + "<p>无波形证据，不绘制仿真曲线。</p>"
    out += (f"<p>交流激励 {wave['ac_a'] * 1e6:g} µA。脉冲从 {wave['start_s'] * 1e6:g} µs 起，"
            f"{wave['return_s'] * 1e6:g} µs 返回。基准取零光工作点 {wave['zero_v']:.6f} V。"
            f"已核查 AC 与瞬态日志，温度 {wave['temp_c']:g} °C，"
            f"从 {wave['tran_points']} 个时间点、{wave['ac_points']} 个频点分段取极值绘制。</p>")
    out += "".join(f"<figure>{svg}</figure>" for svg in charts(wave))
    return out + f"<p>原始证据位于 {_e(wave['source'])} 的 tran、ac 子目录及 summary.json。</p>"


def _eda(record):
    parts = []
    for tool in record["tools"]:
        action, r = tool["action"], tool["result"]
        if r["status"] != "ok" or action not in ("check_fault", "check_good", "create", "fault", "history"):
            continue
        parts.append(f"<h3>#{_e(tool['index'])}　{_e(_LABELS[action])}</h3><p>{_e(r.get('warning'))}</p>")
        if action == "history":
            parts.append(_table(("历史工况", "Rf / kΩ", "外接 / pF", "寄生 / pF", "严格 DRC", "缺项"), (
                (name, _fmt(row["rf_ohm"], .001), _fmt(row["external_f"], 1e12),
                 _fmt(row["parasitic_f"], 1e12), _flag(row["drc"]), "、".join(row["issues"]))
                for name, row in r["cases"].items())))
            continue
        pages = [("重开" if action == "create" else "样本", r, r.get("exit_code"))]
        if action == "fault":
            pages = [(label, r[key], code) for label, key, code in zip(
                ("对照", "断脚", "复查"), ("normal", "fault", "recheck"), r["ordinary_exit_codes"], strict=True)]
            parts.append(f"<p>独立反例流程退出 {_e(r['exit_code'])}，源工程完整性检查{_flag(r['original_unchanged'])}。</p>")
        parts.append(_table(("对象", "件 / 网 / 脚", "差异", "普通退出码", "严格 DRC", "R1 脚 1 / 2", "C1 脚 1 / 2"), (
            (title, f"{p['devices']} / {p['nets']} / {p['pins']}", p["differences"], code,
             _flag(p["drc"]) if "drc" in p else "未运行",
             *(" / ".join(p["feedback"][ref][n] or "空" for n in ("1", "2")) for ref in ("R1", "C1")))
            for title, p, code in pages)))
        for label, p, _ in pages:
            parts.append(_list(p["diagnostic"] + p.get("issues", [])))
            if "format" in p:
                fmt = p["format"]
                parts.append(f"<p>{label} · {_e(p['page'])} · 运行时 {_e(p['runtime'])} · "
                             f"{_e(p['text_count'])} 条标注。格式错误 / 警告 / 提示 "
                             f"{_e(fmt['error'])} / {_e(fmt['warning'])} / {_e(fmt['info'])}，"
                             f"{_e('、'.join(p['format_codes']))}。本地预览 {_e(p['preview'])}，人工待核。</p>")
    return "".join(parts) or "<p>本版没有可核查的图纸或样本。</p>"


def _bom(bom, label):
    if not bom:
        return ""
    out = (f"<h3>{label}</h3><p>{_e(bom['source'])} · {_e(bom['warning'])}。"
           f"物料{_flag(bom['material_ok'])}，连通{_flag(bom['connection_ok'])}。"
           f"纳入 {len(bom['included'])}，排除 {len(bom['excluded'])}，待核 {len(bom['pending'])}。</p>")
    out += _table(("位号", "数量", "标称", "厂家 / 订货号", "立创编号", "封装", "归类", "限制"), (
        (r["ref"], r["qty"], r["value"], (r.get("manufacturer") or "待核") + " / " + (r["mpn"] or "待核"),
         r["lcsc"], r["footprint"], r["status"], r["note"]) for r in bom["rows"]), "material")
    if bom["case"] == "S0" and bom["material_ok"]:
        out += ("<p>资料对应见 docs/eda-sources.md。D1 的光谱依据为 OSRAM BPW 34 S V1.7 p.1、3，"
                "U1 脚位见 SBOS365G p.4 图 6-1。R1 容差见风华 T 系列 p.1、3，"
                "C1 容差取自三环 DRAAW108M/1-2023 p.1、5–6，J1 引脚参考系列图 Rev. A p.1。</p>")
    return out + _table(("位号", "字段", "预期", "实读", "原因"), (
        (d.get("ref"), d.get("field"), d.get("expected"), d.get("actual"), d.get("reason"))
        for d in bom["differences"]))


_STYLE = """
*{box-sizing:border-box}
body{background:#eff3f7;color:#193148;margin:0;font:15px/1.65 "Microsoft YaHei","PingFang SC",
"Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1080px;margin:24px auto;background:white;padding:4%;border-top:6px solid #006d75}
header{border-bottom:1px solid #b9c9d4;padding-bottom:14px}
header p,footer{color:#486278;font-size:13px}
h1,h2,h3{line-height:1.35;break-after:avoid}
h1{font-size:30px;margin:8px 0}h2{font-size:21px;color:#006571;margin-top:28px}
h3{font-size:16px}p{margin:.6em 0}ul{padding-left:1.5em}
.review{padding:15px 20px 15px 36px;border-left:4px solid #b55519;background:#fff6e8;color:#70310a}
.review li{margin:.35em 0}
.grid{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;min-width:510px}
tr{break-inside:avoid}th,td{text-align:left;padding:7px 9px;border-bottom:1px solid #dbe4ec}
th{background:#164766;color:white;white-space:nowrap}
tbody tr:nth-child(even){background:#f4f8fb}
.material :is(th,td):is(:nth-child(-n+3),:nth-child(5),:nth-child(7)){white-space:nowrap}
.material td:nth-child(4){overflow-wrap:normal}
figure{margin:14px auto;text-align:center;break-inside:avoid}code{white-space:pre-wrap}
footer{margin-top:24px;border-top:1px solid #b9c9d4}
@media(max-width:600px){main{margin:0}h1{font-size:23px}body{font-size:14px}}
@page{size:A4;margin:14mm 12mm}
@media print{main{margin:0;padding:0}body{background:white;font-size:10pt}
.grid{overflow:visible}table{font-size:8pt;line-height:1.35;min-width:0}
th{color:#123c57;background:#e7eef4;white-space:normal}td,th{padding:4px 3px}
thead{display:table-header-group}h1{font-size:19pt}h2{font-size:14pt}
li{break-inside:avoid}svg{max-height:84mm}}
"""


def render(record: dict) -> str:
    """生成仅依赖本版结构化证据的自包含报告。包导出层负责校验源记录。"""
    if record.get("sealed") is not True or record.get("qualified") is not False:
        raise ValueError("仅接受已封存且保留未签核标记的设计")
    rev = int(record["revision"])
    mode = "离线工具" if record["mode"] == "offline" else "AI Agent"
    host = record.get("host") or {}
    run = _e(record["run"])
    parts = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">""",
        f'<title>OptoEDA · 设计报告 R{rev}</title><style>{_STYLE}</style></head><body><main>',
        f'<header><b>OptoEDA　/　{mode}　·　R{rev}　/　工程未签核</b><h1>光电探测前端设计报告</h1>',
        f'<p>{run}　·　封存状态 {_e(record["status"])}　·　仅供评审</p></header>',
        '<h2>结论与风险</h2>', _list(_summary(record), "review"),
        '<h2>需求与依据</h2>', _inputs(record), _selection(record),
        '<h2>性能与目标对照</h2>', _performance(record), _simulation(record),
        '<h2>图纸与连通核查</h2>', _eda(record),
        '<h2>工程物料</h2>',
        _bom(record.get("bom"), "位号映射") or "<p>无工程回读，未生成可用 BOM。</p>",
        _bom(record.get("fault_bom"), "独立故障副本"),
        '<h2>本版工具与证据</h2>',
        _table(("轮次", "事件", "动作", "工具状态", "读取方式", "固定解 SHA-256"), (
            (t["turn"], "#" + str(t["index"]), _LABELS.get(t["action"], t["action"]),
             _state(t["result"]["status"]), "未派发" if t.get("denied") else "缓存" if t.get("cached") else "执行",
             t["result"].get("snapshot_sha256") or "—") for t in record["tools"])),
        _table(("追溯项", "记录值"), [("源码", record["source"]), ("Python", record.get("python")),
               ("宿主", host.get("host")), ("开始时间", record.get("started")),
               ("提供方 / 模型", (host.get("provider") or "—") + " / " + (host.get("model") or "—")),
               ("Skill", (host.get("skill") or "—") + " " + str(host.get("skill_version") or "")),
               ("草稿指纹", record.get("fingerprint")), ("封存摘要", record.get("seal_sha256"))]),
        '<footer><p>计算依据见对应源码 docs/formulas.md。F-01 至 F-05 说明光电与基础跨阻，'
        'F-06 至 F-11 说明工作点与补偿、频响，F-12 至 F-14 说明噪声与动态范围，'
        'F-15 说明器件条件，F-16 至 F-18 说明等效模型和波形计量。</p>',
        '<p>事件号对应本地源记录 events.jsonl，明细按事件号查 detail-N.json。'
        '本地路径仅作索引。公开包不含会话原文、工程原件或厂家资料。</p>',
        f'<p>持有源记录时，按对应版本 README 安装后可再次导出本版。</p>'
        f'<code>python -X utf8 examples/delivery.py export {run} --revision {rev}</code>',
        '<p>独立检查下载包时请替换下列文件名。</p>'
        '<code>python -X utf8 examples/delivery.py verify "交付包.zip"</code>',
        '</footer></main></body></html>',
    ]
    return "".join(parts) + "\n"
