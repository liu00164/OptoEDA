"""只检查阶段 0 的安装、入口与依赖。"""

import subprocess
import sys
from importlib import import_module
from importlib.metadata import version
from pathlib import Path


def test_packages_importable():
    for name in ("agent", "core", "devices", "simulation", "eda", "report", "ui"):
        import_module(f"optoeda.{name}")


def test_module_entrypoint(tmp_path):
    # 在仓库外启动，避免当前目录掩盖安装或包发现问题。
    output = subprocess.check_output(
        [sys.executable, "-m", "optoeda"], cwd=tmp_path, text=True
    )
    assert f"OptoEDA {version('optoeda')}" in output
    for name in ("numpy", "scipy", "pydantic"):
        assert f"{name} {version(name)}" in output


def test_numerical_example(tmp_path):
    script = Path(__file__).resolve().parents[1] / "examples" / "smoke.py"
    subprocess.run([sys.executable, script], cwd=tmp_path, check=True)
