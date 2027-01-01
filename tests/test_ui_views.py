"""真实 Streamlit 控件和离线 Session。模型仅以隔离替身计数，禁止访问外部服务。"""

from base64 import b64decode
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

pytest.importorskip("streamlit", minversion="1.68")
from streamlit.testing.v1 import AppTest, app_test

from optoeda.agent import record
from optoeda.agent.host import HostError
from optoeda.core.photodiode import photocurrent
from optoeda.core.units import PowerRange
from optoeda.ui import service
from optoeda.ui.forms import _number
from optoeda.eda import project


APP = Path(__file__).resolve().parents[1] / "examples/app.py"


@pytest.fixture(scope="session", autouse=True)
def release_test_storage():
    # Streamlit 1.68 的 AppTest 在模块导入时建临时目录，解释器退出前需显式释放。
    yield
    if folder := getattr(app_test, "TMP_DIR", None):
        folder.cleanup()


@pytest.fixture()
def app(monkeypatch, tmp_path):
    box = tmp_path.resolve() / "测试 副本"
    for mod in (project, record):
        monkeypatch.setattr(mod, "OUTPUTS", box)
    monkeypatch.setattr(record, "_source", lambda: "archive/unknown")
    monkeypatch.delenv("OPTOEDA_LIVE", raising=False)
    monkeypatch.setattr(service, "Codex", lambda: pytest.fail("禁止访问真实模型"))
    ui = AppTest.from_file(str(APP), default_timeout=40).run()
    assert not ui.exception and not box.exists()
    yield ui
    ui.session_state["desk"].reset()


def field(widgets, name):
    return next(item for item in widgets if item.label == name)


def click(app, name="计算并封存"):
    field(app.button, name).click().run()
    assert not app.exception


def case(app, name):
    field(app.selectbox, "装载可编辑案例").select(name).run()
    assert not app.exception


def change(app, name, text):
    field(app.text_input, name).set_value(text)


def test_vectors_survive_html_filtering(app):
    # Streamlit 1.68 的 st.html 会清理裸 SVG，图像数据必须独立封装。
    def vectors():
        rows = []
        for node in app.get("html"):
            assert not node.proto.unsafe_allow_javascript
            html = node.proto.body
            assert "<svg " not in html
            if "data:image/svg+xml;base64," in html:
                data = html.split("data:image/svg+xml;base64,", 1)[1].split('"', 1)[0]
                svg = b64decode(data, validate=True).decode()
                assert 'xmlns="http://www.w3.org/2000/svg"' in svg and "<script" not in svg
                rows.append(svg)
        return rows

    logo, current = vectors()
    assert "<path " in logo and "入射光功率 / µW" in current and "光生电流 / µA" in current
    case(app, "合成 TIA")
    click(app)
    assert "理论 · 跨阻幅值 / kΩ" in vectors()[-1]


def test_preview_export_and_invalidation(app):
    assert not app.session_state["archive"]
    change(app, "功率下限", "17.56")
    change(app, "功率上限", "92.39")
    change(app, "响应度 (A/W)", ".437")
    field(app.selectbox, "功率单位").select("nW").run()
    assert not app.session_state["archive"]
    click(app)
    doc = app.session_state["local_doc"]
    tool, = doc["tools"]
    expected = PowerRange(minimum=17.56, maximum=92.39, unit="nW")
    assert tool["result"]["current_a"] == [photocurrent(p, .437) for p in expected.watts()]
    assert doc["sealed"] and doc["mode"] == "offline" and not doc["qualified"]
    click(app, "生成交付包")
    bundle = app.session_state["bundle"][1]
    with ZipFile(BytesIO(bundle["delivery.zip"])) as z:
        assert z.testzip() is None
        assert z.read("report.html") == bundle["report.html"]
    assert len(app.get("download_button")) >= 6
    app.run()
    assert len(app.session_state["archive"]) == 1
    change(app, "功率上限", "8")
    app.run()
    assert app.error and field(app.button, "计算并封存").disabled
    assert "local_doc" not in app.session_state and not app.get("download_button")
    app.radio[0].set_value("只读复核").run()
    change(app, "运行编号", doc["run"])
    app.run()
    click(app, "校验并打开")
    assert app.session_state["review_doc"]["fingerprint"] == doc["fingerprint"]
    change(app, "运行编号", "../agent-other")
    click(app, "校验并打开")
    assert app.error and "review_doc" not in app.session_state


@pytest.mark.parametrize("value", ["NaN", "-Infinity", "1e3000", "1e-3000", "1.2nF", "x"])
def test_invalid_numbers(value):
    with pytest.raises(ValueError):
        _number(value)
    assert _number("") is None and _number("0") == 0


@pytest.mark.parametrize(("name", "value"), [
    ("功率下限", "-1"), ("功率上限", "0.5"), ("响应度 (A/W)", "NaN"),
])
def test_errors_block_record_creation(app, name, value):
    change(app, name, value)
    app.run()
    assert app.error and not app.exception and field(app.button, "计算并封存").disabled
    assert not app.session_state["archive"]


def test_tia_model_and_changed_working_point(app):
    case(app, "合成 TIA")
    click(app)
    tool, = app.session_state["local_doc"]["tools"]
    assert tool["draft"] == {"preset": "synthetic_b"}
    assert tool["result"]["metrics"]["rf_ohm"] == 220e3
    change(app, "固定 Rf (Ω)", "470000")
    click(app)
    assert app.session_state["local_doc"]["tools"][0]["result"]["failed"]
    change(app, "波长 (nm)", "1600")
    app.run()
    assert app.error and field(app.button, "计算并封存").disabled
    field(app.checkbox, "已核实新工作点的响应度").check().run()
    assert not app.error and not app.exception
    field(app.selectbox, "输出基准").select("absolute").run()
    assert field(app.button, "计算并封存").disabled


def test_tia_confirmation_matches_only_current_point_and_response(app):
    case(app, "合成 TIA")
    label = "已核实新工作点的响应度"
    change(app, "波长 (nm)", "1600")
    app.run()

    def confirm():
        assert not field(app.checkbox, label).value
        assert app.error and field(app.button, "计算并封存").disabled
        field(app.checkbox, label).check().run()
        app.run()
        assert field(app.checkbox, label).value
        assert not app.error and not app.exception and not field(app.button, "计算并封存").disabled

    confirm()
    change(app, "波长 (nm)", "1590")
    app.run()
    confirm()
    change(app, "响应度 (A/W)", "0.81")
    app.run()
    confirm()
    field(app.selectbox, "温度单位").select("°C").run()
    change(app, "温度 (°C)", "25")
    app.run()
    confirm()
    change(app, "温度 (°C)", "26")
    app.run()
    confirm()
    click(app)
    draft = app.session_state["local_doc"]["tools"][0]["draft"]
    assert draft["temperature_c"] == 26 and draft["responsivity_a_per_w"] == .81
    assert draft["wavelength_nm"] == 1590 and "temperature_k" not in draft


def test_strict_and_conditional(app):
    case(app, "器件选型")
    click(app)
    strict = app.session_state["local_doc"]["tools"][0]["result"]
    assert strict["counts"]["pairs"] == 100 and strict["counts"]["by_status"]["FAIL"] == 50
    assert len(strict["pending"]) == 50 and strict["qualified"] == []
    change(app, "筛选候选型号", "G15553")
    app.run()
    assert not app.exception and len(app.session_state["archive"]) == 1
    field(app.selectbox, "温度单位").select("°C").run()
    assert field(app.button, "计算并封存").disabled
    change(app, "温度 (°C)", "25")
    change(app, "PIN 订货号", "G15553-003C")
    change(app, "运放订货号", "OPA365AIDBVR")
    field(app.checkbox, "允许条件试算").check().run()
    click(app)
    result = app.session_state["local_doc"]["tools"][0]["result"]
    assert result["request"]["temperature_k"] == 298.15
    assert result["candidates"][0]["result"]["rf_ohm"] == 180e3
    change(app, "PIN 订货号", "UNKNOWN-PART")
    click(app)
    assert app.session_state["local_doc"]["tools"][0]["result"]["status"] == "blocked"


@pytest.mark.parametrize(("name", "code"), [("良品核查", 0), ("断脚核查", 1)])
def test_fixture_result_is_distinct_from_exit(app, name, code):
    case(app, name)
    click(app)
    doc = app.session_state["local_doc"]
    result = doc["tools"][0]["result"]
    assert result["status"] == "ok" and result["exit_code"] == code
    assert len(result["diagnostic"]) == code
    assert doc["bom"]["connection_ok"] is (code == 0) and not doc["bom"]["material_ok"]
    assert not doc["qualified"]


def test_rerun_scope_and_version_download(app, monkeypatch):
    class Host:
        calls = []
        closed = 0

        def __enter__(self):
            return self

        def __exit__(self, *_):
            Host.closed += 1

        def start(self, *_args, **_kwargs):
            return {"host": "test", "model": "test-double"}

        def turn(self, text, step):
            Host.calls.append(text)
            patch = {"power": {"maximum": 12}} if len(Host.calls) > 1 else {
                "power": {"minimum": 2, "maximum": 8, "unit": "µW"}, "responsivity_a_per_w": .82}
            step({"action": "photocurrent", "purpose": "离线测试", "patch": patch})
            return "<img src='https://invalid.test'>"

    monkeypatch.setattr(service, "Codex", Host)
    monkeypatch.setenv("OPTOEDA_LIVE", "1")
    # 本测试只计数提交与控件授权，不占用真实实机锁。
    monkeypatch.setattr(service, "_exclusive", service.nullcontext)
    app.radio[0].set_value("AI 助手").run()
    app.checkbox[0].check()
    app.text_area[0].set_value("未发送")
    app.radio[0].set_value("离线设计").run()
    app.radio[0].set_value("AI 助手").run()
    assert not any(box.value for box in app.checkbox) and not Host.calls
    token = app.session_state["agent_token"]
    app.checkbox[0].check()
    app.text_area[0].set_value("仅核算光生电流")
    click(app, "发送需求")
    assert app.session_state["agent_token"] != token
    assert not any(box.value for box in app.checkbox) and not app.text_area[0].value
    assert not app.session_state["agent_doc"]["sealed"]
    assert not app.get("download_button")
    app.run()
    assert Host.calls == ["仅核算光生电流"]
    app.text_area[0].set_value("上限改为 12 µW")
    click(app, "发送需求")
    click(app, "结束并核查")
    assert Host.closed == 1 and app.session_state["agent_doc"]["revision"] == 2
    click(app, "生成交付包")
    field(app.selectbox, "设计版本").select(1).run()
    assert not app.get("download_button")
    assert app.session_state["agent_doc"]["revision"] == 1
    click(app, "核查并对照")
    assert app.session_state["compared"]["revision"] == 2
    click(app, "新建设计")
    assert len(Host.calls) == 2 and "agent_doc" not in app.session_state


def test_two_sessions_and_idle_close(app, monkeypatch):
    def fail():
        raise HostError("模型身份验证失败")

    monkeypatch.setattr(service, "Codex", fail)
    click(app)
    app.radio[0].set_value("AI 助手").run()
    assert not app.checkbox
    app.text_area[0].set_value("试算")
    click(app, "发送需求")
    assert app.error and "agent_doc" not in app.session_state
    app.session_state["desk"].expired = app.session_state["archive"][0]
    app.run()
    assert not app.text_area and app.warning
    other = AppTest.from_file(str(APP), default_timeout=20).run()
    assert not other.exception and not other.session_state["archive"]
    assert other.session_state["desk"] is not app.session_state["desk"]
