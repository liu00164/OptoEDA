# 用 ngspice 重跑光电前端

[验收报告](spice-validation.md) · [模型、许可与端序](spice-models.md) · [公式 F-16–F-18](formulas.md)

## 运行环境

使用源码树，在根目录按照 [README](../README.md) 安装 Python 3.12 项目和测试依赖。另备 [ngspice 控制台](https://ngspice.sourceforge.io/download.html)，本次验证 Windows x64 47。无需 PySpice、EDA 会话、网络或历史 outputs。Windows 查找 `ngspice_con.exe`，其他系统查找 `ngspice`。未加 PATH 时可用 `--spice` 指定可执行文件绝对路径。Windows GUI 版 `ngspice.exe` 会被拒绝。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 examples/spice.py --case S0
& $py -X utf8 examples/check_spice.py
& $py -X utf8 examples/spice.py --case S2 --output "outputs/寄生 对照"
& $py -X utf8 examples/spice.py --case S4
~~~

可选绘图需要 Matplotlib 和中文字体，例如 Microsoft YaHei 或 Noto Sans CJK SC。

~~~powershell
& $py -m pip install -e ".[dev,plot]"
& $py -X utf8 -W error examples/spice.py --case all --plots
~~~

- `--case` 支持 S0（默认）、S1、S2、S3、S4、all。`--model` 默认为 equivalent。S0 仅用公开合成输入。S1–S3 使用阶段 3 条件试算，分别查订货号和器件库版本。S4 保留两个温度不符、严格匹配、缺输出基准四份记录，并另外实跑故意缺子电路的网表。
- 每轮新建 `outputs/spice-日期-时间-随机后缀/`，控制台首行打印实际位置。可用 `--output` 改变父目录。脚本按自身位置查找 data，从仓库外调用时给程序和脚本完整路径。
- 退出码 0 表示本次要求的软件检查通过，包含预期的反例。1 表示有未完成分析、模型阻断、工具或绘图异常，先查 manifest.json 的 errors。参数输入错误为 2。S2、S3 已知设计 FAIL 不会被改判。未请求的原厂验证不计入成功次数。
- `examples/check_spice.py` 是独立真实工具测试。先实跑受控失败再标定电阻、运行 S0，随后在新目录 repeat 下重跑本次 13 份原网表，按 plot 和向量名核对全部样点，相对容差 1e−10、绝对容差 0。见 check.json 及各次 run.json。默认 pytest 不调用 ngspice。

## 本地原件入口

先阅读[许可与恢复条件](spice-models.md)。有权使用原件且已完成核对时，设置当前会话的 `OPTOEDA_OPA365_LIB` 为提取的 OPA365.lib 完整路径。下例提示输入该路径，程序不接受任意 include 指令。

~~~powershell
$env:OPTOEDA_OPA365_LIB = Read-Host "已获许可的 OPA365.lib 完整路径"
& $py -X utf8 examples/spice.py --case S1 --model both --opa365 "$env:OPTOEDA_OPA365_LIB" --plots
~~~

`both` 在两个独立目录比较 equivalent 和 TI。`--model TI` 只请求宏模型，all 仍保留 S0 合成基准和 S4 反例。不提供合法路径时记录缺失并返回 1。OPA320 的 `--opa320` 参数仅预留给后续审查，未经审查的版本一律拒绝。未核实原厂 PIN 子电路，TI 栏特指运放。实测故障路径可用 `--case all --model both` 且不传库文件来复现。不要公开传出本地工作目录。

## 从 Python 使用

`freeze_design(case_b())` 接受阶段 2 请求对象或同结构 JSON 字典。阶段 3 可从缓存报告精确重放，示例代码在仓库根目录使用。

~~~python
from pathlib import Path
from tempfile import mkdtemp
from examples.frontend import example
from optoeda.devices import load_catalog, select_frontend
from optoeda.simulation.binding import freeze_candidate
from optoeda.simulation.runner import executable
from optoeda.simulation.study import calibrate, simulate

pin, amp = "G15553-003C", "OPA365AIDBVR"
cat = load_catalog(Path("data").resolve())
request = example(1550, temperature_k=298.15, conditional=True, pins=(pin,), amps=(amp,))
report = select_frontend(request, cat)
s = freeze_candidate(request, cat, pin, amp, report=report, conditional=True)
if s["blocked"]:
    raise ValueError(s["blocked"])
root = Path(mkdtemp(prefix="spice-", dir="outputs"))
tool = executable()
cal = calibrate(root, tool)
result = simulate(root / "S1_base" / "equivalent", tool, s, catalog=cat,
                  calibrated=cal["status"] == "OK")
print(root, result["design_status"], result["engineering"])
~~~

输入的 null 表示待自动选择，0 F 明确不装，无法取得反馈解时拦截。条件试算需要请求与绑定两处显式开启。可传 `changes={"parasitic_f": 2e-13}` 单独修改寄生，另支持 rf_ohm、reading_offset_a_per_w。不要手改快照。所有变体独立冻结、复算并重新生成网表。当前模板支持反相求和节点接阳极、阴极接正轨、低阻参考、零光基准、正的双端光功率、明确负载、温度、暗流和可分解电容的稳定单极点输入。不支持的结构保留诊断。

## 输出和原始波形

| 路径 | 如何复核 |
|---|---|
| manifest.json、comparison.csv、report.md | 版本与状态、带单位的对照、中文摘要。缺项使用 null 或空单元格 |
| calibration/、S4_failure/、`S4_*/blocked.json` | 100 kΩ 电阻标定、受控故障、原始选型的拦截原因 |
| 案例/模型/design.json | 原始输入与固定输入、选型与变体状态、理论全量。真实器件另带 request、证据、库版本和缺口 |
| 案例/模型/model.json、summary.json | 元件、极性、节点、假设、温度、各项运行状态、工程门限和软件比较 |
| zero、low、high、tf_low、tf_high | 三个 DC 点和两端线性化。反馈电流从 sum 指向 out 为正，驱动电流从运放流向外部为正 |
| ac、tran、noise_low、noise_high | 细网格。对应的 _coarse 目录为粗网格。每个目录有 circuit.cir、run.json、stdout.txt、stderr.txt、run.log 和成功时的 wave.raw。除单点 .tf 外另存 data.csv，.tf 的 Ω 数值在 run.json |
| 案例/response.png、parasitic.png、margin.png | 可选。实线为运行波形，空心点为理论值，幅频菱形标注半功率点。只在存在对应数据时生成 |

[ngspice 47 手册](https://ngspice.sourceforge.io/docs/ngspice-47-manual.pdf) §11.3、p.340、§12.4。先以 `-b -o run.log circuit.cir` 核对控制台和目录。正式入口用 `-n -b -D filetype=ascii -o run.log -r wave.raw circuit.cir`，忽略个人初始化，不混用 .control 或 .meas 与批处理 raw 输出。超时 45 s，版本查询 10 s。每项检查退出码、错误和收敛信息、实际 TEMP、plot 类型、单位、向量、点数、递增轴与范围。未审查的 Warning 一律保留并停止相应分析的判定。原始日志完整保存，不重试放宽。有序重复时间点取同一时刻最后一条，保留重复数。输出保留约 16 位有效数字。

若只重跑一份已知的等效网表，从输出根目录起步，将该文件复制到空目录，禁止覆盖原始证据。

~~~powershell
$dir = New-Item -ItemType Directory -Path ("repeat-" + [guid]::NewGuid().ToString("N"))
Copy-Item -LiteralPath "S0/equivalent/ac/circuit.cir" -Destination $dir.FullName
Push-Location $dir.FullName
try {
    & ngspice_con.exe -n -b -D filetype=ascii -o run.log -r wave.raw circuit.cir
    $LASTEXITCODE
} finally { Pop-Location }
~~~

Linux 下将程序名替换为 ngspice，跨平台结果仍需另验。原始波形通过 `optoeda.simulation.runner.read_raw(Path("wave.raw"))` 解析。不得对外来未审查的网表直接运行命令。
