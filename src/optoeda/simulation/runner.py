"""ngspice 控制台与 ASCII raw。每个目录只写一次，不读取上轮数据。"""

import json
import math
import re
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np


def dump(path: Path, value):
    with path.open("w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, indent=2)


def executable(path=None):
    name = path or ("ngspice_con.exe" if sys.platform == "win32" else "ngspice")
    if sys.platform == "win32" and Path(name).name.lower() in ("ngspice", "ngspice.exe"):
        raise ValueError("Windows 请指定 ngspice_con.exe 控制台版")
    found = shutil.which(str(name))
    if not found:
        raise FileNotFoundError(f"找不到 ngspice 控制台程序 {name}")
    program = str(Path(found).resolve())
    result = subprocess.run([program, "-v"], capture_output=True, timeout=10)
    version = (result.stdout + result.stderr).decode(errors="replace")
    if result.returncode or not re.search(r"ngspice-\d+", version, re.I):
        raise ValueError(f"无法确认 ngspice 版本 {result.returncode} {version}")
    return program, version


def read_raw(path: Path):
    """校验每个 plot、声明的维度、单位和数据索引。只支持本模板用到的格式。"""
    lines = iter(line.strip() for line in path.read_text("ascii").splitlines() if line.strip())
    plots = {}
    try:
        for title in lines:
            if not title.startswith("Title:"):
                raise ValueError("raw 标题或尾部异常")
            fields = {}
            while (line := next(lines)) != "Variables:":
                key, _, val = line.partition(":")
                fields[key] = val.strip()
            name = fields["Plotname"]
            cols, rows = int(fields["No. Variables"]), int(fields["No. Points"])
            flag = fields["Flags"]
            if min(cols, rows) <= 0 or flag not in {"real", "complex"} or name in plots:
                raise ValueError("raw 维度、复数标识或 plot 重复")
            if (name == "AC Analysis") != (flag == "complex"):
                raise ValueError("plot 与复相量标识不符")
            names = []
            for j in range(cols):
                index, label, unit, *_ = next(lines).lower().split()
                if int(index) != j or label in names:
                    raise ValueError("raw 向量名或顺序异常")
                expected = {"frequency": "frequency", "time": "time",
                            "onoise_spectrum": "voltage-density",
                            "inoise_spectrum": "current-density"}.get(label)
                if expected is None:
                    expected = "current" if label.startswith("i(") else "voltage"
                if unit != expected:
                    raise ValueError(f"{label} 单位不匹配 {unit}")
                names.append(label)
            if next(lines) != "Values:":
                raise ValueError("raw 缺 Values")
            data = []
            for i in range(rows):
                index, value = next(lines).split()
                if int(index) != i:
                    raise ValueError("raw 采样序号不连续")
                row = [value]
                for _ in range(cols - 1):
                    row.append(next(lines))
                if flag == "complex":
                    row = [v.split(",") for v in row]
                data.append(row)
            a = np.asarray(data, dtype=float)
            if not np.isfinite(a).all():
                raise ValueError("raw 含非有限值")
            if flag == "complex":
                if a.shape != (rows, cols, 2):
                    raise ValueError("缺失相量实部或虚部")
                a = a[:, :, 0] + 1j * a[:, :, 1]
            plots[name] = dict(zip(names, a.T, strict=True))
    except (StopIteration, KeyError) as exc:
        raise ValueError("raw 元数据缺失或数据截断") from exc
    if not plots:
        raise ValueError("raw 空波形")
    return plots


def inspect_log(log, temperature_c):
    temps = re.findall(r"at TEMP\s*=\s*([+\d.eE-]+)", log)
    if re.search(r"(?im)^\s*(?:fatal|error|panic|doAnalyses:)|aborted|singular matrix|"
                 r"timestep too small|no convergence|failed to converge|not converg|"
                 r"unknown subckt|simulation interrupted|no simulations run|"
                 r"(analysis|transient op|operating point) failed", log):
        raise ValueError("求解或模型加载异常，见 run.log")
    if not temps or any(abs(float(t) - temperature_c) > 1e-5 for t in temps):
        raise ValueError(f"未确认仿真温度 {temps} °C")
    return [line.strip() for line in log.splitlines() if re.search(r"\bwarning\b", line, re.I)]


def execute(folder, tool, deck, temp_c, evaluate, *, timeout=45, library=None):
    """evaluate 同时检查向量与业务指标。deck 只接收本包生成的受控内容。"""
    folder.mkdir(parents=True, exist_ok=False)
    cmd = [tool[0], "-n", "-b", "-D", "filetype=ascii", "-o", "run.log",
           "-r", "wave.raw", "circuit.cir"]
    record = dict(command=cmd, version=tool[1], temperature_c=temp_c,
                  timeout_s=timeout, returncode=None, status="FAILED", warnings=[])
    stdout = stderr = b""
    try:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout 必须为正秒数")
        raw = deck.encode("ascii")
        (folder / "circuit.cir").write_bytes(raw)
        record["netlist_sha256"] = sha256(raw).hexdigest()
        if library is not None:
            record["model_sha256"] = library.install(folder)
        proc = subprocess.run(cmd, cwd=folder, capture_output=True, timeout=timeout)
        stdout, stderr = proc.stdout, proc.stderr
        record["returncode"] = proc.returncode
        if proc.returncode:
            raise ValueError(f"ngspice exit {proc.returncode}")
        log = (folder / "run.log").read_text(errors="replace")
        combined = log + "\n" + (stdout + stderr).decode(errors="replace")
        record["warnings"] = inspect_log(combined, temp_c)
        if record["warnings"]:
            raise ValueError("未核准的求解警告，保留原始波形待复核")
        wave = folder / "wave.raw"
        record["wave_sha256"] = sha256(wave.read_bytes()).hexdigest()
        metrics = evaluate(read_raw(wave))
        json.dumps(metrics, allow_nan=False)
        record.update(status="OK", metrics=metrics)
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = exc.stdout or b"", exc.stderr or b""
        record["error"] = f"TimeoutExpired {exc}"
    except (ValueError, ArithmeticError, KeyError, OSError, IndexError, TypeError, RuntimeWarning) as exc:
        record["error"] = f"{type(exc).__name__} {exc}"
    finally:
        (folder / "stdout.txt").write_bytes(stdout)
        (folder / "stderr.txt").write_bytes(stderr)
        dump(folder / "run.json", record)
    return record
