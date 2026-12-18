"""用脱敏网表及其故障副本验证离线核查命令。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "examples" / "check_rc.py"
FIXTURE = HERE / "fixtures" / "rc_netlist.json"


def run_check(path):
    return subprocess.run(
        [sys.executable, "-X", "utf8", SCRIPT, path], capture_output=True, encoding="utf-8"
    )


def test_export_matches_rc():
    result = run_check(FIXTURE)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "field, value, diagnostic",
    [
        ("pinInfoMap.2.net", "RC_IN", "C1.2: expected RC_OUT"),
        ("pinInfoMap.1", None, "C1.1: expected RC_IN"),
        ("pinInfoMap.1.number", "2", "C1.1: expected RC_IN"),
        ("props.Designator", "R1", "Duplicate designator: R1"),
        ("props.Value", "470pF", "C1 Value: expected 47pF"),
        ("props.Supplier Part", "C22961", "C1 Supplier Part: expected C1671"),
        ("props.Manufacturer Part", "", "C1 Manufacturer Part: expected CL10C470JB8NNNC"),
    ],
)
def test_reject_bad_export(tmp_path, field, value, diagnostic):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    target = data["components"]["part2"]
    *keys, last = field.split(".")
    for key in keys:
        target = target[key]
    if value is None:
        del target[last]
    else:
        target[last] = value
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    result = run_check(path)
    assert result.returncode == 1
    assert diagnostic in result.stderr
