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

## 噪声与性能

analyze_noise 在指定工作点计算单边谱、有限频带 ENBW 和逐源 RMS。对数网格分段后各段再分四份，以 Simpson 法积分，并在弱阻尼极点附近加密。integration_error_v 是粗细网格总 RMS 的差值绝对值，不是严格误差上界。各源收敛检查超出相对 1e-6 时标为部分估算。input_rms_a 先逐频折回再积分，dc_equivalent_rms_a 用总输出 RMS 除以直流跨阻。

参考源密度不含独立偏置电阻。2π fH Rb Cdiff 不超过 0.01 是当前实现的保守筛查，仅检查差模电容耦合。纯白噪声拐点明确填 0。无穷并联电阻对应开路模型，不能用零欧或浮点无穷表示。已知贡献不足时仍输出已知谱并列出 missing。analyze_performance 以 [F-13](formulas.md) 的光散粒系数重算两个端点和检测门限。饱和后的线性外推、未收敛或缺参结果不能用于确认 SNR。

## 统一入口与运放选型

调用 optoeda.core.tia.design_tia(request) 即可。传入 TIADesignInput 或可序列化的 JSON 对象。可用 TIADesignInput.model_json_schema() 生成调用工具的输入规范，用 TIADesignResult.model_validate_json() 重新校验历史结果。字典数组和 Python 元组均支持，不接受把数值写成字符串。没有足够信息反求正电阻时可显式传入 rf_ohm 做诊断。

checks 每行包含目标、实际、单位、余量、依据、原因和建议。gbw、cin、ac_drive 为近似或保守预算，越界发 WARNING；drive 单独检查直流电流硬约束。bias、offset、en、in 的 target 是允许上限，slew、drive 等为所需下限，足以反查候选参数需求。噪声分配固定其他贡献，其他源已超预算时直接报告负剩余方差。输出判据的优先次序为 FAIL、INSUFFICIENT_DATA、WARNING、PASS。warnings 另列适用条件和无有限 GM 等说明。无效输入抛出 ValueError（包括 Pydantic ValidationError），不构造假解。

遇到不满足或初筛告警时，alternatives 列出能完成复算的局部方案。固定元件可解除，其他选项尝试减小 Rf、减小一项输入电容、增加 GBW 或降低运放输入噪声，并重新选择补偿。每项保留完整假设与增益、带宽、峰化、PM、输出噪声、SNR、动态范围和失败项。只有 PASS 表示在给定条件下符合全部判据。局部搜索失败不证明任何器件组合都不可行。传 alternatives=False 可关闭附加搜索。
