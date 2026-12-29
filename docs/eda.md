# 阶段 5 · 可编辑 TIA 模板 F5.1

[器件、封装和原厂图纸](eda-sources.md) · [阶段 5 验收与人工核图](eda-validation.md) · [命令行入口](../examples/eda/tia.py)

## 运行前

1. 使用源码树和 [README](../README.md) 中的 Python 3.12 环境。在根目录运行。离线命令不需要 EDA、登录或 ngspice。
2. 真实创建需国区嘉立创EDA专业版桌面客户端和可查询的系统库。已实测 `lceda-pro 4.1.128.eafc08c8`。先运行已安装 easyeda-cli Skill 的只读检测脚本，核对 `--help`、`doctor`、`mode query` 和 `session list`。要求已连接、版本匹配且处于 `HALF_OFFLINE`。若未连接，先在桌面客户端打开独立的本地测试副本，关掉工程但保持客户端运行。不要为了脚本切换全局模式。
3. 在半离线客户端选择**本地文件夹工程**，创建一个从未放件、布线或编辑 PCB 的空白工程。保留默认 `Schematic1 / P1` 与 A4 图框。完全关闭该工程，将整个文件夹复制到仓库的 `outputs/blank/`。例子假设入口是 `blank.eprj3`，实际名称不同时只调整下列 `$blank`。不可只复制入口，不能传入含 RC 的样件、正式工程或符号链接。仅允许一个入口、默认的原理图目录、可选说明和空白 PCB1、Panel1。
4. 客户端的系统库查询可能需要联网。程序只通过 `open --headless true --path` 操作本轮副本，不调用 `createProject`、上传、同步、模式切换或个人库写入。客户端对工程内文件双向同步。不要在脚本运行时用另一个窗口打开副本。

## 命令

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$cli = "examples/eda/tia.py"
$blank = "outputs/blank/blank.eprj3"
& $py -X utf8 $cli --help
& $py -X utf8 $cli expect --case S0
& $py -X utf8 $cli check tests/fixtures/tia_good.json
& $py -X utf8 $cli check tests/fixtures/tia_fault.json
& $py -X utf8 $cli expect --case S4_C_clarify

lceda-pro doctor | Out-String
lceda-pro mode query | Out-String
lceda-pro session list | Out-String
& $py -X utf8 $cli create $blank --case S0 --exercise
~~~

每次首行打印本轮证据目录。将这次 S0 的目录复制到下列交互提示，不按目录时间猜测。以下命令分别核对正常网表、故障网表、已保存工程和独立反例。后两条仅在新副本操作。每条后可执行 `$LASTEXITCODE`。

~~~powershell
$good = Read-Host "粘贴 S0 本轮证据目录"
$entry = Join-Path $good "normal/TIA-S0/TIA-S0.eprj3"
& $py -X utf8 $cli check "$good/normal/netlist.json" --readback "$good/normal/readback.json"
& $py -X utf8 $cli check "$good/fault/netlist.json" --readback "$good/fault/readback.json"
& $py -X utf8 $cli verify $entry
& $py -X utf8 $cli fault $entry
~~~

如需把实测工程关联到已完成的阶段 4 **等效**分析，传入包含 `manifest.json`、对应案例的 `equivalent/design.json`、`model.json`、`summary.json` 的同一轮根目录。可按[阶段 4 说明](spice.md)生成。S3 还需同轮 S3_300_high。没有 `--run` 时只重放固定解和模型端点，引用历史风险，不填本轮波形。

~~~powershell
& $py -X utf8 examples/spice.py --case all
$run = Read-Host "粘贴本次 spice 输出根目录"
& $py -X utf8 $cli create $blank --case S0 --run $run --exercise
foreach ($case in 'S1_base','S1_parasitic','S3_300') {
    & $py -X utf8 $cli create $blank --case $case --run $run
    "$case exit=$LASTEXITCODE"
}
~~~

- **0** 表示所选命令的检查成功。`expect` 仅导出冻结设计。`check` 只检查指定的网表与可选回读文件，不推断严格 DRC。故障专测必须只出现 R1.1 的开路且复查原件完好。
- **1** 表示存在网表或属性差异，或真实操作的严格 DRC 未过。故障样本普通核查、缺封装的评审图均应返回 1。检查原文与差异字段，不能把任意非零退出当作成功检出。
- **2** 表示准入拒绝、参数、格式、会话、落盘、导出或反例验证失败。错误记录在 `error.json`，参数解析失败由 argparse 直接提示。写超时可能继续执行，禁止在同一副本重放。先查 `cli.jsonl`、磁盘、会话和图页，保留失败目录。确认客户端和输入后另起新目录。

## 证据目录与再编辑

根目录含 `design.json`、`expected.json`，真实路径另有 `cli.jsonl`。空白页基线在 `blank/`。每个重开目录含 `format.json`、`reopen.json`、`readback.json`、原生 `netlist.json`、`normalized.json`、`differences.json`、`check.json`、`drc.json`、`preview.png`、`核查.txt` 和 `summary.json`。创建时 `normal/place.json` 另存系统库几何和放置记录。重开会话复核同一工程的原理图和图页标识。用画布回读的 14 条文本与 `expected.json` 比较，避免将外接负载、零光定义、案例和寄生假设混用。以 `texts_ok`、`netlist_ok`、`drc`、`issues`、`format` 分别取数。所有模板均为 `qualified=false`。

- 保留 `normal/TIA-案例名/` 整个文件夹。需要人工修改时，先在关闭状态另复制整个目录。打开其中的同名 .eprj3，双击 `Schematic1 / P1`，再双击 R1 或 C1 编辑 Value，保存并关闭。仅改等值表达可用 `verify` 复查。换标称必须重算设计并重新选器件，不能保留旧料号。
- `--exercise` 另保留 `edited/` 和 `restored/` 两个状态，恢复基于改写后已重开的副本。两次核对原始字符串，禁止将等值未改误判为编辑成功。编辑警告单列，恢复要求严格 DRC 通过。
- `fault/` 只在合格 S0 新副本断开 R1.1，`recheck/` 重新打开本轮良品。两者共用首次冻结的预期。派生副本检查同位号的原始业务属性、位置、旋转、镜像、符号和焊盘，仅放行编辑态的两处等值改写与内部标识变化。即使严格 DRC 通过，反例仍须精确命中断脚。若有 DRC 提示，只接受单独的 R1.1 浮脚警告。完整反例见 `fault-check.json`。工程回退使用保留的原件或从空白目录再生成，源码回退可在独立工作区检出所需提交。

## 离线样本

[良品](../tests/fixtures/tia_good.json)、[断脚](../tests/fixtures/tia_fault.json)来自 4.1.128 同一 S0 实验的两次真实重开导出。只投影版本、核对所需的业务字段与各脚原文，组件索引改为顺序名，去掉 UUID、工程标识、链接和无关数据。两份样本唯一的值差异是 R1.1 的 net。两次相同的[器件回读](../tests/fixtures/tia_readback.json)保留脚号、脚名、主动 NC、符号名和焊盘中心。投影不含可导入的库图形。离线 `check` 无法证明工程已保存、DRC 通过或图面标注完整，缺少回读时 `check.json` 中 `readback=false`。

## 先冻结拓扑

本页是独立于布线器的电路约定。仅在本地空白文件夹工程副本的 `Schematic1 / P1` 上构建。采用单通道、阳极求和、外部供电和低阻参考。按[阶段 4 等效电路](spice.md)核对，电流从 K 流向 A，标称反偏约 2.5 V，光功率升高时输出下降。2 V 约束指相对零光基线的变化量绝对值，不能用输出对地电压或两端点差替换。

| SPICE | 图上网络 | S0、S1 两种条件的全部端子 | S3_300 变化 |
|---|---|---|---|
| vdd | VDD | J1.1、U1.5、D1.2 (K) | D1.2 换成 D1.1 (K) |
| ref | VREF | J1.2、U1.3 (+IN) | 同左 |
| 0 | GND | J1.3、U1.2 | 同左 |
| sum | SUM | D1.1 (A)、U1.4 (−IN)、R1.1、C1.1 | D1.1 换成 D1.3 (A) |
| out | OUT | J1.4、U1.1、R1.2、C1.2 | 同左 |
| 未建模 | 待核，保持独立 | 无 | D1.2 为 Case，禁止自动接地或标为 NC |

J1 是外部边界，1 输入 +5 V，2 输入低阻 2.5 V，3 地，4 输出。外部只在 4 与 3 间施加一次 10 kΩ ∥ 5 pF。未实现参考源、去耦或实物负载。交流低阻不改变直流分网。电流测量、受控源、偏置与噪声源、PIN 结电容与微分电阻、运放内部和寄生电容均只在模型中。

| 审查对象 | 设计性质 | R1 (Rf) | C1 (外接 Cf) | 仅模型寄生 |
|---|---|---|---|---|
| S0 | 合成 B，300 K | 220 kΩ | 0.5 pF | 0.1 pF |
| S1_base / S1_parasitic | 1550 nm，25 °C，条件试算 | 180 kΩ | 0.7 pF | 0.1 / 0.2 pF |
| S3_300 | 850 nm，25 °C，独立 300 kΩ 变体 | 300 kΩ | 0.5 pF | 0.1 pF |

S0 不绑定真实光电性能。S1 的 D1.1=A、D1.2=K 属项目端号，按光敏面向左的右侧视图对应上、下端，待实物封装确认。S3 的 1 K、2 Case、3 A 按厂家引脚端图。U1 采用 DBV 俯视脚序，禁止按 PSpice 实参顺序布线。R1 与 C1 均固定 1 脚向 SUM。端子集合与器件属性须在放置前冻结，不能依据导出结果更改预期。
