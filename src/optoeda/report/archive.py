"""从指定封存链读取一个需求版本。预览只能由仍持有 Record 的本地会话发起。"""

import json
import re

from optoeda.agent import lab, record
from optoeda.agent.quantities import Draft, is_s0, merge
from optoeda.agent.session import COMPUTE
from optoeda.eda.design import _unique
from optoeda.eda.project import safe


def _json(text):
    return json.loads(text, object_pairs_hook=_unique)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _load(root, name):
    return _json(record._read(root / name))


def _chain(root, manifest, tail):
    previous = record.digest(manifest)
    rows = []
    draft, revision = Draft(), 0
    for i, line in enumerate(record._read(root / "events.jsonl").splitlines(), 1):
        row = _json(line)
        _require(row["index"] == i and row["prev"] == previous, "事件链发生变化")
        previous = record.digest(row)
        if row["kind"] == "tool":
            if row["action"] in COMPUTE:
                changed = merge(draft, row["patch"])
                revision += int(changed != draft)
                draft = changed
            fields = draft.model_dump(mode="json", exclude_none=True)
            _require(row["draft"] == fields and row["fingerprint"] == record.digest(fields),
                     "补丁与需求版本不一致")
        if "revision" in row:
            _require(type(row["revision"]) is int and row["revision"] == revision, "版本顺序不一致")
        rows.append(row)
    _require(rows and tail == previous, "未取得一致的记录快照")
    return rows


def _tool(root, row):
    detail = None
    if ref := row.get("detail"):
        _require(ref["file"] == f"detail-{row['index']}.json", "明细引用不属于该事件")
        detail = _load(root, ref["file"])
        _require(record.digest(detail) == ref["sha256"], "计算明细校验失败")
    return dict(index=row["index"], turn=row["turn"], action=row["action"],
                revision=row["revision"], result=row["result"], detail=detail,
                draft=row.get("draft", {}), patch=row.get("patch", {}),
                cached=row.get("cached", False), denied=row["kind"] == "denied",
                detail_ref=row.get("detail"))


def _assemble(root, manifest, rows, revision, status, seal):
    versions = sorted({r["revision"] for r in rows if r["kind"] in {"answer", "tool", "denied"}})
    if not versions:
        versions = [0]
    if revision is None:
        revision = versions[-1]
    _require(type(revision) is int and revision in versions, "指定版本不存在")
    selected = [r for r in rows if r.get("revision") == revision]
    tools = [_tool(root, row) for row in selected if row["kind"] in {"tool", "denied"}]
    users = {r["turn"]: r for r in rows if r["kind"] == "user"}
    turns = []
    for row in selected:
        if row["kind"] != "answer":
            continue
        user = users[row["turn"]]
        receipts = [r for r in row["receipts"]
                    if r["ref"] in {f"{root.name}#{t['index']}" for t in tools}]
        turns.append(dict(text=user["text"], granted=user["granted"], receipts=receipts,
                          **{k: row[k] for k in ("answer", "turn", "stop", "unfulfilled", "revision")}))
    hashes = {r["fingerprint"] for r in selected if r["kind"] == "tool"}
    _require(len(hashes) <= 1, "同版出现多个草稿")
    return dict(schema="optoeda/1", run=root.name, mode="offline" if
                manifest["host"].get("host") == "offline" else "agent",
                source=manifest["source"], host=manifest["host"], python=manifest["python"],
                revision=revision, revisions=versions, fingerprint=next(iter(hashes), None),
                started=manifest["started"], sealed=seal is not None, seal_sha256=seal,
                status=status, qualified=False, turns=turns, tools=tools, wave={},
                bom=None, fault_bom=None, preview=None, snapshot_sha256=None,
                catalog_version=None)


def _evidence(root, doc):
    success = {}
    for item in doc["tools"]:
        action, data = item["action"], item["result"]
        if data["status"] != "ok":
            continue
        if action in lab.LIVE:
            prior = {"simulate": "tia", "create": "simulate", "fault": "create"}[action]
            _require(is_s0(Draft.model_validate(item["draft"])) and prior in success,
                     "实机证据缺少同版前置动作")
            _require(re.fullmatch(r"simulate/spice-[a-z0-9_-]+", data["run"]), "仿真目录非法")
            if action == "simulate":
                doc["snapshot_sha256"] = data["snapshot_sha256"]
            else:
                _require(data["run"] == success["simulate"]["run"] and
                         data["snapshot_sha256"] == doc["snapshot_sha256"], "跨轮工程或快照不一致")
        if action == "select":
            doc["catalog_version"] = data["catalog_version"]
        success[action] = data
    if "simulate" in success:
        from .wave import extract
        doc["wave"] = extract(root, success["simulate"])
    if "create" in success:
        from .bom import audit
        doc["bom"] = audit(root / "create/normal")
        doc["preview"] = safe(root / "create/normal/preview.png")
        if "fault" in success:
            doc["fault_bom"] = audit(root / "fault/fault")
        for bom in (doc["bom"], doc["fault_bom"]):
            if bom is not None:
                _require(bom["evidence_ok"], "实读核查与原始检查结果冲突")
                _require(doc["snapshot_sha256"] == bom["snapshot_sha256"], "物料与仿真快照不一致")
    elif lab.SAMPLES.keys() & success.keys():
        from .bom import sample
        # 故障与对照同时出现时，主表保留请求中检出的故障。
        for action in ("check_good", "check_fault"):
            if action in success:
                doc["bom"] = sample(fault=action == "check_fault",
                                    folder=root / success[action]["evidence"])
    return doc


def review(name, revision=None):
    """复算只用于校验，展示的数值始终取自封存记录。"""
    checked = record.replay(name)
    root = safe(record.OUTPUTS / name)
    manifest = _load(root, "manifest.json")
    result = _load(root, "result.json")
    rows = _chain(root, manifest, result["last"])
    _require(result["qualified"] is False and result["count"] == len(rows)
             and manifest["run"] == name and manifest["host"] == checked["host"]
             and result["status"] == checked["recorded_status"]
             and (manifest["schema"] == 1 or (rows[-1]["kind"] == "seal"
                  and rows[-1]["status"] == result["status"])), "复核时封存状态发生变化")
    return _evidence(root, _assemble(root, manifest, rows, revision, result["status"], result["last"]))


def preview(session):
    rec = session.record
    _require(not rec.closed and session.turn is None, "仅可预览本会话已结束的轮次")
    rows = _chain(rec.root, rec.manifest, rec.last)
    doc = _assemble(rec.root, rec.manifest, rows, session.revision, "preview", None)
    for item in doc["tools"]:
        if item["action"] in lab.ACTIONS and item["result"]["status"] == "ok":
            lab.verify(item["action"], rec.root, item["result"])
    return _evidence(rec.root, doc)
