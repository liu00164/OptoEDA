"""阶段 5 可编辑 TIA。默认不联网，真实操作必须指定 outputs 内独立文件夹工程。"""

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from optoeda.eda.workflow import execute, new_run, save


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for cmd, help_text in (
        ("expect", "离线导出已复核的设计和预期拓扑"),
        ("check", "离线核对指定原生网表，可同时核查重开属性"),
        ("create", "真实 CLI 从已关闭的空白工程副本生成 TIA 并重开"),
        ("verify", "真实 CLI 在指定本地工程的新副本上重开、核查"),
        ("fault", "真实 CLI 在已通过自动核查的 S0 新副本断开 R1.1 并复查良品"),
    ):
        sub = actions.add_parser(cmd, help=help_text, description=help_text)
        sub.add_argument("--case", default="S0", help="S0、S1_base、S1_parasitic、S3_300")
        sub.add_argument("--run", type=Path, help="指定阶段 4 同轮 manifest.json 所在目录")
        if cmd == "check":
            sub.add_argument("netlist", type=Path)
            sub.add_argument("--readback", type=Path, help="独立重开 readback.json")
        elif cmd != "expect":
            sub.add_argument("project", type=Path, help="outputs 下已关闭的独立 .eprj3")
            if cmd == "create":
                sub.add_argument("--exercise", action="store_true", help="另做 S0 编辑、恢复、断脚和复查")
    args = parser.parse_args(argv)
    root = new_run()
    print("本轮证据", root, flush=True)
    try:
        return execute(root, **vars(args))
    except (OSError, RuntimeError, ValueError, TypeError, KeyError) as exc:
        notes = getattr(exc, "__notes__", [])
        save(root / "error.json", dict(action=args.action, error=type(exc).__name__,
                                       reason=str(exc), notes=notes))
        print(type(exc).__name__, str(exc), *notes, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
