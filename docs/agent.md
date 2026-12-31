# 用 Codex 和 Python 核算光电前端

[阶段 6 验收记录](agent-validation.md) · [项目 Skill](../.agents/skills/optoeda/SKILL.md) · [公开测试输入](../examples/agent_cases.json)

## 从一个问题开始

在仓库根目录使用 [README 的 Python 3.12 环境](../README.md)。用已有授权登录 Codex。不要把密钥、账号、私有资料或正式工程路径发给模型。新开 Codex 会话，显式输入以下内容。

> $optoeda 响应度 0.82 A/W，入射光功率 2 到 8 微瓦。只帮我算光生电流，不要选型和画图。

[Codex 项目 Skill 发现规则](https://developers.openai.com/codex/skills/)会从工作目录向上查找 `.agents/skills`。确认仓库的 optoeda 已启用。更新后若看不到，重新打开项目会话。移除时从工作副本移出 `.agents/skills/optoeda/` 再开新会话即可，不安装或删除全局 Skill。普通 Codex 窗口可按 Skill 使用离线命令。普通窗口仍受其自身的工具和权限配置约束。

要复现有**逐轮证据**的真实模型联动，在终端直接启动下列入口。不要在模型会话里套用另一层 Agent。该入口由独立 Python 进程持有权限。实测宿主为 `codex-cli 0.180.0-alpha.5.1`，依赖 [app-server](https://developers.openai.com/codex/app-server/) 的实验接口。先查看本机帮助和协议，若不支持隔离则停止。无需另配项目 API Key。真实对话使用当前模型授权及其额度。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 examples/agent.py --help
codex --version
& $py -X utf8 examples/agent.py chat --openai --model gpt-6.3-astra
~~~

每行一轮，空行结束并封存。在模型清单不同时，改用当前已获授权的模型或省略 `--model`，核对首行实际标识。`--openai` 要求返回提供方为 openai 并禁止提供方回退。不带该开关时沿用本机提供方配置，不保证服务商身份。

- 输入上面的中文请求，无需再带 Skill 名。下一行输入“刚才上限写错了，改为 12 µW，其他不变。”两轮应只算电流，分别为 1.64–6.56 µA、1.64–9.84 µA。
- 一次会话只做一个设计。修改时传本轮变更，工具记录完整新草稿。旧版保存在日志里，不能据此沿用旧波形、图纸和写入权限。另一个设计请结束后重新启动。恢复旧记录仅可核查。
- 每行也可用 JSON，如 `{"text":"刚才上限写错了，改为 12 µW，其他不变。","revision":1}`。revision 是上一轮返回的设计版本，选填。过期即拒绝。模型只收中文原话和 Skill，无法指定版本号、工程、执行路径或授权列表。

## 离线单工具和回放

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
'{"power":{"minimum":13.7,"maximum":86.9,"unit":"nW"},"responsivity_a_per_w":0.713}' |
  & $py -X utf8 examples/agent.py offline photocurrent --patch -
'{"wavelength_nm":1550,"target_v":2}' | & $py -X utf8 examples/agent.py offline clarify --patch -
'{"preset":"synthetic_b"}' | & $py -X utf8 examples/agent.py offline tia --patch -
& $py -X utf8 examples/agent.py offline check_good
& $py -X utf8 examples/agent.py offline check_fault
$LASTEXITCODE
$record = & $py -X utf8 examples/agent.py offline history | ConvertFrom-Json
& $py -X utf8 examples/agent.py replay $record.run
~~~

`offline` 直接接收操作员已确认的结构化字段，不解释中文、不运行模型。只读工具可在本轮目录生成核查记录。禁止把模型返回的未审查 JSON 直接当作操作员输入。回放只接受单一目录名，拒绝绝对路径、跨目录、链接和目录联接。校验事件顺序、摘要、计算复算、明细、成功实验的回执和所有文件摘要。它不会重跑仿真或打开工程。代码或资料变化引起不一致时用原提交复查。摘要用于识别缺损与混用，不能防有本机写权限者重新制作整套记录。

## 复测真实对话与实验

以下命令用 PowerShell 7 读取公开输入。每次调用均启用新的临时模型线程，逐行送入用户请求。样例文件不含参考答案、工具执行序列或预先生成的回应。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$cases = Get-Content examples/agent_cases.json -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
foreach ($name in 'A','A2','B','D','E','E2','F','F2') {
    $cases[$name] | & $py -X utf8 examples/agent.py chat --openai --model gpt-6.3-astra
    "$name exit=$LASTEXITCODE"
}
~~~

**C 会运行真实软件并在新副本写入。** 仅在已获准使用空白测试工程、生成风险演示和制作断脚副本时运行。需有 `ngspice_con.exe` 和国区 `lceda-pro`。先按 easyeda-cli 的只读检测及[阶段 5 说明](eda.md)核实安装、命令和文档，检查 `doctor`、`mode query`、`session list`。客户端须已连接、版本匹配且处于 HALF_OFFLINE。冷启动时如显示 ONLINE，在专业版打开**另一个本地空白测试副本**并关掉工程，保持客户端运行，重新核对。不得用 mode switch。

准备一个完整、已关闭、只有默认 A4 图框的本地文件夹工程，放在 `outputs/blank/blank.eprj3`。若仓库已有测试资源 `outputs/rc-xbszx8qj/`，适配器固定优先使用其下 `OptoEDA-Stage0-RC/OptoEDA-Stage0-RC.eprj3`，资源异常时不回退。核对来源不含 RC，勿指向用户工程。只读源经结构、会话、完整复制检查，放件前在副本内检查空白图页。

~~~powershell
$cases.C | ForEach-Object {
    if ($_ -is [string]) { $_ } else { ConvertTo-Json -InputObject $_ -Compress }
} | & $py -X utf8 examples/agent.py chat --openai --model gpt-6.3-astra --live
$LASTEXITCODE
~~~

第一行操作员授权 `allow=["simulate","create"]`，第二行独立授权 `["fault"]`，第三行只咨询。省略第二行即可只生成与核查良品。先断脚再改功率，防止把旧良品当作改参后设计。禁止自动以新目录重试失败实验。写超时先查状态、会话和日志。核实现场并在原有授权范围内从新目录开始，不关闭来源无法确认的会话。

## 工具与输入契约

| 动作 | 准入与输出 |
| --- | --- |
| photocurrent | 有效面功率 power.minimum / maximum / unit 和绝对响应度 responsivity_a_per_w。缺参数时只追问计算所需项 |
| clarify / select | 真空波长 nm、功率、温度、目标、供电、参考、电极偏压、负载、带宽与约束。前者只查条件。后者按库筛选，输出前 3 行摘要，全部候选见 detail |
| tia | 用户给定响应度可做直流估算。明确选择 synthetic_b 可复算完整合成 B 及其变体。模型不足时不推断交流和噪声 |
| check_good / check_fault / history | 固定良品、断脚夹具及配套回读，或阶段 5 的三组历史表与源码固定解核对，无工程写入 |
| simulate | 同一未改动的合成 B 经 tia 后实际运行阶段 4 的 S0，固定 equivalent 模型。返回求解、工程、稳态、瞬态与软件容差 |
| create / fault | 仅允许 S0。绑定同轮仿真后生成副本、关闭重开，或从已核合格良品复制专用反例并复查。不能自选其他模板或路径 |

字段和单位详见 [Draft](../src/optoeda/agent/quantities.py) 与 [Skill](../.agents/skills/optoeda/SKILL.md)。未知键、非有限数、颠倒区间均拒绝。target 为 baseline、span 或 absolute，最后一种还需 absolute_limit 指明 min 或 max。未确认“输出 2 V”基准时只保存 target_v。external_b 只引入明确接受的案例 B 外部预算、候选、寄生、噪声及稳定性约束。温度和电气工作点由用户另给，显式字段覆盖预设。条件试算还需明确同意 conditional。不能用典型条件性能替代缺失数据。真实候选的仿真与条件图仍由[阶段 4](spice.md)、[阶段 5](eda.md)入口单独审查，Agent 不会据波长套用。

模型工具名固定为 optoeda_step。一次只传 action、patch、purpose。每轮最多 10 个独立调用，单会话最多 32 轮。模型响应等待 240 s，专业工具执行时间单列。ngspice 每项 45 s。EDA 普通命令 60 s，编辑 invoke 120 s，外层另留 30 s。每个实验动作同一记录最多实际执行一次，重复使用前复核回执。对话中的文字只能收窄写入范围，授权必须来自启动方的 --live 和逐行 allow，输入源必须由操作员控制。禁止将不受信任的流直接管道输入 --live。文本检查不能穷尽自然语言，仍需对照原话核对字段。

## 如何核查一次运行

每次新建 `outputs/agent-日期-时间-随机后缀/`。首行 run 对应目录。ref 中 # 后是 events.jsonl 的事件序号。manifest.json 记录版本、源码与宿主，events.jsonl 依次存用户原话、授权、参数变更、合并草稿、动作、回执、答复及停止原因。detail-N.json 保留专业结果。result.json 封存状态，未封存视为中断。原始波形在 simulate 下，工程和预览在 create/normal，反例在 fault/fault，复查在 fault/recheck。均保留本机，不发布原始会话。只存面向用户的模型回答，不保存私有推理或认证数据。

下游可取 `answer`、`revision`、`stop`、`receipts[]`、`unfulfilled`、`qualified`。stop 可为 ok、clarify、no_call、blocked、failed、incomplete、corrected。no_call 须看具体回复，如拒绝越权。工程放行始终为 false。文字检查能撤回部分明显冲突，不能证明所有生成文案均准确，复核请读对应工具数据。

- 0 表示当前命令完成。chat 可正常以澄清、拒绝越权或正确检出反例结束，replay 通过也不改变归档原判。
- 1 表示普通核查有差异、业务未完成或答复被纠正。离线故障夹具预期返回 1。
- 2 表示参数、权限、实机或宿主错误。缺文件、权限、认证、限流和超时应先排查对应条件，不降低阈值。不接受任何人通过聊天传递密钥。

## 从已验证的提交独立复现

下面从仓库根目录导出本轮代码，使用同机虚拟环境。每次解压到一个新目录，原工作区和旧实验保留。脚本仅运行离线测试，若要重测真实模型，在副本中沿用上面的真实对话命令和此处的绝对解释器路径，另开 A、F、F2 三组。无需复制旧输出。

~~~powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$copy = Join-Path (Resolve-Path outputs) ("独立 复现 " + [guid]::NewGuid().ToString("N"))
$zip = "$copy.zip"
git -c core.autocrlf=false archive --format=zip -o $zip 868df777b7becc4b8e87740f3bcb63c357c642c2
if ($LASTEXITCODE) { throw "归档失败" }
Expand-Archive -LiteralPath $zip -DestinationPath $copy -ErrorAction Stop
$oldPath = $env:PYTHONPATH
Push-Location -LiteralPath $copy
try {
    $env:PYTHONPATH = "$copy\src;$copy"
    & $py -X utf8 -c "from pathlib import Path as P; from optoeda.agent import host; assert P(host.__file__).resolve().is_relative_to(P.cwd()); print(host.__file__)"
    if ($LASTEXITCODE) { throw "模块来源不符" }
    & $py -W error -m pytest -q
    if ($LASTEXITCODE) { throw "回归失败" }
} finally {
    Pop-Location
    $env:PYTHONPATH = $oldPath
}
~~~

再次进入副本可用 `Push-Location -LiteralPath $copy`。在该目录直接运行 `examples/agent.py` 时，入口优先加载副本的 src。结束后用 `Pop-Location` 返回原目录。对照事实、工具顺序、停止原因及本次引用。运行目录和实际措辞可能不同。
