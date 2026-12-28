"""只识别逐件审查过的原件。公开仓库不包含模型，运行仅引用用户清楚授权的本地文件。"""

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np

from .runner import dump, execute

# 订货号、型号、端序和原始字节指纹必须一起匹配。禁止从文件名推测映射。
_MODELS = {
    "OPA365AIDBVR": ("OPA365", "3 4 5 2 1",
                     "cc95b072dc92d3730f2d8c292a6657273d5007ceaaa62f7f504d2256ac722fc8",
                     "SBOC133A / Rev. B", "https://www.ti.com/lit/zip/SBOC133"),
}


@dataclass(frozen=True)
class LocalModel:
    part: str
    path: Path

    @property
    def metadata(self):
        name, pins, digest, rev, url = _MODELS[self.part]
        return dict(part=self.part, subckt=name, order=pins, sha256=digest, version=rev, url=url,
                    ports=["+IN", "-IN", "V+", "V-", "OUT"], dbv=[3, 4, 5, 2, 1],
                    nodes=["ref", "sum", "vdd", "0", "out"], dialect="PSpice",
                    scope="本地未修改原件，未确认完整噪声与全部温度特性，不分发")

    @property
    def instance(self):
        return "Xamp ref sum vdd 0 out " + self.metadata["subckt"]

    def checked_bytes(self):
        if self.part not in _MODELS:
            raise ValueError(f"{self.part} 尚无审查通过的端序与原件指纹")
        raw = self.path.read_bytes()
        meta = self.metadata
        headers = re.findall(r"(?im)^\s*\.subckt[ \t]+" + meta["subckt"] + r"[ \t]+(.+)$",
                             raw.decode("latin1"))
        if [" ".join(line.split()) for line in headers] != [meta["order"]]:
            raise ValueError("原厂子电路名称、唯一性或端序不符")
        if sha256(raw).hexdigest() != meta["sha256"]:
            raise ValueError("原件 SHA-256 不符，需重新审核版本、条款与依赖")
        return raw

    def install(self, folder):
        # 固定文件名，防止 include 路径注入。只写入本地运行目录。
        with (folder / "model.lib").open("xb") as file:
            file.write(self.checked_bytes())
        return self.metadata["sha256"]


def preflight(root, tool, part, path):
    if not path:
        raise ValueError(f"{part} 缺少获准本地使用的原厂 .lib")
    lib = LocalModel(part, Path(path))
    lib.checked_bytes()
    folder = root / ("preflight_" + part)
    results = []
    for j, v in enumerate((2.4, 2.5, 2.6)):
        deck = f"""OptoEDA voltage follower
.temp 2.5e1
.include model.lib
Vdd vdd 0 5e0
Vref ref 0 {v:.16e}
Xamp ref out vdd 0 out {lib.metadata['subckt']}
Rload out 0 1e4
Cload out 0 5e-12
.save v(ref) v(out) i(vdd)
.op
.end
"""

        def check(plots):
            p = plots["Operating Point"]
            if len(p["v(out)"]) != 1 or abs(float(p["v(ref)"][0])-v) > 1e-6:
                raise ValueError("跟随器输入不符")
            return dict(input_v=v, out_v=float(p["v(out)"][0]), supply_a=-float(p["i(vdd)"][0]))

        rec = execute(folder/str(j), tool, deck, 25, check, library=lib)
        if rec["status"] != "OK":
            raise ValueError(f"{part} 跟随器预验证失败 {rec['error']}")
        results.append(rec["metrics"])
    y = np.array([m["out_v"] for m in results])
    gain = (y[2]-y[0])/.2
    ok = bool(abs(gain-1) < .01 and max(abs(y-[2.4, 2.5, 2.6])) < .005)
    dump(folder/"check.json", dict(model=lib.metadata, points=results, gain=gain, passed=ok))
    if not ok:
        raise ValueError("跟随器偏置、极性或增益超出预验证范围")
    return lib
