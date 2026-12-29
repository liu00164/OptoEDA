"""专业版 CLI 的单次 headless 会话。只读预检可并发，编辑请求只发一次。"""

import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

OUTPUTS = Path(__file__).resolve().parents[3] / "outputs"
WRITES = {"place", "edit", "restore", "fault"}
ACTIONS = WRITES | {"blank", "export"}
PAGE_KEYS = ("sheetId", "pageId")


def _project(path):
    path = Path(path).absolute()
    if (path.suffix.lower() != ".eprj3" or path.parent == OUTPUTS
            or not path.is_relative_to(OUTPUTS) or path.resolve(strict=True) != path
            or not path.is_file() or len(list(path.parent.glob("*.eprj3"))) != 1):
        raise ValueError("仅允许 outputs 下独立目录中的唯一 .eprj3 副本，拒绝链接或越界")
    return path


def _same_path(row, project):
    name = row.get("path")
    return (isinstance(name, str) and Path(name).is_absolute()
            and Path(name).resolve() == project)


def _id(row):
    sid = row.get("sessionId")
    if not ((type(sid) is int and sid > 0)
            or (isinstance(sid, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]*", sid))):
        raise RuntimeError("无效 sessionId")
    return str(sid)


def _failure(label, error):
    if not isinstance(error, dict):
        return RuntimeError(f"{label} 失败，{str(error)[:300]}")
    code = error.get("code", "ERROR")
    message = str(error.get("message", ""))[:500]
    kind = TimeoutError if code == "REQUEST_TIMEOUT" else RuntimeError
    return kind(f"{label} {code} {message}".strip())


class Client:
    def __init__(self, js: Path, log: Path):
        self.js = Path(js).resolve()
        self.log = Path(log)
        self._lock = Lock()
        self._pages: dict[Path, dict[str, str]] = {}

    def _check_page(self, project, args, *, bind=False):
        """同一入口从首次成功就绪起固定图页。projectId 只在单次会话内有效。"""
        with self._lock:
            if bind:
                self._pages.setdefault(project, {key: args[key] for key in PAGE_KEYS})
            for key, expected in self._pages.get(project, {}).items():
                if args[key] != expected:
                    raise RuntimeError(f"{key} 与该工程首次就绪时不符")

    def _record(self, **fields):
        with self._lock:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("a", encoding="utf-8") as stream:
                row = dict(time=datetime.now(timezone.utc).isoformat(), **fields)
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")

    def call(self, *args):
        """返回 CLI 封套中的 value。format validate 的嵌套结果由调用方归档并检查。"""
        args = [str(a) for a in args]
        command = " ".join(args[:2]) if args[0] in ("mode", "format", "session") else args[0]
        audit = {"command": command, "exit": None, "ok": False}
        timeout = 60
        if command == "invoke":
            if "--timeout" in args:
                timeout = int(args[args.index("--timeout")+1]) / 1000 + 30
            if "--args" in args:
                action = json.loads(args[args.index("--args")+1]).get("action")
                if action in ACTIONS | {"ready", "state"}:
                    audit["action"] = action
        try:
            proc = subprocess.run(["lceda-pro", *args], capture_output=True, timeout=timeout)
            audit["exit"] = proc.returncode
            try:
                envelope = json.loads(proc.stdout)
            except ValueError as exc:
                raise RuntimeError(f"{command} exit {proc.returncode}，CLI 未返回有效 JSON") from exc
            if not isinstance(envelope, dict):
                raise RuntimeError(f"{command} 返回封套异常")
            if proc.returncode or envelope.get("ok") is not True or "value" not in envelope:
                error = envelope.get("error", "无有效 value")
                if isinstance(error, dict):
                    audit["error_code"] = str(error.get("code", ""))[:80]
                    cause = error.get("cause")
                    if isinstance(cause, dict) and isinstance(cause.get("executionState"), str):
                        audit["executionState"] = cause["executionState"][:80]
                raise _failure(f"{command} exit {proc.returncode}", error)
            value = envelope["value"]
            audit["ok"] = True
            if isinstance(value, dict):
                for key in ("ready", "persisted", "connected", "versionMatch", "ok"):
                    if type(value.get(key)) is bool:
                        audit["business_ok" if key == "ok" else key] = value[key]
                if command == "doctor":
                    audit["bridgeVersion"] = value.get("bridgeVersion")
                if command == "mode query":
                    audit["mode"] = value.get("mode")
            return value
        except subprocess.TimeoutExpired:
            audit["error_code"] = "PROCESS_TIMEOUT"
            raise TimeoutError(f"{command} PROCESS_TIMEOUT，等待 {timeout:g} s") from None
        finally:
            # 日志不复制命令参数、工程路径、账号、会话标识、原始导出或错误堆栈。
            self._record(**audit)

    def _sessions(self):
        rows = self.call("session", "list")
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise RuntimeError("session list 格式异常")
        return [r for r in rows if r.get("status") != "closed"]

    def _preflight(self, project):
        with ThreadPoolExecutor(max_workers=3) as pool:
            doctor = pool.submit(self.call, "doctor")
            mode = pool.submit(self.call, "mode", "query")
            sessions = pool.submit(self._sessions)
            info = doctor.result()
            if (not isinstance(info, dict) or info.get("connected") is not True
                    or info.get("versionMatch") is not True):
                raise RuntimeError("doctor 未连接或 CLI 与编辑器版本不符")
            current = mode.result()
            if not isinstance(current, dict) or current.get("mode") != "HALF_OFFLINE":
                raise RuntimeError("本模板仅在 HALF_OFFLINE 模式操作，不自动切换")
            rows = sessions.result()
        if any(_same_path(row, project) for row in rows):
            raise RuntimeError("测试工程已被其他会话占用")
        return {_id(row) for row in rows}

    def _owner(self, opened, project, *, exclusive=True):
        sid = _id(opened)
        rows = self._sessions()
        matched = [r for r in rows if _id(r) == sid]
        if len(matched) != 1:
            raise RuntimeError("无法确认唯一的新会话")
        row, = matched
        if (row.get("status") != "alive" or row.get("origin") != "cli"
                or row.get("headless") is not True or row.get("renderId") != opened["renderId"]
                or not _same_path(row, project)):
            raise RuntimeError("会话归属、编辑器窗口或工程路径不符")
        if exclusive and any(_same_path(r, project) and _id(r) != sid for r in rows):
            raise RuntimeError("工程出现并发会话")
        return sid

    def _invoke(self, sid, payload):
        timeout = "15000" if payload["action"] == "ready" else "120000"
        value = self.call("invoke", "--session", sid, "--timeout", timeout,
                          "--code-file", self.js.as_posix(), "--args",
                          json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
        if not isinstance(value, dict):
            raise RuntimeError("invoke 业务返回缺失")
        if value.get("ok", payload["action"] == "ready") is not True:
            raise _failure(payload["action"], value.get("error", "业务 ok 非 true"))
        return value

    def _ready(self, sid, args):
        end = time.monotonic() + 45
        while True:
            result = self._invoke(sid, args | {"action": "ready"})
            if result.get("ready") is True:
                break
            if result != {"ready": False}:
                raise RuntimeError("ready 未返回有效就绪状态")
            if time.monotonic() >= end:
                raise TimeoutError("等待工程和原理图页就绪超时")
            time.sleep(.5)
        for key in (*PAGE_KEYS, "projectId"):
            value = result.get(key)
            if not isinstance(value, str) or not value.strip() or (key in args and args[key] != value):
                raise RuntimeError(f"ready {key} 与目标不符")
        return args | {"projectId": result["projectId"]}

    def _perform(self, sid, args):
        write = args["action"] in WRITES
        try:
            result = self._invoke(sid, args)
        except TimeoutError as exc:
            # CLI 超时不能保证编辑器内代码已停止。只查询状态，永不重放或推断写入成功。
            if write:
                try:
                    state = self._invoke(sid, args | {"action": "state"})
                except Exception as probe:
                    self._record(event="state_failed", error=type(probe).__name__)
                    exc.add_note(f"写入超时后状态查询失败，{probe}")
                else:
                    counts = {k: v for k, v in state.items()
                              if k in ("components", "wires", "count", "pending", "persisted")
                              and type(v) in (int, bool)}
                    self._record(event="state_after_timeout", **counts)
                    exc.add_note(f"写入超时后已查询，{counts}，未重放")
            raise
        if write and result.get("persisted") is not True:
            raise RuntimeError("未确认持久化完成，persisted 非 true")
        for key in PAGE_KEYS:
            if result.get(key) != args[key]:
                raise RuntimeError(f"{args['action']} 业务返回 {key} 缺失或与目标不符")
        return result

    def run(self, project: Path, args: dict) -> dict:
        """每次开一个新会话，关闭前重新核对归属。只对 ready=false 轮询。"""
        project = _project(project)
        if not self.js.is_file():
            raise FileNotFoundError(self.js)
        if not isinstance(args, dict) or args.get("action") not in ACTIONS:
            raise ValueError("不支持的 F5 action")
        for key in PAGE_KEYS:
            if not isinstance(args.get(key), str) or not args[key].strip():
                raise ValueError(f"缺少目标 {key}")
        payload = args | {"path": project.as_posix()}
        self._check_page(project, payload)
        json.dumps(payload, allow_nan=False)
        previous = self._preflight(project)
        opened = self.call("open", "--headless", "true", "--path", project.as_posix())
        if (not isinstance(opened, dict) or _id(opened) in previous
                or opened.get("headless") is not True or opened.get("renderId") is None
                or not _same_path(opened, project)):
            raise RuntimeError("open 未返回本次独立 headless 工程会话，禁止调用或关闭")
        failure = None
        try:
            sid = self._owner(opened, project)
            bound = self._ready(sid, payload)
            self._check_page(project, bound, bind=True)
            if args["action"] in WRITES:
                self._owner(opened, project)
            return self._perform(sid, bound)
        except BaseException as exc:
            failure = exc
            self._record(event="run_failed", action=args["action"], error=type(exc).__name__)
            raise
        finally:
            try:
                sid = self._owner(opened, project, exclusive=False)
                close = self.call("session", "close", "--session", sid, "--destroy", "true")
                if not isinstance(close, dict) or close.get("status") != "closed":
                    raise RuntimeError("session close 未确认关闭")
            except Exception as exc:
                self._record(event="cleanup_failed", error=type(exc).__name__)
                if failure is None:
                    raise
                failure.add_note(f"会话清理异常，{exc}")
