"""只在临时目录创建真实的离线 Session。"""

import json

import pytest

from optoeda.agent import record
from optoeda.agent.session import Session, Turn
from optoeda.eda import project
from optoeda.report.archive import preview, review

POWER = dict(power=dict(minimum=0, maximum=8, unit="µW"), responsivity_a_per_w=.82)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for mod in record, project:
        monkeypatch.setattr(mod, "OUTPUTS", tmp_path.resolve() / "独立 证据")
    monkeypatch.setattr(record, "_source", lambda: "archive/unknown")


def calculate(session, patch, action="photocurrent"):
    session.begin(Turn(text="仅本机核算 光电"))
    session.step(dict(action=action, patch=patch, purpose="测试"))
    session.finish("已记录")


def test_scoped():
    session = Session(dict(host="offline"))
    calculate(session, POWER)
    run = session.record.root.name
    assert preview(session)["sealed"] is False
    with pytest.raises(FileNotFoundError):
        review(run)
    calculate(session, {"power": {"maximum": 12}})
    session.record.close("finished")
    with pytest.raises(ValueError):
        preview(session)
    before, after = review(run, 1), review(run)
    assert before["revisions"] == [1, 2] == after["revisions"]
    assert before["fingerprint"] != after["fingerprint"]
    assert before["seal_sha256"] == after["seal_sha256"]
    for doc, index, current in [(before, 2, 6.56), (after, 5, 9.84)]:
        item, = doc["tools"]
        assert item["index"] == index and item["result"]["current_a"] == pytest.approx([0, current*1e-6])
        assert not doc["qualified"] and not doc["wave"] and doc["bom"] is None
        assert doc["turns"][0]["receipts"][0]["ref"] == f"{run}#{index}"
        assert "model_text" not in doc["turns"][0]
    for invalid in (-1, 0, 3, True, "2"):
        with pytest.raises(ValueError):
            review(run, invalid)


@pytest.mark.parametrize("target", ["manifest.json", "events.jsonl", "result.json", "detail-2.json"])
def test_damage(target):
    session = Session(dict(host="offline"))
    calculate(session, {"preset": "synthetic_b"}, "tia")
    session.record.close("finished")
    root = session.record.root
    assert review(root.name)["tools"][0]["detail"]["checks"]
    path = root / target
    lines = path.read_text(encoding="utf8").splitlines()
    lines[0] = json.dumps(json.loads(lines[0]) | dict(count=-1))
    path.write_text("\n".join(lines), encoding="utf8")
    with pytest.raises(ValueError):
        review(root.name)


def test_cross_run():
    first, second = Session(dict(host="offline")), Session(dict(host="offline"))
    for s in first, second:
        calculate(s, POWER)
        s.record.close("finished")
    for name in ["events.jsonl", "result.json"]:
        (first.record.root / name).write_bytes((second.record.root / name).read_bytes())
    with pytest.raises(ValueError):
        review(first.record.root.name)


@pytest.mark.parametrize("action,patch,state", [
    ("photocurrent", {}, "clarify"), ("photocurrent", {"power": {"minimum": -1}}, "blocked"),
    ("tia", {"preset": "synthetic_b", "rf_ohm": 470000}, "ok"),
])
def test_no_silent_completion(action, patch, state):
    session = Session(dict(host="offline"))
    calculate(session, patch, action)
    session.record.close("diagnostic")
    doc = review(session.record.root.name)
    tool, = doc["tools"]
    assert tool["result"]["status"] == state
    assert doc["qualified"] is False
    if state == "ok":
        assert tool["result"]["failed"]
    elif state == "blocked":
        assert tool["denied"]
    else:
        assert tool["result"]["missing"]
