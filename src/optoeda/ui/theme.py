"""桌面与窄屏共用样式。使用系统字体和内联矢量图，动态文本统一转义。"""

from base64 import b64encode
from html import escape
from math import isfinite

import streamlit as st


_STYLE = """
<style>
:root {
  --oe-blue:#1958cf; --oe-navy:#102946; --oe-teal:#04766c; --oe-ink:#142b44;
  --oe-muted:#50647a; --oe-line:#d9e3ef; --oe-paper:white; --oe-bg:#f1f5fa;
  --oe-tint:#ebf3ff; --oe-ring:#00788f;
  --oe-font:"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif;
}
[data-testid="stMain"] {background:var(--oe-bg)}
[data-testid="stMainBlockContainer"] {max-width:1510px;padding:1.2rem clamp(1rem,4vw,4rem) 3rem}
[data-testid="stHeader"] {background:transparent;height:0}
[data-testid="stToolbar"],[data-testid="stDecoration"] {display:none}
[data-testid="stMain"] :is(p,input,textarea,label,button,summary) {
 font-family:var(--oe-font);font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
[data-testid="stMain"] [data-testid="stWidgetLabel"] p {font-weight:500;font-size:.91rem}
[data-testid="stMain"] :is(button,[data-baseweb="input"],[data-baseweb="select"]>div) {min-height:44px}
[data-testid="stMain"] button[kind*="primary" i] {background:var(--oe-blue);border-color:var(--oe-blue);color:white}
[data-testid="stMain"] button[kind*="primary" i]:hover:not(:disabled) {background:#10459f}
[data-testid="stMain"] button:focus-visible,
[data-testid="stMain"] [data-baseweb="input"]:focus-within {outline:2px solid var(--oe-ring);outline-offset:2px}
.st-key-inputs,.st-key-analysis {background:var(--oe-paper);border-radius:16px;border-color:var(--oe-line);
 box-shadow:0 2px 4px #11284605;padding:clamp(.9rem,1.7vw,1.6rem)}
.oe-head,.oe-title,.oe-kpis,.oe-guide,.oe-note,.oe-chart {font-family:var(--oe-font);overflow-wrap:anywhere}
.oe-head {background:var(--oe-navy);border-radius:14px;padding:15px 22px;display:flex;align-items:center;gap:14px;
 color:white;box-shadow:0 4px 10px #10294610}
.oe-head h1 {color:white;font:700 1.55rem/1.2 var(--oe-font);letter-spacing:-.045em;padding:0;margin:0}
.oe-head h1 span {color:#7ae3dc}
.oe-head img {height:42px;width:42px;flex:none}
.oe-head strong {font-size:1rem;font-weight:500;border-left:1px solid #667b94;padding-left:18px;color:#dce9ff}
.oe-head small {margin-left:auto;font-size:.85rem;color:#cfe2fb}
.st-key-mode [role="radiogroup"] {display:flex;gap:6px;flex-wrap:wrap}
.st-key-mode label[data-testid="stRadioOption"] {padding:8px clamp(.6rem,1.6vw,1.45rem);min-height:44px;
 color:var(--oe-muted);border-radius:9px;margin:0;cursor:pointer}
.st-key-mode label[data-testid="stRadioOption"]>div:first-of-type:not(:has(p)) {display:none}
.st-key-mode label[data-testid="stRadioOption"] p {font-size:.98rem;font-weight:600;color:inherit}
.st-key-mode label[data-testid="stRadioOption"]:hover {background:var(--oe-line)}
.st-key-mode label[data-testid="stRadioOption"]:has(input:focus-visible) {outline:2px solid var(--oe-ring)}
.st-key-mode label[data-testid="stRadioOption"]:has(input:checked) {color:var(--oe-blue);
 background:var(--oe-paper);box-shadow:inset 0 -3px var(--oe-blue),0 2px 5px #213c5b0d}
.oe-title {display:flex;align-items:center;gap:10px;flex-wrap:wrap;color:var(--oe-ink);margin:0}
.oe-title h2 {font:650 1.18rem/1.4 var(--oe-font);padding:0;margin:0;color:inherit}
.oe-title span {font-size:.8rem;font-weight:600;color:var(--oe-blue);
 background:var(--oe-tint);padding:3px 9px;border-radius:6px;margin-left:auto}
.oe-kpis {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));
 gap:16px;background:var(--oe-bg);border-radius:10px;padding:16px;color:var(--oe-muted);font-size:.87rem}
.oe-kpis b {display:block;font-size:clamp(1.15rem,1.8vw,1.7rem);font-weight:650;font-variant-numeric:tabular-nums;
 line-height:1.25;color:var(--oe-ink);padding-top:6px}
.oe-kpis small {font-weight:500;color:var(--oe-muted);font-size:.85rem}
.oe-note {color:var(--oe-ink);white-space:pre-wrap;font-size:.96rem;line-height:1.72}
.oe-guide {display:grid;gap:16px;padding:12px 0;color:var(--oe-muted);font-size:.95rem;line-height:1.6}
.oe-guide b {display:block;color:var(--oe-ink);margin-bottom:3px}
.oe-guide div {border-left:3px solid var(--oe-line);padding-left:14px}
.oe-chart {width:100%;height:auto;display:block;font-variant-numeric:tabular-nums}
[data-testid="stTabs"] [data-baseweb="tab-list"] {gap:1.1rem}
[data-testid="stTabs"] [aria-selected="true"] {color:var(--oe-blue);font-weight:600}
[data-testid="stTabs"] [data-baseweb="tab-highlight"] {background:var(--oe-blue)}
@media(prefers-color-scheme:dark) {
 :root {--oe-ink:#eef5fe;--oe-muted:#c2d1e3;--oe-blue:#83b8ff;--oe-paper:#182a42;
 --oe-bg:#0e1e31;--oe-tint:#253f60;--oe-line:#445775;--oe-ring:#50ddec}
 [data-testid="stMain"] button[kind*="primary" i] {background:#1958cf;border-color:#83b8ff}
}
@media(max-width:800px) {
 [data-testid="stMainBlockContainer"] {padding:.6rem .66rem 2rem}
 .oe-head {gap:9px;padding:12px 14px}
 .oe-head strong {font-size:.85rem;border:0;padding:0}
 .oe-head h1 {font-size:1.2rem}
 .oe-head img {width:32px;height:32px}
 .oe-head small {display:none}
 .st-key-mode label[data-testid="stRadioOption"] {padding:6px 9px}
 .st-key-mode label[data-testid="stRadioOption"] p {font-size:.91rem}
 .oe-kpis {grid-template-columns:repeat(auto-fit,minmax(min(110px,100%),1fr));gap:10px;padding:12px}
 .oe-chart {min-width:440px}
 .oe-wave {min-width:640px}
 .oe-plot {overflow-x:auto}
}
@media(prefers-reduced-motion:reduce) {
 [data-testid="stMain"] * {transition:none!important;animation:none!important}
}
</style>
"""

def _svg_image(svg, alt, css=""):
    # Streamlit 会过滤内嵌 svg。用独立的本地图像数据，不放宽 HTML 消毒策略。
    if "xmlns=" not in svg:
        svg = svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    data = b64encode(svg.encode()).decode("ascii")
    return f'<img class="{css}" alt="{escape(alt)}" src="data:image/svg+xml;base64,{data}">'


def plot(svg, alt, *, wide=True):
    image = _svg_image(svg, alt, "oe-chart oe-wave" if wide else "oe-chart")
    st.html(f'<div class="oe-plot">{image}</div>')


_MARK = """<svg viewBox="0 0 44 44" aria-hidden="true" fill="none">
  <rect x="1" y="1" width="42" height="42" rx="12" fill="#174569"/>
  <path d="M5 23H12L16 15L21 32L27 9L31 23H39" stroke="#75f1e1" stroke-width="2.5"
    stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="37" cy="23" r="3" fill="white"/>
 </svg>"""
_BRAND = f"""
<div class="oe-head">
 {_svg_image(_MARK, "")}
 <h1>Opto<span>EDA</span></h1><strong>光电前端设计工作台</strong>
 <small>本地运行　/　仅供工程评审</small>
</div>
"""


def header():
    st.html(_STYLE)
    st.html(_BRAND)


def title(label, state):
    st.html(f'<div class="oe-title"><h2>{escape(label)}</h2><span>{escape(state)}</span></div>')


def note(value):
    st.html(f'<div class="oe-note">{escape(str(value))}</div>')


def guide(items):
    parts = [f'<div><b>{escape(heading)}</b>{escape(info)}</div>' for heading, info in items]
    st.html('<div class="oe-guide">' + "".join(parts) + "</div>")


def kpis(*items):
    tiles = []
    for name, value, unit in items:
        tiles.append(f'<div>{escape(name)}<b>{escape(str(value))} <small>{escape(unit)}</small></b></div>')
    st.html('<div class="oe-kpis">' + "".join(tiles) + "</div>")


def display(value, factor=1, digits=7):
    if value is None:
        return "待核"
    if not isfinite(value * factor):
        return "超出显示范围"
    return f"{value * factor:.{digits}g}"


def line(result):
    """按已算的两个端点作线性示意，单点不外推。不为缺失输入生成数据。"""
    p1, p2 = result["power_w"]
    i1, i2 = result["current_a"]
    kpis(("下限光生电流", display(i1, 1e6), "µA"), ("上限光生电流", display(i2, 1e6), "µA"),
         ("响应度", display(result["responsivity_a_per_w"]), "A/W"))
    if p1 == p2 or not all(isfinite(v * 1e6) for v in (i1, i2, p1, p2)):
        return
    y1 = 60 if i1 == i2 else 160
    # 纵轴从两个端点向外留白，零响应时两端显示于同一水平线。
    y2 = 60
    grid = "".join(f'<path d="M{x} 38V185" stroke="#dbe7f1"/>' for x in range(90, 541, 90))
    labels = "".join(f'<text x="{x}" y="{y - 12}" text-anchor="middle" fill="#075c59" '
                     f'font-weight="600">{display(i, 1e6)}</text>'
                     f'<text x="{x}" y="205" text-anchor="middle">{display(p, 1e6)}</text>'
                     f'<circle cx="{x}" cy="{y}" r="6" fill="#04766c" stroke="white" stroke-width="2"/>'
                     for x, y, p, i in ((90, y1, p1, i1), (540, y2, p2, i2)))
    plot(f"""<svg viewBox="0 0 630 240" role="img" style="font-family:Segoe UI,Microsoft YaHei,sans-serif"
        aria-label="给定光功率区间的理论光生电流端点">
      <rect width="630" height="240" rx="10" fill="#f5f9fd"/>
      <g fill="#37526d" font-size="15">
       <text x="18" y="24">光生电流 / µA</text>
       <text x="610" y="24" text-anchor="end">理论 · 线性 PIN</text>
       {grid}
       <path d="M65 185H565M65 60H565M65 110H565M65 160H565" stroke="#dbe7f1"/>
       <path d="M90 {y1}L540 {y2}V185H90Z" fill="#12a38d" opacity=".09"/>
       <path d="M90 {y1}L540 {y2}" stroke-width="3" stroke="#04766c" fill="none"/>
       {labels}
       <text x="315" y="227" text-anchor="middle">入射光功率 / µW</text>
      </g></svg>""", "理论光生电流随入射功率变化", wide=False)
