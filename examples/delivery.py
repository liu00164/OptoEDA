"""对指定版本单独导出，或离线检查交付包，不启动模型和实验。"""

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from optoeda.agent.record import canonical
from optoeda.report.delivery import export, verify


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    export_cmd = sub.add_parser("export", help="核查并导出到新的 outputs/delivery-*")
    export_cmd.add_argument("run", help="agent-… 运行编号")
    export_cmd.add_argument("--revision", required=True, type=int)
    sub.add_parser("verify", help="仅检查文件与清单一致性").add_argument("zip", type=Path)
    args = p.parse_args(argv)
    try:
        if args.mode == "export":
            directory, files = export(args.run, args.revision)
            result = verify(files["delivery.zip"])
            result["directory"] = directory.relative_to(ROOT).as_posix()
        else:
            path = args.zip.absolute()
            if (path.resolve(strict=True) != path or path.stat().st_nlink != 1 or
                    not path.is_file() or path.stat().st_size > 64 * 1024 * 1024):
                raise ValueError("输入文件不独立或过大")
            result = verify(path.read_bytes())
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, IndexError, AttributeError,
            zipfile.BadZipFile, ArithmeticError) as exc:
        print(canonical(dict(status="error", error=type(exc).__name__,
                             reason="未通过核查。检查运行编号、封存状态、版本、源文件及 ZIP 完整性。")))
        return 2
    print(canonical(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
