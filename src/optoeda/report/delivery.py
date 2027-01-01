"""独立的交付目录。仅序列化可审查的结构化数据，不遍历或打包实验目录。"""

import io
import json
import stat
import tempfile
import zipfile
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from optoeda.agent import record
from optoeda.eda.design import _unique
from optoeda.eda.project import safe

from . import archive, bom, html
from .privacy import clean, shareable

_ROLES = {"design.json": "本版设计、工具数据和波形", "report.html": "自包含中文设计报告",
          "bom.json": "物料与逐脚核查", "mapping.csv": "完整位号",
          "bom.csv": "实际纳入", "excluded.csv": "排除及待核"}
_HOST = {"host", "provider", "requested_provider", "model", "requested", "skill", "skill_version",
         "skill_sha256", "isolated", "scope"}
_MAX = 64 * 1024 * 1024


def _public(obj):
    if isinstance(obj, dict):
        result = {k: _public(v) for k, v in obj.items() if shareable(k)}
        if obj.get("preview") in ("create/normal/preview.png", "fault/normal/preview.png",
                                 "fault/fault/preview.png", "fault/recheck/preview.png"):
            result["preview"] = obj["preview"]
        return result
    if isinstance(obj, list):
        return [_public(x) for x in obj]
    if isinstance(obj, str):
        return clean(obj)
    return obj


def publish(doc):
    """原话与答复留在本机。需求由各工具完整草稿和变更字段表达。"""
    public = {k: doc[k] for k in (
        "schema", "run", "mode", "source", "python", "revision", "fingerprint", "started",
        "sealed", "seal_sha256", "status", "qualified", "tools", "wave", "bom", "fault_bom",
        "snapshot_sha256", "catalog_version")}
    public["host"] = {k: v for k, v in doc["host"].items() if k in _HOST}
    public["rounds"] = [{k: t[k] for k in ("turn", "revision", "stop", "unfulfilled")}
                        for t in doc["turns"]]
    return _public(public)


def _encode(obj):
    return (record.canonical(obj) + "\n").encode()


def _manifest(data, files):
    return dict(schema=1, run=data["run"], revision=data["revision"], qualified=False,
                seal_sha256=data["seal_sha256"], scope="仅覆盖下列交付文件，不含清单自身及 ZIP。摘要不证明身份。",
                files=[dict(path=k, role=role, size=len(files[k]), sha256=sha256(files[k]).hexdigest())
                       for k, role in _ROLES.items()])


def pack(data):
    materials = {k: data[k] for k in ("run", "revision", "qualified", "bom", "fault_bom")}
    files = {"design.json": _encode(data), "report.html": html.render(data).encode(),
             "bom.json": _encode(materials), **bom.csv_files(data["bom"])}
    files["manifest.json"] = _encode(_manifest(data, files))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as output:
        for name, content in files.items():
            output.writestr(name, content)
    files["delivery.zip"] = buf.getvalue()
    return files


def verify(content: bytes):
    """从内存逐项解压校验。拒绝额外文件、伪装路径、重复文件名和链接。"""
    if len(content) > _MAX:
        raise ValueError("压缩包过大")
    with zipfile.ZipFile(io.BytesIO(content)) as container:
        entries = container.infolist()
        if (len(entries) != len(_ROLES) + 1 or set(container.namelist()) != {*_ROLES, "manifest.json"}
                or sum(i.file_size for i in entries) > _MAX
                or any(i.flag_bits & 1 or stat.S_IFMT(i.external_attr >> 16) not in (0, stat.S_IFREG)
                       for i in entries)):
            raise ValueError("包内文件名、类型或大小异常")
        files = {i.filename: container.read(i) for i in entries}
    doc = json.loads(files["design.json"], object_pairs_hook=_unique)
    manifest = _manifest(doc, files)
    if (doc["qualified"] is not False or doc["sealed"] is not True or doc["schema"] != "optoeda/1"
            or files["manifest.json"] != _encode(manifest)):
        raise ValueError("交付版本或摘要不一致")
    return manifest


def export(run: str, revision: int, *, seal=None):
    before = archive.review(run, revision)
    if seal is not None and before["seal_sha256"] != seal:
        raise ValueError("指定记录已改变，请重新核查")
    data = publish(before)
    files = pack(data)
    verify(files["delivery.zip"])
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = Path(tempfile.mkdtemp(dir=safe(record.OUTPUTS), prefix=f".partial-{stamp}-"))
    for name, content in files.items():
        with (safe(target) / name).open("xb") as stream:
            stream.write(content)
    for name, content in files.items():
        item = safe(target / name)
        if item.stat().st_nlink != 1 or item.read_bytes() != content:
            raise ValueError("交付文件回读失败")
    after = archive.review(run, revision)
    if record.digest(publish(after)) != record.digest(data):
        raise ValueError("交付期间源记录变化，停止使用本次输出")
    final = target.with_name(target.name.replace(".partial-", "delivery-", 1))
    safe(target).rename(final)
    return final, files
