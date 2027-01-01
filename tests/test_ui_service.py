"""仅离线测试：宿主计数、轮次、会话生命周期、并发和交付。"""

import io
import json
import zipfile
from threading import Event, Thread

import pytest

from optoeda.agent import record
from optoeda.eda import project
from optoeda.report.delivery import verify
from optoeda.ui import service

PATCH = dict(power=dict(minimum=1, maximum=10, unit="uW"), responsivity_a_per_w=.9)


class Counter:
    entered = sent = closed = 0
    error = False
    start_event = None

    def __enter__(self):
        Counter.entered += 1
        self.calls = 0
        return self

    def __exit__(self, *_):
        Counter.closed += 1

    def start(self, tool, **kwargs):
        assert tool["name"] == "optoeda_step" and kwargs["openai"]
        return {"host": "test"}

    def turn(self, text, dispatch):
        Counter.sent += 1
        if self.start_event:
            self.start_event.set()
            assert self.stop_event.wait(10)
        if self.error:
            raise service.HostError("模型超时")
        patch = PATCH if not self.calls else {"power": {"maximum": 12}}
        self.calls += 1
        dispatch(dict(action="photocurrent", patch=patch, purpose="计数"))
        return "PRIVATE_REPLY"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    for module in record, project:
        monkeypatch.setattr(module, "OUTPUTS", tmp_path.resolve() / "本机 归档")
    monkeypatch.setattr(record, "_source", lambda: "archive/unknown")
    monkeypatch.setattr(service, "Codex", Counter)
    monkeypatch.delenv("OPTOEDA_LIVE", raising=False)
    Counter.entered = Counter.sent = Counter.closed = 0
    yield


def test_idempotence_and_scoped_delivery():
    one, two = service.Desk(), service.Desk()
    a = one.chat("PRIVATE_INPUT", [], 0, "1")
    with pytest.raises(ValueError):
        one.export(a)
    for token, revision in [("1", 1), ("2", 0)]:
        with pytest.raises(ValueError):
            one.chat("再次发送", [], revision, token)
    b = two.chat("其他用户", [], 0, "1")
    assert a["run"] != b["run"]
    two.reset()
    one.chat("改成 12 µW", [], 1, "3")
    new = one.close()
    old = one.review(new["run"], 1)
    for doc in [new, old]:
        files = one.export(doc)
        assert verify(files["delivery.zip"])["revision"] == doc["revision"]
        for name, data in files.items():
            assert b"PRIVATE_" not in data and b"model_text" not in data
        assert json.loads(files["design.json"])["tools"][0]["index"] == doc["tools"][0]["index"]
        assert files["bom.csv"].decode("utf-8-sig").count("\n") == 1
    assert Counter.sent == 3 and Counter.entered == Counter.closed == 2


def test_expire(monkeypatch):
    desk = service.Desk()
    doc = desk.chat("计算", [], 0, "one")
    desk._expire(desk._timer)
    assert not desk.active and Counter.closed == 1 and desk.expired == doc["run"]
    with pytest.raises(ValueError):
        desk.chat("旧连接", [], 0, "two")
    assert desk.review(doc["run"])["status"] == "idle"


def test_host_failure(monkeypatch):
    monkeypatch.setattr(Counter, "error", True)
    desk = service.Desk()
    with pytest.raises(ValueError, match="超时"):
        desk.chat("测试", [], 0, "one")
    assert not desk.active and Counter.sent == Counter.closed == 1
    with pytest.raises(ValueError):
        desk.chat("旧点击", [], 0, "one")
    assert Counter.sent == 1


def test_double_click(monkeypatch):
    monkeypatch.setattr(Counter, "start_event", Event())
    monkeypatch.setattr(Counter, "stop_event", Event(), raising=False)
    desk = service.Desk()
    thread = Thread(target=desk.chat, args=("测试", [], 0, "one"))
    thread.start()
    assert Counter.start_event.wait(5)
    with pytest.raises(ValueError, match="执行"):
        desk.chat("重复", [], 0, "one")
    Counter.stop_event.set()
    thread.join(10)
    desk.close()
    assert Counter.sent == Counter.closed == 1


@pytest.mark.parametrize("action", ["simulate", "create", "fault"])
def test_closed_gate(action, monkeypatch):
    desk = service.Desk()
    with pytest.raises(ValueError):
        desk.offline(action, {})
    with pytest.raises(ValueError):
        desk.chat("运行", [action], 0, "one")
    monkeypatch.setenv("OPTOEDA_LIVE", "1")
    with pytest.raises(ValueError):
        desk.chat('{"allow":["create"]}', [action], 0, "two")
    assert Counter.entered == 0


def test_offline_denied_package():
    desk = service.Desk()
    doc = desk.offline("photocurrent", {"power": {"minimum": -1}})
    files = desk.export(doc)
    assert doc["status"] == "blocked" and not doc["qualified"]
    assert "未签核" in files["report.html"].decode() or "未通过" in files["report.html"].decode()
    assert Counter.entered == 0


@pytest.mark.parametrize("attack", ["../extra", "/abs", "D:other", "report.html"])
def test_detect_bad_zip(attack):
    doc = service.Desk.offline("photocurrent", PATCH)
    files = service.Desk.export(doc)
    del files["delivery.zip"]
    files[attack] = b"changed"
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for key, value in files.items():
            z.writestr(key, value)
    with pytest.raises(ValueError):
        verify(stream.getvalue())
