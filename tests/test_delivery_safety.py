"""离线安全回归。仅使用临时目录和无效占位文本，不接触真实凭据、模型或实机。"""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

import pytest

from optoeda.agent import record
from optoeda.agent.session import Session, Turn
from optoeda.eda import project
from optoeda.report import archive, delivery
from optoeda.ui import service

POWER = dict(power=dict(minimum=2, maximum=8, unit="µW"), responsivity_a_per_w=.82)


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    outputs = tmp_path.resolve() / "隔离 验收"
    for module in (project, record):
        monkeypatch.setattr(module, "OUTPUTS", outputs)
    monkeypatch.setattr(record, "_source", lambda: "archive/unknown")
    monkeypatch.setattr(service, "Codex", lambda: pytest.fail("不允许创建模型连接"))
    monkeypatch.delenv("OPTOEDA_LIVE", raising=False)


@pytest.mark.parametrize("text", [
    "试算，目录 D:\\Demo\\PrivateMarker",
    r"目录：\\test.invalid\Demo\PrivateMarker",
    "记录：/home/PrivateMarker/design.json",
    "目录 /Users/PrivateMarker/",
    '{"api_key":"PrivateMarker"}',
    "答复发至 PrivateMarker@test.invalid",
    "token=PrivateMarker",
])
def test_private_input_stops_before_model_or_record(text):
    desk = service.Desk()
    with pytest.raises(ValueError) as error:
        desk.chat(text, [], 0, "一次提交")
    assert "PrivateMarker" not in str(error.value)
    assert not desk.active and not record.OUTPUTS.exists()


@pytest.mark.parametrize("allow,text", [
    (["fault", "create"], "在副本断开 Rf 的 SUM 端"),
    (["simulate"], '{"text":"为合成案例 B 执行仿真"}'),
    (["create"], '[{"allow":["create"]}]'),
    (["unknown"], "仅合成演示"),
])
def test_disallow_mixed_grants_and_json_even_with_master_switch(monkeypatch, allow, text):
    monkeypatch.setenv("OPTOEDA_LIVE", "1")
    monkeypatch.setattr(service, "_exclusive", lambda: pytest.fail("不应占用本机实验资源"))
    with pytest.raises(ValueError):
        service.Desk().chat(text, allow, 0, "当前表单")
    assert not record.OUTPUTS.exists()


def test_busy_lab_consumes_request_without_host_or_retry(monkeypatch):
    monkeypatch.setenv("OPTOEDA_LIVE", "1")
    released = Event()

    class Busy:
        def __enter__(self):
            return self

        def bind(self, endpoint):
            assert endpoint[0] == "127.0.0.1"
            raise OSError("PrivateMarker")

        def __exit__(self, *_):
            released.set()

    monkeypatch.setattr(service, "socket", SimpleNamespace(socket=Busy))
    desk = service.Desk()
    with pytest.raises(ValueError, match="资源被占用") as failure:
        desk.chat("合成案例 B 仿真", ["simulate"], 0, "旧表单")
    assert "PrivateMarker" not in str(failure.value) and released.is_set()
    with pytest.raises(ValueError, match="未重发"):
        desk.chat("合成案例 B 仿真", ["simulate"], 0, "旧表单")
    assert not record.OUTPUTS.exists()


def test_lab_capture_is_serial_and_recovers_from_failure(monkeypatch):
    # 使用可观察的互斥入口，无需休眠或在测试进程替换全局 stdout。
    first, waiting, proceed = Event(), Event(), Event()
    mutex = Lock()
    order = []

    def step(args):
        name = args["action"]
        order.append(name)
        if name == "simulate":
            first.set()
            assert proceed.wait(5)
            order.append("停止")
            raise TimeoutError
        return name

    class Capture:
        def __enter__(self):
            if first.is_set():
                waiting.set()
            mutex.acquire()

        def __exit__(self, *_):
            mutex.release()

    monkeypatch.setattr(service, "_CAPTURE", Capture())
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(service._dispatch, SimpleNamespace(step=step), {"action": "simulate"})
        try:
            assert first.wait(5)
            two = pool.submit(service._dispatch, SimpleNamespace(step=step), {"action": "check_fault"})
            assert waiting.wait(5)
            assert order == ["simulate"]
        finally:
            proceed.set()
        with pytest.raises(TimeoutError):
            one.result(timeout=5)
        assert two.result(timeout=5) == "check_fault"
    assert order == ["simulate", "停止", "check_fault"]


def _step(session, patch):
    return session.step(dict(action="photocurrent", purpose="本地", patch=patch))


def test_two_changes_within_turn_keep_only_same_version_receipts():
    session = Session({"host": "offline"})
    session.begin(Turn(text="同轮两次确认"))
    original = _step(session, POWER)
    updated = _step(session, {"power": {"maximum": 12}})
    session.finish("按最终上限核算")
    session.record.close("finished")
    previous = archive.review(session.record.root.name, 1)
    current = archive.review(session.record.root.name, 2)
    assert {t["index"] for t in previous["tools"]} == {2}
    assert {t["index"] for t in current["tools"]} == {3}
    assert not previous["turns"]
    assert [r["ref"] for r in current["turns"][0]["receipts"]] == [updated["ref"]]
    assert original["ref"] != updated["ref"]
    assert current["tools"][0]["result"]["current_a"] == pytest.approx([1.64e-6, 9.84e-6])


def test_new_version_does_not_inherit_sample_mapping_or_permission():
    session = Session({"host": "offline"})
    session.begin(Turn(text="核对样本", allow=[]))
    diagnosis = session.step(dict(action="check_fault", purpose="离线复查", patch={}))
    assert diagnosis["status"] == "ok" and diagnosis["exit_code"] == 1
    session.finish("断脚")
    session.begin(Turn(text="改为电流核算"))
    _step(session, POWER)
    session.finish("重新计算")
    session.record.close("finished")
    before = archive.review(session.record.root.name, 0)
    after = archive.review(session.record.root.name, 1)
    assert before["bom"]["connection_differences"][0]["ref"] == "R1"
    assert after["bom"] is None and after["fault_bom"] is None and not after["wave"]
    assert after["preview"] is None and not any(t["granted"] for t in after["turns"])


@pytest.mark.parametrize("field,bad", [("status", "finished"), ("count", 0), ("qualified", True)])
def test_replay_and_read_must_see_same_seal(monkeypatch, field, bad):
    session = Session({"host": "offline"})
    session.begin(Turn(text="记录诊断"))
    _step(session, {"power": {"minimum": -1}})
    session.finish("已拒绝")
    session.record.close("diagnostic")
    original = record.replay

    def mutate(name):
        checked = original(name)
        path = session.record.root / "result.json"
        result = json.loads(path.read_text(encoding="utf-8"))
        result[field] = bad
        path.write_text(record.canonical(result), encoding="utf-8")
        return checked

    monkeypatch.setattr(record, "replay", mutate)
    with pytest.raises(ValueError):
        archive.review(session.record.root.name)


@pytest.mark.parametrize("name", [
    "来源：/home/PrivateMarker/device.json", r"来源：\\test.invalid\PrivateMarker",
    "目录：/Users/PrivateMarker/Desktop",
])
def test_denied_input_locations_cannot_leak_through_public_reason(name):
    session = Session({"host": "offline"})
    session.begin(Turn(text="无效字段测试"))
    assert _step(session, {name: 1})["status"] == "blocked"
    session.finish("字段错误")
    session.record.close("diagnostic")
    public = delivery.publish(archive.review(session.record.root.name))
    assert "PrivateMarker" not in record.canonical(public)
    assert public["tools"][0]["result"]["status"] == "blocked"


@pytest.mark.parametrize("key", [
    "api_key", "accessToken", "password", "thread_id", "account", "sessionId",
    "projectId", "path", "model_text", "email", "来源：/home/PrivateMarker/input.json",
])
def test_public_nested_metadata_cannot_leak_credentials_or_identifiers(key):
    doc = service.Desk.offline("photocurrent", POWER)
    # 仅在内存中模拟新增的嵌套元数据，防止今后扩展误带私有字段。
    doc["tools"][0]["result"]["metadata"] = [{key: "PrivateMarker"}]
    public = delivery.publish(doc)
    assert "PrivateMarker" not in record.canonical(public)
    assert public["tools"][0]["result"]["current_a"] == pytest.approx([1.64e-6, 6.56e-6])
