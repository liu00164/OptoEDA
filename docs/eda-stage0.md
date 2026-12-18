# 阶段 0 · 嘉立创EDA CLI 验证记录

**2026-12-18，自动检查通过，保留一条图页格式警告。** 两个真实库器件组成并联 RC 样件，专门用于验证编辑器操作。没有接入光电二极管、运放或电源，不能由此推断 TIA 性能。

## 本次核对结果

| 位号 | 系统库型号 | 立创编号 | 初始值 → 等值改写 → 最终回读 |
| --- | --- | --- | --- |
| R1 | 0603WAF2203T5E | C22961 | 220kΩ → 220000Ω → 220kΩ |
| C1 | CL10C470JB8NNNC | C1671 | 47pF → 0.047nF → 47pF |

| 预期网络 | 预期引脚 | 重开后实际网表 | 差异 |
| --- | --- | --- | --- |
| RC_IN | R1.1、C1.1 | R1.1、C1.1 | 无 |
| RC_OUT | R1.2、C1.2 | R1.2、C1.2 | 无 |

器件信息来自本次客户端系统库查询。改写只改变同一标称值的表达方式，不改变料号。分步实测时，等值改写后关闭并重开一次，恢复标称写法后再次关闭并重开。导出原理图中 R1 在上、C1 在下，左侧接 RC_IN，右侧接 RC_OUT。已比对导出预览及网表，仍需人工在编辑器中核图。

## 从空白工程复现

1. 按 [README](../README.md) 配置环境。启动嘉立创EDA 专业版桌面客户端。确认系统库可查到 C22961 和 C1671。实测使用国区 `lceda-pro` 4.1.128.eafc08c8、编辑器 4.1.128，运行时为 `HALF_OFFLINE`。没有更改客户端模式。
2. 准备一个只含默认原理图 `Schematic1 / P1` 的空白本地文件夹工程。关闭该工程，保留客户端。把整个独立工程文件夹放在 `outputs/blank/`，以下例子假定入口为 `outputs/blank/blank.eprj3`，实际文件名可以不同。脚本会复制整个文件夹，请勿传入正式工程、混合工作目录或含符号链接的目录。
3. 在仓库根目录运行下列 PowerShell 命令。检查 `doctor` 的 `connected` 与 `versionMatch`，两项均应为 `true`。

```powershell
lceda-pro --help | Out-String
lceda-pro doctor | Out-String
lceda-pro mode query | Out-String
.\.venv\Scripts\python.exe examples/eda/probe.py .\outputs\blank\blank.eprj3
```

每次运行使用新的 `outputs/rc-*/`。控制台打印本次路径。该目录内保留可编辑工程副本和 `netlist.json`。成功时严格 DRC 为 `True`，末行以 `RC check passed` 开头。复现脚本会立即回读两种写法，恢复标称值并等待落盘后关闭，再重开核对最终网表。原始工程和原始导出留在本地。公开仓库仅保存[核查所需字段](../tests/fixtures/rc_netlist.json)。

没有客户端时可以运行以下离线检查。它只覆盖固定 RC 样件的网表内容。

```powershell
.\.venv\Scripts\python.exe examples/check_rc.py tests/fixtures/rc_netlist.json
.\.venv\Scripts\python.exe -m pytest -q tests/test_rc.py
```

## 技术证据与限制

- **创建与隔离**。12 月 17 日用 `DMT_Project.createProject` 在半离线模式创建本地 `.eprj3`，首次放件遭遇 `REQUEST_TIMEOUT`。次日通过 Source API 查询两个位号均返回 `PRIMITIVE_NOT_FOUND`，在空白副本上重新执行。复现脚本从现有空白工程开始，避免意外创建云端工程。
- **写入与同步**。[Python 脚本](../examples/eda/probe.py)通过 `open --headless true` 打开独立副本。工程树可能晚于会话就绪，因此只轮询读取状态。写操作超时后先检查落盘结果，禁止直接重放。[CLI 脚本](../examples/eda/rc.js)使用 `sch_SourcePrimitiveComponent` 放件和修改属性，保留其余业务字段，按 `sch_SourcePin.getGeometry` 的真实引脚端点连线。写后等待 `waitForPersistReady`。
- **回读**。重开后依次等待 `waitForDocumentReady` 和 `waitForAllDocsConsistent`。严格 `sch_Drc.check(true, false, false)` 返回 `true`，分步检查的详细列表为空。使用 `getNetlistFile` 导出 JLCEDA 专业版 JSON 2.0.0。[核查脚本](../examples/check_rc.py)独立比较型号、料号、标称值及逐脚连接。引脚编号和网络名均须精确匹配。
- **格式检查**。`format validate` 针对 `P1.esch2` 报告 0 错误、1 警告和 1 提示。原始空白图页已存在 `COMPANION_MISSING`，提示 `SCH_PAGE` 缺少 `CANVAS`，编辑器使用默认画布。另有 `REF_UNVERIFIABLE`，单页文件无法单独核实对外部原理图文档的引用。重开时可读取 `Schematic1 / P1`，能导出预览和正确网表。没有直接改写格式记录来消除提示。
- **人工复核**。打开输出副本的 `.eprj3`，进入 `Schematic1 / P1`，双击阻容查看属性，逐一高亮两条网络并对照上表核图。将复核人、版本和差异记入[验收表](acceptance.md)。不要把严格 DRC 或脚本结果当作人工签核。
