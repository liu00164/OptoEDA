"""OptoEDA 的离线工具、指定运行核查和真实 Codex 多轮入口。"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from optoeda.agent.host import Codex, HostError
from optoeda.agent.record import canonical, replay
from optoeda.agent.session import ACTIONS, TOOL, Session, Step, Turn, lab
from optoeda.eda.design import _unique


def parser():
    p = argparse.ArgumentParser(description=__doc__, epilog="0 完成，1 差异/业务失败，2 输入、权限或工具错误")
    sub = p.add_subparsers(dest="mode", required=True)
    offline = sub.add_parser("offline", help="单工具离线计算或只读核查，不调用模型")
    offline.add_argument("action", choices=[a for a in ACTIONS if a not in lab.LIVE])
    offline.add_argument("--patch", default="{}", help="确认的结构化草稿 JSON，- 表示标准输入")
    audit = sub.add_parser("replay", help="只读核对指定归档并复算，不调用模型、EDA 和求解器")
    audit.add_argument("run", help="outputs 下的单个 agent-… 目录名")
    chat = sub.add_parser("chat", help="真实模型。逐行输入中文或操作员 JSON，空行结束")
    chat.add_argument("--openai", action="store_true", help="要求 OpenAI 提供方并禁止回退")
    chat.add_argument("--model", help="指定已获授权的模型标识，省略则由宿主选择")
    chat.add_argument("--live", action="store_true",
                      help="启用本地实验。还须由操作员在对应行给出 allow 动作列表和具体授权原话")
    return p


def loads(text):
    value = json.loads(text, object_pairs_hook=_unique)
    canonical(value)
    return value


def emit(obj):
    print(canonical(obj), flush=True)


def chat(args):
    with Codex() as host:
        metadata = host.start(TOOL, model=args.model, openai=args.openai)
        session = Session(metadata)
        emit(dict(run=session.record.root.name, **metadata))
        if sys.stdin.isatty():
            print("输入中文，或 JSON 对象（text、可选 allow 和 revision）。空行结束。", flush=True)
        code = 0
        try:
            for line in sys.stdin:
                if not line.strip():
                    break
                turn = Turn.model_validate(loads(line)) if line.lstrip().startswith("{") else Turn(text=line.strip())
                if turn.allow and not args.live:
                    raise ValueError("未启用本地实验")
                session.begin(turn)
                response = session.finish(host.turn(turn.text, session.step))
                emit(response)
                if response["stop"] in {"blocked", "failed", "corrected", "incomplete"}:
                    code = max(code, 1, *(r.get("exit_code", 0) for r in response["receipts"]))
            if not session.number:
                raise ValueError("缺少用户输入")
        except Exception as exc:
            session.record.append("error", reason=str(exc) if isinstance(exc, HostError) else type(exc).__name__)
            session.record.close("interrupted")
            raise
        session.record.close("finished" if not code else "diagnostic")
        return code


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.mode == "chat":
            return chat(args)
        if args.mode == "replay":
            emit(replay(args.run))
            return 0
        patch = loads(sys.stdin.read() if args.patch == "-" else args.patch)
        step = Step(action=args.action, patch=patch, purpose="单工具复核")
        s = Session(dict(host="offline"))
        s.begin(Turn(text="结构化请求，操作员直接确认草稿中的单位、基准、预设和条件假设"))
        result = s.step(step.model_dump())
        s.finish("离线调用，无模型答复。")
        s.record.close(result["status"])
        emit(result | dict(run=s.record.root.name))
        return result.get("exit_code", 0 if result["status"] == "ok" else 2)
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        # 解析异常可能含原始输入，不在标准输出回显。
        emit(dict(status="error", reason=str(exc) if isinstance(exc, HostError)
                  else f"{type(exc).__name__}，检查参数、运行记录、工具版本及授权"))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
