# OptoEDA · 光电探测前端设计工作台

光电工程师可以在同一页输入入射光功率、波长和电路约束，核算光生电流，筛选 PIN 与运放，设计跨阻放大器（TIA）。有模型授权时，可让 AI 助手追问缺项、调用工具、解释限制。工作台按设计版本展示结果，并生成中文报告、位号映射、BOM 和 ZIP。

**工程边界**　合成 B（S0）的 20 ns 边沿在[既有等效仿真](docs/spice-validation.md)中越过 2 V 变化量上限约 57.65 mV。图上 BPW34S-Z 只演示极性，不能证明 1550 nm 探测性能。真实候选的工作点、封装、完整噪声和厂商模型仍有缺口，尚无人工签核和实物验证。**禁止据演示结果采购或投板。**

[工作台手册](docs/ui.md) · [物料口径](docs/bom.md) · [报告与下载包](docs/report.md) · [目标验收表](docs/acceptance.md) · [变更记录](CHANGELOG.md)

参赛话题　#嘉立创EDA AI生态热身赛

[阶段 7 与项目总验收](docs/stage7-validation.md) · [实录分镜与逐句解说](docs/demo.md) · [参赛核对单](docs/contest.md) · 视频待发布

<details>
<summary>查看离线工作台实测截图</summary>

![离线设计，根据响应度和入射光功率计算光生电流](docs/images/workbench.png)

</details>

## 安装与启动

在 Windows PowerShell 中进入完整源码仓库根目录，保留 `data/`、`examples/`、`tests/fixtures/` 和 `.agents/`。首次安装需要 Python 3.12 和可用的依赖源。运行 `py -0p` 查看启动器标签。以下使用 Astral 的 3.12.15，如列出的是标准标签，换为 `py -3.12 -m venv .venv`。已有匹配的项目环境可跳过创建步骤。

```powershell
py -0p
py -V:Astral/CPython3.12.15 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -i https://pypi.org/simple -e ".[dev,ui]"
& $py -m pip check
& $py -m optoeda
```

`dev` 提供 pytest，`ui` 提供 Streamlit 1.68 至 2.0 之前的版本。仅运行命令行可安装 `.[dev]`。阶段 2–4 的 Matplotlib 绘图脚本另需 `plot`。工作台默认不需要模型账号、ngspice 或嘉立创EDA。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 -m streamlit run examples/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false --server.fileWatcherType none
```

打开 [http://127.0.0.1:8501](http://127.0.0.1:8501)，选择 **离线设计 → 装载可编辑案例 → 计算并封存 → 交付下载 → 生成交付包**。记下运行编号和版本，下载完整 ZIP。解压后打开 `report.html`，支持离线阅读和打印。端口占用时同时修改命令和地址中的端口号。退出前先结束 AI 会话，待工具完成，再在启动终端按 Ctrl+C。

## 三个独立离线案例

下表中的 A、B、C 对应本节三个操作，均可在全新安装后单独运行。真实对话案例编号另见 [agent_cases.json](examples/agent_cases.json)。

| 案例 | 工作台案例及输入 | 预期与核查要点 |
| --- | --- | --- |
| A · 估算 PIN 电流 | 光生电流，1–10 µW、0.9 A/W | 0.9–9 µA。CLI 的 `current_a` 单位为 A。将上限改为 8 µW 时上限电流为 7.2 µA |
| B · 设计 TIA | 合成 TIA，保留案例 B 预设，1550 nm、300 K、单电源 5 V、参考 2.5 V | 理想 Rf 上限约 222.22 kΩ，选 220 kΩ，外接 Cf 0.5 pF，寄生 0.1 pF，理论带宽约 1.655 MHz。只做理论计算 |
| C · 查反馈开路 | 断脚核查，读取仓库脱敏网表与回读样本 | R1.1 预期 SUM，实为空网，C1 仍跨 SUM 和 OUT。普通检查退出 1 表示检出差异。换良品核查应为 0。未执行 DRC |

也可在另一个 PowerShell 终端进入同一仓库，逐项运行。前半段分别计算并封存，循环按本轮实际编号和版本导出三份文件包。若只跑其中一项，请在循环中只保留对应变量。

```powershell
$py = ".\.venv\Scripts\python.exe"
$a = '{"power":{"minimum":1,"maximum":10,"unit":"uW"},"responsivity_a_per_w":0.9}' | & $py -X utf8 examples/agent.py offline photocurrent --patch - | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw "光电计算失败" }
$a.current_a
$b = '{"preset":"synthetic_b"}' | & $py -X utf8 examples/agent.py offline tia --patch - | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw "合成 TIA 计算失败" }
$b.metrics
$c = & $py -X utf8 examples/agent.py offline check_fault | ConvertFrom-Json
if ($LASTEXITCODE -ne 1) { throw "未按预期检出断脚" }
$c.diagnostic
$c.feedback.C1
foreach ($case in @($a, $b, $c)) {
    $pack = & $py -X utf8 examples/delivery.py export $case.run --revision $case.revision | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw "源记录或报告导出异常" }
    $zip = Join-Path $pack.directory "delivery.zip"
    & $py -X utf8 examples/delivery.py verify $zip
    if ($LASTEXITCODE -ne 0) { throw "文件校验失败" }
    Write-Output $zip
}
```

每项计算在 `outputs/agent-*/` 保存本机记录，导出在独立的 `outputs/delivery-*/` 写入 7 份文件及其 ZIP。核验成功输出清单并返回 0。`qualified=false` 表明工程未签核。A、B 没有实机工程，物料 CSV 只有表头。C 的清单标明离线样本，缺少纳入标记的物料列为待核。用 **只读复核** 输入 `$a.run` 所对应的编号即可再次查看，不要输入路径。

另可选择 **器件选型**，保持 1550 nm、300 K、严格匹配。当前库 100 对中 50 对淘汰、50 对证据不足，合格项为空。对照命令为 `& $py -X utf8 examples/frontend.py --case A_auto_300K`。默认回归用 `& $py -m pytest -q`，严格检查用 `& $py -W error -m pytest -q`。两者都无需外部服务，验收 UI 时请安装 `ui`，单独报告任何跳过项。

## 真实助手与实机演示

- **中文对话**　在已登录且有模型授权的 Codex 环境中选择 **AI 助手**。发送“响应度 0.82 A/W，入射光功率 2 到 8 微瓦。只帮我算光生电流，不要选型和画图。”再发送“刚才上限写错了，改为 12 µW，其他不变。”上限应从 6.56 变为 9.84 µA。点 **结束并核查** 后切换版本。工作台请求 OpenAI `gpt-6.3-astra`，通过仓库 [optoeda Skill](.agents/skills/optoeda/SKILL.md) 调用 Python 工具。先核对实际宿主与回执，调用会使用模型额度。
- **S0 实验**　仅供已授权的本机操作员。需 ngspice 控制台、已连接并处于 `HALF_OFFLINE` 的国区嘉立创EDA专业版、可查询的系统库及已关闭的空白文件夹工程完整副本。按[操作手册](docs/ui.md)核对后，在专用终端设置 `$env:OPTOEDA_LIVE="1"` 再启动工作台。逐轮另行勾选授权。图纸必须在另一个完整副本中编辑，避免破坏封存记录。
- **故障恢复**　模型未就绪时可切回离线设计。核验失败时对照运行编号、源码和完整原目录。遇写入超时或掉线，先查会话、磁盘与工具回执，禁止重复提交或改写证据。

## 各阶段入口与证据

| 模块 | 运行及证据 |
| --- | --- |
| RC 与 PIN 基础 | [RC 验证](docs/eda-stage0.md) · [光电 CLI](examples/photodiode.py) · [公式和手算](docs/formulas.md) |
| 跨阻设计与反馈补偿 | [接口](docs/tia-design.md) · [四组案例](docs/tia-validation.md) |
| 真实器件筛选 | [运行说明](docs/frontend.md) · [资料与页码](docs/device-sources.md) · [验证](docs/frontend-validation.md) |
| ngspice | [运行说明](docs/spice.md) · [模型许可](docs/spice-models.md) · [等效验证](docs/spice-validation.md) |
| 嘉立创EDA | [空白副本和工具命令](docs/eda.md) · [器件映射](docs/eda-sources.md) · [重开验证](docs/eda-validation.md) |
| Codex 工具编排 | [多轮 CLI 和权限](docs/agent.md) · [真实模型验证](docs/agent-validation.md) |
| 工作台与交付 | [应用入口](examples/app.py) · [导出与核查](examples/delivery.py) · [使用说明](docs/ui.md) |

[需求](docs/requirements.md) · [架构与源码索引](docs/architecture.md) · [开发路线](ROADMAP.md) · [开发约定](AGENTS.md)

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
| 2026-12-31 至 2027-01-01 | 阶段 7 工作台、BOM、中文报告和实录 | 1099 项离线回归、同机干净副本复测与真实浏览器三轮 S0 联调。视频待发布，未正式提交 |

## 提交约定

- 完成一项可说明的设计决策、功能改动或测试后，及时提交并推送到 GitHub。
- 在提交说明中写明改动目的、验证方法和结果。尚未验证的部分明确标注。
- 在本页汇总重要里程碑，具体变更以 Git 提交历史为准。
