"""每个页面会话持有独立的 Desk。这里不依赖 Streamlit，也不接收命令或路径。"""

import os
import socket
from contextlib import contextmanager, nullcontext
from threading import Lock, Timer

from pydantic import ValidationError

from optoeda.agent import lab
from optoeda.agent.host import Codex, HostError
from optoeda.agent.session import ACTIONS, TOOL, Session, Step, Turn
from optoeda.report import archive
from optoeda.report.privacy import clean

# lab.execute 使用 redirect_stdout，不能在两个线程中重叠进入。
_CAPTURE = Lock()
IDLE_SECONDS = 900


def live_enabled():
    return os.environ.get("OPTOEDA_LIVE") == "1"


@contextmanager
def _exclusive():
    """在同机多个服务进程间互斥。只绑定端口，不监听或收发数据，进程退出自动释放。"""
    with socket.socket() as lock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            lock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            lock.bind(("127.0.0.1", 49721))
        except OSError:
            raise ValueError("本机实验资源被占用。请先核实其他会话及客户端状态。") from None
        yield


def _dispatch(session, args):
    action = args.get("action") if isinstance(args, dict) else None
    with _CAPTURE if isinstance(action, str) and action in lab.ACTIONS else nullcontext():
        return session.step(args)


def _issue(error):
    if isinstance(error, HostError):
        return str(error) + "。核对 Codex 登录、Skill 与授权，或使用离线设计。"
    if isinstance(error, ValidationError):
        item = error.errors(include_input=False, include_url=False)[0]
        return ".".join(map(str, item["loc"])) + " " + clean(item["msg"])[:160]
    if isinstance(error, FileNotFoundError):
        return "未找到 Codex 或完整记录。检查安装、运行编号及封存状态，可切换到离线设计。"
    if type(error) is ValueError:
        return clean(str(error))[:180]
    return f"{type(error).__name__}，请核对运行记录、工具版本或连接。未自动重试。"


def _seal(session, status):
    if session and not session.record.closed:
        session.allowed = set()
        session.prior.clear()
        session.record.close(status)


class Desk:
    def __init__(self):
        self._mutex = Lock()
        self._session = self._host = self._timer = None
        self._seen = set()
        self._status = "finished"
        self.expired = None

    @property
    def active(self):
        return self._session is not None

    @property
    def revision(self):
        return self._session.revision if self.active else 0

    @staticmethod
    def review(run, revision=None):
        try:
            return archive.review(run, revision)
        except Exception as exc:
            raise ValueError("未通过归档核查，停止导出。" + _issue(exc)) from None

    @staticmethod
    def export(doc):
        from optoeda.report.delivery import export
        try:
            if not doc["sealed"]:
                raise ValueError("请先结束会话并核查")
            _, files = export(doc["run"], doc["revision"], seal=doc["seal_sha256"])
            return files
        except Exception as exc:
            raise ValueError("交付失败。" + _issue(exc)) from None

    @staticmethod
    def offline(action, patch):
        if action not in ACTIONS or action in lab.LIVE:
            raise ValueError("离线设计不能派发实机动作")
        session = None
        try:
            step = Step(action=action, patch=patch, purpose="离线表单复核")
            session = Session(dict(host="offline"))
            session.begin(Turn(text="操作员确认表单输入和单位，未调用模型"))
            result = _dispatch(session, step.model_dump())
            session.finish("离线计算，未调用大模型。")
            _seal(session, result["status"])
            return Desk.review(session.record.root.name)
        except Exception as exc:
            _seal(session, "interrupted")
            raise ValueError(_issue(exc)) from None

    def _release(self, status):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        host, session = self._host, self._session
        self._session = self._host = None
        try:
            _seal(session, status)
        finally:
            if host:
                host.__exit__(None, None, None)

    def _expire(self, ticket):
        with self._mutex:
            if self.active and self._timer is ticket:
                self.expired = self._session.record.root.name
                self._release("idle")

    def _arm(self):
        if self._timer:
            self._timer.cancel()
        ticket = Timer(IDLE_SECONDS, lambda: self._expire(ticket))
        ticket.daemon = True
        self._timer = ticket
        ticket.start()

    def chat(self, text, allow, revision, token):
        # 在首次外部调用前消费提交标识，连失败也不能重放。
        if not self._mutex.acquire(blocking=False):
            raise ValueError("上次请求仍在执行，请等待回执")
        try:
            if self.expired:
                raise ValueError(f"空闲会话已关闭，请新建设计。可复核 {self.expired}")
            if not token or token in self._seen:
                raise ValueError("已处理该请求，未重发")
            self._seen.add(token)
            turn = Turn(text=text.strip(), allow=allow, revision=revision)
            if turn.revision != self.revision:
                raise ValueError("版本已变化，请核对当前条件")
            if turn.text != clean(turn.text):
                raise ValueError("请去除凭据、邮箱、链接及本机路径")
            if allow and (not live_enabled() or turn.text.startswith(("{", "[")) or
                          ("fault" in allow and len(allow) != 1)):
                raise ValueError("实机未开启、混合授权或输入不是独立的操作请求")
            with _exclusive() if allow else nullcontext():
                try:
                    if not self.active:
                        self._host = Codex().__enter__()
                        meta = self._host.start(TOOL, model="gpt-6.3-astra", openai=True)
                        self._session = Session(meta)
                        self._status = "finished"
                    session = self._session
                    session.begin(turn)
                    answer = self._host.turn(turn.text, lambda args: _dispatch(session, args))
                    response = session.finish(answer)
                    if response["stop"] in {"blocked", "failed", "corrected", "incomplete"}:
                        self._status = "diagnostic"
                    doc = archive.preview(session)
                    self._arm()
                    return doc
                except BaseException as exc:
                    try:
                        if self.active:
                            self._session.record.append("error", reason=type(exc).__name__)
                    finally:
                        self._release("interrupted")
                    raise
        except Exception as exc:
            raise ValueError(_issue(exc)) from None
        finally:
            self._mutex.release()

    def close(self):
        with self._mutex:
            if not self.active:
                raise ValueError("当前无活动会话")
            run = self._session.record.root.name
            self._release(self._status)
        return self.review(run)

    def reset(self):
        with self._mutex:
            self._release("interrupted")
            self.expired = None
