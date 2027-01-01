# F6 位号映射和物料核查

**合成演示，禁止据此采购或投板。** 清单回答“图上放了什么、哪些项目按回读标记纳入、哪些差异尚未解决”。真实选型、模型覆盖、严格 DRC、人工签核和生产放行各自需要证据。

## 阅读下载文件

| 文件 | 范围 | 如何核对 |
| --- | --- | --- |
| `mapping.csv` | 设计、重开属性、原生网表三者的位号并集 | 先看实例数、设计与实读标称、订货号、封装、立创编号、纳入标志及归类 |
| `bom.csv` | 证据齐全且两处均明确纳入的位号 | 每位号一行，数量 1。同型号也不合并，避免隐藏规格差异 |
| `excluded.csv` | 排除和待核的位号 | 按“归类”区分设计明确排除、资料不足和属性冲突。额外位号、重复位号和漏件也在此列 |
| 设计 JSON 中的 `bom`、`fault_bom` | 本版物料和独立反例的核查结果 | 分别看 `material_ok`、`connection_ok`、`differences`、`unmapped` 和 `qualified`。无对应产物时不应沿用别版清单 |

CSV 使用 UTF-8 BOM，包含中文和 Ω。文本型公式前缀加单引号保护，正常负数和单位保留。JSON 保留结构化差异。没有工程或样本时三份 CSV 只有表头，表示未生成对应物料。没有价格、库存、采购资格或替代推荐。

## 怎样得到一行

1. [核查器](../src/optoeda/report/bom.py)只读指定重开目录，以 [固定解重放](../src/optoeda/eda/design.py)校验 `design.json` 中的设计参数和快照摘要，再比对 [topology.expected](../src/optoeda/eda/topology.py) 与同轮 `expected.json`。原始仿真与会话归属由上游另验。校验不改写旧证据。
2. 以 `props.Designator` 关联 `readback.json` 和 `netlist.json` 的 components。通过 [check](../src/optoeda/eda/check.py) 逐脚核查，用 `value_si` 进行十进制单位比较。保留两处原文，500 fF 和 0.5 pF 可以相等，0.6 pF 不等于 0.5 pF，容差不能用来消除标称差异。
3. 重新核查结果要与同目录 `check.json` 一致。缺失文件或固定解冲突阻断核查。原检查结果不符时 `evidence_ok=false`，所有位号转待核。缺件或重复时保留两处实例数，数量不推断，重复字段可在 `duplicates` 查看。
4. F5 模板对排除项写明 `no`。其他项需要在重开属性和原生网表中同时读到 `Add into BOM=yes`，且物料、符号、焊盘等核对一致。标志缺失、冲突、错料或缺料进入待核。引脚差异另列，断脚图即使物料未变也不能称作连通。
5. 主表采用实读物料属性。电容容差仅在读到对应订货号后引用[器件资料页码](eda-sources.md#r1-与-c1)，注明非实读。未知字段不从预期填充。标注来源、符号、查询编号、目标型号和实际订货号分列。

## 案例的证据边界

S0 的独立验收参照如下。每次导出以该版回读为准。

| 位号 | 标称或用途 | 库订货号 | 立创编号 | 预期纳入 |
| --- | --- | --- | --- | --- |
| R1 | 反馈 220 kΩ | TD03G2203BT | C667183 | yes |
| C1 | 外接 0.5 pF | TCC0402COG0R5B500AT | C5448829 | yes |
| J1 | 供电、参考、地和输出接口 | B-2100S04P-A110 | C124378 | yes |
| D1 | 极性占位，不能用于证明 1550 nm 性能 | BPW34S-Z | C67891 | no |
| U1 | 合成运放的几何占位，不能代入真实运放性能 | OPA365AIDBVR | C96626 | no |

反馈寄生 0.1 pF 只用于模型。10 kΩ ∥ 5 pF 是外部负载，不额外装配。S0 仍有 20 ns 边沿瞬态越限风险。故障副本要单独核查 R1.1 和并联 C1 两端。

[阶段 5 历史记录](eda-validation.md)中，S1_base 与 S1_parasitic 都是 180 kΩ / 0.7 pF，寄生分别为 0.1 / 0.2 pF。两者只借 D1 符号，设计目标为 G15553-003C。S3_300 是 300 kΩ / 0.5 pF，目标为 S5971，社区编号不作为采购依据，外壳脚和封装待核。三者均保留 `symbol_only` 与未映射标记，严格 DRC 曾报 MISSDEVICE、MISSFOOTPRINT，S3 另有 CHECKFLOATPIN。仅凭历史摘要无法生成实读 BOM。

## 离线复核

在仓库根目录执行以下命令，不启动 EDA。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -W error -m pytest -q tests/test_delivery_bom.py
& $py -X utf8 -c "from optoeda.report.bom import sample; b=sample(True); print(b['connection_differences'], b['pending'])"
```

脱敏样本应只报 R1.1 一处连接差异。三只本应纳入的器件缺少两侧明确的纳入标记，另列 C1、J1、R1 待核。样本没有执行 DRC。公开夹具的规范化 JSON 摘要与已审查版本不一致时拒绝复核，请恢复对应源码版本的样本。即便逐脚结果相同，改变纳入标志也会影响物料结论。单元测试在临时目录构造带标记的正反例，不可当作实机验证。
