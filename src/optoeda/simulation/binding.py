"""阶段 3 候选重绑定。原判、固定设计和单独的敏感性复算各自保留。"""

from pydantic import NonNegativeFloat, PositiveFloat

from optoeda.core.tia import design_tia
from optoeda.core.tia_models import SIModel
from optoeda.devices import Catalog, FrontendRequest, select_frontend
from optoeda.devices.selection import summarize

from .netlist import validate


class Changes(SIModel):
    """仅用于显式条件试算，保留原器件证据，不改库或自动选择结果。"""

    rf_ohm: PositiveFloat | None = None
    parasitic_f: NonNegativeFloat | None = None
    reading_offset_a_per_w: float | None = None


def _same(expected, actual, path):
    """同一版本重放要求精确一致。指出首个差异，避免打印整份波形。"""
    if type(expected) is type(actual):
        if isinstance(expected, dict):
            if expected.keys() == actual.keys():
                for key, value in expected.items():
                    _same(value, actual[key], f"{path}.{key}")
                return
            raise ValueError(f"{path} 字段不符 {sorted(expected.keys() ^ actual.keys())}")
        if isinstance(expected, list) and len(expected) == len(actual):
            for index, (a, b) in enumerate(zip(expected, actual, strict=True)):
                _same(a, b, f"{path}[{index}]")
            return
        if expected == actual:
            return
    raise ValueError(f"{path} 不一致，预期 {expected!r:.80}，得到 {actual!r:.80}")


def _extract(report, pin, amp):
    rows = [r for r in report["candidates"] if (r["pin"], r["amp"]) == (pin, amp)]
    if len(rows) != 1:
        raise ValueError(f"{pin} + {amp} 要求唯一候选，实际 {len(rows)} 行")
    return dict(
        row=rows[0], request=report["request"], catalog_version=report["catalog_version"],
        counts=report["counts"], clarify=report["clarify"],
        pin_match=report["pins"][pin], amp_match=report["amps"][amp],
        evidence={key: report["evidence"][key] for key in (pin, amp)},
    )


def _fixed(row):
    # inputs 里的 null 代表自动决策，外接 0 F 则为明确不装。
    selected = design_tia(row["inputs"], alternatives=False)
    _same(summarize(selected), row["result"], "候选.result")
    if selected.feedback is None:
        raise ValueError("未取得可复核的反馈解，核查 Cin、A0、GBW 和反馈支路")
    data = selected.inputs.model_dump(mode="json")
    data["rf_ohm"] = selected.dc.rf_ohm
    data["feedback"]["external_f"] = selected.feedback.external_f
    fixed = design_tia(data, alternatives=False)
    _same(row["result"], summarize(fixed), "冻结.result")
    validate(fixed)
    return fixed


def _vary(fixed, changes):
    data = fixed.inputs.model_dump(mode="json")
    data["source"] += "，保留原选型证据，另作固定阻容敏感性试算"
    if "rf_ohm" in changes:
        data["rf_ohm"] = changes["rf_ohm"]
    if "parasitic_f" in changes:
        data["feedback"]["parasitic_f"] = changes["parasitic_f"]
    if "reading_offset_a_per_w" in changes:
        data["source"] += "，响应度读数同向偏移，非器件公差"
        data["responsivity_a_per_w"] += changes["reading_offset_a_per_w"]
    result = design_tia(data, alternatives=False)
    validate(result)
    return result


def freeze_candidate(
    request: FrontendRequest | dict, catalog: Catalog, pin: str, amp: str, *,
    report: dict | None = None, conditional: bool = False, changes: dict | None = None,
) -> dict:
    """按请求与订货号重选，可核对既有 select_frontend 报告。blocked 非空时无可用输入。"""
    if type(conditional) is not bool:
        raise ValueError("conditional 必须为布尔值")
    changes = Changes.model_validate({} if changes is None else changes).model_dump(exclude_none=True)
    source = _extract(select_frontend(request, catalog), pin, amp)
    if report is not None:
        try:
            _same(source, _extract(report, pin, amp), "阶段3")
        except (KeyError, TypeError) as exc:
            raise ValueError(f"阶段 3 报告结构不完整 {exc}") from exc
    row = source.pop("row")
    q = source["request"]
    blocked = []
    snapshot = row | source | dict(
        evidence_status=row["evidence"], conditional=conditional, changes=changes,
        diagnostic=True, blocked=blocked, variant_status=row["status"], fixed_inputs=None,
        theory=None,
    )
    if not row["inputs"] or not row["model_ok"] or source["clarify"]:
        blocked.extend([row["stage"], *source["clarify"].values(), *row["reject"], *row["gaps"]])
    if (row["status"] != "PASS" or changes) and not (conditional and q["conditional"]):
        blocked.append("选型请求和仿真均须显式启用条件试算")
    if q["node"] != "anode" or q["other_v"] != q["supply_v"]:
        blocked.append("当前网表仅支持阳极接求和节点、阴极接正电源")
    if blocked:
        return snapshot
    try:
        fixed = _fixed(row)
        if changes:
            fixed = _vary(fixed, changes)
    except ValueError as exc:
        blocked.append(str(exc))
        return snapshot
    if fixed.verdict == "FAIL" or fixed.dc.worst_target_margin_v < 0:
        snapshot["variant_status"] = "FAIL"
    snapshot.update(fixed_inputs=fixed.inputs.model_dump(mode="json"),
                    theory=fixed.model_dump(mode="json"))
    return snapshot


def verify_candidate(snapshot: dict, catalog: Catalog) -> dict:
    """与当前库及重新执行的选型、冻结和变体结果逐字段比对，返回独立副本。"""
    try:
        _same(catalog.version, snapshot["catalog_version"], "catalog_version")
        fresh = freeze_candidate(snapshot["request"], catalog, snapshot["pin"], snapshot["amp"],
                                 conditional=snapshot["conditional"], changes=snapshot["changes"])
    except (KeyError, TypeError) as exc:
        raise ValueError(f"快照结构不完整 {exc}") from exc
    _same(fresh, snapshot, "快照")
    return fresh
