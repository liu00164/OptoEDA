"""只向 outputs 新子目录复制独立工程。磁盘记录只用于校验身份和空白状态。"""

import json
import shutil
import stat
from hashlib import sha256
from pathlib import Path

from .session import OUTPUTS


def safe(path):
    path = Path(path).absolute()
    if not path.is_relative_to(OUTPUTS) or ".." in path.parts:
        raise ValueError(f"路径越界 {path.name}")
    chain = [OUTPUTS]
    for part in path.relative_to(OUTPUTS).parts:
        chain.append(chain[-1] / part)
    for step in chain:
        meta = step.lstat()
        if (step.is_symlink() or step.is_junction() or
                getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
                step.resolve(strict=True) != step):
            raise ValueError("拒绝链接、目录联接或重解析点")
    return path


def page_file(project):
    return project.parent / "sch" / "Schematic1" / "P1.esch2"


def _records(path):
    # 只读取 4.1.128 的 DOCHEAD 和空白页记录类型。绝不自行改写文件。
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        head, sep, value = line.partition("||")
        if not sep:
            raise ValueError("不支持的工程记录格式")
        kind = json.loads(head)["type"]
        yield kind, json.loads(value.removesuffix("|")) if kind == "DOCHEAD" else None


def identity(project, blank=False):
    page = page_file(project)
    sheet, = [v["uuid"] for k, v in _records(page.with_name("Schematic1.ecfg"))
              if k == "DOCHEAD" and v["docType"] == "SCH"]
    pages, kinds = [], []
    active = False
    for kind, v in _records(page):
        if kind == "DOCHEAD":
            active = v["docType"] == "SCH_PAGE"
            if active:
                pages.append(v["uuid"])
        elif active:
            kinds.append(kind)
    if len(pages) != 1 or not pages[0] or not sheet:
        raise ValueError("需要唯一原理图页")
    if blank and (set(kinds) - {"META", "CANVAS", "COMPONENT", "ATTR"} or kinds.count("COMPONENT") > 1):
        raise ValueError("不是只有默认图框的空白页")
    return {"sheetId": sheet, "pageId": pages[0]}


def tree(project):
    project = safe(project)
    if project.suffix.lower() != ".eprj3" or not project.is_file() or project.parent == OUTPUTS:
        raise ValueError("需要独立工程目录下的 .eprj3 文件")
    root = project.parent
    allowed = {project.name, "eprj3-intro.md", "sch/Schematic1/Schematic1.ecfg",
               "sch/Schematic1/P1.esch2", "pcb/PCB1.epcb2", "panel/Panel1.epan2"}
    result = {}
    for folder, dirs, files in root.walk(on_error=_raise):
        for d in dirs:
            if safe(folder / d).relative_to(root).as_posix() not in {"sch","sch/Schematic1","pcb","panel"}:
                raise ValueError("混合目录或非默认工程结构")
        for name in files:
            path = safe(folder / name)
            key = path.relative_to(root).as_posix()
            if key not in allowed or not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError(f"非独立工程文件 {key}")
            if path.suffix in (".epcb2", ".epan2") and any(
                    k not in {"DOCHEAD", "META", "CANVAS"} for k, _ in _records(path)):
                raise ValueError("PCB 或面板已有设计")
            result[key] = sha256(path.read_bytes()).hexdigest()
    if not {project.name,"sch/Schematic1/P1.esch2","sch/Schematic1/Schematic1.ecfg"} <= result.keys():
        raise ValueError("缺少工程入口、原理图或图页")
    return result


def _raise(exc):
    raise exc


def clone(client, source, folder, name, *, blank=False):
    source, folder = safe(source), safe(folder)
    before = tree(source)
    identity(source, blank)
    if folder.is_relative_to(source.parent) or Path(name).name != name or name in ("", ".", ".."):
        raise ValueError("禁止递归复制或非法文件名")
    sessions = client.call("session", "list")
    if not isinstance(sessions, list) or any(
            r.get("status") != "closed" and r.get("path") and
            Path(r["path"]).resolve() == source for r in sessions):
        raise RuntimeError("源工程未关闭")
    dest = folder / name
    dest.mkdir()
    for rel in before:
        path = dest / (f"{name}.eprj3" if rel == source.name else rel)
        path.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(safe(source.parent / rel), path)
    project = dest / f"{name}.eprj3"
    after = tree(project)
    after[source.name] = after.pop(project.name)
    if before != after or tree(source) != before:
        raise RuntimeError("复制时源工程发生变化或文件不完整")
    return project
