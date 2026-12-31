"""本机 Codex app-server 的临时动态工具会话。仅向本地 stdio 写入公开任务。"""

import json
import re
import subprocess
import time
from hashlib import sha256
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / ".agents/skills/optoeda/SKILL.md"


class HostError(RuntimeError):
    """面向操作员的安全诊断，不把 RPC 错误、会话和凭据写入记录。"""


def classify(error):
    text = str(error).lower()
    for pattern, label in (
        ("quota|usage.?limit|insufficient|余额", "模型额度不足"),
        ("401|403|unauthorized|authentication|sign.in|login", "模型身份验证失败"),
        ("429|rate.?limit", "模型限流"),
        ("timeout|timed out", "模型超时"),
        ("disconnect|connect|network|stream", "模型连接中断"),
        ("invalid.request|invalid.param|3260|schema", "Codex 接口或工具参数不兼容"),
    ):
        if re.search(pattern, text):
            return label
    return "Codex 调用失败"


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("重复字段")
    return obj


def _receive(stream, queue):
    try:
        for line in stream:
            queue.put(json.loads(line, object_pairs_hook=_object))
    except (ValueError, OSError):
        pass
    finally:
        queue.put(None)


def _label(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w.:-]{1,80}", value):
        raise HostError("模型标识缺失或格式无效")
    return value


def _record(value):
    if not isinstance(value, dict):
        raise HostError("Codex 消息格式异常")
    return value


def _identifier(record, name="id"):
    value = _record(record).get(name)
    if not isinstance(value, str) or not value.strip():
        raise HostError("Codex 消息缺少有效标识")
    return value


class Codex:
    """每实例只有一个 thread，按 turn 分发，拒绝其它反向请求。"""

    def __enter__(self):
        self.proc = subprocess.Popen(["codex", "app-server", "--stdio"], cwd=ROOT,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, shell=False)
        self.inbox = Queue()
        self.reader = Thread(target=_receive, args=(self.proc.stdout, self.inbox), daemon=True)
        self.reader.start()
        self.sequence = 0
        return self

    def __exit__(self, *_):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait()
        self.reader.join(timeout=3)
        self.proc.stdout.close()

    def _send(self, **msg):
        self.proc.stdin.write((json.dumps(msg, allow_nan=False) + "\n").encode())
        self.proc.stdin.flush()

    def _next(self, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise HostError("模型超时，停止本轮")
        try:
            msg = self.inbox.get(timeout=remaining)
        except Empty:
            raise HostError("模型超时，停止本轮") from None
        if not isinstance(msg, dict):
            raise HostError("Codex 连接关闭或消息格式异常")
        return msg

    def _rpc(self, method, **params):
        self.sequence += 1
        self._send(method=method, params=params, id=self.sequence)
        deadline = time.monotonic() + 45
        while True:
            msg = self._next(deadline)
            if "id" not in msg:
                continue
            if "method" in msg or type(msg["id"]) is not int or msg["id"] != self.sequence:
                raise HostError("Codex 消息时序异常")
            if "error" in msg:
                raise HostError(method + " " + classify(msg["error"]))
            return _record(msg.get("result"))

    def start(self, spec, *, model=None, openai=False):
        self._rpc("initialize", clientInfo=dict(name="optoeda", version="1.0"),
                  capabilities=dict(experimentalApi=True))
        self._send(method="initialized", params={})
        data = self._rpc("skills/list", cwds=[str(ROOT)], forceReload=True).get("data")
        if not isinstance(data, list) or any(not isinstance(_record(g).get("skills"), list) for g in data):
            raise HostError("Codex 技能列表格式异常")
        found = [s for group in data for s in group["skills"]
                 if _record(s).get("name") == "optoeda" and s.get("scope") == "repo"
                 and s.get("enabled") is True and isinstance(s.get("path"), str)
                 and Path(s["path"]) == SKILL and SKILL.resolve(strict=True) == SKILL]
        if len(found) != 1:
            raise HostError("未发现唯一启用的仓库 optoeda Skill")
        body = SKILL.read_bytes()
        options = {"model": _label(model)} if model else {}
        if openai:
            options.update(modelProvider="openai", allowProviderModelFallback=False)
        # 独立会话不继承系统工具、用户技能或私人上下文。显式加载刚发现的仓库版。
        result = self._rpc("thread/start", cwd=str(ROOT), ephemeral=True,
                           environments=[], selectedCapabilityRoots=[], isolatedDynamicTools=True,
                           baseInstructions="你是光电设计助手，只能调用登记的 Python 工具，不做手工专业计算。",
                           developerInstructions=body.decode("utf-8"),
                           dynamicTools=[spec], **options)
        if result.get("isolatedDynamicTools") is not True:
            raise HostError("宿主未确认动态工具隔离，停止")
        provider = _label(result.get("modelProvider"))
        if openai and provider != "openai":
            raise HostError("宿主未确认 OpenAI 提供方，停止")
        cli = subprocess.run(["codex", "--version"], timeout=10, check=True,
                             capture_output=True, text=True).stdout.strip()
        if not re.fullmatch(r"codex-cli [\w.\-+]+", cli):
            raise HostError("Codex CLI 版本不可核")
        actual = _label(result.get("model"))
        self.thread = _identifier(result.get("thread"))
        return dict(host=cli, requested=model or "host-default", model=actual,
                    requested_provider=options.get("modelProvider", "host-default"),
                    provider=provider, isolated=True, scope="repo",
                    skill="optoeda", skill_version="1.1", skill_sha256=sha256(body).hexdigest())

    def turn(self, text, dispatch):
        result = self._rpc("turn/start", threadId=self.thread,
                           input=[dict(type="text", text="$optoeda " + text)])
        turn = _identifier(result.get("turn"))
        deadline = time.monotonic() + 240
        replies, messages = {}, []
        while True:
            msg = self._next(deadline)
            method, p = msg.get("method"), _record(msg.get("params", {}))
            if "id" in msg:
                if (method != "item/tool/call" or p.get("threadId") != self.thread
                        or p.get("turnId") != turn or p.get("tool") != "optoeda_step"
                        or p.get("namespace") is not None):
                    raise HostError("拒绝未知工具或跨会话请求")
                key = _identifier(p, "callId")
                args = _record(p.get("arguments"))
                try:
                    request = json.dumps(args, sort_keys=True, allow_nan=False)
                except ValueError:
                    raise HostError("工具参数含非有限数") from None
                if key in replies and replies[key][0] != request:
                    raise HostError("重复调用标识的参数不一致")
                if key not in replies:
                    if len(replies) >= 10:
                        raise HostError("超过单轮工具上限")
                    start = time.monotonic()
                    reply = dispatch(args)
                    deadline += time.monotonic() - start
                    replies[key] = request, dict(success=True, contentItems=[dict(
                        type="inputText", text=json.dumps(reply, ensure_ascii=False, allow_nan=False))])
                self._send(id=msg["id"], result=replies[key][1])
            elif p.get("threadId") != self.thread:
                continue
            elif method == "item/completed" and p.get("turnId") == turn:
                item = _record(p.get("item"))
                if item.get("type") == "agentMessage" and item.get("phase") != "commentary":
                    if not isinstance(item.get("text"), str) or not item["text"].strip():
                        raise HostError("无有效模型答复")
                    messages.append(item["text"])
            elif method == "turn/completed" and _identifier(p.get("turn")) == turn:
                if p["turn"].get("status") != "completed":
                    raise HostError(classify(p["turn"].get("error")))
                if not messages:
                    raise HostError("无可复核的模型答复")
                return messages[-1]
            elif method == "error" and p.get("turnId") == turn and p.get("willRetry") is not True:
                raise HostError(classify(p.get("error")))
