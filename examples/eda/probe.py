"""仅用于阶段 0。复制空白 eprj3 工程，放置并联 RC，重开后导出网表。"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import mkdtemp

HERE = Path(__file__).resolve().parent


def cli(*args):
    proc = subprocess.run(["lceda-pro", *args], capture_output=True, timeout=150)
    result = json.loads(proc.stdout)
    if proc.returncode or not result.get("ok"):
        raise RuntimeError(result.get("error", "CLI 执行失败"))
    return result["value"]


def run_session(project, action):
    session = cli("open", "--headless", "true", "--path", project.as_posix())
    sid = session["sessionId"]
    try:
        if not session["headless"] or Path(session["path"]).resolve() != project:
            raise RuntimeError("CLI 打开目标与副本不符")
        # open 返回时，工程树可能还未绑定。只轮询只读状态，写入操作绝不自动重试。
        deadline = time.monotonic() + 45
        while not cli(
            "invoke", "--session", sid, "--code",
            "return await eda.dmt_Project.waitForReady(undefined, 3000) && "
            "!!(await eda.dmt_Schematic.getAllSchematicsInfo())[0]?.page?.[0]?.uuid",
        ):
            if time.monotonic() >= deadline:
                raise TimeoutError("等待工程和原理图页就绪超时")
            time.sleep(0.5)
        return cli(
            "invoke", "--session", sid, "--timeout", "120000",
            "--code-file", (HERE / "rc.js").as_posix(),
            "--args", json.dumps({"action": action}),
        )
    finally:
        closed = cli("session", "close", "--session", sid, "--destroy", "true")
        if closed["status"] != "closed":
            raise RuntimeError("测试会话未关闭")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blank", type=Path, help="独立空白工程的 .eprj3 文件")
    source = parser.parse_args().blank.resolve(strict=True)
    if not source.is_file() or source.suffix != ".eprj3" or not (source.parent / "sch").is_dir():
        parser.error("需要完整的本地文件夹工程")
    if len(list(source.parent.glob("*.eprj3"))) != 1:
        parser.error("源目录必须只包含一个独立测试工程")
    outputs = HERE.parents[1] / "outputs"
    if outputs.is_relative_to(source.parent):
        parser.error("请把空白工程放在独立子目录中")
    doctor = cli("doctor")
    if not doctor["connected"] or not doctor["versionMatch"]:
        parser.error("请先启动与 CLI 版本匹配的嘉立创EDA专业版")
    print("JLCEDA Pro", doctor["bridgeVersion"], cli("mode", "query")["mode"])
    outputs.mkdir(exist_ok=True)
    out = Path(mkdtemp(prefix="rc-", dir=outputs))
    print("本次输出", out, flush=True)
    project = out / source.parent.name / source.name
    shutil.copytree(source.parent, project.parent)
    if not run_session(project, "place")["persisted"]:
        raise RuntimeError("未确认写入")
    page, = (project.parent / "sch").rglob("*.esch2")
    check = cli("format", "validate", "--file", page.as_posix())
    print("格式检查", check["summary"])
    if not check["ok"]:
        raise RuntimeError(check["problems"])
    result = run_session(project, "export")
    netlist = out / "netlist.json"
    netlist.write_text(result["netlist"], encoding="utf-8")
    print("严格 DRC", result["drc"], flush=True)
    subprocess.run([sys.executable, HERE.parent / "check_rc.py", netlist], check=True)
    if result["drc"] is not True:
        raise RuntimeError("严格 DRC 未通过")


if __name__ == "__main__":
    main()
