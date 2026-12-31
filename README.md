# OptoEDA

OptoEDA 是面向光电探测前端的电路设计助手项目，拟参加嘉立创EDA AI 驱动硬件开发工具生态热身赛的 AI Agent 赛道。目标是把波长、光功率、带宽、供电及输出要求转化为可复核的器件选择、跨阻放大器（TIA）设计、仿真、可编辑原理图和设计报告。

**阶段 6 已接入真实 Codex 模型。** 在仓库新会话输入 `$optoeda` 和中文需求，或用[多轮工具入口](docs/agent.md)核对每次调用。模型负责澄清和决策，Python 负责计算及准入。已实测 OpenAI 的 `gpt-6.3-astra` 驱动 ngspice 和嘉立创EDA。合成 B 的直流变化量在限值内，20 ns 边沿仍超出约 57.65 mV。见[阶段 6 验收记录](docs/agent-validation.md)。

**阶段 5 已在嘉立创EDA专业版生成可编辑的 TIA。** 合成 S0 重开 15 脚零差异，严格 DRC 通过。专用副本已检出 R1.1 开路并复查原件。1550 nm、850 nm 条件图已验证换值，D1 器件和封装待核，严格 DRC 未过。F5 部分通过，人工核图待完成。见[运行说明](docs/eda.md)与[验收记录](docs/eda-validation.md)。

**阶段 4 已用 ngspice 47 复现合成 TIA 和 8 组真实参数等效电路。** [验收报告](docs/spice-validation.md)列出直流、交流、瞬态、噪声和交点误差。1550 nm 主例两档寄生均有超过 1 MHz 的电带宽，但 0.1 pF 情形有瞬态越限风险。850 nm 降到 300 kΩ 后余量改善。原厂宏模型因许可待确认尚未运行，无工程合格项。

阶段 3 已实现离线器件查询和 PIN 与 TIA 联合选型。 [20 款器件](docs/device-sources.md)可追溯到原厂手册。支持按工作条件筛选、重选反馈阻容、追查淘汰原因和导出复算输入。1550 nm 与 850 nm 都有可继续验证的方案，当前证据不足以确认任何组合满足全部指标。见[阶段 3 验收报告](docs/frontend-validation.md)。尚未开发界面，未做实物验证。

参赛话题　#嘉立创EDA AI生态热身赛

## 快速开始

在 Windows PowerShell 中进入仓库根目录。已有项目虚拟环境时可跳过创建步骤。用 `py -0p` 确认 Python 3.12 对应的启动器标签。

```powershell
py -0p
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pip check
```

若启动器列出的是 `-V:Astral/CPython3.12.15`，把创建环境的命令换成 `py -V:Astral/CPython3.12.15 -m venv .venv`。如需一并安装可选的 Streamlit 依赖，用 `".[dev,ui]"` 替换 `".[dev]"`。安装完成后，以下检查均可离线运行。

```powershell
.\.venv\Scripts\python.exe -m optoeda
.\.venv\Scripts\python.exe -X utf8 examples/photodiode.py
.\.venv\Scripts\python.exe examples/smoke.py
.\.venv\Scripts\python.exe examples/check_rc.py tests/fixtures/rc_netlist.json
.\.venv\Scripts\python.exe -m pytest -q
```

| 命令 | 预期结果 |
| --- | --- |
| `-m optoeda` | 打印 OptoEDA、Python、NumPy、SciPy、Pydantic 的版本 |
| `examples/photodiode.py` | 给定 0.9 A/W 和 1–10 µW，得到光生电流 0.9–9 µA |
| `examples/smoke.py` | 校验无量纲向量并输出 `norm([3, 4]) = 5.0` |
| `examples/check_rc.py` | 使用真实网表的脱敏字段，输出 `RC check passed: R1 and C1, 4 pins, RC_IN and RC_OUT` |
| `-m pytest -q` | 949 项离线测试通过，含 251 项阶段 6 测试。默认不启动 EDA、ngspice 或大模型 |

### 用中文提问

在已有 Codex 模型授权的终端中运行。第一条只显示本地命令，第二条启动真实模型。也可用 [offline 和 replay](docs/agent.md) 单独验证 Python 工具。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 examples/agent.py --help
& $py -X utf8 examples/agent.py chat --openai --model gpt-6.3-astra
~~~

依次输入“响应度 0.82 A/W，入射光功率 2 到 8 微瓦。只帮我算光生电流，不要选型和画图。”及“刚才上限写错了，改为 12 µW，其他不变。”预期电流上限由 6.56 变为 9.84 µA。空行结束。实验动作默认关闭，只有操作员逐轮授权的原始合成 B 才能运行本地演示。见[样例输入](examples/agent_cases.json)。

### 重跑阶段 4 仿真

另备 ngspice 控制台，Windows 使用 `ngspice_con.exe`，其他系统查找 `ngspice`。未在 PATH 时加 `--spice` 和绝对路径。S0 仅用公开材料。最后一条需另安装 `.[plot]` 和中文字体。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 examples/spice.py --case S0
& $py -X utf8 examples/check_spice.py
& $py -X utf8 examples/spice.py --case all --plots
~~~

S0 预期带宽约 1.655 MHz，低端已建模白谱约 279.715 µV RMS。独立入口先实跑受控失败，再核对 13 份网表的重跑数据。每次在 outputs 下新建目录，先看 report.md、comparison.csv，再查分项 raw 和日志。见[使用说明](docs/spice.md)和[原厂模型边界](docs/spice-models.md)。

### 查询真实器件和复算阶段 3

保留源码树中的 data 目录。使用[联合选型接口](docs/frontend.md)可传入自己的请求或限制订货号。命令行示例按脚本所在目录定位库，默认离线运行。

```powershell
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --list
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --part G15553-003C
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --case A_auto_300K
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --case A_auto
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --case B_auto
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --case C_clarify
.\.venv\Scripts\python.exe -X utf8 examples/frontend.py
```

| 案例 | 可复核结果 |
| --- | --- |
| A_auto_300K | 1550 nm 原需求。50 对超出已列光谱范围，另 50 对证据不足 |
| A_auto | 25 °C 条件试算。G15553-003C 与 OPA365AIDBVR 取 180 kΩ、外接 0.7 pF 时约 1.524 MHz |
| B_auto | 25 °C、850 nm。S5971 的绝对响应度插值为 0.605 A/W，另有 330 kΩ 与 300 kΩ 的读图偏差对照 |
| C_clarify | 返回需要澄清的输出基准 target，保留光生电流估算 |

不带参数时执行 19 个场景并写入新的 `outputs/frontend-*` 目录。安装下方 plot 依赖后加 `--plots` 可生成三张中文图。表中带宽为单主极点电路计算，已知噪声分量不足以判定总噪声、SNR 或动态范围。

### 复算阶段 2 的 TIA

[阶段 2 开发报告](docs/tia-validation.md)列出 A–D 的参数、实际结果、失效原因及验收记录。

第一个示例只需基本依赖。绘图另装 plot 可选依赖，需 Microsoft YaHei 或 Noto Sans CJK SC 等中文字体。每次运行均在 `outputs/` 下新建目录。

```powershell
.\.venv\Scripts\python.exe -X utf8 examples/tia_design.py
.\.venv\Scripts\python.exe -m pip install -e ".[dev,plot]"
.\.venv\Scripts\python.exe -X utf8 examples/tia_sweep.py
```

| 案例 | 复核重点 |
| --- | --- |
| A 理想直流 | 两种 2 V 基准分别给出 222.22、246.91 kΩ。按零光基线选 220 kΩ，两项各偏高 1% 时越限 |
| B 合成模型 | 1550 nm、1–10 µW、单电源 5 V。有效反馈 0.6 pF，半功率带宽约 1.655 MHz，PM 约 65.91°，最低光功率下约 279.73 µV RMS |
| C 单变量扫描 | 第二个示例输出 59 行、五张中文图及 JSON、CSV，9 行至少一项约束失败 |
| D 异常输入 | 第一个示例同时输出 22 个反例，分别拒绝输入、指出设计失败或标明数据不足 |

可在仓库根目录直接调用核心。传入自己的数据时保留来源和测试条件，完整输入示例见 [case_b](examples/tia_design.py)。结果字段使用 SI 单位。

```python
from optoeda.core.tia import design_tia
from examples.tia_design import case_b

result = design_tia(case_b())
print(result.verdict, result.frequency.bandwidth_hz)
print([(c.name, c.status, c.reason) for c in result.checks if c.status != "PASS"])
```

### 复算阶段 1 的光电结果

以下命令均在仓库根目录执行。功率指单色光落在有效面上的功率，光生电流已扣除暗电流，只给出大小。命令行以 `uW`、`uA` 表示 µW、µA。

**已知响应度**。无参数运行即采用首个手算案例。也可以自行指定光功率下限、上限和响应度。

```powershell
.\.venv\Scripts\python.exe -X utf8 examples/photodiode.py --power-uw 1 10 --responsivity 0.9
```

预期输出为 `响应度 0.9 A/W，光生电流 0.9 至 9 uA`。没有波长或暗电流时，不推断量子效率或散粒噪声。

**按合成曲线插值并计算噪声**。使用[手算基准 F-04](docs/formulas.md)的两点演示插值。这里假设暗电流 0.1 µA、等效噪声带宽（ENBW）1 MHz，均为算例输入。

```powershell
.\.venv\Scripts\python.exe -X utf8 examples/photodiode.py --demo-curve-nm 1550 --dark-current-a 1e-7 --enbw-hz 1e6
```

1550 nm 处得到 0.9 A/W，外量子效率约 71.9908%。在 1 µW 和 10 µW 两端，输入等效散粒噪声分别约为 0.56607 nA RMS 和 1.70762 nA RMS。省略 `--enbw-hz` 时只报告噪声幅度谱密度。信号的 −3 dB 带宽不能直接当作 ENBW。合成曲线仅用于算法验证。

**异常输入**。以下三条命令分别触发下限为负、范围颠倒和波长越界。每条都应提示原因并以退出码 `2` 结束，PowerShell 中可用 `$LASTEXITCODE` 查看。

```powershell
.\.venv\Scripts\python.exe -X utf8 examples/photodiode.py --power-uw -1 10
.\.venv\Scripts\python.exe -X utf8 examples/photodiode.py --power-uw 10 1
.\.venv\Scripts\python.exe -X utf8 examples/photodiode.py --demo-curve-nm 1601
```

使用自己的数据时，按 [Python 示例](examples/photodiode.py)构建 `ResponsivityCurve`，为每段连续覆盖的曲线提供 `source`、`conditions` 和波长严格递增的 `points` 元组。每个点为 `(波长 m, 绝对响应度 A/W)`。调用方须核对曲线出处和适用条件。[核心接口表](docs/formulas.md)列出反求响应度、效率换算及噪声函数。

### 在嘉立创EDA 中复现阶段 5 TIA

先运行离线检查。成功样本应返回 0，故障样本应返回 1 并指出 R1.1 的 SUM 变为空网名。命令每次打印新的证据目录。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$cli = "examples/eda/tia.py"
& $py -X utf8 $cli --help
& $py -X utf8 $cli expect --case S0
& $py -X utf8 $cli check tests/fixtures/tia_good.json --readback tests/fixtures/tia_readback.json
& $py -X utf8 $cli check tests/fixtures/tia_fault.json --readback tests/fixtures/tia_readback.json
~~~

真实验证需已连接且为 `HALF_OFFLINE` 的国区专业版客户端，系统库可查。按[空白工程要求](docs/eda.md)准备并关闭只含默认 A4 图框的本地文件夹工程，把**整个目录**复制到 `outputs/blank/`。入口名不同时调整变量。下列命令从源码复算，不依赖既往仿真目录。

~~~powershell
$blank = "outputs/blank/blank.eprj3"
& $py -X utf8 $cli create $blank --case S0 --exercise
$LASTEXITCODE
~~~

成功返回 0。保留打印目录下的整个 `normal/TIA-S0/`，在专业版打开 `TIA-S0.eprj3` → `Schematic1 / P1`。双击 R1、C1 查看 Value，应为 220 kΩ、0.5 pF。在另外的完整副本编辑。等值改写、恢复、单独断开 R1.1、复查良品的证据分别在 `edited/`、`restored/`、`fault/`、`recheck/`。禁止据演示工程采购投板。

### 复现阶段 0 RC 工具验证

启动嘉立创EDA 专业版桌面客户端，准备一个独立的空白 `.eprj3` 文件夹工程，保留默认原理图 `Schematic1 / P1`。按[验证记录](docs/eda-stage0.md)运行 `examples/eda/probe.py`。脚本复制输入工程，在 `outputs/` 的新目录内放置、编辑并连接 R1 与 C1，关闭后重开，检查严格 DRC 及导出网表。系统库需要能解析指定料号。

预期两条网络各有两个引脚。已测试的客户端对默认空白图页给出一条画布配置警告，详见验证记录。RC 样件独立保留，不向 TIA 模板导入 RC 器件。

## 项目结构

| 位置 | 用途 |
| --- | --- |
| [需求](docs/requirements.md) · [架构](docs/architecture.md) · [公式](docs/formulas.md) | 输入条件、模块边界、设计依据与手算基准 |
| [开发路线](ROADMAP.md) · [验收表](docs/acceptance.md) · [变更记录](CHANGELOG.md) | 计划、实测进度及交付要求 |
| [src/optoeda](src/optoeda/) | `core` 负责物理量校验和计算，`devices` 负责器件证据、条件匹配与组合复算，`simulation` 负责网表、求解与波形比较，`eda` 负责 TIA 冻结输入、脚位映射、CLI 与重开核验 |
| [data](data/) · [examples](examples/) · [tests](tests/) · [outputs](outputs/) | 数据登记说明、示例、测试及本地输出 |

[项目 Skill](.agents/skills/optoeda/SKILL.md) 与 [agent](src/optoeda/agent/) 共同完成需求澄清与工具编排。核心算法统一使用 SI 单位，分别记录理论、仿真及实物验证结果。开发约定见 [AGENTS.md](AGENTS.md)。

## 开发记录

| 日期 | 进展 | 验证范围 |
| --- | --- | --- |
| 2026-12-17 | 初始化 Git 仓库，建立 `main` 分支并配置文件忽略规则 | 本次仅建立版本管理，未提交功能代码 |
| 2026-12-18 | 完成 Python 骨架与 RC 工具验证 | 环境、器件编辑、严格 DRC、网表及反例测试。人工复核待完成 |
| 2026-12-19 | 立项通过，完成阶段 1 计算与示例 | 公式手算、单位、曲线、散粒噪声及异常输入，116 项离线测试通过 |
| 2026-12-20 | 完成阶段 2 理论设计和 A–D 验证 | 255 项离线测试通过，单独复核运行数据和中文图表 |
| 2026-12-24 至 25 | 完成阶段 3 器件库与条件选型 | 20 款、355 条参数，336 项测试通过，独立副本对比 46 个文件一致 |
| 2026-12-27 至 28 | 阶段 4 等效电路批处理与故障隔离 | 422 项离线测试通过，ngspice 47 主运行 118 次成功、1 次预期失败。副本 491 个向量逐点一致 |
| 2026-12-28 至 29 | 阶段 5 本地 TIA 模板、重开与反例 | S0 编辑与断脚实测通过。S1、S3 分别按 180 kΩ、300 kΩ 重开，限条件评审 |
| 2026-12-30 至 31 | 阶段 6 Codex Skill 和受控工具 | 真实多轮对话、条件选型、S0 等效仿真、原理图和异常核查。保留瞬态风险与人工复核 |

## 提交约定

- 完成一项可说明的设计决策、功能改动或测试后，及时提交并推送到 GitHub。
- 在提交说明中写明改动目的、验证方法和结果。尚未验证的部分明确标注。
- 在本页汇总重要里程碑，具体变更以 Git 提交历史为准。
