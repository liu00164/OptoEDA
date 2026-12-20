# TIA 接口与计算边界

## 直流设计

传入 DCDesignInput 调用 design_dc。功率用 PowerRange 指定单位，其余字段以名称中的 SI 单位填写。source 要说明工作条件和来源。direction 为 in 时光增强使输出下降，out 时上升。target 为 baseline、span 或 absolute，后者要求明确 absolute_limit 为 min（下界）或 max（上界）。功率端点对应的 v_min_v 和 v_max_v 按光功率排序。delta_min_v、delta_max_v 和 span_v 是正的变化量大小。

nominal 和 worst 分别返回电阻上下界、可行性和标称候选。自动选择依据标称条件，有上限时取区间内最大标准值，只有下限时取最小合规标准值。指定 rf_ohm 可检查固定方案。若约束冲突，保留可计算的诊断点，不能将候选当作已经通过。worst 是已给误差的独立角点包络，missing 标明缺失条件。未提供并联电阻表示选择开路近似。暗电流与局部斜率必须对应同一工作点。详见 [F-06 至 F-07](formulas.md)。

## 电容与带宽初选

InputCapacitance 接受 total_f 或完整分量。若运放手册仅给合计，可指定 opamp_total_f 替代 cdiff_f 和 ccm_f。通过 ac_ground 明确同相端和探测器另一电极的交流条件。每一项额外输入电容都会下移噪声增益零点，通常使可用带宽和相位裕度下降，并提高电压噪声的高频贡献。反馈寄生单独填在 FeedbackNetwork.parasitic_f 中。

estimate 只给出 [F-10](formulas.md) 的初筛数值。Cin 为零时仍可分析精确传递函数。10% 是提示 Cf 不再远小于 Cin 的经验阈值，不是器件规范。

## 反馈候选与稳定性

构造 SmallSignal 后用 transfer 查询具体频点的复数相量，analyze_frequency 返回可序列化的频响与极点。单极点时用频率平方的二次方程在整个正频域求根。指定 extra_poles_hz 时构造完整特征多项式，对幅值平方或环路虚部的正根定位，并在有变号区间用 Brent 法细化。曲线横轴从最小到最大特征频率分别外扩两个十倍频程，附加全部峰值与交点。相位按因子连续累积。极点靠近虚轴会告警，到达数值临界时拒绝报告有限峰值。附加极点用于模型敏感性测试，不能代表任意运放的实测开环特性。

select_feedback 会替换模型中的 cf_f，分别检查解析值、给定外接候选加寄生，以及仅靠反馈寄生的情况。未固定 external_f 时优先选可行集合中最接近解析值者，若无解则返回诊断工作点。effective_range_f 只表示离散合格样点的最小和最大值。即使模型下 PM 合格，也须核实有效电容的可控性和实际负载。
