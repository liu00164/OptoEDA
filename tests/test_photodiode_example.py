"""在仓库外运行 README 中的探测器示例，核对单位、退出码和失败行为。"""

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "photodiode.py"


def run_example(directory, *args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", SCRIPT, *args],
        cwd=directory, capture_output=True, encoding="utf-8",
    )


def test_known_response(tmp_path):
    result = run_example(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "0.9 A/W，光生电流 0.9 至 9 uA" in result.stdout
    assert "量子效率" not in result.stdout
    assert "噪声" not in result.stdout


def test_synthetic_curve_and_noise(tmp_path):
    result = run_example(
        tmp_path, "--demo-curve-nm", "1550", "--dark-current-a", "1e-7", "--enbw-hz", "1e6",
    )
    assert result.returncode == 0, result.stderr
    assert "合成示例" in result.stdout
    assert "71.9908%" in result.stdout
    assert "0.9 至 9 uA" in result.stdout
    assert "5.6607007e-13 A/sqrt(Hz)" in result.stdout
    assert "5.6607007e-10 A RMS" in result.stdout
    assert "1.7076187e-09 A RMS" in result.stdout


def test_explicit_zero_dark_current_without_bandwidth(tmp_path):
    result = run_example(
        tmp_path, "--power-uw", "0", "25", "--responsivity", "0.4", "--dark-current-a", "0",
    )
    assert result.returncode == 0, result.stderr
    assert "0 至 10 uA" in result.stdout
    assert "密度 0 A/sqrt(Hz)" in result.stdout
    assert "RMS" not in result.stdout


@pytest.mark.parametrize(
    "args, reason",
    [
        (["--power-uw", "-1", "10"], "minimum"),
        (["--power-uw", "10", "1"], "maximum"),
        (["--demo-curve-nm", "1601"], "禁止外推"),
        (["--enbw-hz", "1e6"], "--dark-current-a"),
        (["--dark-current-a", "0", "--enbw-hz", "0"], "enbw_hz"),
        (["--responsivity", "nan"], "responsivity_a_per_w"),
        (["--responsivity", "0.8", "--demo-curve-nm", "1550"], "--demo-curve-nm"),
    ],
)
def test_invalid_example_has_no_partial_result(tmp_path, args, reason):
    result = run_example(tmp_path, *args)
    assert result.returncode == 2
    assert reason in result.stderr
    assert "Traceback" not in result.stderr
    assert not result.stdout
