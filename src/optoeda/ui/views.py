"""本地工作台。控件只收集本轮要求，权限、会话和正式导出交给 service。"""

from secrets import token_hex

import streamlit as st

from optoeda.agent.design import evaluate
from optoeda.agent.quantities import Draft
from optoeda.report import wave

from . import theme
from .forms import CASES, Fields
from .service import Desk, live_enabled
from .theme import display, guide, kpis, note, title


_MODES = ["离线设计", "AI 助手", "只读复核"]
_STATUS = {
    "ok": "工具完成", "clarify": "等待补充", "blocked": "已阻止", "failed": "执行失败",
    "no_call": "未调用工具", "incomplete": "部分操作未完成", "corrected": "撤回无依据结论",
    "PASS": "通过", "FAIL": "未通过", "UNKNOWN": "缺少证据", "WARNING": "警告",
    "INSUFFICIENT_DATA": "证据不足",
}
_DOWNLOADS = {
    "delivery.zip": ("完整 ZIP", "application/zip"), "report.html": ("中文报告", "text/html"),
    "design.json": ("设计 JSON", "application/json"), "mapping.csv": ("位号映射", "text/csv"),
    "bom.csv": ("BOM 清单", "text/csv"), "excluded.csv": ("排除与待核", "text/csv"),
    "manifest.json": ("文件清单", "application/json"), "bom.json": ("物料 JSON", "application/json"),
}


def _status(value):
    return _STATUS.get(value, value or "待核")


def _remember(doc):
    s = st.session_state
    if doc["sealed"] and doc["run"] not in s.archive:
        s.archive.insert(0, doc["run"])
    s.pop("bundle", None)
    s.pop("compared", None)
    return doc


def _issue(message, info):
    # 仅固定标题使用 Markdown。输入、回执和模型文字均以纯文本显示。
    st.error(message)
    note(info)


def _offline(s):
    title("输入条件", "离线 · 无模型调用")
    choice = st.selectbox("装载可编辑案例", list(CASES), key="case")
    action = CASES[choice]
    if s.get("choice") != action:
        s.choice, s.load_id = action, token_hex(8)
    error = st.empty()
    patch = {}
    if action in ("photocurrent", "tia", "select"):
        try:
            patch = Fields(action, s.load_id).collect()
        except ValueError as exc:
            with error.container():
                _issue("输入需要修正", str(exc))
            patch = None
    elif action in ("check_good", "check_fault"):
        name = "tia_good.json" if action == "check_good" else "tia_fault.json"
        st.caption(f"读取 tests/fixtures/{name} 和 tia_readback.json。只核对脱敏样本，不运行 DRC。")
    else:
        st.caption("核查阶段 5 验收表和固定解。无本轮实机证据。")

    if s.get("inputs") != (action, patch):
        if s.pop("local_doc", None):
            st.caption("输入已变化。请重新计算，旧记录可通过只读复核单独打开。")
        s.pop("bundle", None)
        s.inputs = (action, patch)
    token = s.setdefault("local_token", token_hex(8))
    if st.button("计算并封存", key="calc_" + token, type="primary", width="stretch",
                 disabled=patch is None):
        s.local_token = token_hex(8)
        s.pop("local_doc", None)
        try:
            with st.spinner("调用本地工具并复核记录…", show_time=True):
                s.local_doc = _remember(s.desk.offline(action, patch))
        except ValueError as exc:
            s.offline_error = str(exc)
        st.rerun()
    if failure := s.pop("offline_error", None):
        _issue("本次计算或核查未完成", failure)
    if st.button("恢复案例输入", width="stretch", key="restore_" + s.load_id):
        s.load_id = token_hex(8)
        s.pop("local_doc", None)
        st.rerun()
    if s.desk.active:
        st.caption("当前表单独立于 AI 会话。修改后请在 AI 助手中另行确认，旧授权不会转入表单。")
    return s.get("local_doc")


def _agent(s):
    desk = s.desk
    doc = s.get("agent_doc")
    latest = desk.revision if desk.active else max((doc or {}).get("revisions") or [0])
    title("需求与授权", f"会话最新 r{latest}" if latest else "新会话")
    locked = bool(doc and doc["sealed"])
    if desk.expired:
        st.warning("会话闲置超时，旧授权已失效。请在只读复核中核查原记录，继续对话需新建设计。")
        st.code(desk.expired, language=None, wrap_lines=True)
        s.pop("agent_doc", None)
        doc = None
    elif locked:
        st.info("已结束会话。可以复核历史版本或新建设计。")
    else:
        st.caption("发送后由本机 Codex 调用真实模型。只填写允许发送的需求，不含个人资料或路径。闲置 15 分钟自动关闭。")
        if s.get("local_doc"):
            st.caption("AI 会话只使用已确认的对话条件，离线表单不会自动覆盖当前版本。")
        token = s.setdefault("agent_token", token_hex(16))
        with st.form("agent_" + token, border=False, enter_to_submit=False):
            text = st.text_area("中文需求", key="text_" + token, height=122, max_chars=3000,
                                placeholder="描述入射光功率、响应度或选型目标。也可补充上一轮条件。")
            allow = []
            if live_enabled():
                st.caption("本轮操作员授权 · 仅原始合成 B，限 outputs 新副本。下一轮全部清零。")
                for action, name in (("simulate", "等效仿真"), ("create", "生成演示图"),
                                     ("fault", "独立断脚")):
                    if st.checkbox(f"{action} · {name}", key=action + "_" + token):
                        allow.append(action)
                st.caption("断脚须另起一轮，仅复制本次连通对照图。20 ns 边沿有越限风险，禁止生产。")
            else:
                st.caption("实机总开关已关闭。可对话、计算、选型和核查样本。")
            send = st.form_submit_button("发送需求", type="primary", width="stretch",
                                         key="send_" + token)
        if send:
            # 在任何外部调用前轮换整组控件。旧表单事件不能提交到下一轮。
            s.agent_token = token_hex(16)
            if not text.strip():
                s.agent_error = "请填写本轮需求。"
            elif "fault" in allow and len(allow) > 1:
                s.agent_error = "断脚实验须单独授权，不能同时申请仿真或画图。"
            else:
                try:
                    with st.spinner("正在处理本轮请求，请等待工具回执，切勿重复提交…", show_time=True):
                        s.agent_doc = _remember(desk.chat(text, allow, desk.revision, token))
                except ValueError as exc:
                    s.pop("agent_doc", None)
                    s.agent_error = str(exc)
            st.rerun()
        if message := s.pop("agent_error", None):
            _issue("本轮未完成，未自动重发", message)
            st.caption("请先核查工具现场和模型登录状态。也可切换至离线设计。")
        if st.button("结束并核查", width="stretch", disabled=not desk.active):
            try:
                with st.spinner("封存会话并重新核对证据…", show_time=True):
                    s.agent_doc = _remember(desk.close())
                st.rerun()
            except ValueError as exc:
                s.pop("agent_doc", None)
                _issue("封存核查未通过", exc)
                return None
    if st.button("新建设计", width="stretch", disabled=desk.active,
                 help="请先结束正在进行的会话。历史记录可在只读复核中打开。"):
        desk.reset()
        s.pop("agent_doc", None)
        s.agent_token = token_hex(16)
        st.rerun()
    return doc


def _review(s):
    title("打开归档", "只读")
    st.caption("只核查有权访问的已封存记录。按编号查找，不启动模型、仿真或 EDA。")
    if s.archive:
        picked = st.selectbox("本会话已封存记录", s.archive, index=None, placeholder="选取本会话归档")
        if picked and picked != s.get("picked"):
            s.run_name = picked
        s.picked = picked
    run = st.text_input("运行编号", key="run_name", placeholder="agent-日期-时间-随机后缀",
                        max_chars=80).strip()
    if run != (s.get("review_doc") or {}).get("run"):
        s.pop("review_doc", None)
    if st.button("校验并打开", type="primary", width="stretch", disabled=not run):
        s.pop("review_doc", None)
        try:
            with st.spinner("核对封存摘要、版本、工具与专业证据…", show_time=True):
                s.review_doc = _remember(s.desk.review(run))
        except ValueError as exc:
            _issue("归档校验未通过，停止展示和导出", exc)
    return s.get("review_doc")


def _version(s, doc):
    if not doc:
        return None
    name = doc["run"]
    st.caption("运行编号")
    st.code(name, language=None, wrap_lines=True)
    if not doc["sealed"]:
        st.caption("当前为预览。结束并核查后才能选择历史版本、下载文件。")
        return doc
    versions = sorted(doc["revisions"], reverse=True)
    revision = st.selectbox("设计版本", versions, format_func=lambda r: f"r{r}",
                            key=f"revision_{s.mode}_{name}")
    if revision != doc["revision"]:
        try:
            with st.spinner("重新校验选中版本…", show_time=True):
                doc = s.desk.review(name, revision)
            if s.mode == "只读复核":
                s.review_doc = doc
            elif s.mode == "AI 助手":
                s.agent_doc = doc
            else:
                s.local_doc = doc
        except ValueError as exc:
            _issue("所选版本校验未通过", exc)
            return None
    if revision != versions[0]:
        st.warning("正在查看历史版本。其证据和权限不会转入新设计。")
    return doc


def _start(s):
    if s.mode == "离线设计":
        action, patch = s.inputs
        if action == "photocurrent" and patch is not None:
            result = evaluate(Draft.model_validate(patch), action)
            if result["status"] == "ok":
                title("光生电流", "即时试算 · 未封存")
                theme.line(result)
                st.caption("F-01　I = R × P　｜　按输入工作点线性估算。点击「计算并封存」可生成报告。")
                return
            if result.get("missing"):
                st.warning("尚缺输入")
                note("\n".join(result["missing"].values()))
            elif result.get("reason"):
                _issue("无法试算", result["reason"])
        title("设计评审", "待计算")
        guide([("确认输入条件", "检查单位、极性与电压基准。空字段表示未知或自动选择，显式 0 表示零值。"),
               ("查看结果与限制", "计算并封存后可复核指标、缺失证据和样本差异。改参请重新计算。"),
               ("下载当前版本", "报告和交付包保留未通过项。离线操作不会创建实机工程。")])
    elif s.mode == "AI 助手":
        title("设计对话", "等待输入")
        guide([("只算光生电流", "给出有效面功率区间、单位和工作点响应度。后续可只更正一个端点。"),
               ("筛选探测器与运放", "描述波长、带宽、供电和输出约束。缺少基准或偏压时，根据追问继续补充。"),
               ("核查与交付", "实机限授权的合成演示。结束并核查后，可复核每个版本的工具回执、图纸和报告。")])
    else:
        title("证据核查", "未加载")
        guide([("指定运行编号", "输入 outputs 下的 agent 目录名称。不可填写完整路径。"),
               ("按版本查看", "单独核查所选版本的计算、波形、逐脚差异与物料，保留已有结论。")])


def _turns(doc):
    if doc["mode"] != "agent":
        return
    host = doc.get("host") or {}
    note(" · ".join(str(host[k]) for k in ("provider", "model", "host", "skill", "skill_version")
                   if host.get(k)))
    for offset, turn in enumerate(reversed(doc["turns"])):
        with st.expander(f"第 {turn['turn']} 轮 · {_status(turn['stop'])}", expanded=offset == 0):
            st.caption("输入")
            note(turn["text"])
            st.caption("助手答复")
            note(turn.get("answer") or "未收到有效答复")
            if turn.get("unfulfilled"):
                st.warning("以下授权操作未完成")
                note("、".join(turn["unfulfilled"]))
            if turn.get("granted"):
                note("本轮曾授权 " + "、".join(turn["granted"]) + " · 已清零")
            if turn.get("receipts"):
                st.json(turn["receipts"], expanded=False)


def _selection(tool, key):
    r, d = tool["result"], tool.get("detail") or {}
    counts = r["counts"]
    kpis(("组合", counts["pairs"], "对"), ("淘汰", counts["by_status"].get("FAIL", 0), "对"),
         ("待核", len(r["pending"]), "对"), ("确认合格", len(r["qualified"]), "对"))
    if not r["qualified"]:
        st.warning("无确认合格的组合。条件试算仅供评审，不能据排名推荐采购。")
    note(r["ranking"])
    rows = d.get("candidates") or r["candidates"]
    if not rows:
        return
    query = st.text_input("筛选候选型号", placeholder="输入 PIN 或运放订货号", key="query_" + key)
    shown = [row for row in rows if query.lower() in f"{row['pin']} {row['amp']}".lower()]
    if not shown:
        st.info("没有与当前筛选条件匹配的组合。")
        return
    st.dataframe([_pair(row, numeric=True) for row in shown], hide_index=True, width="stretch",
                 column_config={k: st.column_config.NumberColumn(format="%.7g")
                                for k in ("Rf / kΩ", "Cf / pF", "带宽 / MHz")})
    item = st.selectbox("查看组合依据", range(len(shown)),
                        format_func=lambda j: " × ".join([shown[j]["pin"], shown[j]["amp"]]),
                        key="pair_" + key)
    row = shown[min(item, len(shown) - 1)]
    for field, name in (("reject", "淘汰依据"), ("gaps", "证据缺口")):
        if row.get(field):
            st.caption(name)
            note("\n".join(dict.fromkeys(row[field])))
    with st.expander("器件库版本、资料与完整判据"):
        note(r["catalog_version"])
        st.json({name: d.get("evidence", {}).get(name) for name in (row["pin"], row["amp"])},
                expanded=False)
        st.json(row, expanded=False)


def _pair(row, numeric=False):
    result = row.get("result") or {}
    def quantity(key, scale):
        value = result.get(key)
        if numeric:
            return None if value is None else value * scale
        return display(value, scale)

    return {"PIN": row["pin"], "运放": row["amp"], "状态": _status(row["status"]),
            "Rf / kΩ": quantity("rf_ohm", .001), "Cf / pF": quantity("external_f", 1e12),
            "带宽 / MHz": quantity("bandwidth_hz", 1e-6),
            "淘汰与缺证": " · ".join(row["reject"] + row["gaps"])}


def _comparison(s, doc, key):
    if not doc["sealed"] or len(doc["revisions"]) < 2:
        return
    with st.expander("跨版本对照 · 各自独立核查"):
        other = st.selectbox("对照版本", [r for r in doc["revisions"] if r != doc["revision"]],
                             format_func=lambda r: f"r{r}", key="compare_" + key)
        if st.button("核查并对照", key="open_" + key):
            s.pop("compared", None)
            try:
                with st.spinner("正在核查…"):
                    s.compared = s.desk.review(doc["run"], other)
            except ValueError as exc:
                _issue("对照版校验未通过", exc)
        previous = s.get("compared") or {}
        if previous.get("run") == doc["run"] and previous.get("revision") == other:
            for column, current in zip(st.columns(2), (doc, previous)):
                with column:
                    title("设计", f"r{current['revision']}")
                    for tool in current["tools"]:
                        r = tool["result"]
                        if r.get("counts"):
                            q = r["request"]
                            note(f"{q['wavelength_nm']} nm · {q['temperature_k']} K")
                            note(f"确认合格 {len(r['qualified'])} / {r['counts']['pairs']} 对")
                            if r["counts"]["pairs"] == 1:
                                for name, val in _pair(r["candidates"][0]).items():
                                    note(f"{name}　{val}")
                        if r.get("current_a"):
                            note("光生电流 " + " 至 ".join(display(v, 1e6) for v in r["current_a"]) + " µA")
                    st.json([t["draft"] for t in current["tools"]], expanded=False)


def _connection(page):
    kpis(("器件", page["devices"], "件"), ("网络", page["nets"], "网"),
         ("引脚", page["pins"], "脚"), ("差异", page["differences"], "处"))
    if "drc" in page:
        note(f"{page['page']}　严格 DRC {'通过' if page['drc'] else '未通过'}　"
             f"标注 {page['text_count']} 条　格式错误 {page['format']['error']} / "
             f"警告 {page['format']['warning']} / 提示 {page['format']['info']}")
        if page.get("issues"):
            note("、".join(page["issues"]))
    else:
        st.caption("脱敏样本 · 未运行 DRC")
    if not page["netlist_ok"]:
        st.error("逐脚核查发现连接差异")
        note("\n".join(page["diagnostic"]))
    else:
        st.info("逐脚连接一致，未作工程签核。")
    note("　".join(f"{ref}　" + " ↔ ".join(pin or "空网" for pin in pins.values())
                 for ref, pins in page["feedback"].items()))


def _design(doc, key):
    _turns(doc)
    for tool in reversed(doc["tools"]):
        r, action = tool["result"], tool["action"]
        exit_code = f" · 退出 {r['exit_code']}" if "exit_code" in r else ""
        note(f"#{tool['index']}　{action} · {_status(r['status'])}{exit_code}" +
             (" · 使用同版回执" if tool.get("cached") else ""))
        if r.get("missing"):
            st.warning("请补充下列条件后继续")
            note("\n".join(f"{field}　{msg}" for field, msg in r["missing"].items()))
        if r.get("reason"):
            _issue("本步骤未完成", r["reason"])
        if r["status"] != "ok":
            continue
        if action == "photocurrent":
            theme.line(r)
            note("响应度来源 · " + r["source"])
        elif action == "select":
            _selection(tool, key + "_" + str(tool["index"]))
        elif action == "tia":
            m = r["metrics"]
            kpis(("Rf", display(m["rf_ohm"], .001), "kΩ"),
                 ("外接 Cf", display(m.get("external_f"), 1e12), "pF"),
                 ("理论带宽", display(m.get("bandwidth_hz"), 1e-6), "MHz"))
            note(f"理论判定　{_status(m['core_verdict'])}　｜　{r['source']}")
            if tool.get("draft") == {"preset": "synthetic_b"} and not doc.get("wave"):
                st.warning("本版仅有理论计算。合成 B 历史等效分析有 20 ns 边沿越限风险。")
            if m.get("low_light_v") is not None and m.get("high_light_v") is not None:
                note(f"对地输出　{display(m['low_light_v'])} → {display(m['high_light_v'])} V"
                     f"　｜　标称余量 {display(m['margin_v'], 1e3)} mV")
            if r["failed"]:
                st.error("以下指标未通过")
                st.json(r["failed"])
            if r.get("warnings"):
                note("\n".join(r["warnings"]))
            if chart := wave.theoretical(tool.get("detail") or {}):
                theme.plot(chart, "理论跨阻幅频曲线")
        elif action in ("check_fault", "check_good", "create"):
            _connection(r)
        elif action == "simulate":
            kpis(("等效带宽", display(r["bandwidth_hz"], 1e-6), "MHz"),
                 ("直流余量", display(r["margin_v"], 1e3), "mV"),
                 ("瞬态峰值", display(r["transient_peak_v"]), "V"))
        elif action == "fault":
            _connection(r["fault"])
            note(f"普通检查退出码 {r['ordinary_exit_codes']}　原件未变 {r['original_unchanged']}")
        elif action == "history":
            note(r["warning"])
            st.json(r["cases"], expanded=2)
    if any(t["action"] in ("tia", "select") and t["result"]["status"] == "ok" for t in doc["tools"]):
        from optoeda.report.html import metrics

        with st.expander("逐项指标、定义与证据"):
            if any(t["action"] == "select" for t in doc["tools"]):
                st.caption("选型指标表只引用归档首对组合，不随筛选变化，不构成推荐。")
            try:
                st.dataframe(metrics(doc), hide_index=True, width="stretch")
            except ValueError as exc:
                _issue("部分指标无法按显示单位表示", exc)


def _trace(doc):
    with st.expander("输入、字段变更与工具回执"):
        note(f"源码　{doc['source']}\n草稿摘要　{doc.get('fingerprint') or '无'}")
        for tool in doc["tools"]:
            note(f"#{tool['index']}　{tool['action']}")
            st.json({"本轮变更": tool.get("patch"), "已接受条件": tool.get("draft"),
                     "结果": tool["result"]}, expanded=2)


def _lab(doc):
    if not doc.get("wave"):
        st.info("所选版本没有已核验的仿真波形。")
    for chart, label in zip(wave.charts(doc.get("wave") or {}), ("等效瞬态与上限", "等效交流跨阻曲线")):
        theme.plot(chart, label)
    for tool in doc["tools"]:
        r = tool["result"]
        if r["status"] != "ok":
            continue
        if tool["action"] == "simulate":
            note(f"等效模型 · 求解 {r['solver']} · {r['analyses']} 项分析\n{r['tolerances']}")
        if tool["action"] == "create":
            _connection(r)
            note("本机只读证据　outputs/" + doc["run"] + "/" + r["project"])
            st.warning("编辑前复制整个已关闭的工程文件夹到独立位置。保存原件会破坏证据摘要。")
        if tool["action"] == "fault":
            for field, name in (("normal", "连通对照"), ("fault", "断脚反例"), ("recheck", "良品复查")):
                with st.expander(name, expanded=field == "fault"):
                    _connection(r[field])
    if doc.get("preview"):
        st.image(str(doc["preview"]), caption="S0 重开预览 · 待人工核图", width="stretch")
    else:
        st.info("没有本版实机图纸。样本核查不产生可编辑工程。")


def _bom(bom):
    if not bom:
        st.info("无同版回读与网表，不能出具实机 BOM。详见设计结果的理论选值或候选。")
        return
    st.warning(bom["warning"])
    kpis(("完整位号", len(bom["rows"]), "个"), ("纳入", len(bom["included"]), "个"),
         ("排除", len(bom["excluded"]), "个"), ("待核", len(bom["pending"]), "个"))
    note("物料" + ("一致" if bom["material_ok"] else "有差异或待核") +
         "　｜　连接" + ("一致" if bom["connection_ok"] else "有差异"))
    keys = {"位号": "ref", "状态": "status", "回读值": "value", "订货号": "mpn", "立创编号": "lcsc",
            "封装": "footprint", "功能": "role", "证据": "evidence", "限制": "note"}
    st.dataframe([{label: row.get(name) or "待核" for label, name in keys.items()}
                  for row in bom["rows"]], hide_index=True, width="stretch")
    with st.expander("预期、实读与原生网表对照"):
        st.json(bom, expanded=2)


def _delivery(s, doc, key):
    if not doc["sealed"]:
        st.info("结束并核查后，才可生成交付包。")
        return
    note(f"{doc['run']}　/　r{doc['revision']}　/　未签核")
    if not doc.get("bom"):
        st.caption("此版缺少工程证据。CSV 仅有表头，不含装配物料。")
    else:
        st.warning(doc["bom"]["warning"])
    if st.button("生成交付包", key="export_" + key, type="primary", width="stretch"):
        s.pop("bundle", None)
        try:
            with st.spinner("重新核查源记录并打包…", show_time=True):
                s.bundle = (key, s.desk.export(doc))
        except ValueError as exc:
            _issue("无法导出，请核查源记录", exc)
    if "bundle" in s and s.bundle[0] == key:
        files = s.bundle[1]
        cols = st.columns(2)
        for i, name in enumerate(n for n in _DOWNLOADS if n in files):
            label, mime = _DOWNLOADS[name]
            cols[i % 2].download_button(label, files[name], file_name=name, mime=mime,
                                        on_click="ignore", width="stretch", key=f"dl_{key}_{name}")
        st.caption("下载不会重跑工具。HTML 可离线查看和打印。公开传播前请人工审查内容与第三方许可。")


def _display(s, doc):
    key = f"{s.mode}_{doc['run']}_{doc['revision']}"
    title("设计评审", f"r{doc['revision']} · " + ("已核查封存" if doc["sealed"] else "未封存预览"))
    if any(tool["result"].get("transient_exceeds") for tool in doc["tools"]):
        st.error("20 ns 边沿越限。稳态结果不能用于瞬态放行。")
    if any(t["action"] == "create" and t["result"]["status"] == "ok" for t in doc["tools"]):
        st.warning("合成演示，禁止据此采购或投板。BPW34S-Z 仅作极性占位，不能证明 1550 nm 性能。")
    tabs = st.tabs(["设计结果", "仿真与原理图", "位号与 BOM", "交付下载"], key="tabs_" + key)
    with tabs[0]:
        _design(doc, key)
        _trace(doc)
        _comparison(s, doc, key)
    with tabs[1]:
        _lab(doc)
    with tabs[2]:
        _bom(doc.get("bom"))
        if doc.get("fault_bom"):
            with st.expander("独立断脚副本 · 仅供诊断"):
                _bom(doc["fault_bom"])
    with tabs[3]:
        _delivery(s, doc, key)


def run():
    st.set_page_config(page_title="OptoEDA · 光电前端", layout="wide")
    s = st.session_state
    if "desk" not in s:
        s.desk = Desk()
        s.archive = []
    theme.header()
    mode = st.radio("工作模式", _MODES, horizontal=True, label_visibility="collapsed", key="mode")
    if s.get("last_mode") != mode:
        s.agent_token = token_hex(16)
        s.last_mode = mode
        s.pop("bundle", None)
    left, right = st.columns([.4, .6], gap="medium")
    with left, st.container(border=True, key="inputs"):
        editor = dict(zip(_MODES, (_offline, _agent, _review)))[mode]
        doc = _version(s, editor(s))
    with right, st.container(border=True, key="analysis"):
        if doc:
            _display(s, doc)
        else:
            _start(s)
