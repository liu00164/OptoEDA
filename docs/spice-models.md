# 阶段 4 模型来源、许可与连接

2026-12-27 查原厂页面和可见版本，12-28 复核条款与运行边界。电气条件另见[器件原页](device-sources.md#阶段-4-工作点补核)。本次成功求解的九组电路均为等效 PIN 加等效运放。**没有原厂宏模型运行结果。**

## 本地与公开材料的边界

[TI 网站条款 §7](https://www.ti.com/en-us/legal/terms-conditions/terms-of-use)要求先查随附软件许可。无单独条款时该节指向 [SSZO061 第 1–2 页](https://www.ti.com/lit/ml/sszo061/sszo061.pdf)，其中涉及本人接受以及限定用途。[OPA365 手册末页](https://www.ti.com/lit/ds/symlink/opa365.pdf#page=36)另有使用设计资源开发对应 TI 产品应用的说明。没有据此认定 PSpice 包自动获得所有使用权。具体处理如下。

| 对象 | 本地使用 | 修改 | 再分发 |
|---|---|---|---|
| OPA365 | 核查时公开下载链接未弹出签约页，已取得压缩包并检查库头。随后查到默认协议，未获本人确认适用许可，未启动模型 | 未确认可改，未修改 | 未确认，未提交原件、内部电路或原始模型日志 |
| OPA320 | 核到原厂入口和版次。因相同条款问题，未下载、未运行 | 未核 | 未核，不提供文件 |
| 两款 PIN | 未核实对应原厂子电路。使用有来源的参数与自行编写的等效电路 | 无原件可改 | 未分发原厂模型 |

下载页没有交互式协议不能消除使用条件。项目不会代用户接受条款。下面的原件验证路径仅用于已获相应使用和内部复制许可的环境。公开仓库只含元数据、固定调用模板和校验逻辑。不要提交本地运行目录。

## 运放登记

1. [OPA365 产品页](https://www.ti.com/product/OPA365)的 [PSpice Rev. A / SBOC133A.ZIP](https://www.ti.com/lit/zip/SBOC133)。2026-12-27 取得，压缩包 SHA-256 为 `657264dc909924bd6fc31224e3f5ed9b8445e05781033f22731cdefab40c5565`。包内 `OPA365-PSpiceFiles/SCHEMATIC1/TransientAnalysis/OPA365.lib` 的 SHA-256 为 `cc95b072dc92d3730f2d8c292a6657273d5007ceaaa62f7f504d2256ac722fc8`，库头为 2006-08-04 Rev. B，包版次与库内版次分列。声明面向 OPA365，按单通道 OPA365AIDBVR 的功能映射，无 DBV 封装寄生保证。库头说明覆盖 DC、AC、瞬态、输入电容与偏流、电压及电流噪声、压摆、驱动和限幅等，标注 −40 至 +125 °C，未保证所有参数跟随温度。失调、闪烁项、逐频噪声和工作点适用性未确认。按 PSpice 方言登记，包内有 schematic1.net 线索。外部依赖、示例接法的交叉复核和 ngspice 原件兼容性均待确认。
2. [OPA320 产品页](https://www.ti.com/product/OPA320)的 [OPAx320 PSpice Rev. G / SBOM437G.ZIP](https://www.ti.com/lit/zip/SBOM437)。目标 OPA320AIDBVR，不能取 OPA320S 的 SBOM823A。获取日期、文件摘要、库内版次、端序、依赖、温度范围和行为覆盖未取得。程序未将该型号列入可加载清单。
3. [G15553-003C](https://www.hamamatsu.com/us/en/product/optical-sensors/infrared-detector/ingaas-photodiode/G15553-003C.html)与 [S5971](https://www.hamamatsu.com/us/en/product/optical-sensors/photodiodes/si-photodiodes/S5971.html) 的原厂文件、日期、版本、摘要、方言、模型温区和依赖均未取得。等效支路只使用 [F-01、05、06、08、16](formulas.md)，不模拟渡越时间、饱和光功率、外壳耦合和偏压依赖曲线。

## 端序与交接

依据 OPA365 库头功能注释及子电路声明，配合 [OPA365 图 6-1](https://www.ti.com/lit/ds/symlink/opa365.pdf#page=4)、[OPA320 §5](https://www.ti.com/lit/ds/symlink/opa320.pdf#page=4)。表内序号按调用顺序从 1 起算。

| 功能 | 两款单通道 DBV 俯视脚号 | OPA365 子电路位置 / 声明端名 | OPA320 子电路 | TIA 节点 |
|---|---:|---|---|---|
| +IN | 3 | 1 / 3 | 未核 | ref |
| −IN | 4 | 2 / 4 | 未核 | sum |
| V+ | 5 | 3 / 5 | 未核 | vdd |
| V− | 2 | 4 / 2 | 未核 | 0 |
| OUT | 1 | 5 / 1 | 未核 | out |

G15553-003C 按手册 p.3 的光敏面向左视图，上端 A 接 sum，下端 K 接 vdd，无数字脚号。S5971 按手册 p.4 图 ①，1 K 接 vdd，3 A 接 sum，2 Case 单列待查屏蔽接法。禁止把 Case 直接并入阳极。反馈电阻、外接和寄生反馈电容分别跨 sum 和 out，输出负载接地。原厂模式去除等效运放的 A0、主极点、差模和共模电容、偏流、失调及内部噪声注入器。保留 PIN、PCB、焊盘、反馈、负载和外部参考网络。实际工作点仿真温度为 25 °C，宏模型温度行为待验证。

## 恢复步骤

1. 由有权使用者核实下载、内部使用和本地复制条件，必要时取得厂商书面澄清。获准后在仓库外取原包，核对压缩包、库文件、示例、端序和外部依赖。未确认时保持阻断。程序不会自行下载。原件摘要改变须重新审查。
2. 仅对登记的 OPA365 原件，使用[本地模型命令](spice.md)。[加载器](../src/optoeda/simulation/vendor.py)先校验名称、端序与原始字节指纹，复制至本机独立目录并以固定名引用。跟随器将反相端接输出，5 V、25 °C、10 kΩ ∥ 5 pF 对地，输入 2.4、2.5、2.6 V。检查每点偏差小于 5 mV、端点斜率与 +1 相差小于 1%。这是端序及加载的初筛预算。预检查通过才按原条件接入 TIA，所得数据只能标为原厂运放加等效 PIN。未通过时保留 `preflight_*` 的错误。
3. [ngspice 47 手册 §12.11](https://ngspice.sourceforge.io/docs/ngspice-47-manual.pdf)区分 PSpice 兼容开关 ps、psa 与默认模式。当前入口仅试原件默认模式，不修改用户配置，不自动改写库。若失败，先查日志与依赖，在许可明确后再以独立目录验证兼容设置或获准变体，记录原件、差异和复测。OPA320 还须补齐专属映射、指纹、内部电容和噪声覆盖审查及回归测试，不能只换路径。
