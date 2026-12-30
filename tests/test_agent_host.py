"""内存中的 JSON-RPC 协议反例。所有消息均为离线夹具，不构成模型调用证据。"""

import json
import time
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from optoeda.agent import host
from optoeda.agent.host import Codex, HostError

SPEC = dict(type="function", name="optoeda_step")
SKILL = dict(name="optoeda", scope="repo", enabled=True, path=str(host.SKILL))
THREAD = dict(thread={"id": "local"}, model="test-version", modelProvider="test",
              isolatedDynamicTools=True)
START = dict(id=1, result={"turn": {"id": "current"}})
END = dict(method="turn/completed", params=dict(threadId="local", turn=dict(id="current", status="completed")))


def tool(rpc=101, **changes):
    params = dict(callId="same", threadId="local", turnId="current",
                  tool="optoeda_step", arguments={"action": "check_good"})
    return dict(id=rpc, method="item/tool/call", params=params | changes)


def answer(text="本轮", phase="final_answer", **changes):
    item = dict(type="agentMessage", text=text, phase=phase)
    return dict(method="item/completed", params=dict(threadId="local", turnId="current", item=item) | changes)


def bootstrap(skills=None, **thread):
    data = [dict(skills=[SKILL] if skills is None else skills)]
    return [dict(id=1, result={}), dict(id=2, result=dict(data=data)), dict(id=3, result=THREAD | thread)]


@pytest.fixture
def transport(monkeypatch):
    """读写内存流。禁止默认测试访问宿主、登录态或外部服务。"""
    def connect(*messages, version="codex-cli 0.0.0-test"):
        wire = b"".join(m if isinstance(m, bytes) else json.dumps(m).encode() + b"\n" for m in messages)
        proc = SimpleNamespace(stdout=BytesIO(wire), stdin=BytesIO(), wait=Mock(), kill=Mock())

        def process(cmd, **options):
            assert cmd == ["codex", "app-server", "--stdio"] and options["shell"] is False
            assert options["cwd"] == host.ROOT and options["stderr"] == host.subprocess.DEVNULL
            return proc

        def cli(cmd, **options):
            assert cmd == ["codex", "--version"] and options["timeout"] > 0
            return SimpleNamespace(stdout=version)

        monkeypatch.setattr(host.subprocess, "Popen", process)
        monkeypatch.setattr(host.subprocess, "run", cli)
        return Codex()

    return connect


def sent(client):
    return [json.loads(line) for line in client.proc.stdin.getvalue().splitlines()]


@pytest.mark.parametrize("explicit", [False, True])
def test_repo_activation_and_provider_evidence(transport, explicit):
    provider = "openai" if explicit else "test"
    with transport(*bootstrap(modelProvider=provider)) as c:
        meta = c.start(SPEC, openai=explicit, model="test-request" if explicit else None)
        init, ready, discover, thread = sent(c)
        assert [m["method"] for m in (init, ready, discover, thread)] == [
            "initialize", "initialized", "skills/list", "thread/start"]
        assert discover["params"] == dict(cwds=[str(host.ROOT)], forceReload=True)
        params = thread["params"]
        assert params["ephemeral"] and params["isolatedDynamicTools"]
        assert params["environments"] == params["selectedCapabilityRoots"] == []
        assert params["dynamicTools"] == [SPEC]
        assert params["developerInstructions"].encode() == host.SKILL.read_bytes()
        assert meta["skill_sha256"] == sha256(host.SKILL.read_bytes()).hexdigest()
        assert (meta["model"], meta["host"], meta["provider"]) == (
            "test-version", "codex-cli 0.0.0-test", provider)
        assert "local" not in str(meta)
        if explicit:
            assert params["modelProvider"] == meta["requested_provider"] == "openai"
            assert params["allowProviderModelFallback"] is False
            assert meta["requested"] == params["model"] == "test-request"
        else:
            assert not {"modelProvider", "model", "allowProviderModelFallback"} & params.keys()
            assert meta["requested_provider"] == meta["requested"] == "host-default"
    assert c.proc.stdout.closed and c.proc.stdin.closed and not c.reader.is_alive()


@pytest.mark.parametrize("skills", [
    [], [SKILL, SKILL], [SKILL | {"scope": "user"}], [SKILL | {"enabled": False}],
    [SKILL | {"path": str(host.ROOT / "SKILL.md")}], [None],
])
def test_undiscoverable_skill_stops_before_thread(transport, skills):
    with transport(*bootstrap(skills)) as c:
        with pytest.raises(HostError):
            c.start(SPEC)
        assert sent(c)[-1]["method"] == "skills/list"


@pytest.mark.parametrize("overrides,options", [
    (dict(isolatedDynamicTools=v), {}) for v in (False, None, "false", 1)
] + [
    (dict(modelProvider="other"), dict(openai=True)),
    (dict(model=""), {}), (dict(modelProvider="not a label"), {}),
    (dict(thread=None), {}), ({}, dict(model="--other args")),
])
def test_invalid_model_or_isolation(transport, overrides, options):
    with transport(*bootstrap(**overrides)) as c:
        with pytest.raises(HostError):
            c.start(SPEC, **options)
        assert not hasattr(c, "thread")


def test_host_version_is_verified(transport):
    with transport(*bootstrap(), version="unparseable") as c:
        with pytest.raises(HostError):
            c.start(SPEC)


@pytest.mark.parametrize("code,expected", [
    ("HTTP 401", "身份验证"), ("403 Forbidden", "身份验证"), ("429", "限流"),
    ("429 insufficient_quota", "额度"), ("usage limit", "额度"), ("timeout", "超时"),
    ("stream disconnected", "连接中断"), ("-32602", "不兼容"), ("opaque", "调用失败"),
])
def test_rpc_failure_redaction(transport, code, expected):
    with transport(dict(id=1, error={"message": code + " PRIVATE_MARKER"})) as c:
        with pytest.raises(HostError, match=expected) as err:
            c.start(SPEC)
        assert "PRIVATE_MARKER" not in str(err.value)


@pytest.mark.parametrize("bad", [
    b'{"id":1,"result":{},"result":{}}\n', b'{\n', None, [], dict(id=1),
    dict(id=1, result=[]), dict(id=2, result={}), dict(id=True, result={}), tool(),
])
def test_bad_rpc_frames(transport, bad):
    with transport(bad) as c:
        with pytest.raises(HostError):
            c.start(SPEC)


def test_expired_deadline_has_no_grace_for_queued_calls(transport):
    with transport(START) as c:
        with pytest.raises(HostError, match="超时"):
            c._next(time.monotonic() - 1)


def test_duplicate_request_and_wrong_thread_notifications(transport):
    broadcast = dict(method="error", params=dict(threadId="other", turnId="current", willRetry=False))
    with transport(START, tool(), tool(102), broadcast, answer("中间", "commentary"), answer(),
                   answer("别轮", turnId="old"), answer("别会话", threadId="other"), END) as c:
        c.thread = "local"
        dispatch = Mock(return_value=dict(status="blocked", reason="不可执行"))
        assert c.turn("只核查", dispatch) == "本轮"
        start, first, second = sent(c)
        assert start["params"]["input"] == [dict(type="text", text="$optoeda 只核查")]
        dispatch.assert_called_once_with(dict(action="check_good"))
        assert (first["id"], second["id"]) == (101, 102)
        assert first["result"] == second["result"]
        assert json.loads(first["result"]["contentItems"][0]["text"]) == dispatch.return_value


def test_call_id_conflict(transport):
    with transport(START, tool(), tool(102, arguments=dict(action="fault"))) as c:
        c.thread = "local"
        dispatch = Mock(return_value={})
        with pytest.raises(HostError):
            c.turn("只核查", dispatch)
        dispatch.assert_called_once_with(dict(action="check_good"))


@pytest.mark.parametrize("event", [
    tool(threadId="other"), tool(turnId="old"), tool(tool="shell"), tool(namespace="other"),
    tool(callId=""), tool(callId=4), tool(arguments=[]), tool(arguments={"number": float("inf")}),
    tool() | dict(method="approval"), answer(" "), answer(None), answer(item=[]),
    answer("未结束", "commentary"), dict(method="turn/completed", params=dict(threadId="local")),
])
def test_no_dispatch_for_other_tools_or_untrusted_events(transport, event):
    with transport(START, event, END) as c:
        c.thread = "local"
        dispatch = Mock()
        with pytest.raises(HostError):
            c.turn("查询", dispatch)
        dispatch.assert_not_called()


def test_call_budget(transport):
    with transport(START, *(tool(i, callId=str(i)) for i in range(11))) as c:
        c.thread = "local"
        dispatch = Mock(return_value={})
        with pytest.raises(HostError, match="上限"):
            c.turn("查询", dispatch)
        assert dispatch.call_count == 10


def test_turn_failed_even_with_prior_answer(transport):
    failed = dict(id="current", status="failed", error=dict(message="401 PRIVATE_MARKER"))
    with transport(START, answer(), dict(method="turn/completed", params=dict(threadId="local", turn=failed))) as c:
        c.thread = "local"
        with pytest.raises(HostError, match="身份验证") as err:
            c.turn("查询", Mock())
        assert "PRIVATE_MARKER" not in str(err.value)
