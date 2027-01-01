# OptoEDA 参赛核对单

**AI Agent 赛道，准备中，尚未正式提交。** [GitHub 公开仓库](https://github.com/liu00164/OptoEDA) · [开发历史](https://github.com/liu00164/OptoEDA/commits/main/) · [中文 README](../README.md) · [目标验收表](acceptance.md) · [阶段 7 验收](stage7-validation.md) · [演示分镜与解说](demo.md)

本轮独立复现使用 [`e20142027ab2336c2d62eaa2dcf577995d5d972d`](https://github.com/liu00164/OptoEDA/tree/e20142027ab2336c2d62eaa2dcf577995d5d972d) 的完整源码。补充工况确认与夹具校验后，以 [ef55982](https://github.com/liu00164/OptoEDA/tree/ef55982420cd0a9589621743ac1dd099b05c703c) 再次独立安装验证。正式投稿版本待定，视频链接 **待发布**。

## 赛事要求与现有证据

2027-01-01 核对[赛事官网的作品提交要求、模型接入及参赛须知](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)和[官方 FAQ](https://oshwhub.com/article/article_lmhssouw)。报名立项与作品提交窗口均为 2026-12-03 至 **2027-02-12**。提交前复查公告及活动页实际开放状态。

| 核对项 | 当前证据 | 剩余动作 |
| --- | --- | --- |
| 个人参赛、单项目、单赛道 | 项目负责人于 2026-12-19 确认已获批。FAQ 02–04 说明开发起点、赛道及个人报名规则 | 本人核对资格、获批原文及赛道，保留审核记录，不公开账号信息 |
| 赛期新项目与连续开发 | 首次提交 `bc68132` 为 2026-12-17。12 月 18 日验证环境和 RC，12 月 19 日开始光电功能。见[路线图](../ROADMAP.md)、[变更记录](../CHANGELOG.md)和 Git 历史 | 保留完整历史及最终 SHA，提交前从未登录窗口复核源码、依赖说明和链接 |
| 开源交付 | GitHub 标记为 Public。FAQ 10 要求提交时公开源码且评审期间可访问，未指定具体开源协议 | 仓库当前未见 LICENSE 文件。由作者决定许可条款，核对原创性、第三方授权和全部自研源码的公开范围 |
| 中文说明、验收表、至少三个案例 | [README 三例](../README.md#三个独立离线案例)包含安装、运行命令、预期结果及 ZIP 校验。已用同机全新虚拟环境执行 | 记录最终版本与复测版差异，若代码或运行步骤改变则复测相关路径。异机环境未实测 |
| 至少一家具名模型厂商 | OpenAI，实际宿主返回 `gpt-6.3-astra`，`codex-cli 0.180.0-alpha.5.1`，仓库 [optoeda Skill 1.2](../.agents/skills/optoeda/SKILL.md)。[原话](../examples/agent_cases.json)及[重复操作方法](ui.md)可查 | 未获取更细的权重快照。仅计一家。若另测厂商，固定同一作品版本和样例，逐家保留结果 |
| 视频与统一话题 | 分镜覆盖真实输入、条件变化、工具结果、故障、限制与复现。README 和下方简介均保留完整话题 | 取得发布授权后核查成片、简介和访问权限。链接应在整个评审期可用 |
| 正式提交 | 当前无提交回执。FAQ 常见问题 09 单列公开展示与正式提交 | 参赛者在活动页提交并保存回执。提交后持续检查仓库、视频与引用材料能否正常访问 |

## 立项目标对照底稿

仓库未收录获批表原文。下表沿用[项目需求的 F1–F6](requirements.md#目标能力与证据)，各项与获批原文的对应关系**均待本人核对**。应在核对后逐项补上获批表原句、差异和取舍，保留未完成项。FAQ 05 允许聚焦硬件开发的具体环节。这里的范围止于光电前端设计与核查，未覆盖 PCB 制造流程。

| 仓库目标与实现 | 可复核结果 | 结论与缺口 |
| --- | --- | --- |
| F1 [PIN 计算](../src/optoeda/core/photodiode.py)和[器件筛选](../src/optoeda/devices/selection.py) | 离线 A 得 0.9–9 µA。AI 对话 B 在 1550 nm、300 K 下检查 100 对，淘汰 50 对，缺证 50 对 | 软件通过。同一反偏与温度的响应度等证据不足，零确认合格 |
| F2 [TIA 设计](../src/optoeda/core/tia.py) | 离线 B 的理想反馈上限约 222.22 kΩ，选 220 kΩ、外接 0.5 pF。光增强时输出下降 | 理论通过。真实运放工作点、负载和最坏余量仍需验证 |
| F3 [性能分析](../src/optoeda/core/tia_performance.py) | [理论案例](tia-validation.md)核查带宽、稳定性和噪声。[器件试算](frontend-validation.md)列出缺证项 | 合成模型通过。真实器件的完整噪声及稳定性尚无充分证据 |
| F4 [ngspice](../src/optoeda/simulation/study.py) | 实验 S0 的 13 项等效分析给出约 1.655 MHz。20 ns 边沿峰值约 2.058 V，超过 2 V 限值 | 等效求解通过，瞬态指标未过。[原厂模型](spice-models.md)未验证 |
| F5 [可编辑工程](../src/optoeda/eda/workflow.py) | S0 重开 5 件、5 网、15 脚一致。反例仅 R1.1 为空网，C1 仍跨 SUM 和 OUT | **部分通过**。BPW34S-Z 只演示连通性。真实候选 D1 映射、严格 DRC 和人工核图仍有缺口 |
| F6 [物料核对](../src/optoeda/report/bom.py)和[报告导出](../src/optoeda/report/delivery.py) | S0 全部 5 个位号，R1、C1、J1 纳入，D1、U1 排除。按版本核对 [CSV](bom.md)、[JSON、中文 HTML 和 ZIP](report.md) | S0 导出及工程一致性通过。**采购、生产均未放行**。实物未验证 |

### 评委复核路径

1. 在新目录按 [README](../README.md#安装与启动) 安装。使用三个离线案例分别验证电流、设计、断脚。普通断脚检查预期退出码 1。检查 ZIP 清单和报告风险，实例编号取自当次运行。
2. 持有模型授权时按下列命令启动，打开 [工作台](http://127.0.0.1:8501)，选“AI 助手”。逐条输入 [A 组](../examples/agent_cases.json)，电流上限应从 6.56 变为 9.84 µA。新开会话输入 B 组，先观察输出基准等追问，再比较 300 K 严格结果与 25 °C 条件试算。模型调用消耗本人额度，措辞可能不同。
3. 只有授权的本机操作员可按[实机说明](ui.md#授权-s0-仿真和副本实验)另起专用进程，执行对话 C 组。按轮许可仿真与建图、独立反例、无实机授权改参。没有专业软件时用离线 C 检查脱敏样本，样本不提供现场 DRC 或绘图证据。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 -m streamlit run examples/app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false --server.fileWatcherType none
```

## 视频发布简介草稿

> 怎样判断一套光电探测前端值得继续验证？在 OptoEDA 里输入光功率与电路要求，让 AI 助手追问缺失条件，由 Python 核算光电流、筛选器件并设计跨阻放大器。跟着实录看 ngspice 为什么报出 20 ns 边沿越限，嘉立创EDA 工程重开后如何定位反馈开路，以及怎样按设计版本下载 BOM 和中文报告。
>
> 合成案例仅用于演示。真实器件、厂商模型和实物指标仍待验证，禁止据此采购或投板。源码、安装说明及三个离线案例见 [OptoEDA](https://github.com/liu00164/OptoEDA)。
>
> #嘉立创EDA AI生态热身赛

## 发布前由参赛者确认

- [ ] 对照获批原文逐条确认完成度，核对视频时间点与演示版本，保留失败和未验证项。
- [ ] 复查[器件资料](device-sources.md)、[模型许可](spice-models.md)、[图符及封装](eda-sources.md)和演示画面的使用权限。排除原始账号、密钥、私有会话、受限资料及未审查工程。确认赛事宣传对图片、视频及资料的授权条款。
- [ ] 确认公开代码许可、提交 SHA 和仓库可访问性。执行 `git rev-parse HEAD` 与 `git ls-remote origin refs/heads/main` 核对计划提交的版本，保存对应永久链接。
- [ ] 授权发布成片，保留完整话题，填入真实视频链接并从未登录窗口测试播放。再次确认视频、README、目标验收表和提交版本一致。
- [ ] 核对赛事最新要求，由本人完成活动页提交，保存日期、链接及回执。签核、发布和获奖状态各自以实际记录为准。
