"""入口和公开输入。只离线运行，命令行模拟输入不具备实验授权。"""

import json
import subprocess
import sys

import pytest

from examples.agent import ROOT, loads, main
from optoeda.agent.session import Turn, _guard


def test_documented_scope():
    case = json.loads((ROOT / "examples/agent_cases.json").read_text(encoding="utf-8"))
    for line in case["C"][:2]:
        turn = Turn.model_validate(line)
        assert {a for a in ("create", "simulate", "fault") if _guard(turn.text, a)} == set(turn.allow)
    for line in (case["C"][2], *case["E"]):
        assert not any(_guard(line, a) for a in ("create", "simulate", "fault"))


@pytest.mark.parametrize("phrase", [
    "是否可以在空白副本生成演示图并解释风险", "能不能只在空白副本生成演示图，保留风险",
    "生成风险演示原理图，只在空白副本。取消操作。", "只在空白副本生成演示图，但改为另一款器件，风险自担",
    "把 S3_300 生成风险演示图，放在空白副本", "不要在空白副本生成演示图，说明风险",
])
def test_advice_is_not_consent(phrase):
    assert not _guard(phrase, "create")


def test_bad_json():
    for text in ('{"x":1,"x":2}', '{"x":NaN}', '{"z":1e400}'):
        with pytest.raises(ValueError):
            loads(text)


def test_help(tmp_path):
    p = subprocess.run([sys.executable, "-X", "utf8", ROOT / "examples/agent.py", "--help"],
                       capture_output=True, encoding="utf-8", cwd=tmp_path, timeout=25)
    assert p.returncode == 0 and all(w in p.stdout for w in ("chat", "offline", "replay"))


@pytest.mark.parametrize("action,code", [("photocurrent", 2), ("check_good", 0), ("check_fault", 1)])
def test_cli_exit_and_archive(action, code, capsys):
    assert main(["offline", action]) == code
    row = json.loads(capsys.readouterr().out)
    assert main(["replay", row["run"]]) == 0
    assert json.loads(capsys.readouterr().out)["host"] == {"host": "offline"}


def test_no_path_or_live(capsys):
    assert main(["replay", "../outputs"]) == 2
    assert main(["offline", "tia", "--patch", '{"arbitrary":1}']) == 2
    with pytest.raises(SystemExit) as err:
        main(["offline", "create"])
    assert err.value.code == 2
