# 公式与手算基准

阶段 1 采用 F-01、F-02、F-04 和 F-05。F-03 留作阶段 2 的设计基准。本文给出手算对照，示例没有绑定真实器件。软件验证结果单列在[验收表](acceptance.md)。

## F-01 光生电流

对固定波长、温度和偏压下线性工作的 PIN 光电二极管，令 $P$ 为落在有效面上的光功率（W），$I_{\mathrm{ph}}$ 为扣除暗电流后的光生电流大小（A）。由光谱响应度 $R_\lambda$（A/W）的定义得到

$$
R_\lambda=\frac{I_{\mathrm{ph}}}{P}
\quad\Longrightarrow\quad
I_{\mathrm{ph}}=R_\lambda P .
$$

比值定义要求 $P>0$。已知响应度后，线性模型在零光时给出零光生电流。宽谱输入须考虑光谱分布，探测器饱和时不能沿用该线性关系。定义见 [Hamamatsu 的 Radiant sensitivity 词条](https://www.hamamatsu.com/eu/en/support/glossary/r.html)。

输入为同一单位下的闭区间，要求 $0\le P_{\min}\le P_{\max}$。响应度非负且固定，两端分别相乘得到电流范围。反求时只接受扣除暗电流后的非负电流大小。例如 $9\,\mathrm{\mu A}/10\,\mathrm{\mu W}=0.9\,\mathrm{A/W}$。没有波长时，单凭这个比值无法检验量子效率。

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

采用 [BIPM 的 SI 定义常数表](https://www.bipm.org/en/measurement-units/si-defining-constants)中的精确值，$h=6.62607015\times10^{-34}\,\mathrm{J\,s}$、$c=299792458\,\mathrm{m/s}$、$q=1.602176634\times10^{-19}\,\mathrm{C}$。避免将以 nm 表示波长时的近似系数 1240 当作精确值。以 1550 nm 为例，0.9 A/W 对应 $\eta\approx0.719908248966969$，$\eta=0.8$ 对应约 1.00012744823130 A/W。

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

## F-04 光谱响应度分段线性插值

对同一器件、温度和偏压下的**绝对**响应度曲线，令相邻两点为 $(\lambda_i,R_i)$ 和 $(\lambda_{i+1},R_{i+1})$，单位分别为 m 和 A/W。取 [NIST DLMF §3.3(i) 式 3.3.1–2](https://dlmf.nist.gov/3.3#i) 中的 $n=1$，两项基函数分别为 $1-t$ 和 $t$，得到

$$
t=\frac{\lambda-\lambda_i}{\lambda_{i+1}-\lambda_i},
\qquad R_\lambda=(1-t)R_i+tR_{i+1},\qquad 0\le t\le1 .
$$

至少提供两点，波长严格递增，逐点用 F-02 核对 PIN 模型上限。查询恰好落在节点时返回原值，超出首尾闭区间即报错。须注明来源与适用条件，不得混用归一化曲线、不同测试条件或跨越数据缺口。插值无法恢复未采到的峰谷，也不能推断器件保证值。

手算仅用合成点。若 1500 nm、1600 nm 分别为 0.8、1.0 A/W，1550 nm 处 $t=0.5$，得 0.9 A/W。

用十进制移位换算单位，使 1.6 µm 与 1600 nm 落在同一个浮点端点。由 F-02 得上限 $R_{\max}(\lambda)=q\lambda/(hc)$ 也是直线。若两个节点均合法，其凸组合在数学上必然满足上限。只对区间内部的计算结果消除向上舍入造成的超限，原始节点、直接反求效率的输入和查询范围均严格校验。

## F-05 PIN 光电二极管散粒噪声

设光生电流与反偏暗电流的非负平均值为 $I_{\mathrm{ph}}$ 和 $I_D$（A）。在独立泊松到达、无内部倍增且频带内噪声近似为白噪声时，两个散粒噪声源的**方差**相加。按 [Hamamatsu《Si photodiodes》第 6 页式 (2-4) 至 (2-7)](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/si_pd_kspd9001e.pdf#page=6) 只取其中两项散粒噪声，除以噪声带宽得到单边功率谱密度 $S_i$（A²/Hz），开方得到幅度谱密度 $i_n$（A/√Hz）。

$$
S_i=2qI_{\mathrm{ph}}+2qI_D,\qquad i_n=\sqrt{S_i}.
$$

令 $H(f)$ 为按所用参考增益归一化的传递函数。按 [Analog Devices 噪声培训，第 19 页](https://www.analog.com/media/cn/other/about-adi/noiseanaylsis-daq.pdf#page=19)，等效噪声带宽 $B_{\mathrm{ENBW}}$（Hz）按单边积分定义。带内等效输入噪声有效值（A）为

$$
B_{\mathrm{ENBW}}=\int_0^\infty |H(f)|^2\,df,\qquad
i_{\mathrm{rms}}=\sqrt{\int_0^\infty S_i|H(f)|^2\,df}
=i_n\sqrt{B_{\mathrm{ENBW}}}.
$$

暗电流必须显式给定，零光下仍可能有暗电流噪声。求 RMS 时必须给出正的 ENBW。不能自动套用信号的 −3 dB 带宽，例如单位直流增益的一阶低通有 $B_{\mathrm{ENBW}}=(\pi/2)f_{-3\,\mathrm{dB}}$。本项不含并联电阻热噪声、运放噪声、光源强度噪声或雪崩倍增效应。

独立手算假设 $I_{\mathrm{ph}}=0.9\,\mathrm{\mu A}$、$I_D=0.1\,\mathrm{\mu A}$，得到 $S_i=3.204353268\times10^{-25}\,\mathrm{A^2/Hz}$、$i_n\approx5.66070072340872\times10^{-13}\,\mathrm{A/\sqrt{Hz}}$。若 ENBW 为 1 MHz，乘以 $\sqrt{10^6}$ 后得到约 0.566070072341 nA RMS。

## 阶段 1 实现与数值容差

计算函数位于 [photodiode.py](../src/optoeda/core/photodiode.py)，常量取自 `scipy.constants`。输入单位在 [units.py](../src/optoeda/core/units.py) 转换。

| 公式 | 接口 | 复核位置 |
| --- | --- | --- |
| F-01 | `photocurrent`、`responsivity` | [电流两端、零光与反求](../tests/test_photodiode.py) |
| F-02 | `responsivity_from_qe`、`quantum_efficiency` | [独立参考数值、0 和 1、模型超界](../tests/test_photodiode.py) |
| F-04 | `ResponsivityCurve.at` | [分段、节点及紧邻区间外的浮点数](../tests/test_responsivity_curve.py) |
| F-05 | `shot_noise_density`、`shot_noise_rms` | [仅光生、仅暗电流、两者叠加及零电流](../tests/test_photodiode.py) |

非零物理量手算对照采用相对容差 `1e-12`、绝对容差 `0`，给双精度运算及参考值舍入留出余量。默认绝对容差 `1e-12` 可能把算成零的微小噪声判为正确。零值和曲线节点直接比较，[换算测试](../tests/test_units.py)相对容差最多为 `1e-15`。这些容差只衡量数值一致性，器件公差和曲线采样误差需另行评估。

## 新增公式的记录要求

每条公式应注明编号、目标量、变量及 SI 单位、符号方向、推导、适用范围和失效条件，附原始文献或厂家资料的页码、图表或公式编号。实现时补上对应函数和测试位置，至少覆盖手算基准、边界及无效输入，并写明数值容差及其依据。
