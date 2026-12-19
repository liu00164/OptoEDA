# OptoEDA

OptoEDA 是面向光电探测前端的电路设计助手项目，拟参加嘉立创EDA AI 驱动硬件开发工具生态热身赛的 AI Agent 赛道。目标是把波长、光功率、带宽、供电及输出要求转化为可复核的器件选择、跨阻放大器（TIA）设计、仿真、可编辑原理图和设计报告。

**阶段 1 的 PIN 光电探测器计算已通过离线测试。** 可以从已知响应度或给定的光谱曲线求光生电流，换算外量子效率，并在给定暗电流和等效噪声带宽后估算散粒噪声。真实器件选型、TIA 计算、SPICE 仿真、AI Agent 和界面尚未实现。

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
| `-m pytest -q` | 116 项离线测试通过，含 7 项 RC 故障反例。测试不会打开 EDA 客户端 |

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

### 在嘉立创EDA 中复现

启动嘉立创EDA 专业版桌面客户端，准备一个独立的空白 `.eprj3` 文件夹工程，保留默认原理图 `Schematic1 / P1`。按[验证记录](docs/eda-stage0.md)运行 `examples/eda/probe.py`。脚本复制输入工程，在 `outputs/` 的新目录内放置、编辑并连接 R1 与 C1，关闭后重开，检查严格 DRC 及导出网表。系统库需要能解析指定料号。

预期两条网络各有两个引脚。已测试的客户端对默认空白图页给出一条画布配置警告，详见验证记录。RC 样件只验证工具操作，尚未生成 TIA 工程。

## 项目结构

| 位置 | 用途 |
| --- | --- |
| [需求](docs/requirements.md) · [架构](docs/architecture.md) · [公式](docs/formulas.md) | 输入条件、模块边界、设计依据与手算基准 |
| [开发路线](ROADMAP.md) · [验收表](docs/acceptance.md) · [变更记录](CHANGELOG.md) | 计划、实测进度及交付要求 |
| [src/optoeda](src/optoeda/) | `core` 负责物理量校验和计算，其余子包按路线图实现 |
| [data](data/) · [examples](examples/) · [tests](tests/) · [outputs](outputs/) | 数据登记说明、示例、测试及本地输出 |

后续由 AI 负责需求澄清与工具编排，Python 负责确定性计算。核心算法统一使用 SI 单位，分别记录理论、仿真及实物验证结果。开发约定见 [AGENTS.md](AGENTS.md)。

## 开发记录

| 日期 | 进展 | 验证范围 |
| --- | --- | --- |
| 2026-12-17 | 初始化 Git 仓库，建立 `main` 分支并配置文件忽略规则 | 本次仅建立版本管理，未提交功能代码 |
| 2026-12-18 | 完成 Python 骨架与 RC 工具验证 | 环境、器件编辑、严格 DRC、网表及反例测试。人工复核待完成 |
| 2026-12-19 | 立项通过，完成阶段 1 计算与示例 | 公式手算、单位、曲线、散粒噪声及异常输入，116 项离线测试通过 |

## 提交约定

- 完成一项可说明的设计决策、功能改动或测试后，及时提交并推送到 GitHub。
- 在提交说明中写明改动目的、验证方法和结果。尚未验证的部分明确标注。
- 在本页汇总重要里程碑，具体变更以 Git 提交历史为准。
