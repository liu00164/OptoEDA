# TIA 接口与计算边界

## 直流设计

传入 DCDesignInput 调用 design_dc。功率用 PowerRange 指定单位，其余字段以名称中的 SI 单位填写。source 要说明工作条件和来源。direction 为 in 时光增强使输出下降，out 时上升。target 为 baseline、span 或 absolute，后者要求明确 absolute_limit 为 min（下界）或 max（上界）。功率端点对应的 v_min_v 和 v_max_v 按光功率排序。delta_min_v、delta_max_v 和 span_v 是正的变化量大小。

nominal 和 worst 分别返回电阻上下界、可行性和标称候选。自动选择依据标称条件，有上限时取区间内最大标准值，只有下限时取最小合规标准值。指定 rf_ohm 可检查固定方案。若约束冲突，保留可计算的诊断点，不能将候选当作已经通过。worst 是已给误差的独立角点包络，missing 标明缺失条件。未提供并联电阻表示选择开路近似。暗电流与局部斜率必须对应同一工作点。详见 [F-06 至 F-07](formulas.md)。
