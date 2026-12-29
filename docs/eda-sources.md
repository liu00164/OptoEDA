# F5 器件、端子和封装核对

2026-12-28 逐页复核厂商图纸和[阶段 3 器件记录](device-sources.md)，对照本机嘉立创EDA专业版系统库。下表服务于[预期连接表](../src/optoeda/eda/topology.py)。**S0 只验证合成电路的装配与连通，S1、S3 的 D1 均只作符号评审，三者均不可据此采购或投板。**

复核时用 `LIB_Device.getByLcscIds` 或 `search` 确认完整型号、厂商与供应商字段，再读 `LIB_Symbol.getGeometry` 的脚名、脚号和 `LIB_Footprint.getGeometry` 的焊盘。下列坐标均为未放置时的库局部坐标，单位 mil。几何比较按 x 向右、y 向上解释。版图朝向、丝印、加工公差、实物极性和装配均未验证。系统库和在线 PDF 会更新，复跑出现差异时先复核该条目及手册版本。

## U1 与接口

[TI OPA365AIDBVR](../data/opamps/fast-opa365.json) 与 [C96626](https://www.lcsc.com/product-detail/C96626.html) 的订货号相符。[SBOS365G，2023-05，p.4 图 6-1](https://www.ti.com/lit/ds/symlink/opa365.pdf#page=4) 采用单通道 DBV 俯视图。[订货表 Addendum p.1，2026-07-29](https://www.ti.com/lit/ds/symlink/opa365.pdf#page=25) 列出 SOT-23、5 脚和 OAVQ 标记。S0 将此器件作为几何占位，保留真实库身份，排除 U1 的 BOM 项。S1、S3 才以此型号作为条件候选。

| U1 脚号 = 焊盘号 | 原厂功能 | 库脚名 | 焊盘中心 (x, y) | [阶段 4 节点](spice-models.md) | 图上网络 |
|---|---|---|---|---|---|
| 1 | VOUT | OUT | (51.185, −37.4) | out | OUT |
| 2 | V− | VS- | (51.185, 0) | 0 | GND |
| 3 | +IN | IN+ | (51.185, 37.4) | ref | VREF |
| 4 | −IN | IN- | (−51.185, 37.4) | sum | SUM |
| 5 | V+ | VS+ | (−51.185, −37.4) | vdd | VDD |

[DBV0005A，4214839/K，2024-08，PDF 第 30–31 页](https://www.ti.com/lit/ds/symlink/opa365.pdf#page=30) 的 1 脚在左上，左列从上到下 1、2、3，右列 5、4。库封装 `SOT-23-5_L3.0-W1.7-P0.95-LS2.8-BR` 的焊盘图按上述坐标解释，相当于旋转 180°。焊盘约 1.10 mm × 0.60 mm，同列节距约 0.95 mm，列距约 2.60 mm，与示例焊盘图相符。OPA365 的 PSpice 位置 1–5 分别对应封装 3、4、5、2、1，阶段 5 不调用该模型。

J1 采用 [Ckmtw B-2100S04P-A110，C124378](https://item.szlcsc.com/125653.html)，库封装 `HDR-TH_4P-P2.54-V-M`。[系列图 Rev. A，2010-08-12，p.1](https://datasheet.lcsc.com/datasheet/pdf/219f7e7eb5f34457895b2c164313179f.pdf?productCode=C124378) 给出单排、2.54 mm 间距和 0.64 mm 方针。4 位由型号和库条目确认。符号上至下、焊盘左至右为 1–4，x 为 −150、−50、50、150，y 均为 0。**项目定义** 1 接外部 +5 V，2 接低阻 2.5 V，3 接 GND，4 接 OUT。仅在 4 与 3 之间外接一次 10 kΩ ∥ 5 pF。该排针无防反插保证。

## D1 的三种用法

| 案例 | 物理依据 | 图上端号及去向 | 证据边界 |
|---|---|---|---|
| S0 | [OSRAM BPW34S-Z，C67891](https://www.lcsc.com/product-detail/C67891.html)，库封装 `SENSOR-TH_BPW34S-Z` | 1 A 接 SUM，2 C 即 K 接 VDD | 保留真实型号、厂商、料号和封装，仅作极性与几何占位，排除 D1 的 BOM 项 |
| S1_base、S1_parasitic | 目标 [Hamamatsu G15553-003C](../data/photodiodes/G15553-003C.json)，本次系统库未查到可确认的精确条目 | 借用两脚光电符号，项目约定 1 A 接 SUM、2 C 即 K 接 VDD | 只保留符号，订货号、厂商、料号和封装留空，待确认实物焊端与焊盘映射 |
| S3_300 | 目标 [Hamamatsu S5971](../data/photodiodes/S5971.json)，库中有同名社区条目 | 1 K 接 VDD，2 Case 独立待核，3 A 接 SUM | 保留三脚符号，清空订货号、厂商、料号和封装，不能用该条目确认实物身份 |

用 `LIB_Symbol.getRenderImage` 比较系统库符号。C85128（Vishay BPW34）的两支光箭头指向外侧，容易误读为发光器件，已排除该符号。C67891 的两支箭头指向二极管，符合入射光方向。此项检查只针对本次库图形。光箭头表示入射光，反偏光生电流方向另记为 K → A。

- **S0**。[OSRAM BPW 34 S，V1.7，2021-05-26，p.1、3](https://look.ams-osram.com/m/1f206a499ac1f0b2/original/BPW-34-S.pdf#page=1) 列出 BPW 34 S-Z、订货代码 Q65110A1209 和 DIL SMT 封装。25 °C 下相对灵敏度 10% 对应的典型光谱范围为 420–1120 nm，未覆盖 1550 nm。合成响应度和阶段 4 波形均不能归于此器件。[p.7 图 GEOY6863 与 p.8 推荐焊盘](https://look.ams-osram.com/m/1f206a499ac1f0b2/original/BPW-34-S.pdf#page=7) 的受光面俯视图标出右端阴极。库编号 1 A、2 C 对应焊盘中心 (−120.08, 0)、(120.08, 0)，中心距约 6.10 mm，与图示 4.7 mm 内间距及两侧 1.4 mm 宽度相符。原厂未给数字脚号。库名中的 `TH` 与厂商的表贴描述有歧义，不能凭名称推断为通孔封装。
- **S1**。[KIRD1140E01，2021-12，p.3 上图 KIRDA0273EB](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/g15553_series_kird1140e.pdf#page=3) 的右侧视图中，光敏面朝左，右边上焊端 A、下焊端 K。图上没有数字脚号。该器件为 [2 mm × 2 mm 陶瓷衬底、裸露光敏芯片](https://www.hamamatsu.com/us/en/product/optical-sensors/infrared-detector/ingaas-photodiode/G15553-003C.html)。只借 C67891 的符号，不沿用它的焊盘。需要按光窗朝向、焊端面视角和厂商装配图复核封装，再将项目端号绑定到实际焊盘。
- **S3**。[KPIN1025E10，2019-11，p.1 与 p.4 图 ① KPINA0022EB](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/s5971_etc_kpin1025e.pdf#page=4) 指定 TO-18。引脚端视图按凸耳在右上定位，右 1 K、下 2 Case、左 3 A。社区编号 `C9900155491` 的厂商字段为空，符号脚名为 `K`、`2`、`A`。库封装名 `TO-46-3_BD5.5-P1.27-L` 与原厂 TO-18 冲突。候选焊盘 1–3 的中心分别为 (−50, 25)、(0, −25)、(50, 25)，三孔均约 0.75 mm。换到元件面观察时，左右镜像后的脚序及 1–3 间距 2.54 mm 与原图相容。原图引线直径 0.45 mm，凸耳、孔径公差和机械配合尚未确认，故不绑定此封装。

**Case 的处理依据**。Hamamatsu [KSPD9001E04，2025-12，p.15 图 3-13](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/si_pd_kspd9001e.pdf#page=15) 把 S5971 列为高速电路示例器件，未给出 Case 接法。[p.12 图 3-4](https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/documents/99_SALES_LIBRARY/ssd/si_pd_kspd9001e.pdf#page=12) 是其他系列的弱光屏蔽示例。现有证据不足以指定本设计的屏蔽回路。D1.2 须在符号中存在，保持待核，禁止自动接地、并入 A/K 或声明 NC。待厂商确认接法后再复核原理图及对应网表。

S1、S3 的 `Add into BOM` 均为 `no`。本机在隔离副本将 `Convert to PCB` 关掉后，原生网表会省略整个 D1，故为逐脚核查保留导出开关。该开关不表示具备转板条件。

## R1 与 C1

两支路的脚 1 均接 SUM，脚 2 均接 OUT。R1 和 C1 是无极性两端器件。库原点下 R0603 的焊盘 1、2 分别在 x = −29.66、29.66，C0402 为 −16.54、16.54，y 均为 0。C344021 的符号脚 1 在右，C5448829 在左。布图须按实际端点调整旋转，并核对 1、2 的去向。

| 案例 | R1，0603，±0.1% | C1，0402，C0G，50 V | 仅作模型假设的反馈寄生 |
|---|---|---|---|
| S0 | [FH TD03G2203BT，C667183](https://www.lcsc.com/product-detail/C667183.html)，220 kΩ | [CCTC TCC0402COG0R5B500AT，C5448829](https://www.lcsc.com/product-detail/C5448829.html)，0.5 ± 0.1 pF | 0.1 pF |
| S1_base、S1_parasitic | [FH TD03G1803BT，C667174](https://www.lcsc.com/product-detail/C667174.html)，180 kΩ | [Murata GJM1555C1HR70CB01D，C344021](https://item.szlcsc.com/320823.html)，0.7 ± 0.25 pF | 分别为 0.1、0.2 pF |
| S3_300 | [UNI-ROYAL TC0325B3003T5F，C2989095](https://www.lcsc.com/product-detail/C2989095.html)，300 kΩ | C5448829，0.5 ± 0.1 pF | 0.1 pF |

- [风华 T 系列 p.1、3](https://datasheet.lcsc.com/datasheet/pdf/dcb0fe04540f009cbf8ae1ad425faf59.pdf?productCode=C667183#page=1) 中 D 为 1/10 W，03 为 0603，G 为 ±25 ppm/°C，B 为 ±0.1%。按高功率表核对，所查页未见版次。[厚声 SMD-SP-014 V.15，2025-04-28，p.2、4](https://datasheet.lcsc.com/datasheet/pdf/d0d02de47642fe4f4639912f1a5cccad.pdf?productCode=C2989095#page=2) 支持 TC03、25、B、3003 与 F 的对应关系。三个标称电阻的初始容差与软件输入一致，未覆盖全温漂移。
- [三环 DRAAW108M/1-2023，2024-01-22，p.1、5–6](https://datasheet.lcsc.com/datasheet/pdf/ebf3bcd1330203c5b34c106291cd9cc8.pdf?productCode=C5448829#page=5) 将 0R5、B、500 对应到 0.5 pF、±0.1 pF 和 50 V。p.6 §5.3 给出的容值测试范围为 0.4–0.6 pF，条件为 25 ± 3 °C、1.0 ± 0.2 V RMS、1 MHz ± 10%。订货号中的 `COG` 按原文保留，库介质字段为 `C0G`。
- [村田 GJM1555C1HR70CB01-01，2017-03-13，p.1–2](https://datasheet.lcsc.com/datasheet/pdf/3781b44eca2e542f8faf1c48b6c71083.pdf?productCode=C344021#page=1) 给出 0.7 pF、±0.25 pF 和卷带后缀 D，电容量测试条件为室温、1.0 ± 0.1 MHz、0.5–5 V RMS。两款电容系统库均有 `Value` 和 `Temperature Coefficient`，未见独立 `Tolerance` 字段。容差取自原厂页，不能算作编辑器实读值。

S1 两个变体只改变寄生假设，可共用同一套 R1、C1。C344021 的绝对容差已大于两组寄生之差。重开只核**标称值**。例如，S0 的 C1 若写成 0.6 pF，即使该数值落在 0.5 pF 器件的容差范围内，也必须报错。实际带宽、瞬态和稳定裕量仍需单独验证。电气条件与已知风险见[阶段 4 记录](spice-validation.md)。
