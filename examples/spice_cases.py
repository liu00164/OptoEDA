"""阶段 4 复用阶段 3 请求。变体在选型后冻结外接补偿，不允许自动重选。"""

from optoeda.devices import load_catalog
from optoeda.simulation.binding import freeze_candidate

if __package__:
    from .frontend import MAIN_AMP, MAIN_PIN, ROOT, example, scenarios
else:
    from frontend import MAIN_AMP, MAIN_PIN, ROOT, example, scenarios


def cases(case: str, catalog=None):
    """按显式订货号绑定，返回安全的目录名和可独立核对的快照。"""
    if catalog is None:
        catalog = load_catalog(ROOT / "data")
    opa365 = "OPA365AIDBVR"
    if case == "S4":
        requests = scenarios()
        for name, pin, amp in (
            ("A_auto_300K", MAIN_PIN, opa365), ("B_auto_300K", "S5971", opa365),
            ("C_strict", MAIN_PIN, MAIN_AMP), ("C_clarify", MAIN_PIN, MAIN_AMP),
        ):
            q = requests[name]
            yield "S4_" + name, freeze_candidate(q, catalog, pin, amp, conditional=q.conditional)
        return
    if case in ("S1", "S2"):
        nm, pin = 1550, MAIN_PIN
        amp, parasitic = (opa365, .2e-12) if case == "S1" else (MAIN_AMP, .125e-12)
        trials = {"base": {}, "parasitic": {"parasitic_f": parasitic}}
    elif case == "S3":
        nm, pin, amp = 850, "S5971", opa365
        # 与 frontend.optical_limits 一致。330 kΩ 取实际自动值，300 kΩ 为独立复算。
        trials = {
            "330": {}, "300": {"rf_ohm": 300e3},
            "330_high": {"reading_offset_a_per_w": .02},
            "300_high": {"rf_ohm": 300e3, "reading_offset_a_per_w": .02},
        }
    else:
        raise ValueError(f"未知阶段 3 对照组 {case}")
    q = example(nm, temperature_k=298.15, conditional=True, pins=(pin,), amps=(amp,))
    for label, changes in trials.items():
        snapshot = freeze_candidate(q, catalog, pin, amp, conditional=True, changes=changes)
        if case == "S3" and snapshot["result"] and snapshot["result"]["rf_ohm"] != 330e3:
            raise ValueError("S3 自动阻值已改变，须重新审查 330 kΩ 与 300 kΩ 的对照条件")
        yield f"{case}_{label}", snapshot
