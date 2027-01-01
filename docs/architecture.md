# 系统架构

阶段 0 已验证 Python 工程和嘉立创EDA CLI 可以独立运行。阶段 1 中，[单位入口](../src/optoeda/core/units.py)负责光功率区间和波长换算，[探测器计算](../src/optoeda/core/photodiode.py)仅接受 SI 数值和带来源、条件的采样点。[离线示例](../examples/photodiode.py)负责解析命令行与展示结果。下图描述按[路线图](../ROADMAP.md)逐步实现的模块协作。

```mermaid
flowchart TD
    U["本机 Streamlit 工作台"] -->|中文需求| A["Codex 和 optoeda Skill"]
    U -->|离线表单| V["Session 与 Draft 校验"]
    A -->|optoeda_step| V
    V --> C["光电、TIA 或选型计算"]
    V --> F["只读样本与历史核查"]
    V -->|原始 S0 和两层授权| G["核对前置动作和证据归属"]
    G -->|同版 tia| N["ngspice 等效仿真"]
    G -->|同版 simulate| E["新副本放件、重开与回读"]
    G -->|同版 create 且允许反例| T["独立断脚、对照和复查"]
    C & F & N & E & T --> L["会话事件链和分项证据"]
    L -->|封存| H["只读核查与版本选择"]
    U -->|指定已有记录| H
    H --> B["位号、物料与连接核对"]
    H --> W["真实波形与指标核对"]
    H & B & W --> R["独立交付目录和 ZIP"]
```

## 模块职责

| `src/optoeda/` 下的包 | 负责 | 与其他模块的边界 |
| --- | --- | --- |
| `agent` | 将自然语言整理为结构化需求，选择工具并解释失败原因 | 只传递已校验参数，数值结论引用工具结果 |
| `core` | 物理量与约束校验、光电与 TIA 数值计算 | 输入 SI 数值及量化器件参数，输出结果和假设。独立于网络、界面和 EDA |
| `devices` | 读取 `data/photodiodes/`、`data/opamps/`，按条件筛选 | 区分典型值、保证值及缺失值。把物理参数与证据一起传给计算层 |
| `simulation` | 按设计生成 SPICE 网表，调用 ngspice，解析波形与日志 | 记录模型、单位、节点对应关系及分析状态。仿真失败时保留诊断信息 |
| `eda` | 将设计映射到已验证模板，调用嘉立创EDA CLI，检查保存与回读 | 只编辑新建工程或模板副本，独立比较参数、位号和网络 |
| `report` | 汇总 BOM、理论结果、仿真证据和 EDA 差异 | 保留缺失、告警和失败状态，不替其他模块补算数值 |
| `ui` | 用 Streamlit 收集输入、展示结果与下载入口 | 可替换交互层，复用同一组校验规则与算法 |

Python 3.12 为目标运行环境。Pydantic 负责校验数据边界，NumPy 和 SciPy 用于数值计算，pytest 验证已实现的行为。初期由 Codex Skill 编排工具，独立大模型 API 接入留待后续评估。

## 设计数据如何流转

1. **需求**保留原始输入、单位、缺失项、换算后的 SI 值及输出幅度定义。禁止把缺失数据静默替换成零。
2. **器件证据**随参数传递。记录厂商、订货型号、封装、数据手册版本和页码、测试条件、立创编号及模型可用性。型号或模型无法核实时保留为待核项。
3. **设计结果**包含可追溯的选型、计算值、选用标称值、约束检查及预期连接表。仿真和 EDA 使用同一版设计。更改标称值后重新计算相关指标，防止沿用旧波形或网表。
4. **运行证据**按次写入 `outputs/` 的独立子目录。保留输入快照、工具版本、输出文件和检查结论。公开记录中剔除密钥、账号标识、本机路径及受限模型。

## 阶段 2 实际调用关系

外部工具只需传入 [TIADesignInput](../src/optoeda/core/tia_constraints.py) 或同结构 JSON 对象，调用 [design_tia](../src/optoeda/core/tia.py)。接口与缺参语义见 [TIA 设计说明](tia-design.md)。

1. tia_models 复用 units 和 photodiode 校验单位、功率与可选波长。tia_dc 调用光生电流函数后解直流区间，复核标称和公差角点。
2. tia_compensation 整理 Cin 与反馈支路，估算 GBW。每个外接候选以独立 SmallSignal 调用 tia_frequency，选定后再次求解并导出曲线。
3. tia_noise 复用 shot_noise_density 和频域相量，给出最低光功率处的分源统计。tia_performance 用零光方差和光生方差斜率求两个端点、检测功率和动态范围。
4. tia_constraints 统一判定，tia 对局部备选重走计算链。结果保存输入及模型。核心层不主动调用器件库和仿真层。
5. examples/tia_design.py 和 examples/tia_sweep.py 负责文件和中文图表。核心层不读写目录、不联网、不导入 Matplotlib。

## 阶段 3 实际调用关系

1. [catalog](../src/optoeda/devices/catalog.py) 从显式 data 路径加载器件，校验字段、来源、条件、重复标识和单位。库以内容指纹标识，未打进 Python wheel。
2. [matching](../src/optoeda/devices/matching.py) 校验 FrontendRequest，列出澄清项，按电极计算标称反偏。复用 PowerRange、wavelength_to_m、ResponsivityCurve、photocurrent 和 quantum_efficiency，按测试工作点组装 OpAmpParameters 和 InputCapacitance。
3. [selection](../src/optoeda/devices/selection.py) 的 select_frontend 遍历 PIN 与运放组合。每次独立构造 TIADesignInput，调用 `design_tia(..., alternatives=False)`，禁止把核心的假设备选当作真实器件。保留原始检查、失败输入、已给角点和每次重算摘要。
4. [命令行](../examples/frontend.py) 负责案例、导出和敏感性复算。[绘图](../examples/frontend_plots.py) 只在指定 `--plots` 时加载。阶段 1、2 的 core 接口及原始示例未变。后续仿真需另行验证模型、端序与加载条件。

## 阶段 4 实际调用关系

1. [binding](../src/optoeda/simulation/binding.py) 按请求、库指纹和唯一型号对重放选择。比较原行、复算摘要和固定阻容解。显式修改按独立变体留存。阶段 2 输入从 [netlist](../src/optoeda/simulation/netlist.py) 的 freeze_design 进入。
2. [study](../src/optoeda/simulation/study.py) 验证快照，先取三点 DC，再把各自可用工作点交给 .tf、AC、瞬态和噪声。只有噪声依赖独立电阻标定。各项保留独立状态及粗细网格检查。诊断允许保留已知设计失败，不签发工程合格。
3. netlist 只将有限 SI 参数写入固定模板。[vendor](../src/optoeda/simulation/vendor.py) 限定本地原件指纹和端序，单独预验证。[runner](../src/optoeda/simulation/runner.py) 隔离进程、日志和 ASCII raw。[measure](../src/optoeda/simulation/measure.py) 从原始向量提取带单位的指标和对照列。
4. [spice.py](../examples/spice.py) 负责命令行、案例、文件及失败摘要，[spice_plots.py](../examples/spice_plots.py) 只读本轮数据。[check_spice.py](../examples/check_spice.py) 独立重跑。core 与 devices 不依赖仿真包。阶段 5 在此基础上核对实际物料、符号和焊盘。

## 阶段 5 实际调用关系

1. [design.py](../src/optoeda/eda/design.py) 从源码重放。指定同轮输入时校对固定值、库指纹、模型端点与仿真结果，记录文件摘要和风险。Pydantic 的冻结对象保留单位及来源。只有四个评审案例进入本地流程。
2. [topology.py](../src/optoeda/eda/topology.py) 在写入前产生端子表、节点反向索引、物料和图面标注。[check.py](../src/optoeda/eda/check.py) 离线解析原生 2.0.0 网表和独立回读，保留原文、脚状态与结构化差异。布线逻辑不参与生成预期。
3. [project.py](../src/optoeda/eda/project.py) 验证关闭的文件夹工程、入口、图页和复制前后文件摘要。[session.py](../src/optoeda/eda/session.py) 固定会话、文件夹和图页，每次操作独立打开与关闭。[tia.js](../examples/eda/tia.js) 负责库查询、几何布线、文字、编辑器导出和等待落盘。
4. [tia.py](../examples/eda/tia.py) 调用 [workflow.py](../src/optoeda/eda/workflow.py) 编排新副本和证据。离线命令与实机命令显式分开。真实客户端只在生成、重开及反例时需要。重开导出失败和检出故障有不同退出码。下游可以读 [summary.json 字段说明](eda.md)，不能据命令成功自行将 `qualified` 改为真。

## 阶段 6 实际调用关系

1. [agent.py](../examples/agent.py) 将操作员输入与模型参数分开。通过 [host.py](../src/optoeda/agent/host.py) 建立本地 Codex app-server stdio，按绝对位置、repo 和 enabled 核实 [Skill](../.agents/skills/optoeda/SKILL.md)。将正文交给临时隔离线程，注册单个动态函数 optoeda_step。核实模型与提供方，逐条处理同一线程和轮次的调用。外层 CLI 负责启动，Skill 自身不启动其他模型。
2. [session.py](../src/optoeda/agent/session.py) 将模型选择的动作、补丁和简短用途交给 Pydantic。输入草稿由 [quantities.py](../src/optoeda/agent/quantities.py) 管理。变更升级版本，清除旧依赖。每轮独立授权，拒绝模型传递权限。调用标识重复时仅返回原回执，跨轮重复实验须复核证据。
3. [design.py](../src/optoeda/agent/design.py) 调用阶段 1–3。参数不足以建立正式请求时先返回澄清项。工具返回决定下一次模型决策。无合格项、已知失败和缺证分别保留。
4. [lab.py](../src/optoeda/agent/lab.py) 将成功复算绑定至 S0，再调用阶段 4 的 spice.run 和阶段 5 的 workflow.execute。[lab_evidence.py](../src/optoeda/agent/lab_evidence.py) 校验同轮固定解、真实进程、波形、重开页、DRC 和反例。只有成功核对的演示图才可作为专用反例来源。候选图仅可解释历史。
5. [record.py](../src/optoeda/agent/record.py) 在独立目录保留可追溯的用户轮次、动作、结果、正文和停止状态。离线核查不恢复原授权，不执行外部工具。权限和超时详见[使用说明](agent.md)。

## 阶段 7 的界面和交付

1. [应用入口](../examples/app.py)调用 [views](../src/optoeda/ui/views.py)。[forms](../src/optoeda/ui/forms.py)将显式字段交给 Draft 校验。[theme](../src/optoeda/ui/theme.py)处理格式、图形和展示单位。首页光生电流预览复用 evaluate。样例与参数表单都不会启动模型。
2. 每个 Streamlit 浏览器会话各自持有一个 [Desk](../src/optoeda/ui/service.py)。离线提交单独封存。中文提交前消费本次表单标识并检查 revision。活动对话复用当前 Session 和临时模型线程。互斥锁阻止重叠提交，另一把进程内锁串行处理使用标准输出重定向的实验适配器。带实机授权的请求在同机临时独占绑定回环端口 49721，不监听。此锁只协调使用相同机制的工作台，其他 CLI 或用户操作仍要单独核对。
3. [archive](../src/optoeda/report/archive.py)区分未封存预览和只读核查。正式导出先用 record.replay 比对复算结果、事件链、明细和成功动作回执，再核对封存状态、补丁、事件顺序和版本。报告数值取自已保存的记录。草稿 fingerprint、器件库版本、固定解 snapshot_sha256 和封存链末端 seal_sha256 分别核对，不能互相替代。
4. [bom](../src/optoeda/report/bom.py)以位号关联设计、预期、回读、原生网表和逐脚差异，区分物料与连接。[wave](../src/optoeda/report/wave.py)检查本版仿真的日志、波形和摘要，保留极值。[html](../src/optoeda/report/html.py)生成中文指标表、风险和可打印报告。没有实验时保留缺项和现有结果。
5. [导出命令](../examples/delivery.py)和工作台共用 [delivery](../src/optoeda/report/delivery.py) 与 [privacy](../src/optoeda/report/privacy.py)。挑选结构化字段、过滤敏感内容，固定文件名构建压缩包。在独立临时目录回读文件，再次核查源记录后才改名为正式交付目录。文件摘要用于检查一致性，不能证明身份。见[使用说明](ui.md)、[物料规则](bom.md)和[报告格式](report.md)。

## 关键风险与处理

| 风险 | 检查与处理 |
| --- | --- |
| AI 误解单位或电压基准 | 对含义不明的需求追问。用等价单位、边界值、非法值及手算结果做回归测试 |
| 器件条件不匹配 | 核对偏压、温度、波长及负载。超出数据覆盖范围时中止受影响的选型，提示缺少的证据 |
| 理想跨阻增益满足，实际电路饱和或不稳定 | 分别检查共模、输出摆幅、总输入电容与补偿。用交流及瞬态验证动态性能，注明模型限制 |
| ngspice 缺少模型、超时或不收敛 | 同时检查退出状态、日志和所需数值序列。失败的分析项不得以理论曲线代替 |
| CLI 版本变化或文件尚未持久化 | 按已安装版本检查帮助和连接状态。等待写入完成，关闭并重开测试工程后再核对 |
| 原理图外观正确但引脚漏接或短接 | 从设计预先给出每个网络的 `位号.引脚号` 集合，与导出网表逐项比对。忽略无意义的自动命名差异，单独核对指定网络名、电源、地和未连接脚。最后人工复核 |

任何工具失败都应指出受影响的步骤、可复现条件及仍然有效的结果。默认测试保持离线可运行，真实外部工具验证单独执行并记录版本。
