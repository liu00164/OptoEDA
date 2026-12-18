# 公式与手算基准

以下推导用于设计评审和后续单元测试。示例参数来自项目需求，尚未绑定真实器件。本文没有给出软件运行、SPICE 仿真或实物测试的结果。

## F-01 光生电流

对固定波长、温度和偏压下线性工作的 PIN 光电二极管，令 $P$ 为落在有效面上的光功率（W），$I_{\mathrm{ph}}$ 为扣除暗电流后的光生电流大小（A）。由光谱响应度 $R_\lambda$（A/W）的定义得到

$$
R_\lambda=\frac{I_{\mathrm{ph}}}{P}
\quad\Longrightarrow\quad
I_{\mathrm{ph}}=R_\lambda P .
$$

比值定义要求 $P>0$。已知响应度后，线性模型在零光时给出零光生电流。宽谱输入须考虑光谱分布，探测器饱和时不能沿用该线性关系。定义见 [Hamamatsu 的 Radiant sensitivity 词条](https://www.hamamatsu.com/eu/en/support/glossary/r.html)。

## F-02 外量子效率与响应度

设 $\lambda$ 为真空波长（m），$h$ 为普朗克常量（J·s），$c$ 为真空光速（m/s），$q$ 为元电荷（C）。单个光子的能量为 $hc/\lambda$，每秒入射光子数为 $P\lambda/(hc)$。在无内部倍增的 PIN 模型中，外量子效率 $\eta$ 表示每个入射光子平均产生并收集的电子数，按比例输入，80% 记作 0.8。

$$
I_{\mathrm{ph}}=q\eta\frac{P\lambda}{hc}
\quad\Longrightarrow\quad
R_\lambda=\frac{\eta q\lambda}{hc},
\qquad
\eta=\frac{R_\lambda hc}{q\lambda}.
$$

对该模型应有 $\lambda>0$ 且 $0\leq\eta\leq1$。若结果超界，先核查单位、波长和增益模型。参见 [Hamamatsu 探测器选择指南，式 2](https://hub.hamamatsu.com/us/en/technical-notes/detector-selection/guide-to-detector-selection.html)。该资料采用 nm 和百分数，上式使用 m 和无量纲比例。

## F-03 跨阻放大器直流增益

设运放在线性负反馈区工作，忽略输入偏置电流、失调电压、暗电流及漏电。直流稳态下反馈电容开路，反相端电位近似等于同相端参考电压 $V_{\mathrm{ref}}$。定义**流入反相求和节点**的外部电流 $I_{\mathrm{in}}$ 为正。由节点电流守恒和欧姆定律得

$$
I_{\mathrm{in}}=\frac{V_{\mathrm{ref}}-V_{\mathrm{out}}}{R_f}
\quad\Longrightarrow\quad
V_{\mathrm{out}}=V_{\mathrm{ref}}-I_{\mathrm{in}}R_f .
$$

$R_f$ 以 Ω 计。光电流流出求和节点时 $I_{\mathrm{in}}=-I_{\mathrm{ph}}$，输出随光增强而上升。相反方向时输出下降。两种接法都要检查供电、输入共模及负载下的输出线性摆幅。参见 [TI《Photodiode Amplifier Circuit》SBOA220B，第 1–2 页](https://www.ti.com/lit/an/sboa220b/sboa220b.pdf)。

### 同样写成 2 V，电阻取值取决于电压基准

给定 $R_\lambda=0.9\ \mathrm{A/W}$、$P=1$ 至 $10\ \mathrm{\mu W}$。由 F-01 得 $I_{\min}=0.9\ \mathrm{\mu A}$、$I_{\max}=9\ \mathrm{\mu A}$。以下两种定义均由 F-03 两个工作点的输出电压相减得到。

| 2 V 的定义 | 理想反馈电阻 | 取 220 kΩ 时 |
| --- | --- | --- |
| 从零光到最大光功率的输出变化量上限 | $2\ \mathrm{V}/I_{\max}\approx222.22\ \mathrm{k\Omega}$ | 最大变化量 1.98 V |
| 从最小到最大光功率的输出差，即两端为波形极值时的峰峰值 | $2\ \mathrm{V}/(I_{\max}-I_{\min})\approx246.91\ \mathrm{k\Omega}$ | 两端差 1.782 V |

项目首个算例采用第一行。选 220 kΩ 作为候选标称值的前提是允许相对 2 V 少 1%，并按标称响应度和理想电阻计算。此时两端相对零光基线的变化量大小为 0.198 V 和 1.98 V。对地电压还要带入参考电压和电流方向。若 2 V 为硬上限，必须再核算电阻公差、响应度离散性和偏置误差。该示例不能证明带宽、噪声或稳定性达标。

## 新增公式的记录要求

每条公式应注明编号、目标量、变量及 SI 单位、符号方向、推导、适用范围和失效条件，附原始文献或厂家资料的页码、图表或公式编号。实现时补上对应函数和测试位置，至少覆盖手算基准、边界及无效输入，并写明数值容差及其依据。
