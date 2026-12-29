"""隔离专业版 CLI。所有响应来自内存，不启动编辑器。"""

import json
import subprocess
from pathlib import Path

import pytest

from optoeda.eda import session

ARGS = dict(action="place", sheetId="sheet", pageId="page", value='引号 " 和空格')


class Bridge:
    def __init__(self, folder):
        self.project = folder/"测试 副本"/"test.eprj3"
        self.project.parent.mkdir(parents=True)
        self.project.touch()
        js = folder/"测试 脚本.js"
        js.touch()
        self.client = session.Client(js, folder/"cli.jsonl")
        self.commands, self.payloads, self.closed = [], [], []
        self.opened = False
        self.fail = {}
        self.before = [dict(status="closed", path=None),
                       dict(status="alive", origin="user", sessionId="private", path=None)]
        self.window = dict(sessionId="internal-id", renderId=12, headless=True,
                           path=self.project.as_posix())
        self.active = dict(self.window, origin="cli", status="alive")
        self.ready = dict(ready=True, projectId="project", sheetId="sheet", pageId="page")
        self.waiting = 0

    def __call__(self, cmd, *, timeout, capture_output):
        assert cmd[0] == "lceda-pro" and isinstance(cmd, list) and timeout > 0 and capture_output
        op = " ".join(cmd[1:3]) if cmd[1] in ("mode", "session", "format") else cmd[1]
        self.commands.append(op)
        if op == "doctor":
            value = dict(connected=True, versionMatch=True, bridgeVersion="test")
        elif op == "mode query":
            value = dict(mode="HALF_OFFLINE")
        elif op == "session list":
            value = self.before + ([self.active] if self.opened else [])
        elif op == "open":
            assert cmd[2:] == ["--headless", "true", "--path", self.project.as_posix()]
            self.opened, value = True, self.window
        elif op == "invoke":
            assert "--code" not in cmd and cmd[cmd.index("--session")+1] == "internal-id"
            assert cmd[cmd.index("--code-file")+1] == self.client.js.as_posix()
            arg = json.loads(cmd[cmd.index("--args")+1])
            self.payloads.append(arg)
            op = arg["action"]
            if op == "ready":
                value = self.ready if self.waiting == 0 else {"ready": False}
                self.waiting = max(0, self.waiting-1)
            elif op == "state":
                value = dict(ok=True, persisted=False, pending=1)
            else:
                value = dict(ok=True, persisted=op in session.WRITES,
                             sheetId=self.ready["sheetId"], pageId=self.ready["pageId"])
        elif op == "session close":
            assert cmd[3:] == ["--session", "internal-id", "--destroy", "true"]
            self.closed.append(cmd[4])
            self.opened = False
            value = {"status": "closed"}
        elif op == "format validate":
            value = {"ok": False, "problems": ["test"]}
        else:
            pytest.fail(f"意外命令 {op}")
        code, data = self.fail.get(op, (0, dict(ok=True, value=value)))
        if code == "timeout":
            raise subprocess.TimeoutExpired(cmd, timeout)
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        return subprocess.CompletedProcess(cmd, code, body, b"")

    def run(self, **changes):
        return self.client.run(self.project, ARGS | changes)

    @property
    def actions(self):
        return [p["action"] for p in self.payloads]

    @property
    def logs(self):
        return [json.loads(s) for s in self.client.log.read_text("utf-8").splitlines()]


@pytest.fixture
def api(tmp_path, monkeypatch):
    outputs = tmp_path.resolve()/"outputs"
    bridge = Bridge(outputs)
    monkeypatch.setattr(session, "OUTPUTS", outputs)
    monkeypatch.setattr(session.subprocess, "run", bridge)
    monkeypatch.setattr(session.time, "sleep", lambda _: None)
    return bridge


@pytest.mark.parametrize("op", sorted(session.ACTIONS))
def test_real_arguments_and_fresh_page_identity(api, op):
    api.waiting = 1
    result = api.run(action=op, path="external", extra="private-data")
    assert result["ok"] and result["persisted"] == (op in session.WRITES)
    assert api.actions == ["ready", "ready", op]
    assert api.payloads[-1] == ARGS | dict(action=op, path=api.project.as_posix(),
                                           projectId="project", extra="private-data")
    assert api.closed == ["internal-id"] and api.commands.count("open") == 1
    audit = api.client.log.read_text("utf-8")
    assert "internal-id" not in audit and "private" not in audit and "eprj3" not in audit
    assert all(x["exit"] == 0 and x["ok"] is True for x in api.logs)
    assert [r["action"] for r in api.logs if "action" in r] == api.actions


@pytest.mark.parametrize("command,response,reason", [
    ("doctor", {"connected": False, "versionMatch": True}, "doctor"),
    ("doctor", {"connected": True, "versionMatch": False}, "doctor"),
    ("mode query", {"mode": "ONLINE"}, "HALF_OFFLINE"),
    ("mode query", {"mode": "OFFLINE"}, "HALF_OFFLINE"),
    ("session list", {}, "session list"),
])
def test_fail_before_open(api, command, response, reason):
    api.fail[command] = 0, dict(ok=True, value=response)
    with pytest.raises(RuntimeError, match=reason):
        api.run()
    assert "open" not in api.commands and not api.actions and not api.closed


def test_user_session_at_same_path(api):
    api.before[-1]["path"] = str(api.project)
    with pytest.raises(RuntimeError, match="占用"):
        api.run()
    assert not api.opened and not api.closed


@pytest.mark.parametrize("row,change", [
    ("window", {"sessionId": "private"}), ("window", {"headless": False}),
    ("window", {"path": None}), ("window", {"sessionId": ""}),
    ("active", {"origin": "user"}), ("active", {"renderId": 18}),
    ("active", {"headless": False}), ("active", {"status": "closed"}),
    ("active", {"path": None}), ("active", {"sessionId": "other"}),
])
def test_never_invoke_or_close_unowned_window(api, row, change):
    getattr(api, row).update(change)
    with pytest.raises(RuntimeError):
        api.run()
    assert not api.actions and not api.closed


@pytest.mark.parametrize("field", ["sheetId", "pageId", "projectId"])
def test_wrong_sheet_or_project(api, field):
    api.ready[field] = "wrong"
    with pytest.raises(RuntimeError, match=field):
        api.run(projectId="project")
    assert api.actions == ["ready"] and len(api.closed) == 1


@pytest.mark.parametrize("field", ["sheetId", "pageId", "projectId"])
def test_initial_ready_requires_complete_identity(api, field):
    del api.ready[field]
    with pytest.raises(RuntimeError, match=field):
        api.run(action="blank")
    assert api.actions == ["ready"] and len(api.closed) == 1


@pytest.mark.parametrize("field", ["sheetId", "pageId"])
def test_reject_changed_disk_identity_before_reopen(api, field):
    api.run()
    commands = api.commands.copy()
    # 重读磁盘和新会话都提供同一个新标识，仍须与首次写入的目标比对。
    api.ready[field] = "different"
    with pytest.raises(RuntimeError, match=field):
        api.run(action="export", **{field: "different"})
    assert api.commands == commands
    api.ready[field] = ARGS[field]
    api.ready["projectId"] = "another-session"
    api.run(action="export")
    assert api.payloads[-1]["projectId"] == "another-session"
    assert api.actions == ["ready", "place", "ready", "export"]
    assert len(api.closed) == 2


def test_first_ready_binds_even_if_write_fails(api):
    api.fail["place"] = 0, dict(ok=True, value={"ok": False, "error": "failed"})
    with pytest.raises(RuntimeError, match="failed"):
        api.run()
    with pytest.raises(RuntimeError, match="pageId"):
        api.run(action="export", pageId="new")
    assert api.actions == ["ready", "place"] and len(api.closed) == 1


def test_failed_ready_does_not_bind_or_cross_project_boundaries(api):
    with pytest.raises(RuntimeError, match="pageId"):
        api.run(pageId="wrong")
    api.run(action="blank")
    # 另一个同名工程，绝对入口不同，应有独立标识。
    api.project = session.OUTPUTS/"另一 副本"/api.project.name
    api.project.parent.mkdir()
    api.project.touch()
    api.window["path"] = api.active["path"] = api.project.as_posix()
    api.ready.update(sheetId="other-sheet", pageId="other-page")
    api.run(action="export", sheetId="other-sheet", pageId="other-page")
    assert api.actions == ["ready", "ready", "blank", "ready", "export"]
    assert len(api.closed) == 3


@pytest.mark.parametrize("op", sorted(session.ACTIONS))
@pytest.mark.parametrize("field", ["sheetId", "pageId"])
@pytest.mark.parametrize("missing", [False, True])
def test_business_response_must_confirm_ready_target(api, op, field, missing):
    result = dict(ok=True, persisted=True, sheetId="sheet", pageId="page")
    if missing:
        del result[field]
    else:
        result[field] = "unexpected"
    api.fail[op] = 0, dict(ok=True, value=result)
    with pytest.raises(RuntimeError, match=field):
        api.run(action=op)
    assert api.actions == ["ready", op] and len(api.closed) == 1


def test_read_deadline(api, monkeypatch):
    api.waiting = 2
    clock = iter([0, 46])
    monkeypatch.setattr(session.time, "monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError, match="就绪"):
        api.run()
    assert api.actions == ["ready"] and len(api.closed) == 1


@pytest.mark.parametrize("problem", ["outside", "multiple", "path", "action", "pageId", "nan"])
def test_local_boundaries_before_cli(api, tmp_path, problem):
    path = api.project
    changes = {}
    if problem == "outside":
        path = tmp_path/"outside.eprj3"
        path.touch()
    if problem == "multiple":
        path.with_name("other.eprj3").touch()
    if problem == "path":
        path = path.parent/".."/path.parent.name/path.name
    if problem == "nan":
        changes["value"] = float("nan")
    if problem in ("action", "pageId"):
        changes[problem] = ""
    with pytest.raises(ValueError):
        api.client.run(path, ARGS | changes)
    assert api.commands == []


@pytest.mark.parametrize("fault,reason", [
    ((0, dict(ok=False, error=dict(code="REQUEST_TIMEOUT", message="write",
                                  cause={"executionState": "running"}))), "REQUEST_TIMEOUT"),
    (("timeout", None), "PROCESS_TIMEOUT"),
    ((0, dict(ok=True, value=dict(ok=False, error={"code": "REQUEST_TIMEOUT"}))), "REQUEST_TIMEOUT"),
])
def test_write_timeout_probe_only(api, fault, reason):
    api.fail["fault"] = fault
    with pytest.raises(TimeoutError, match=reason):
        api.run(action="fault")
    assert api.actions == ["ready", "fault", "state"] and len(api.closed) == 1
    query = next(r for r in api.logs if r.get("event") == "state_after_timeout")
    assert query["pending"] == 1 and query["persisted"] is False


def test_timeout_probe_and_cleanup_failure_preserve_original(api):
    api.fail.update(edit=("timeout", None), state=(1, dict(ok=False, error="no state")))
    api.fail["session close"] = 0, dict(ok=True, value=dict(status="alive"))
    with pytest.raises(TimeoutError, match="PROCESS_TIMEOUT") as failure:
        api.run(action="edit")
    assert api.actions == ["ready", "edit", "state"]
    assert len(failure.value.__notes__) == 2 and len(api.closed) == 1
    assert {x.get("event") for x in api.logs} >= {"state_failed", "run_failed", "cleanup_failed"}


@pytest.mark.parametrize("code,body,reason", [
    (0, b"", "JSON"), (0, [], "封套"), (0, {"ok": True}, "value"),
    (0, dict(ok=False, error=dict(code="BROKEN")), "BROKEN"),
    (1, dict(ok=True, value={"ok": True}), "exit 1"),
    (0, dict(ok=True, value=False), "业务"),
    (0, dict(ok=True, value=dict(ok=False, error="export failed")), "export failed"),
])
def test_export_failure_and_raw_exit_audit(api, code, body, reason):
    api.fail["export"] = code, body
    with pytest.raises(RuntimeError, match=reason):
        api.run(action="export")
    assert api.actions == ["ready", "export"] and len(api.closed) == 1
    record = next(r for r in api.logs if r.get("action") == "export")
    assert record["exit"] == code


@pytest.mark.parametrize("value", [{"ok": True}, {"ok": True, "persisted": False},
                                   {"ok": True, "persisted": 1}])
def test_persistence_requires_explicit_confirmation(api, value):
    api.fail["restore"] = 0, dict(ok=True, value=value)
    with pytest.raises(RuntimeError, match="持久化"):
        api.run(action="restore")
    assert api.actions == ["ready", "restore"] and len(api.closed) == 1


def test_cleanup_rechecks_owner(api, monkeypatch):
    invoke = api.client._invoke

    def handed_off(sid, args):
        data = invoke(sid, args)
        if args["action"] == "export":
            api.active["origin"] = "user"
        return data

    monkeypatch.setattr(api.client, "_invoke", handed_off)
    with pytest.raises(RuntimeError, match="会话归属"):
        api.run(action="export")
    assert not api.closed and api.logs[-1]["event"] == "cleanup_failed"


def test_format_problems_retained_for_caller(api):
    result = api.client.call("format", "validate", "--file", Path("page.esch2"))
    assert result["problems"] and not result["ok"]
    assert api.logs[-1]["ok"] and not api.logs[-1]["business_ok"]
