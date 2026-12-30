"""逐轮只增记录。模型无法提供路径。离线核查只读，不自动恢复实验权限。"""

import json
import platform
import re
import subprocess
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp

from optoeda.eda.project import safe
from optoeda.eda.session import OUTPUTS

from . import lab
from .design import Draft, evaluate

ROOT = Path(__file__).resolve().parents[3]
PRIVATE = re.compile(
    r"(?i)(?:sk-[\w-]{8,}|bearer\s+\S+|(?:api[_ -]?key|token|secret|password|密码|密钥|登录凭据)"
    r"\s*[=:：]\s*\S+|[\w.+-]+@[\w.-]+\.\w+|[a-z]:[\\/][^\n]*|https?://\S+)"
)


def scrub(text):
    return PRIVATE.sub("[已隐藏]", text)


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def digest(obj):
    return sha256(canonical(obj).encode()).hexdigest()


def _source():
    if (ROOT / ".git").exists():
        cmd = ["git", "-C", str(ROOT)]
        try:
            head = subprocess.check_output(cmd + ["rev-parse", "HEAD"], timeout=8).decode().strip()
            dirty = subprocess.check_output(cmd + ["status", "--porcelain", "--",
                                            "src", "examples", "data", ".agents"], timeout=8)
            if re.fullmatch(r"[a-f0-9]{40}", head):
                return head + ("+dirty" if dirty else "")
        except (OSError, subprocess.SubprocessError):
            pass
    return "archive/unknown"


def _read(path):
    if not safe(path).is_file() or path.stat().st_nlink != 1:
        raise ValueError("拒绝非独立证据")
    return path.read_text(encoding="utf-8")


def _save(path, obj):
    safe(path.parent)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(canonical(obj) + "\n")


class Record:
    def __init__(self, host):
        OUTPUTS.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.root = Path(mkdtemp(dir=safe(OUTPUTS), prefix=f"agent-{stamp}-"))
        self.manifest = dict(schema=2, run=self.root.name, python=platform.python_version(),
                             source=_source(), host=host, started=datetime.now(timezone.utc).isoformat())
        _save(self.root / "manifest.json", self.manifest)
        self.last = digest(self.manifest)
        self.count = 0
        self.closed = False

    def append(self, kind, **fields):
        if self.closed:
            raise ValueError("会话已封存，不能继续写入")
        path = safe(self.root) / "events.jsonl"
        row = dict(index=self.count + 1, kind=kind, prev=self.last,
                   time=datetime.now(timezone.utc).isoformat(), **fields)
        data = canonical(row)
        if self.count and (not safe(path).is_file() or path.stat().st_nlink != 1):
            raise ValueError("记录文件异常")
        with path.open("a" if self.count else "x", encoding="utf-8") as stream:
            stream.write(data + "\n")
        self.count += 1
        self.last = digest(row)
        return f"{self.root.name}#{self.count}"

    def detail(self, obj):
        name = f"detail-{self.count + 1}.json"
        _save(self.root / name, obj)
        return dict(file=name, sha256=digest(obj))

    def close(self, status):
        self.append("seal", status=status)
        _save(self.root / "result.json", dict(status=status, count=self.count, last=self.last,
                                              qualified=False))
        self.closed = True


def replay(name):
    if not re.fullmatch(r"agent-\d{8}-\d{6}-[a-z0-9_]{8}", name):
        raise ValueError("只能核查指定的 agent 目录名")
    root = safe(OUTPUTS / name)
    manifest = json.loads(_read(root / "manifest.json"))
    result = json.loads(_read(root / "result.json"))
    rows = _read(root / "events.jsonl").splitlines()
    if (manifest["run"] != name or manifest["schema"] not in (1, 2) or not rows
            or result["count"] != len(rows) or result["qualified"] is not False):
        raise ValueError("运行不完整或版本不符")
    previous = digest(manifest)
    calls = []
    for i, line in enumerate(rows, 1):
        row = json.loads(line)
        if row["index"] != i or row["prev"] != previous:
            raise ValueError("事件顺序或摘要不符")
        previous = digest(row)
        if row["kind"] != "tool":
            continue
        action, data = row["action"], row["result"]
        calls.append([i, action, data["status"]])
        if row["fingerprint"] != digest(row["draft"]):
            raise ValueError("草稿版本不符")
        if row.get("detail"):
            detail = row["detail"]
            if detail["file"] != f"detail-{i}.json":
                raise ValueError("明细不属于此动作")
            if digest(json.loads(_read(root / detail["file"]))) != detail["sha256"]:
                raise ValueError("计算明细已变化")
        if action in lab.ACTIONS:
            if data["status"] == "ok":
                lab.verify(action, root, data)
        else:
            actual = evaluate(Draft.model_validate(row["draft"]), action)
            full = actual.pop("detail", None)
            if (canonical(actual) != canonical(data) or
                    (full is not None and digest(full) != row["detail"]["sha256"])):
                raise ValueError("独立复算与归档不一致")
    if result["last"] != previous:
        raise ValueError("封存摘要不符")
    if manifest["schema"] == 2 and (row["kind"] != "seal" or result["status"] != row["status"]):
        raise ValueError("封存状态与末条记录不符")
    return dict(verification="offline", run=name, calls=calls, recorded_status=result["status"],
                qualified=False, host=manifest["host"])
