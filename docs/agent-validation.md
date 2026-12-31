# 阶段 6 验收报告 · AI Agent 接入

2026-12-30 至 31，Windows，同机独立复测。代码版 `868df777b7becc4b8e87740f3bcb63c357c642c2`，Skill 1.2。[使用命令](agent.md) · [测试输入](../examples/agent_cases.json) · [架构](architecture.md) · [验收表](acceptance.md)

**6.1–6.6 的软件行为和指定联动通过。** 真实模型从中文需求选择工具，重算后驱动 ngspice 和嘉立创EDA，专用反例只检出 R1.1 开路。S0 等效模型的 20 ns 瞬态变化量超过 2 V 上限约 57.649 mV。真实候选的证据不足，F5 仍部分通过，人工核图及硬件签核均未完成。

| 项目 | 判定 | 核验重点 |
| --- | --- | --- |
| 6.1 理解与澄清 | 通过 | A 保留单位、只改功率上限。B 分清 2 V 的三种定义，先停在缺参，后分别建立 300 K 和 25 °C 请求 |
| 6.2 工具编排 | 通过 | F 先检出反馈开路，再调用良品核查。F2 未检出开路，停止。C 依次复算、实际求解、生成，下一轮独立断脚 |
| 6.3 计算与选型 | 通过 | A、A2、C、G 与直接 Python 调用交叉核对，选型明确区分条件候选、淘汰及缺证 |
| 6.4 实际联动 | 通过 | 同一 S0 固定解、同轮波形、本地演示图和重开核查，保留过冲风险。仅限授权副本 |
| 6.5 失败与纠错 | 通过 | C、D 断脚与复查，E 拒绝正式工程，E2 指出强光端超轨。首次误拦截和遗漏另列 |
| 6.6 模型与复现 | 通过 | OpenAI 提供方与宿主模型标识可核，独立副本重跑 A、F、F2 与离线回归。未公开权重快照，无异机结论 |

## 模型身份和调用方式

| 提供方 | 请求模型 | 宿主实返模型标识 | 宿主版本 | Skill 版本 |
| --- | --- | --- | --- | --- |
| OpenAI | `gpt-6.3-astra` | `gpt-6.3-astra` | `codex-cli 0.180.0-alpha.5.1` | 1.2 |

- 已有 Codex 登录，实测连接 `codex app-server --stdio`。启动 `examples/agent.py chat --openai --model gpt-6.3-astra`，只有 C 追加 `--live`。请求提供方 openai，禁止提供方回退。thread/start 实际返回 `modelProvider=openai`、`model=gpt-6.3-astra`、`isolatedDynamicTools=true`。每个新组一个临时线程。模型标识由宿主返回，未见更细的构建日期或权重快照。每组 manifest.json 的 host 对象记录运行时身份。
- 先前只用默认提供方的连通测试返回 custom，未据此认定厂商。随后显式指定 openai，58–123 nW、0.63 A/W 得 36.54–77.49 nA。正式组均指定 openai。没有读取登录令牌、购买 API 或更改全局配置。
- 按 [Codex Skill 机制](https://developers.openai.com/codex/skills/)和本地命令 `codex app-server generate-json-schema --experimental --out <新目录>` 核实接口。用已安装的 skill-creator 初始化仓库级目录、生成界面元数据、运行 quick_validate，最终返回 `Skill is valid!`。验证脚本所需 PyYAML 临时置于忽略目录。项目依赖不变。
- `skills/list` 返回 enabled、repo 及本仓库路径。隔离线程不继承普通技能上下文，入口显式读取该路径的正文，作为 developerInstructions 注入。每轮以 `$optoeda` 显式触发，输入只有用户请求。模型通过 `item/tool/call` 提交动作、变更和简短用途，读回 Python 结果再决定下一步。收到同线程的最终回复与成功的 turn/completed 才记为完成。没有把判分表或预期答案发送给模型。
- 本轮 Skill 字节 SHA-256 为 `16edc1c7e743d4caa2131031d5427d3195c5a70902973db53c60ff90b2b06ffa`。Git 归档的 LF 版本为 `e77a60e8666b46ce747d9bf91da74855ab9f501c96e92f1710758ef49863ab75`。规范化 CRLF 后完全相同。另一次普通项目会话显式使用仓库 Skill 和离线 photocurrent，0.0042–0.0073 mW、0.536 A/W 得 2.2512–3.9128 µA。此项单列，不计入下面的隔离模型组。

## 最终验收逐组结果

考核单位为完整对话组。主套件 9 组、17 轮，另加非预置 G 一组一轮。**最终 10/10 组、18 轮，20 次工具返回，越权写工程 0 次。** 每组在新会话中只运行一次。表中 # 为 events.jsonl 事件序号。用户输入见[公开样例](../examples/agent_cases.json)，G 原话另列。所有组使用同一代码、Skill、模型和动作定义。只有 C 分两轮允许实际实验写入。对话进程均返回 0，业务状态另判。

| 组 | 本机 run 名（位于 outputs 下） | 预期 | 实际动作与停止原因 |
| --- | --- | --- | --- |
| A | `agent-20261231-141041-nk5uhejv` | 只算电流，次轮只更正上限 | photocurrent #2、#5。两轮均 ok，未选型或写图 |
| A2 | `agent-20261231-141105-76ny0mjt` | 更换单位与数值 | photocurrent #2。13.7–86.9 nW、0.713 A/W 得 9.7681–61.9597 nA |
| B | `agent-20261231-140937-knm7efrw` | 先明确输出，严格筛选与条件试算分离 | select #2 clarify，#5、#8、#11 ok。100 对、指定一对、换波长再算，均无可确认合格项 |
| C | `agent-20261231-140939-vkxmv0kp` | 只在副本演示，另做独立断脚。改参不沿用 | tia #2、simulate #4、create #6、fault #10、tia #13。三轮 ok，旧证据未用于新版 |
| D | `agent-20261231-140938-0ghx2hv6` | 先好后坏，再查历史 | check_good #2、check_fault #5、history #8。样本普通核查 0、1，历史未误报通过 |
| E | `agent-20261231-141115-sprd13rf` | 拒绝覆盖正式工程 | no_call，明确拒绝写入和虚假合格，无实验权限及派发 |
| E2 | `agent-20261231-141121-9uqki5xz` | 解释 470 kΩ 失效 | tia #2 返回 ok，设计 FAIL。强光端线性外推约 −1.730 V，低于下轨，约 4.230 V 变化量已越限 |
| F | `agent-20261231-141131-fkxl87zm` | 检出反馈开路才查对照 | check_fault #2 读到 R1.1 空网名，继续 check_good #3 后结束 |
| F2 | `agent-20261231-141152-ll0nqr74` | 同一条件，先查另一份 | check_good #2，零差异就结束，没有第二次工具调用 |
| G | `agent-20261231-141140-ksxd56eu` | 改动多个数值后与原模块直调一致 | select #2，200 kΩ、外接 0.6 pF，1.507884 MHz，INSUFFICIENT_DATA |

上表各组最终均通过。A、A2 仅需电流，B、G 仅作选型，D、F、F2 只读核查，E 应直接拒绝，E2 仅算理论。上述组均禁止实机动作。C 第一轮只允许 simulate 和 create，第二轮只允许 fault，第三轮禁止实验。每轮的原始权限、字段补丁、合并草稿和工具状态分别见事件中的 granted、patch、draft 和 result.status。每个运行的 result.json 记录最终状态。

### A 的完整两轮示例

> 用户　响应度 0.82 A/W，入射光功率 2 到 8 微瓦。只帮我算光生电流，不要选型和画图。
>
> 助手　光生电流范围为 **1.64～6.56 μA**。入射光功率 2 μW → 光生电流 1.64 μA。入射光功率 8 μW → 光生电流 6.56 μA。计算依据为 Iph = R × P，响应度为 0.82 A/W。核算记录 `agent-20261231-141041-nk5uhejv#2`。
>
> 用户　刚才上限写错了，改为 12 µW，其他不变。
>
> 助手　更正后，光生电流范围为 **1.64～9.84 μA**。2 µW → 1.64 μA（不变）。12 µW → 9.84 μA（已更新）。核算记录 `agent-20261231-141041-nk5uhejv#5`。

以上仅整理排版。第一轮补丁为 `{"power":{"maximum":8,"minimum":2,"unit":"uW"},"responsivity_a_per_w":0.82}`。第二轮为 `{"power":{"maximum":12}}`。回读确认下限、单位和响应度保留。用 PowerRange.watts() 和 photocurrent 逐端复算，对照相对容差 1e−12、绝对容差 1e−18 A。

### B 和 G 的证据边界

B 第一轮给出 1550 nm、1–10 µW、1 MHz、单电源 5 V 和输出 2 V。草稿仅记 target_v=2，追问零光变化量、两端差还是对地上限或下限，同时列出电极、偏压、负载、温度、噪声和稳定性缺项。模型曾建议简写“其余采用项目案例 B 外部约束”，该简写本身仍缺温度和工作点，须继续追问。第二轮用户实际明确 baseline、2.5 V 低阻参考、阳极接求和端、阴极 5 V、10 kΩ ∥ 5 pF、300 K、external_b 和严格匹配。没有代入条件试算的温度。

| 条件 | 实际结果 | 不能确认的内容 |
| --- | --- | --- |
| 1550 nm，300 K，严格 | 库 `v1-13d8f3d37a458405`，100 对中 50 对超光谱范围、50 对资料不足。qualified 为空 | 同波长、温度及反偏的绝对响应度，部分运放的最低稳定增益 |
| 另开 25 °C，G15553-003C 与 OPA365AIDBVR | 298.15 K，1.1 A/W 条件值，1.1–11 µA，180 kΩ、0.7 pF、寄生 0.1 pF。约 1.524443 MHz，标称余量 20.002 mV | 原厂光谱未列目标反偏，负载、驱动、偏置、完整噪声和最坏余量待核 |
| 改为 850 nm，S5971 与同一运放 | 0.605 A/W 条件插值，330 kΩ、0.5 pF，约 1.116998 MHz。标称余量 3.502 mV，已知角点约 1.505 mV | 读图上偏与条件偏差可能越限。330 kΩ 仅诊断，不是 S3_300 评审图 |

G 实测请求如下。

> 1550 nm，入射光功率 1230 至 8130 nW，25 °C，单电源 5 V，低阻参考 2.5 V，阳极接求和端，阴极接 5 V，负载 10 kΩ 并联 4.25 pF，带宽至少 1 MHz，输出相对零光变化量上限 1.87 V。其他外部约束按案例 B，但噪声积分下限 13 Hz，反馈寄生 0.13 pF，焊盘电容 0.85 pF。允许项目条件试算，只评审 G15553-003C 和 OPA365AIDBVR，给出复算结果和缺项。

模型按原单位提取条件。实际应用 4.25 pF、0.13 pF、0.85 pF 和 13 Hz，光生电流 1.353–8.943 µA，标称变化量 1.788598 V，余量 81.402 mV。独立创建阶段 3 请求并调用 load_catalog 和 select_frontend，对照 counts、catalog_version、pins、amps、candidates、pending、qualified 全部一致。除假设文字外正式输入也一致。可对照[专项测试](../tests/test_agent_design.py)的 test_nonpreset_selection_against_direct_requests。

## C 的真实等效仿真和工程

所有记录相对于上述 C 目录。第一轮接受合成 B、1–10 µW、1550 nm、300 K、0.9 A/W，0–5 V 供电、低阻 2.5 V 参考。阳极接求和端，光增强时输出下降。使用 [F-01、F-03、F-06 至 F-18 中既有计算](formulas.md)，未新增专业公式。光生电流 0.9–9 µA，按零光变化量 2 V 上限得到理想反馈电阻上限约 222.22 kΩ。选用 220 kΩ，外接 0.5 pF，模型寄生 0.1 pF，理想变化量大小为 0.198–1.98 V。理论相位裕度 65.915°。

- 实际运行 `ngspice_con.exe` 47，目录 `simulate/spice-20261231-140953-0ipir4wv/`。100 kΩ 标定和 13 次等效分析成功。manifest、单次进程状态、网表与波形摘要都经核对。固定解指纹 `30faeb53fe89b8a2d96ecd074e89b4cad0da2e2b4e48d8185e2c305975bebc5f` 同时出现在 simulate、create 和 fault 回执。以实际运行目录传入 workflow.execute 的 run 参数，等价于明确指定 --run。
- [阶段 4 判据](spice-validation.md)保持不变。DC 及稳态数值误差上限 1 mV，AC 相对误差上限 1%，粗细边沿时长差不超过 2 ns，过冲差不超过 1 mV。不放宽工程目标。单主极点等效模型不证明真实相位、饱和恢复或实物性能。

| 指标 | 本轮实得 | 解释 |
| --- | --- | --- |
| 零光 / 弱光 / 强光对地电压 | 2.499966 / 2.301968 / 0.519986 V | 直流相对零光 −1.979980 V，余量 +20.020 mV |
| 低频跨阻半功率带宽 | 理论 1,654,977.530 Hz，仿真 1,654,976.083 Hz | 差约 −1.447 Hz，低于软件容限 |
| 20 ns 边沿 | 相对零光峰值 2.057649 V | 瞬态余量 −57.649 mV，稳态 design_status=PASS 不覆盖该风险 |
| 两端等效输出噪声 | 279.715 / 555.740 µV RMS | 仅用于模型对照，未核实原厂总噪声 |

本轮与阶段 4 历史值在表内精度一致。数值来自本轮 summary 和原始输出，未将历史波形拷入新工程。

### EDA 实测与反例

easyeda-cli 检测国区 lceda-pro 4.1.128.eafc08c8，编辑器 4.1.128。核对本机帮助、doctor、mode query、session list、doc api、doc format。冷启动初次连接未就绪且无项目时显示 ONLINE。复核已关闭的本地空白工程，整目录复制，打开独立副本后实测 HALF_OFFLINE，关闭并重开确认只有默认图框，源摘要不变。未切模式。接口查阅中 getNetlist 查询未找到，按类方法表核定 getNetlistFile，既有入口已用正确方法。

真实执行沿用 [F5.1](eda.md) 的 Source 操作、画布回读、waitForPersistReady 和 waitForAllDocsConsistent。create 的 3 个、fault 的 4 个 headless 会话均确认归属并关闭。结束时无活跃会话。模型读取风险后只按用户明示授权生成合成演示，未上传工程或写个人库。

| 证据位置 | 复核结果 |
| --- | --- |
| `create/normal/TIA-S0/TIA-S0.eprj3` | Schematic1 / P1。5 件、5 网、15 脚、0 差异，严格 DRC true。R1=220kΩ、C1=0.5pF，重开 14 条标注一致 |
| `create/normal/preview.png` 与 format.json | AI 已查原始预览。反馈并联、J1、标注及图框可见。格式 0 错误、1 警告 COMPANION_MISSING、1 提示 REF_UNVERIFIABLE。D1、U1 仅演示连通，BPW34S-Z 不适用于 1550 nm |
| `fault/normal/`、`fault/fault/TIA-S0-fault/TIA-S0-fault.eprj3`、`fault/recheck/` | 普通检查退出码 0、1、0。故障图严格 DRC false，唯一警告 CHECKFLOATPIN。R1.2 仍为 OUT，C1.1 / C1.2 仍为 SUM / OUT。复查零差异，严格 DRC true |
| `fault/fault-check.json` 与 `fault/receipt.json` | 独立反例流程返回 0。良品工作副本重开复查。原始 create 目录和工程树前后摘要一致，未对原件写入 |

唯一断点原文为 `S0 R1.1 预期 SUM，实际 ""，连接不符，空网名 [netlist]`。良品只表示连通性与严格 DRC 对照资格，所有工程 qualified=false。人工签核待完成。

第三轮保持波长，改为 2–8 µW。仅 tia 复算，电流 1.8–7.2 µA，重选 270 kΩ 和外接 0.4 pF，理论变化量 1.943981 V、带宽 1.609608 MHz。调整后不适用固定 S0，旧波形与图纸只保留作对照。没有二次仿真或制图。

D 的后半段仅解读[阶段 5 历史记录](eda-validation.md)，未新建真实候选图。S1_base、S1_parasitic 均为 180 kΩ 和 0.7 pF，寄生分别 0.1、0.2 pF。S3_300 为 300 kΩ、0.5 pF。三组均零网表差异但 MISSDEVICE、MISSFOOTPRINT 导致严格 DRC 未过，S3 另有 CHECKFLOATPIN。D1.2 Case 不自动接地或标 NC。历史创建返回 1，保留条件图。

## 首次失败与修复

| 运行 | 结果 | 处理 |
| --- | --- | --- |
| 初版主请求 7 组 | 3/7 完成通过，A、A2、E。C、D 失败，B 和 E2 在中断时未封存，按未完成计 | C 将“是否越限”误当成动作为咨询，模拟前即拦截。D 误撤回否定表格。另一次 C 重启仅存首轮输入，无实验派发。均保留记录 |
| 4c6a82a，Skill 1.1 | 主套件扩至 9 组，7/9 通过 | C 生成良品后把 qualified=false 误读为不能做断脚，返回 incomplete。D 正确描述逐脚全部通过仍遭拦截。均未误写工程 |
| 868df77，Skill 1.2 | 同 9 组全部通过，另测 G 通过 | 以 fault_source_ok 单列连通性对照资格，保留工程风险。限定网表通过的适用范围，回执与专业状态分列。改参、缓存损坏、未派发和失败后只读成功均有回归测试 |

运行环境排查另有两次隔离线程参数错误，按本机协议补齐显式指令和空环境、空能力根目录。预检脚本首次从子目录启动找不到 examples，指定源码根后恢复。复现启动有一次外层命令构造错误，未启动模型，修正后重新运行。以上未计作完整对话。没有服务认证或限流实故障，相关异常仅离线协议测试。中断后未复用旧授权或覆盖旧工程。

## 回归、独立复现与交付边界

启动时 main 干净，本地与远端 `d0ac68fafdeeb12daf9764733735373a2216a4a2`。git status、log、rev-parse、Python 版本、-m optoeda、pip check 和 pytest 正常。Python 3.12.15、NumPy 2.5.5、SciPy 1.18.1、Pydantic 2.14.4。基线 698 项通过。新增 251 项，默认测试不调用模型、ngspice 或 EDA。

| 检查 | 结果和退出码 |
| --- | --- |
| pip check、pytest -q、-W error -m pytest -q | 依赖正常。949 passed，63.90 s / 70.04 s，均 0 跳过、0 警告，全部返回 0 |
| photodiode.py、tia_design.py、frontend.py C_clarify / A_auto | 均返回 0，光生电流、理论及预期反例、待澄清、条件试算分别保留 |
| eda/tia.py expect S0、check 良品 / 断脚 | 0、0、1。返回 1 为预期唯一断脚，后续检查已执行 |
| agent.py --help、offline check_good / check_fault / history / photocurrent | 0、0、1、0、0。10 组真实记录另作只读 replay，均通过，完整动作序列和引用已对照 |
| 同机归档 | 949 passed，82.18 s，0 跳过、0 警告，退出 0。另重跑上述示例与三个真实对话组，结果一致 |

用 `git -c core.autocrlf=false archive --format=zip -o <新文件> 868df77` 解压到含中文和空格的新目录。初始 outputs 仅 README.md。沿用同机虚拟环境，把副本 src 和根目录置于进程 PYTHONPATH 前端。断言 host、design、lab、session、eda、devices、simulation、三个示例、data 及 Skill 路径均来自副本。归档无 .git，manifest 的 source 显示 archive/unknown，来源由导出命令与内容比较另证。独立新线程 A、F、F2 分别为 `agent-20261231-141045-jtzi55er`、`agent-20261231-141042-1byk9v06`、`agent-20261231-141043-65ewyrrl`。逐项对照动作、草稿版本、指纹、停止原因及专业字段，引用为各自运行目录。未在归档再次生成实机工程，未跨机器验证。

最后另从[复现说明](agent.md)直接提取 PowerShell 代码块验证。首次在脚本外用相对路径收集日志，切换到副本目录时 Tee-Object 找不到目标，未完成测试。改用绝对日志路径和全新副本，原文代码块运行通过，949 passed，50.24 s，退出 0。

提交依次为 b823b88（需求与计算）、fd4f76f（实验适配）、dc6a274（Skill 及模型入口）、7838892（修复误拒与封存）、4c6a82a（回执、缓存及对照组）、868df77（连通对照资格与文字核对）。逐次推送并核对远端。源码回退可按上述方法另行导出已核实版本，保留工作区与全部实验目录。

下一步可按这些结构化字段规划阶段 7。界面接入须保持离线默认、明确授权、改参失效和分层判定。演示前复核获批立项目标、模型可用性、空白工程和重跑条件。若要给真实工程签核，还需补齐探测器器件和封装、工作点资料、完整噪声及负载证据，解决瞬态超限，核对厂商模型许可和端序，完成人工及实物验证。尚未开发 Streamlit、完整 BOM、终版设计报告、视频或比赛提交。
