"""F5 编排与退出状态的隔离测试。所有工程和导出响应都是临时协议样本。"""

import json
from unittest.mock import Mock

import pytest

from examples.eda import tia
from examples.tia_design import case_b
from optoeda.eda import project, workflow as flow
from optoeda.eda.check import read_json
from optoeda.simulation.netlist import freeze_design


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    outputs = tmp_path.resolve() / "独立 测试"
    outputs.mkdir()
    for module in (project, flow):
        monkeypatch.setattr(module, "OUTPUTS", outputs)
    monkeypatch.setattr(flow, "Client", Mock(side_effect=AssertionError("禁止启动客户端")))
    return outputs


@pytest.mark.parametrize("case,reason", [
    ("S4_A_auto_300K", "温度"), ("S4_B_auto_300K", "温度"),
    ("S4_C_strict", "反偏"), ("S4_C_clarify", "target"),
    ("S3_330", "允许列表"), ("../../S0", "允许列表"),
])
def test_reject_before_client_creation(sandbox, case, reason):
    assert tia.main(["create", "unused.eprj3", "--case", case]) == 2
    root, = sandbox.iterdir()
    assert reason in read_json(root / "error.json")["reason"]
    assert not (root / "normal").exists()
    flow.Client.assert_not_called()


def test_changed_design_is_blocked_before_open(sandbox, tmp_path):
    run = tmp_path / "试算"
    base = run / "S0" / "equivalent"
    base.mkdir(parents=True)
    snap = freeze_design(case_b())
    snap["fixed_inputs"]["feedback"]["external_f"] = .6e-12
    flow.save(base / "design.json", snap)
    flow.save(run / "manifest.json", {})
    assert tia.main(["create", "unused.eprj3", "--run", str(run)]) == 2
    root, = sandbox.iterdir()
    assert "external_f" in read_json(root / "error.json")["reason"]
    assert not (root / "expected.json").exists()
    flow.Client.assert_not_called()


def test_cli_offline_exit_codes_preserve_prior_run(sandbox, tmp_path, capsys):
    assert tia.main(["expect"]) == 0
    first, = sandbox.iterdir()
    spec = read_json(first / "expected.json")
    assert spec["nets"]["SUM"] == ["C1.1", "D1.1", "R1.1", "U1.4"]
    path = tmp_path / "导出.json"
    flow.save(path, {"version": "2.0.0", "components": {}})
    assert tia.main(["check", str(path)]) == 1
    assert "缺少器件" in capsys.readouterr().out
    path.write_bytes(b"")
    assert tia.main(["check", str(path)]) == 2
    assert len(list(sandbox.iterdir())) == 3
    assert read_json(first / "expected.json") == spec
    assert len(list(sandbox.glob("*/error.json"))) == 1
    flow.Client.assert_not_called()


@pytest.mark.parametrize("data", [None, [], {}])
def test_explicit_readback_may_not_silently_disappear(sandbox, tmp_path, data):
    net, rows = tmp_path / "net.json", tmp_path / "readback.json"
    flow.save(net, {"version": "2.0.0", "components": {}})
    flow.save(rows, data)
    assert tia.main(["check", str(net), "--readback", str(rows)]) == 2
    root, = sandbox.iterdir()
    assert not (root / "check.json").exists()
    flow.Client.assert_not_called()


@pytest.mark.parametrize("ok,errors", [(True, 1), (False, 0)])
def test_format_gate_precedes_export(sandbox, ok, errors):
    client = Mock()
    invalid = {"ok": ok, "summary": {"error": errors}, "problems": ["SCHEMA_REQUIRED"]}
    client.call.return_value = invalid
    with pytest.raises(RuntimeError, match="SCHEMA_REQUIRED"):
        flow.export(client, sandbox / "test.eprj3", sandbox, {})
    client.run.assert_not_called()
    assert read_json(sandbox / "format.json") == invalid


@pytest.mark.parametrize("action", ["place", "edit", "restore", "fault"])
def test_persistence_flag_cannot_replace_disk_change(sandbox, monkeypatch, action):
    client = Mock()
    client.run.return_value = {"persisted": True, "ok": True}
    monkeypatch.setattr(flow, "identity", lambda *args: {})
    monkeypatch.setattr(flow, "tree", lambda path: {"sch/Schematic1/P1.esch2": "same"})
    with pytest.raises(RuntimeError, match="磁盘页未变"):
        flow._write(client, sandbox / "test.eprj3", sandbox, {}, action)
    client.run.assert_called_once()
    assert not (sandbox / "files.json").exists()


@pytest.mark.parametrize("editor,netlist", [
    ("220kΩ", "220000Ω"), ("220000Ω", "220kΩ"), ("220kΩ", "220kΩ"),
])
def test_stale_equivalent_spelling_does_not_prove_edit(sandbox, editor, netlist):
    flow.save(sandbox / "readback.json", [{"props": {"Designator": "R1", "Value": editor}}])
    flow.save(sandbox / "normalized.json", {"R1": {"props": {"Value": netlist}}})
    with pytest.raises(RuntimeError, match=r"R1\.Value.*220000Ω"):
        flow.ensure_values(sandbox, {"R1": "220000Ω"})


@pytest.mark.parametrize("nets,drc,issues", [
    (False, True, []), (True, False, []), (True, True, ["SHOWDANDLING"]),
    (True, False, ["ATTRMATCHCODE"]),
])
def test_fault_requires_clean_original(sandbox, monkeypatch, nets, drc, issues):
    client = Mock()
    monkeypatch.setattr(flow, "Client", Mock(return_value=client))
    monkeypatch.setattr(flow, "clone", Mock(return_value=sandbox / "good.eprj3"))
    monkeypatch.setattr(flow, "ensure_values", Mock())
    monkeypatch.setattr(flow, "export", Mock(return_value=(
        {"ok": nets}, {"drc": drc, "issues": issues})))
    monkeypatch.setattr(flow, "_exercise", Mock())
    assert tia.main(["fault", "unused.eprj3"]) == 1
    flow._exercise.assert_not_called()
    client.run.assert_not_called()


@pytest.mark.parametrize("issues,severities,reason", [
    (["SHOWDANDLING"], ["warn"], "等值改写"),
    (["ATTRMATCHCODE", "SHOWDANDLING"], ["warn", "warn"], "等值改写"),
    (["ATTRMATCHCODE"], ["error"], "等值改写"),
    (["ATTRMATCHCODE"], ["fatalError"], "等值改写"),
    (["ATTRMATCHCODE"], ["warn"], "恢复验证"),
    ([], [], "恢复验证"),
])
def test_only_edit_can_have_code_warning(sandbox, monkeypatch, issues, severities, reason):
    copy = sandbox / "edit.eprj3"
    monkeypatch.setattr(flow, "clone", Mock(return_value=copy))
    monkeypatch.setattr(flow, "_write", Mock())
    monkeypatch.setattr(flow, "ensure_values", Mock())
    edited = {"ok": True}, {"drc": not issues, "issues": issues, "severities": severities}
    reset = {"ok": True}, {"drc": False, "issues": ["ATTRMATCHCODE"], "severities": ["warn"]}
    monkeypatch.setattr(flow, "export", Mock(side_effect=[edited, reset]))
    with pytest.raises(RuntimeError, match=reason):
        flow._exercise(Mock(), sandbox / "good.eprj3", sandbox, {}, edit=True)
    writes = [c.args[-1] for c in flow._write.call_args_list]
    assert writes == (["edit", "restore"] if reason == "恢复验证" else ["edit"])
    assert not (sandbox / "fault").exists()


def _response(*, rf="", cf="SUM"):
    # 最小测试协议只保留反馈支路，故障时单独断开 R1.1。DRC 特意返回通过。
    parts, readback = {}, []
    for ref, value, first in (("R1", "220kΩ", rf), ("C1", "0.5pF", cf)):
        props = {"Designator": ref, "Value": value}
        parts[ref] = {"props": props, "pinInfoMap": {
            "1": {"number": "1", "net": first}, "2": {"number": "2", "net": "OUT"}}}
        readback.append({"props": props.copy(), "pins": ["1", "2"]})
    return dict(ok=True, readback=readback, texts=["S0"], drc={"strict": True, "issues": []},
                netlist=json.dumps({"version": "2.0.0", "components": parts}),
                png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
                    "+A8AAQUBAScY42YAAAAASUVORK5CYII=")


@pytest.mark.parametrize("problem", [
    "timeout", "empty", "corrupt", "missing_readback", "null_readback", "bad_image", "extra_cut",
    "good_changed", "failed_recheck", "none",
])
def test_only_one_confirmed_break_counts_as_detection(sandbox, monkeypatch, problem):
    source = sandbox / "normal" / "good.eprj3"
    copy = sandbox / "fault" / "bad.eprj3"
    source.parent.mkdir()
    flow.save(source.parent / "readback.json", _response(rf="SUM")["readback"])
    spec = {"case": "S0", "version": "test", "texts": {"title": "S0"}, "parts": {
        "R1": {"props": {"Value": "220kΩ"}, "pins": {"1": "SUM", "2": "OUT"}},
        "C1": {"props": {"Value": "0.5pF"}, "pins": {"1": "SUM", "2": "OUT"}},
    }}
    response = _response()
    if problem == "empty":
        response["netlist"] = ""
    elif problem == "corrupt":
        response["netlist"] = "{"
    elif problem == "missing_readback":
        del response["readback"]
    elif problem == "null_readback":
        response["readback"] = None
    elif problem == "bad_image":
        response["png"] = ""
    elif problem == "extra_cut":
        response = _response(cf="")

    monkeypatch.setattr(flow, "clone", Mock(return_value=copy))
    monkeypatch.setattr(flow, "_write", Mock())
    final_hash = "changed" if problem == "good_changed" else "first"
    monkeypatch.setattr(flow, "tree", Mock(side_effect=["first", final_hash]))
    monkeypatch.setattr(flow, "identity", lambda path: {"pageId": "test"})
    client = Mock()
    client.call.return_value = {"ok": True, "summary": {"error": 0}}
    good = _response(rf="SUM")
    good["drc"]["strict"] = problem != "failed_recheck"
    client.run.side_effect = [TimeoutError("REQUEST_TIMEOUT") if problem == "timeout" else response,
                              good]
    if problem == "none":
        flow._exercise(client, source, sandbox, spec, edit=False)
    else:
        exception = {
            "timeout": TimeoutError, "extra_cut": RuntimeError, "good_changed": RuntimeError,
            "failed_recheck": RuntimeError,
        }.get(problem, ValueError)
        with pytest.raises(exception):
            flow._exercise(client, source, sandbox, spec, edit=False)
    flow._write.assert_called_once_with(client, copy, sandbox / "fault", spec, "fault")
    assert [call.args[0] for call in client.run.call_args_list] == [copy, source]
    assert read_json(sandbox / "recheck/check.json")["ok"]
    proof = sandbox / "fault-check.json"
    if problem in ("extra_cut", "good_changed", "failed_recheck", "none"):
        assert read_json(proof)["ok"] == (problem == "none")
    else:
        assert not proof.exists()
