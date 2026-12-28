"""独立真实工具验收。先做受控失败，再跑 S0，最后从刚生成的网表重跑。"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from optoeda.simulation.netlist import freeze_design
from optoeda.simulation.runner import dump, executable, execute, read_raw
from optoeda.simulation.study import calibrate, simulate

if __package__:
    from .spice import ROOT, case_b, controlled_failure, new_root
else:
    from spice import ROOT, case_b, controlled_failure, new_root


def compare(reference, plots):
    if plots.keys() != reference.keys():
        raise ValueError("重跑的 plot 不一致")
    stats = {}
    for name, vectors in plots.items():
        if reference[name].keys() != vectors.keys():
            raise ValueError("重跑的向量名不一致")
        for key, actual in vectors.items():
            expected = reference[name][key]
            if actual.shape != expected.shape or not np.allclose(actual, expected, rtol=1e-10, atol=0):
                raise ValueError(f"重跑数据不一致 {name} {key}")
            stats[name+" "+key] = {"points": len(actual), "max_abs": float(abs(actual-expected).max())}
    return stats


def check(tool, root):
    failure = controlled_failure(root, tool)
    calibration = calibrate(root, tool)
    folder = root/"S0"/"equivalent"
    result = simulate(folder, tool, freeze_design(case_b()), calibrated=calibration["status"] == "OK")
    replay = {}
    for key, status in result["runs"].items():
        if status != "OK":
            continue
        source = folder/key
        raw = (source/"circuit.cir").read_bytes()
        original = json.loads((source/"run.json").read_text("utf-8"))
        if sha256(raw).hexdigest() != original["netlist_sha256"]:
            raise ValueError(f"{key} 文件摘要改变")
        reference = read_raw(source/"wave.raw")
        entry = execute(root/"repeat"/key, tool, raw.decode("ascii"), 26.85,
                        lambda plots: compare(reference, plots))
        replay[key] = entry["status"]
    passed = (failure["status"] == "EXPECTED_FAILURE" and calibration["status"] == "OK"
              and result["status"] == "OK" and len(replay) == 13
              and all(v == "OK" for v in replay.values()))
    dump(root/"check.json", dict(passed=passed, controlled_failure=failure,
                                 calibration=calibration, runs=result["runs"], replay=replay))
    return passed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spice", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT/"outputs")
    args = parser.parse_args()
    destination = new_root(args.output)
    print(destination, flush=True)
    tool = executable(args.spice)
    passed = check(tool, destination)
    print("PASS" if passed else "FAILED")
    raise SystemExit(0 if passed else 1)
