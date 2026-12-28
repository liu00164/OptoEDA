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

## 阶段 2 评审边界与共用符号

以下 F-06 至 F-14 均以 F-03 的经典反相 TIA 为对象。PIN 无倍增，另一电极由固定低阻偏置驱动。同相端接低阻参考，反馈为 $R_f\parallel C_f$，信号源与反馈元件都接反相节点。电压对地（V），$d=+1$ 表示光电流流入节点，$d=-1$ 表示流出。$S=R_\lambda$（A/W），$P$（W），电流（A），电阻（Ω），电容（F），频率 $f$（Hz），$s=j2\pi f$。增益和公差按比例给出。以下每节沿用这些条件、方向和单位，除非另行说明。每条的实现和测试索引集中在文末。

只在线性区讨论频响和噪声。负余量下的输出是线性外推，不能当成饱和后的波形。真实运放的输出阻抗、额外极点、摆幅随负载变化、探测器渡越时间、漏电漂移和相关噪声都可能使预测失效。输入值须来自同一偏压、温度及负载，或显式声明为合成数据。

### F-06 直流工作点、对地输出与电阻区间

依据 [TI SBOA220B 第 1–2 页步骤 1](https://www.ti.com/lit/an/sboa220b/sboa220b.pdf#page=2) 和 [ADI Stabilize Your Transimpedance Amplifier 图 1–3](https://www.analog.com/en/resources/technical-articles/stabilize-transimpedance-amplifier-circuit-design.html)，从 KCL 重新推导。暗电流大小 $I_D$ 与光同向，偏置电流 $I_B$ 正值流入运放，失调 $V_{OS}$ 加在同相等效输入。$V_r$ 是标称参考，$E=V_r+\delta V_r+V_{OS}$。可选的 $G_s=1/R_{sh}$ 是在 $v_-=V_r$ 处的局部斜率，暗电流已在该点给定，不再叠加整段反偏电压除以并联电阻。开路模型取 $G_s=0$。令 $a=1/A_0$（理想直流取 0），$g=1+R_fG_s$。

$$
I=d(SP+I_D)-I_B=(v_--V_o)/R_f+G_s(v_--V_r),\quad v_-=E-aV_o,
\qquad V_o(P)=\frac{E+R_f[G_s(E-V_r)-I]}{1+a g}.
$$

反馈令节点电压近似不变，光电流增量几乎全部流过反馈电阻，所以 $|\Delta V|=R_f S|\Delta P|/(1+ag)$。有限增益下斜率与 F-09 的直流极限相同。令上式分子为 $E+R_f L$，分母为 $D_0+R_f D_1$，其中 $D_0=1+a,D_1=aG_s$。

- 对地目标 $U$ 指最大光下的电压。等式解 $R_f=(U D_0-E)/(L-U D_1)$，上限约束解 $(L-U D_1)R_f\le U D_0-E$，下限反向。系数为负时除后变号，为零时按常数项判定。理想情况下 $V_r=2.5$、$d=1$、9 µA、目标 0.52 V 得 220 kΩ。
- 基线变化量取 $\Delta P=P_{\max}$，两端差取 $\Delta P=P_{\max}-P_{\min}$。理想上限分别为 F-03 的 222.22 和 246.91 kΩ。限幅 $U$ 给出 $(S\Delta P-U D_1)R_f\le U D_0$。零跨度不能反推唯一阻值。
- 取正电阻、目标、指定电阻范围和零光及两端线性摆幅各半空间的交集。从 [Vishay Dale 31001 第 1 页](https://www.vishay.com/docs/31001/dectable.pdf) 的 E24/E96 首数乘十的整数次幂，筛掉区间外的值。系列不代表实物公差。对地目标也可给允许区间。电源、输出或输入共模余量取到上下界的较小有符号距离，共模保守检查两个输入引脚。

### F-07 有界直流误差和运放要求

沿用 F-06，参见 [TI SBOA122 第 8 页 §6](https://www.ti.com/lit/an/sboa122/sboa122.pdf#page=8)。设实际阻值为 $(1+\epsilon_R)R_f$、响应度为 $(1+\epsilon_S)S$。暗电流、偏流、失调和参考各自在声明的区间变化。固定其他参数时，每个输出对单个变量是线性或正分母的一次分式，导数不变号。因此遍历独立区间顶点得到上下界，电阻区间也可逐角点求交。每个差值必须在同一角点计算，固定偏移在相减时消失。非线性温漂、增益或偏压联动不在保证范围内。例，1.98 V、两项均 +1% 得 2.019798 V，标称通过仍会越限。缺失项只做已知误差包络。

以分配给单项的输出误差预算 $b$（V）筛选，$|I_B|\le b(1+ag)/R_f$，$|V_{OS}|\le b(1+ag)/g$，由 F-06 偏导直接得到。理想开路模型、1 mV、100 kΩ 对应 10 nA 和 1 mV。两项预算必须分别给定，不能各自用完整系统预算担保总误差。对以两端输出为极值的正弦，微分得 $SR_{req}=\pi f|\Delta V|$（V/s），1 MHz、2 Vpp 得 6.283185 MV/s，参见 [TI SDAA309 第 3 页图 2-1](https://www.ti.com/lit/an/sdaa309/sdaa309.pdf#page=3)。对地负载 $R_L,C_L$ 初筛需覆盖负载及反馈支路的电流，电阻项按端点最大绝对压差除以电阻，电容项按 $C\,SR$；相加为保守预算，超预算须复核相位。不能由此推出容性负载稳定或无失真。

对地负载的静态硬约束为 $I_o=V_o/R_L+(V_o-v_-)/R_f$，取零光与两端的最大绝对值。由 $v_-=E-V_o/A$，在目标正弦下反馈电容两端最大斜率为 $SR_{req}|1+1/A(j2\pi f)|$。电阻和电容各项峰值绝对值之和是三角不等式给出的上界。候选驱动能力小于上界时仅告警，不能据此认定必然超载。

### F-08 求和节点电容与反馈寄生

由 $i=C\,d(v_--v_x)/dt$，仅当另一端为交流地时全额相加。
$C_{in}=C_{pd}+C_{diff}+C_{cm-}+C_{pcb}+C_{pad}+C_{other}$，
$C_f=C_{ext}+C_{par}$。同相对地电容不在求和节点；反馈电容另一端跟随输出，不能并入输入。厂家给合计时替换对应分量，整节点总值与明细互斥。结电容取工作反偏下的数值，含封装的端电容不能再加封装。[Hamamatsu Si photodiodes 第 7 页式 2-9、2-10](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/si_pd_kspd9001e.pdf#page=7) 的 Si 反偏趋势源于耗尽层变宽，不能外推为任意 PIN 的定量模型。

交叉核对 [TI SBOA521 第 8 页图 4-1、式 3](https://www.ti.com/lit/an/sboa521/sboa521.pdf#page=8) 与 SBOA220B 第 2 页。后者列出的 11+2+1 pF 实为 **14 pF**，文中 13 pF 与分量不符。非低阻参考需联立两个节点，拒绝套用本模型。

### F-09 有限开环增益的传递函数

对照 [TI SBOA122 第 2–4 页图 1–2、式 1–7](https://www.ti.com/lit/an/sboa122/sboa122.pdf#page=2)。定义 $p=2\pi GBW/A_0$（rad/s），$A=A_0/(1+s/p)$，此处 GBW 是主极点外推积，单极点真正单位增益频率为 $GBW\sqrt{1-A_0^{-2}}$（$A_0>1$）。扩展时可再除以 $\prod_k(1+s/p_k)$。输入支路阻抗 $Z_{in}=1/Y_i$，$Y_i=G_s+sC_{in}$；开路用零导纳表示。$Z_f=1/Y_f$，$Y_f=1/R_f+sC_f$。信号置零做分压，$\beta=Y_f/(Y_f+Y_i)$，$NG=1/\beta$，$T=A\beta$。由 $i=Y_i v_-+Y_f(v_--v_o)$ 和 $v_o=-A v_-$ 得

$$
Z_t=-\frac{A}{Y_i+(1+A)Y_f}=-Z_f\frac{A}{A+NG},
\quad NG=\frac{g+su}{1+sv},\quad u=R_f(C_{in}+C_f),\quad v=R_f C_f.
$$

故单极点下 $Z_t=-A_0R_f/D(s)$，$D=A_0+g+s(A_0v+u+g/p)+s^2u/p$。例，$A_0=99$、100 kΩ、开路，直流为 −99 kΩ。电容全为零时带宽为 $(A_0+g)p/(2\pi g)$。NG 零点、极点分别为 $g/(2\pi u)$、$1/(2\pi v)$，时间常数为零时无对应有限拐点。输入电容使 NG 提前升高，降低环路增益并引入反馈滞后，反馈电容可限制 NG 的上升。

### F-10 GBW 和补偿初选

令 $D=d_0+d_1s+d_2s^2$。与标准二阶式比较得 $\omega_0=\sqrt{d_0/d_2}$、$Q=\sqrt{d_0d_2}/d_1$。在 $A_0\gg g,C_{in}\gg C_f,A_0v\gg u+g/p$ 下，$f_0\simeq\sqrt{GBW/(2\pi R_f C_{in})}$，$Q\simeq1/(2\pi R_f C_f f_0)$。取 Butterworth 的 $Q=1/\sqrt2$，以目标半功率频率 $B$ 反解

$$
GBW_{est}=2\pi R_f C_{in} B^2,\quad C_{in,est}^{max}=GBW/(2\pi R_f B^2),
\quad C_{f,B}\simeq\sqrt{C_{in}/(\pi R_f GBW)}.
$$

这是 [TI SBOA122 第 4–5 页式 8–12](https://www.ti.com/lit/an/sboa122/sboa122.pdf#page=4) 的平坦响应初筛。100 kΩ、10 pF、1 MHz 得 6.283185 MHz；GBW 取 $100/\pi$ MHz 时 $C_{f,B}=1$ pF。极小输入电容下估算失效，不能从零值推出无需带宽。[ADI Stabilize Your Transimpedance Amplifier 图 4–8](https://www.analog.com/en/resources/technical-articles/stabilize-transimpedance-amplifier-circuit-design.html) 用交点附近补偿，令 $1/(2\pi R_f C_f)\simeq f_0$ 会少一个 $\sqrt2$ 因子，阻尼目标不同。SBOA220B 步骤 2 的 RC 限值也未包含有限环路误差。

第二种方法对可实现的外接值逐个按 F-09、F-11 求解，保留同时满足带宽、峰化、相位裕度和稳定性条件的离散集合。报告范围仅为这些样点的包络。比较解析候选和实际样点；若寄生已大于估值，先核算不装外接电容时的响应，不能推荐负值或无法控制的微小差值。


### F-11 带宽、峰化与稳定性

按 [TI SBOA521 第 8 页图 4-1 后的定义](https://www.ti.com/lit/an/sboa521/sboa521.pdf#page=8) 与 [ADI AN148 第 2 页图 2](https://www.analog.com/media/en/technical-documentation/application-notes/an148fa.pdf#page=2)，对每个 $|T|=1$ 交点计算 $PM=180^\circ+\arg T$，相位连续展开；在相位为 −180°（模 360°）时 $GM=-20\log_{10}|T|$ dB。无有限交点给出原因，多个交点逐一记录，不能只挑最好值。闭环极点取特征多项式根，任一实部非负即非渐近稳定。单主极点和正无源元件下二阶系数全正，不能用减小正电容伪造右半平面极点；另加极点可构造反例，如归一化 $A=27/(1+s)^3,NG=1$ 的两个闭环根为 $0.5\pm j3\sqrt3/2$。小 PM 使 $1+T$ 在交越处的模很小，因而易峰化，并对未建模的相移敏感。

以直流幅值为基准，工程 −3 dB 定义为半功率（−3.0103 dB）。带宽取首次下降交点，其余交点保留。由 F-09 得 $|D|^2=(d_0-d_2\omega^2)^2+d_1^2\omega^2$，令其等于 $2d_0^2$ 求带宽，最小化得 $\omega_{pk}^2=\max(0,(2d_0d_2-d_1^2)/(2d_2^2))$。峰化为 $20\log_{10}(|Z_{pk}|/|Z_t(0)|)$。一阶模型峰化为 0 dB，$A_0=2,NG=1$ 时交越在 $\sqrt3 p$ rad/s，PM 为 120°。对高阶模型须从完整频响和极点判断。

### F-12 输出噪声谱和积分

每个独立源的单边 PSD 为 ASD 的平方，单位分别是 A²/Hz、V²/Hz 及 A/√Hz、V/√Hz。按 [Hamamatsu Si photodiodes 第 6 页式 2-4 至 2-8](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/si_pd_kspd9001e.pdf#page=6)、[ADI Programmable-Gain Transimpedance Amplifiers 图 8、式 3–7b](https://www.analog.com/en/resources/analog-dialogue/articles/programmable-gain-transimpedance-amplifiers.html) 与 [TI SBOA122 第 6 页图 4、式 13](https://www.ti.com/lit/an/sboa122/sboa122.pdf#page=6) 分源列 KCL。温度 $T_K$（K），$k$ 为 [SI 定义的玻尔兹曼常量](https://www.bipm.org/en/measurement-units/si-defining-constants)。

| 源 | 单边输入 PSD | 到输出的传递 |
| --- | --- | --- |
| 光、暗两路 | 分别 $2qSP,2qI_D$，复用 F-05 | 各乘 $Z_t$ |
| 反馈电阻、独立并联电阻的 Norton 电流 | 分别 $4kT_K/R_f,4kT_K G_s$ | 各乘 $Z_t$ |
| 反相输入电流 | $i_n^2(1+f_{ci}/f)$ | $Z_t$，符号随源方向，独立 PSD 不变 |
| 运放内部差分电压 | $e_n^2(1+f_{ce}/f)$ | $H_e=-Z_t(Y_i+Y_f)$ |
| 同相参考源、独立偏置网络热噪声 | 分别 $e_r^2,4kT_K R_b$ | $H_r=-Z_t(Y_i+Y_f-sC_{diff})$ |
| 同相电流 | $i_+^2(1+f_{c+}/f)$ | $R_b H_r$ |

用 $v_o=A(e-v_-)$ 代入 F-09 可得 $H_e=NG\,A/(A+NG)$，所以运放电压噪声在环路足够大时会被 NG 放大。外部同相扰动还通过差模电容注入 $sC_{diff}e$，因而要扣掉这条通路。$R_b$ 为低阻参考的戴维南电阻，需在全带宽保持交流近似短路。偏置噪声不能已含于参考源数据。仅在独立电导和反偏暗流可分开建模时同时计入，避免重复。白噪声与闪烁项独立相加，低频渐近式见 [ADI MT-048 第 1–2 页式 1–4](https://www.analog.com/media/en/training-seminars/tutorials/MT-048.pdf#page=1)，拐点处比单独白噪声高 3.01 dB，含闪烁时下限必须为正。

输出 PSD $S_o=\sum_j |H_j|^2 S_j$，总输入等效 ASD 为 $\sqrt{S_o}/|Z_t|$。在声明的 $[f_L,f_H]$ 上积分各项输出 PSD 得方差 $\sigma_j^2$，占比 $\sigma_j^2/\sum\sigma_j^2$，RMS 为方差和开方。按直流增益折回的等效 RMS 与逐频折回后积分含义不同。各通路带内 ENBW 为 $\int |H_j/H_j(0)|^2df$，没有对单边积分再乘 2。手算，300 K、100 kΩ 的热噪声 PSD 为 $1.6567788\times10^{-25}$ A²/Hz；一阶低通的积分为 $B[\arctan(f_H/B)-\arctan(f_L/B)]$，从 0 到 $B$ 为 $\pi B/4$。后级滤波主导的近似式不能替代分源积分。

### F-13 灵敏度、饱和与动态范围

依据 [Hamamatsu WITS$ 指南式 4、6](https://hub.hamamatsu.com/us/en/technical-notes/detector-selection/the-wits-guide-to-selecting-a-photodetector.html) 及 F-05，令 $G=|Z_t(0)|S$（V/W）、$a_n=\sigma_o^2(0)$、$b_n=2qS\int |Z_t|^2df$，则 $\sigma_o^2(P)=a_n+b_nP$。信号取相对零光的直流变化量大小，幅比 $SNR=GP/\sigma_o(P)$，电压或电流幅比为 $20\log_{10}$，零信号不输出负无穷。频点暗态 $NEP(f)=\sqrt{S_o(f,0)}/(|Z_t(f)|S)$（W/√Hz）。

令线性门限为 $K$，平方移项得 $P^2-xP-y^2=0$，$x=b_n(K/G)^2,y=\sqrt{a_n}K/G$，正根 $P_{det}=x/2+\sqrt{(x/2)^2+y^2}$。例，$G=1$ V/W，$K=1,a_n=2$ V²，$b_n=1$ V²/W 时得 2 W。由 F-06，零光在线性区时沿输出方向到摆幅边界的距离除以 $G$ 得 $P_{sat}$；例，1 V 至 3 V、1 V/W 得 2 W。光功率动态范围为 $P_{sat}/P_{det}$，取 $10\log_{10}$ dB。此上限仅按输出摆幅，未保证 PIN 线性、负载或大信号性能。若门限先于可测区失效应报告不可行。

### F-14 候选运放噪声预算

从 F-12、F-13 的方差和反解。在规定最低光功率和目标幅比 $K_s$ 下，允许总方差 $V_b=(GP_{\min}/K_s)^2$。对某一路白噪声密度 $w$，保持其余贡献 $V_{rest}$ 与拐点不变，$w_{\max}=\sqrt{(V_b-V_{rest})/W}$，其中 $W=\int|H|^2(1+f_c/f)df$。电压用 $H_e$，电流用 $Z_t$。例如可用方差 $10^{-12}$ V²、权重 $10^6$ Hz 得 1 nV/√Hz。两项仅能分别替换，余量为负说明其他项已超预算。缺少频带、其他源或拐点时不能给出保证值。出处同 F-12 的 ADI 图 8 和 F-13 的式 6。

### 实现与复核索引

| 公式 | 核心入口 | pytest 文件 |
| --- | --- | --- |
| F-06、F-07 | design_dc、standard_resistors、design_tia | test_tia_dc.py、test_tia.py |
| F-08、F-10 | InputCapacitance、estimate、select_feedback | test_tia_compensation.py |
| F-09、F-11 | transfer、analyze_frequency | test_tia_frequency.py |
| F-12、F-13 | analyze_noise、analyze_performance | test_tia_noise.py |
| F-14 | design_tia | test_tia.py |

手算未截断的 SI 非零值一般取相对误差 $10^{-12}$、绝对误差 0，零值单测。频域根和相位另计多项式条件数与求根误差，常规算例按约 $10^{-7}$ 相对量级复核；积分使用解析原函数和加密前后的差值检验，允许离散误差，具体网格与界限见测试。示例中的有限位显示值不充当高精度参考。所有这些误差均不包含器件离散性。

## F-15 器件工作点与电压增益换算

[Hamamatsu G15553 p.1–3](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/g15553_series_kird1140e.pdf) 的反偏与端子图配合 [TI SBOA220B p.1](https://www.ti.com/lit/an/sboa220b/sboa220b.pdf) 的反相节点。以同一地为电位零点，反偏 $V_R=V_K-V_A$（V）。由 F-06 虚短近似，节点在阳极时 $V_R\simeq V_{other}-V_r$，光电流流入节点。节点在阴极则反号。例，另一端为 5 V、阳极 2.5 V 得 2.5 V，另一端 0 V、阴极 2.5 V 也得 2.5 V。负值超出反偏模型。实际节点另受失调和有限增益影响，标称匹配不能证明整个摆幅内反偏恒定。

[ADI MT-033 p.1–2](https://www.analog.com/media/en/training-seminars/tutorials/MT-033.pdf) 的开环电压增益与 [TI OPA320 §6.7 p.8](https://www.ti.com/lit/ds/symlink/opa320.pdf#page=8) 的 AOL。按 F-11 电压幅度比的分贝定义 $L=20\log_{10}|A_0|$，两边除以 20 取以 10 为底的指数，得 $|A_0|=10^{L/20}$（V/V）。例，100 dB 对应 $10^5$，132 dB 对应约 3981071.70553497，100 V/mV 也等于 $10^5$ V/V。仅用于给定工作点的增益幅值，不能恢复相位或额外极点。手算相对容差 $10^{-12}$，绝对容差 0。SI 前缀十进制换算，摄氏温度加 273.15 转为 K。测试见 test_catalog.py、test_frontend.py。

## 阶段 4 · 网表与波形计量（编码前评审）

依据 [ngspice 47 手册](https://ngspice.sourceforge.io/docs/ngspice-47-manual.pdf) §1.3、§2.14、§3.3.1、独立源与线性受控源章节、§11.3（尤其 p.330–331 的 NOISE）、p.340、§12.4 和 [TI SBOA122 图 1–4](https://www.ti.com/lit/an/sboa122/sboa122.pdf)。沿用 F-01、05–09、11–13、15 的方向、低阻条件、符号及 SI 单位。以下离散测量约定只用于本项目。

### F-16 等效电路与单边噪声源

用跨导 $g_m=A_0/R_p$ 从地向主极点注入 $g_m(v_++V_{OS}-v_-)$，节点并联无噪声 $R_p$ 与 $C_p=A_0/(2\pi GBW R_p)$，单位增益电压缓冲隔离输出。由 KCL 除以 $1/R_p+sC_p$ 即得 F-09。取 1 kΩ、$10^5$、40 MHz 得 100 S、397.887 nF、400 Hz。输出阻抗为零，不会复现负载极点、饱和或压摆率。PIN 微分电阻接无噪声标称参考，差模电容接实际参考，故参考噪声走 F-12 的 $H_r$。暗电流另加，不能让微分电阻跨越完整反偏。

理想电流源没有散粒噪声。将各独立 1 kΩ 电阻开路噪声 $e_*=\sqrt{4kT R_*}$ 以受控源隔离，转为所需电流 ASD $i$（跨导 $i/e_*$，S）或串联电压 ASD $e$（电压增益 $e/e_*$）。光和暗各按 F-05。内部电压只串进运放，外部参考、偏置电阻及同相电流分别以 $e_r,\sqrt{4kTR_b},R_b i_+$ 串在参考端，按低阻近似。300 K、100 kΩ 独立电阻应有 40.70355 nV/√Hz，10 Hz–10 MHz 平坦带内 $\sqrt{4kTR(10^7-10)}\approx128.716$ µV。原生 .noise 在等效电路中比较白谱同源集合。另算 F-12 有、无已知闪烁项的方差之差，加到仿真方差后再开方，仅列为混合估算。厂商模型不得再补内含运放项，源集合不明时不作同源判定。

### F-17 复跨阻、带宽与积分

.tf 对同一工作点电流源线性化，得有符号 $Z_0=dV_o/dI$（Ω）。AC 令电流相量为实数 $10^{-6}$ A，$Z=V_o/I$。例如 −0.2+j0.02 V 得 −200+j20 kΩ，约 106.064 dBΩ、−185.711°。相位连续展开后以低频 −180° 为锚，差值取模到 [−180°,180°)。$20\log_{10}(|Z|/1\,\Omega)$ 只作显示。按 F-11 求 $y=20\log_{10}(\sqrt2|Z|/|Z_0|)$ 的变号，在相邻点按 $\log f$ 对 y 线性求零点，保留括区和方向。两倍频点间若为 +1、−1 dB，则交点为几何平均。只有首个下降交点且有衰减段、加密收敛时给带宽。交点区间跨工程门限时保留不确定性。峰化按含直流的最大采样幅度，峰位为网格估计。闭环相位不推算环路裕度。

默认未设置 sqrnoise。按 F-12 以真实频率逐段累加 $(a_i^2+a_{i+1}^2)(f_{i+1}-f_i)/2$，其中 a 为输出或输入 ASD，累计开方为 RMS。2 nV/√Hz 恒定跨 9 Hz 得 6 nV RMS。分别核对工具的输出、逐频折回积分量及输出 RMS 除以 $|Z_0|$。不将两种折回混同。

### F-18 有限边沿的测量

按 [ngspice 47 手册的 PULSE、TRAN](https://ngspice.sourceforge.io/docs/ngspice-47-manual.pdf) 设置光电流，按 F-01 从实测支路电流反算功率。取独立 DC 起终值 $V_a,V_b$，归一化 $x=(V(t)-V_a)/(V_b-V_a)$，首次正向穿越 0.1、0.9 的局部线性插值时刻之差即转换时间。若输出从 2 V 线性降到 1 V 历时 100 ns，则阈值是 1.9、1.1 V，转换 80 ns。超调或下冲为 $\max(0,\max x-1)|V_b-V_a|$，振铃以首次到达目标后显著的交替极值记录。建立按从输入边沿开始到最后一次超出 ±1% 步幅后的首个带内点，要求后续持续在带内且覆盖末尾稳态窗口。窗内最大绝对 DC 偏差另列。未到阈值、无末态或零步幅不猜测。

**预设软件误差预算**。同模型 DC 和稳态各 ≤1 mV，低频跨阻和半功率带宽相对差各 ≤1%，同源积分 RMS ≤2%。AC、噪声扫频加密，瞬态最大步长减半，使用独立解析值、交点括区与两网格差复核。预算不适用于宏模型拟合，不放宽 2 V、1 MHz、0.5 dB 等工程目标。

补充瞬态风险量。沿用 F-06 的零光基准，在 F-18 记录的全部样点上取 $D_{\rm pk}=\max(|V_{\min}-V_o(0)|,|V_{\max}-V_o(0)|)$（V）。这是绝对值函数在区间端点取极大的直接结果。另列 $U-D_{\rm pk}$，如零光 2.5 V、最低 0.45 V、最高 2.4 V、上限 2 V 时余量为 −50 mV。该量随边沿和时间步长改变，只提示过冲风险，保留 F-06 稳态判定。

实现见 [netlist](../src/optoeda/simulation/netlist.py)、[measure](../src/optoeda/simulation/measure.py) 和 [study](../src/optoeda/simulation/study.py)。单点、阈值及故障测试见 [test_spice](../tests/test_spice.py)，选型重放见 [test_spice_binding](../tests/test_spice_binding.py)。
