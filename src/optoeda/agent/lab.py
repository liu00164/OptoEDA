"""会话层授权后才可调用的工具适配层。请求中没有命令、路径、模板或会话标识。"""

import io
import json
import re
import tempfile
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path

from examples import spice
from examples.tia_design import case_b
from optoeda.eda import project, workflow
from optoeda.eda.check import read_json
from optoeda.eda.design import ROOT

from . import lab_evidence as proof
from .lab_evidence import EvidenceError, require

LIVE = {"simulate", "create", "fault"}
SAMPLES = {"check_good": "tia_good.json", "check_fault": "tia_fault.json"}
ACTIONS = LIVE | SAMPLES.keys() | {"history"}
_GOOD = "normal/TIA-S0/TIA-S0.eprj3"


def _base(root):
    path = project.safe(root)
    require(path.parent == project.OUTPUTS and path.is_dir()
            and re.fullmatch(r"agent-[A-Za-z0-9_-]+", path.name), "仅接受本轮 Agent 目录")
    return path


def _raise(exc):
    raise exc


def _digest(folder):
    """覆盖整次工具调用，含目录名、原始波形及本地工程。拒绝 hardlink 和 reparse point。"""
    entries = {}
    for path, dirs, files in project.safe(folder).walk(on_error=_raise):
        for name in dirs:
            project.safe(path / name)
        for name in files:
            item = project.safe(path / name)
            require(item.is_file() and item.stat().st_nlink == 1, "证据文件不独立")
            entries[item.relative_to(folder).as_posix()] = sha256(item.read_bytes()).hexdigest()
    return sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def verify(action: str, root: Path, result: dict):
    """重算成功动作的归属、回执和文件摘要，不调用外部工具。摘要不提供防恶意重签能力。"""
    root = _base(root)
    require(action in ACTIONS and isinstance(result, dict) and result.get("status") == "ok",
            "缺少成功的前置工具记录")
    name = result.get("evidence")
    require(isinstance(name, str) and (name == action if action in LIVE else
            re.fullmatch(action + r"-[a-z0-9_]+", name)), "证据引用越界或不属于该动作")
    folder = root / name
    digest = _digest(folder)
    require(digest == result.get("artifact_sha256"), "证据文件缺失或已变化")
    receipt = read_json(project.safe(folder / "receipt.json"))
    require(receipt["owner"] == root.name and receipt["action"] == action and
            receipt["result"] | {"artifact_sha256": digest} == result, "回执不属于本轮或摘要已变更")


def _simulate(folder, tia):
    design = proof.load_design("S0")
    require(isinstance(tia, dict) and tia.get("status") == "ok", "须先复算同设计 TIA")
    metrics = tia["metrics"]
    conditions = case_b().model_dump(mode="json", exclude={"opamp", "tolerance", "capacitance"})
    conditions["other_v"] = design.supply_v[1]
    require(tia["conditions"] == conditions and metrics["core_verdict"] == design.status
            and tia["current_a"] == list(design.photo_a) and tia["power_w"] == list(design.power_w)
            and (metrics["rf_ohm"], metrics["external_f"], metrics["parasitic_f"]) ==
            (design.rf_ohm, design.cf_f, design.parasitic_f), "理论摘要与 S0 固定解不一致")
    options = spice.options(["--case", "S0", "--model", "equivalent", "--output", str(folder)])
    run, code = spice.run(options)
    require(project.safe(run).parent == folder and re.fullmatch(r"spice-[a-z0-9_-]+", run.name),
            "求解器返回非本轮目录")
    ref = run.relative_to(folder.parent).as_posix()
    if code:
        return dict(status="failed", run=ref, exit_code=code,
                    reason="等效仿真未完成，请查 manifest.json 的 errors 和单次 run.json")
    _digest(run)
    return dict(status="ok", exit_code=code, run=ref, **proof.simulation(run))


def _blank():
    # 两个只读来源。指定来源异常时不尝试从历史工程中猜测空白。
    source = project.OUTPUTS / "rc-xbszx8qj/OptoEDA-Stage0-RC/OptoEDA-Stage0-RC.eprj3"
    if not (project.OUTPUTS / "rc-xbszx8qj").exists():
        source = project.OUTPUTS / "blank/blank.eprj3"
    project.tree(source)
    project.identity(source, blank=True)
    return source


def _sample(folder, action):
    fixtures = ROOT / "tests/fixtures"
    net, back = fixtures / SAMPLES[action], fixtures / "tia_readback.json"
    for path in (net, back):
        require(path.resolve(strict=True) == path and path.stat().st_nlink == 1, "样本路径异常")
    code = workflow.execute(folder, "check", "S0", netlist=net, readback=back)
    broken = action == "check_fault"
    require(code == int(broken), "样本网表普通检查结果异常")
    return dict(status="ok", exit_code=code, source=net.relative_to(ROOT).as_posix(),
                template=read_json(folder / "expected.json")["version"],
                warning="仅核查脱敏样本，未启动 EDA 或执行 DRC", **proof.connection(folder, broken))


def _ordinary_checks(folder, run):
    codes = []
    for state in ("normal", "fault", "recheck"):
        source = folder / state
        target = folder / ("check_" + state)
        target.mkdir()
        code = workflow.execute(target, "check", "S0", run=run, netlist=source / "netlist.json",
                                readback=source / "readback.json")
        proof.connection(target, state == "fault")
        codes.append(code)
    require(codes == [0, 1, 0], "普通检查未复现唯一断脚及恢复")
    return codes


def _fault_source(page):
    """故障对照要求一张电气连接已核对的演示图，不能据此推断生产资格。"""
    return (page["drc"] is True and page["netlist_ok"] is True and page["texts_ok"] is True
            and page["differences"] == 0 and page["pins"] == 15 and page["format"]["error"] == 0)


def _eda(folder, action, prior):
    root = folder.parent
    sim = prior.get("simulate")
    verify("simulate", root, sim)
    # 只用已核对的 spice.run 返回目录，复用阶段 5 --run 的 Python 参数。
    require(re.fullmatch(r"simulate/spice-[a-z0-9_-]+", sim["run"]), "仿真目录引用无效")
    run = project.safe(root / sim["run"])
    require(proof.simulation(run)["snapshot_sha256"] == sim["snapshot_sha256"],
            "仿真固定解与请求不一致")
    if action == "create":
        source = _blank()
    else:
        verify("create", root, prior.get("create"))
        require(prior["create"]["snapshot_sha256"] == sim["snapshot_sha256"]
                and prior["create"]["fault_source_ok"] is True and _fault_source(prior["create"]),
                "独立断脚要求同轮连通性验证合格的 S0 演示图")
        source = root / "create" / _GOOD
    before = project.tree(source)
    try:
        code = workflow.execute(folder, action, "S0", run=run, project=source)
    finally:
        require(project.tree(source) == before, "只读来源发生变化，停止并人工排查")
    verify("simulate", root, sim)
    if code:
        return dict(status="failed", exit_code=code, reason="检查未通过，保留工程与差异，请查 normal/summary.json")
    _digest(folder)
    data = proof.eda(folder, run, action)
    if action == "create":
        data["fault_source_ok"] = _fault_source(data)
    else:
        # F5 在良品的完整副本操作及重开复查，另复核初始良品全部文件未变。
        verify("create", root, prior["create"])
        data["ordinary_exit_codes"] = _ordinary_checks(folder, run)
        data["original_unchanged"] = True
    return dict(status="ok", exit_code=code, run=sim["run"], **data)


def _dispatch(folder, action, prior):
    if action == "simulate":
        return _simulate(folder, prior.get("tia"))
    if action in ("create", "fault"):
        return _eda(folder, action, prior)
    if action == "history":
        return dict(status="ok", exit_code=0, **proof.history())
    return _sample(folder, action)


def _error(exc):
    # 不把 CLI 原文、异常文件名、会话标识或原始设备字段转交模型。
    if isinstance(exc, EvidenceError):
        return str(exc)
    if isinstance(exc, TimeoutError):
        return "超时，执行状态待核。检查 cli.jsonl 及客户端状态，禁止在原副本重试"
    if isinstance(exc, FileNotFoundError):
        return "缺少工具、必需证据或已关闭的空白工程，核对环境与资料"
    if isinstance(exc, RuntimeError):
        return "工具业务失败，请检查 doctor、HALF_OFFLINE、会话和 cli.jsonl"
    return "路径、输入或工具证据无效，停止并检查本轮原始文件"


def execute(action: str, root: Path, prior: dict[str, dict]) -> dict:
    """执行单个登记动作。实机目录独占保留，即使中断也不允许在同一轮重发。"""
    if not isinstance(action, str) or action not in ACTIONS:
        return dict(status="blocked", exit_code=2, reason="未登记的实验动作")
    try:
        root = _base(root)
        if action in LIVE:
            folder = root / action
            folder.mkdir()
        else:
            folder = Path(tempfile.mkdtemp(dir=root, prefix=action + "-"))
    except (OSError, ValueError, RuntimeError):
        return dict(status="blocked", exit_code=2, reason="目录无效或该动作已经执行，禁止重发")
    try:
        with redirect_stdout(io.StringIO()):
            data = _dispatch(folder, action, prior)
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError, IndexError) as exc:
        data = dict(status="failed", exit_code=2, reason=_error(exc), error=type(exc).__name__)
    result = dict(**data, qualified=False, evidence=folder.name)
    if data["status"] != "ok":
        workflow.save(folder / "error.json", result)
        return result
    workflow.save(folder / "receipt.json", dict(owner=root.name, action=action, result=result))
    return result | {"artifact_sha256": _digest(folder)}
