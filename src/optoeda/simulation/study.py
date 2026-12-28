"""单个快照的真实求解、依赖隔离和软件误差预算。"""

from functools import partial

from optoeda.core.tia import design_tia

from . import measure
from .netlist import CALIBRATION, deck, validate
from .runner import dump, execute


def calibrate(root, tool):
    path = root / "calibration"
    return execute(path, tool, CALIBRATION, 26.85, partial(measure.noise, path))


def _compare(data, r, macro):
    checks, engineering = {}, {}
    if all(k in data for k in ("zero", "low", "high")):
        zero, low, high = [data[k]["out_v"] for k in ("zero", "low", "high")]
        delta = high-zero
        margin = r.inputs.target_v-abs(delta)
        engineering.update(delta_low_v=low-zero, delta_max_v=delta, span_v=high-low,
                           margin_v=margin, output_met=margin >= 0,
                           theory_delta_max_v=-r.dc.delta_max_v, delta_error_v=delta+r.dc.delta_max_v)
        checks["polarity"] = high < low < zero
        if not macro:
            checks["dc"] = max(abs(data[k]["error_v"]) for k in ("zero", "low", "high")) <= .001
    if "ac" in data and "ac_coarse" in data:
        a, b = data["ac"], data["ac_coarse"]
        drift = abs(a["bandwidth_hz"]/b["bandwidth_hz"]-1)
        resolved = (drift < .001 and abs(a["peaking_db"]-b["peaking_db"]) < .01
                    and len(a["crossings"]) == len(b["crossings"]))
        checks["frequency_grid"] = resolved
        engineering.update(grid_relative=drift,
                           bandwidth_hz=a["bandwidth_hz"] if resolved else None,
                           bandwidth_met=a["bandwidth_met"] if resolved else None,
                           peaking_met=(bool(a["peaking_db"] <= r.inputs.peaking_db)
                                        if resolved and r.inputs.peaking_db is not None else None))
        if not macro:
            checks["ac"] = max(abs(a["bandwidth_relative"]), abs(a["gain_relative"]),
                               a["max_complex_relative"]) <= .01
    if "tran" in data and "tran_coarse" in data:
        tr, coarse = data["tran"], data["tran_coarse"]
        errors = [tr["initial_error_v"], coarse["initial_error_v"]]
        for side in ("fall", "rise"):
            a, b = tr[side], coarse[side]
            errors.extend([a["steady_error_v"], b["steady_error_v"]])
            checks[side+"_grid"] = bool(abs(a["duration_s"]-b["duration_s"]) <= 2e-9
                                        and abs(a["overshoot_v"]-b["overshoot_v"]) <= .001)
        checks["steady"] = max(errors) <= .001
        if "zero" in data:
            zero = data["zero"]["out_v"]
            peak = max(abs(tr[k]-zero) for k in ("min_v", "max_v"))
            engineering.update(transient_peak_v=peak, transient_margin_v=r.inputs.target_v-peak,
                               transient_exceeds=peak > r.inputs.target_v)
    for name in ("noise_low", "noise_high"):
        if name in data and name+"_coarse" in data:
            a, b = data[name], data[name+"_coarse"]
            checks[name+"_grid"] = bool(abs(a["rms_v"]/b["rms_v"]-1) < .001)
            if not macro:
                checks[name] = bool(abs(a["noise_relative"]) <= .02)
    return checks, engineering


def simulate(folder, tool, snapshot, *, calibrated, library=None, catalog=None):
    """区分阶段 2 合成输入与按当前器件库重放的阶段 3 快照。"""
    if snapshot.get("pin") or "catalog_version" in snapshot:
        from .binding import verify_candidate
        if catalog is None:
            raise ValueError("真实候选必须提供当前器件库")
        snapshot = verify_candidate(snapshot, catalog)
        if snapshot["blocked"]:
            raise ValueError(str(snapshot["blocked"]))
    else:
        from .netlist import freeze_design
        if freeze_design(snapshot["inputs"]) != snapshot:
            raise ValueError("合成输入与快照不符")
    r = design_tia(snapshot["fixed_inputs"], alternatives=False)
    validate(r)
    if r.model_dump(mode="json") != snapshot["theory"]:
        raise ValueError("固定解与快照不符")
    x = r.inputs
    macro = library is not None
    temp = x.noise.temperature_k - 273.15
    if macro and (library.part != snapshot["amp"] or temp != 25 or x.supply_v != (0, 5)):
        raise ValueError("厂商型号、温度或供电与预验证条件不符")
    folder.mkdir(parents=True, exist_ok=False)
    dump(folder/"design.json", snapshot)
    dump(folder/"model.json", dict(
        pin="PIN 等效，K=vdd，A=sum，光从 vdd 流入 sum，参考与阴极交流低阻",
        amp=library.metadata if macro else "F-09 单极点，理想输出，无电源电流及限幅模型",
        nodes={"ground": "0", "reference": "ref", "supply": "vdd", "inverting": "sum",
               "output": "out", "feedback": ["sum", "out"], "load": ["out", "0"]},
        package_pins=({k: v["pins"] for k, v in snapshot["evidence"].items()}
                      if snapshot.get("pin") else None),
        case_pin="2 Case 独立，未建模，屏蔽接法待复核" if snapshot.get("pin") == "S5971" else None,
        temp_c=temp, temp_k=x.noise.temperature_k, theory_parameters=r.model.model_dump(),
        stimulus=dict(ac_a=measure.AC_A, power_w=x.power.watts(), photo_a=[r.dc.i_min_a, r.dc.i_max_a]),
        feedback=x.feedback.model_dump(), capacitance=x.capacitance.model_dump(),
        nominal_pole_hz=x.opamp.gbw_hz/x.opamp.a0 if not macro else None,
        source_limits={"pin_shunt": "独立微分支路" if x.shunt_ohm else "未知，按开路近似",
                       "dc_bias": "由模型决定" if macro else
                       "偏流和失调未给方向时在线性诊断中忽略",
                       "supply": "Vdd 给 PIN 和宏模型供电，理想缓冲器不从 Vdd 取电"},
        approximations=r.dc.assumptions,
        noise="光、暗散粒及参考和偏置白谱用独立热噪声转换。"
              + ("运放内部及负载噪声按宏模型，不作同源比较。" if macro else
                 "仅含已知白谱，Rpole 无噪声，1/f 差额单独理论补充。")))
    runs, data = {}, {}

    def run(name, kind, evaluator, **options):
        path = folder / name
        record = execute(path, tool, deck(r, kind, library=library, **options),
                         temp, evaluator, library=library)
        runs[name] = record["status"]
        if "metrics" in record:
            data[name] = record["metrics"]
        else:
            runs[name] += " " + record["error"]

    for j, name in enumerate(("zero", "low", "high")):
        run(name, "op", partial(measure.op, folder/name, r=r, point=j), dark=j == 0, high=j == 2)
    for name in ("low", "high"):
        if name in data:
            run("tf_"+name, "tf", measure.dc_gain, high=name == "high")
        else:
            runs["tf_"+name] = "BLOCKED 工作点"
    for fine, suffix in ((False, "_coarse"), (True, "")):
        name = "ac"+suffix
        if "tf_low" in data:
            run(name, "ac", partial(measure.ac, folder/name, r=r, z0=data["tf_low"]["zt_ohm"],
                                    fine=fine), fine=fine)
        else:
            runs[name] = "BLOCKED 低端 .tf"
        name = "tran"+suffix
        if "low" in data and "high" in data:
            run(name, "tran", partial(measure.transient, folder/name, r=r,
                                      low=data["low"]["out_v"], high=data["high"]["out_v"],
                                      fine=fine), fine=fine)
        else:
            runs[name] = "BLOCKED 两端工作点"
        for point in ("low", "high"):
            name = "noise_"+point+suffix
            if point not in data or not calibrated:
                runs[name] = "BLOCKED 工作点或独立噪声标定"
                continue
            gain = data.get("tf_"+point, {}).get("zt_ohm")
            run(name, "noise", partial(measure.noise, folder/name, r=r, high=point == "high",
                                       fine=fine, gain=gain, macro=macro),
                high=point == "high", fine=fine)
    checks, engineering = _compare(data, r, macro)
    ok = all(s == "OK" for s in runs.values()) and all(checks.values())
    summary = dict(status="OK" if ok else "PARTIAL", source_status=snapshot["status"],
                   design_status=snapshot.get("variant_status", snapshot["status"]),
                   model="TI" if macro else "equivalent", runs=runs, software=checks,
                   metrics=data, engineering=engineering, qualified=False)
    dump(folder/"summary.json", summary)
    return summary
