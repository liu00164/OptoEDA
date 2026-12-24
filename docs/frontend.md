# 离线器件查询与联合选型

[器件证据规范](device-evidence.md) · [20 款原厂资料索引](device-sources.md) · [案例与验收](frontend-validation.md)

## 运行

按 [README](../README.md) 安装基本依赖。数据独立于 wheel，使用源代码发行树中的 data，或将其中 photodiodes 和 opamps 两个子目录连同 JSON 原样复制。调用方显式指定绝对路径。示例按脚本位置找库，与当前目录无关。查询、计算和测试均不联网。

~~~powershell
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 examples/frontend.py --list
& $py -X utf8 examples/frontend.py --part G15553-003C
& $py -X utf8 examples/frontend.py --part OPA320AIDBVR
& $py -X utf8 examples/frontend.py --case A_auto_300K
& $py -X utf8 examples/frontend.py --case A_fixed
& $py -X utf8 examples/frontend.py --case A_auto
& $py -X utf8 examples/frontend.py --case B_auto
& $py -X utf8 examples/frontend.py --case C_clarify
& $py -X utf8 examples/frontend.py --case C_feedback
& $py -X utf8 examples/frontend.py --plots
~~~

不带参数运行全部案例，不要求绘图库。最后一条还需要 plot 可选依赖和中文字体。输出均在 outputs 下按时间和随机后缀新建。使用 `--request 文件名` 读取单个 FrontendRequest 对象。示例的 A、B 不带温度后缀时均指 298.15 K，对比原厂条件。300 K 场景明确加后缀。

## Python 调用

在仓库根目录运行。下例采用任务书给定的外部条件，仅限制型号。若需要完全独立的调用，可把某次输出中的 request 对象交给 FrontendRequest.model_validate_json。

~~~python
from pathlib import Path
from examples.frontend import example
from optoeda.devices import load_catalog, select_frontend
from optoeda.core.tia import design_tia

catalog = load_catalog(Path("data").resolve())
print(catalog.version, catalog.get("S5971").export()["params"]["resp_840"])
request = example(1550, pins=("G15553-003C",), amps=("OPA365AIDBVR",))
report = select_frontend(request, catalog)
print(report["counts"], report["qualified"], report["clarify"])
for item in report["candidates"]:
    print(item["pin"], item["amp"], item["status"], item["reject"], item["gaps"])
    if item["inputs"]:
        result = design_tia(item["inputs"], alternatives=False)
        print(result.dc.target_margin_v, result.verdict)
~~~

## 逐步理解结果

1. catalog 读取 UTF-8 JSON，校验原值、量纲、范围、唯一性及连续段，按确定顺序生成版本指纹。默认严格读库。使用 `load_catalog(path, strict=False)` 时，无效记录及同一芯片的重复条目均进入 errors。查询混有无效型号时保留有效项，整类全无匹配时抛 ValueError。核对来源需要人工回到原页。
2. matching 使用 [F-15](formulas.md) 从求和节点的电极与另一端电位核对标称反偏。node 为 anode 时电流流入，cathode 时流出。仅支持负轨为地、负载对地、同相端与另一电极为交流地。reference_v、other_v、node、target、target_v 或绝对目标的 absolute_limit 缺失时先返回 clarify，保留能做的光学计算。baseline 指零光到最大光，span 指两端之差，absolute 指最大光处对地值。
3. 波长在厂商声明范围外或超过反偏及供电限制时淘汰。范围内无可用点时返回数据不足。绝对谱仅在同一连续段调用 ResponsivityCurve.at。无温度或偏压依据不做温度换算、反偏插值或响应度外推。放大器按实际供电、共模、负载及反馈结构核对。去补偿、反馈类型未知或无法确认最低稳定增益的组合停在 model。
4. 默认 conditional=False。示例显式打开条件试算，允许在同温度下采用未标反偏的原厂绝对谱，暂用同电源的小信号参数评估不同负载下的趋势。若测试共模明确不符，不映射该字段。未注明共模的项记录缺口。中点负载和恒流测试的摆幅、短路电流不作对地线性能力。PIN 端电容目前要求测试频率与目标频率一致，改变带宽目标可能因此缺少频响结果。未取到对应微分电阻时明确采用开路近似。
5. selection 为每对器件独立创建 TIADesignInput。固定 Rf 和外接 Cf 时只核该点。自动设计从直流允许的最大 E24 或 E96 值起，按降序至多试 max_trials 个。每次调用 design_tia 且 alternatives=False。无外接固定值时，核心从声明清单和不装电容中选满足频域要求且靠近解析估值者。若核心 FAIL 或已知角点越限才继续降阻。无解时保留首个诊断点及每次 trials。可显式限 rf_min_ohm、rf_max_ohm，有限搜索不证明全局最优。亚皮法清单只代表假设可实现的候选。
6. 通过 inputs 复算选中方案，checks 保存所有核心原判，feedback 保存离散补偿试验，noise_sources_v 为各已知分量的输出 RMS。若去掉噪声分析后能保留其余计算，noise_error 给出原始输入和报错。偏流、失调方向不明时保持未知，直流电平为忽略这些项的诊断值。known_corner_margin_v 只覆盖已给偏差，worst_margin_v 缺证据时为空。未知白谱、1/f 拐点和参考噪声通路不会由单点密度补齐。
7. 状态优先次序为硬性或条件试算失败、证据不足、警告、通过。原始核心结果见 core_verdict。待核列表含资料不足和模型不适用的组合，按完整噪声、频响、直流、缺项少、跨阻大、输出余量大、订货号字典序排列。排序用于分配复核顺序。当前库只有典型与部分边界证据，未提供方向明确的偏流和失调、全带运放噪声或完整公差映射，不会签发工程 PASS。qualified 为空时应先检查证据，禁止按部分 RMS 把缺参器件推为低噪声赢家。

## 输出对应关系

| 文件 | 内容 |
| --- | --- |
| inventory.csv、evidence.csv | 型号、封装、引脚、资料、模型和字段原值、单位、SI、条件 |
| A_*.json、B_*.json、C_*.json 或 custom.json | 全量请求、数据库指纹、条件筛选、原始证据、淘汰理由、复算输入与结果 |
| candidates.csv、reasons.csv | 逐组合数值和缺项、失败、建议，按 case、pin、amp 关联 |
| report.md、selection.json | 中文摘要、分组数量、澄清、合格及待核列表 |
| sensitivity.csv / JSON | 1550 nm 冻结重选阻容后的两项单变量扫描 |
| reading.csv / JSON | 850 nm 读数偏差与相邻阻值的六次复算 |
| sensitivity.png、comparison.png、response.png | 可选的中文验收图。热图保留失败工作点，颜色只表示数值大小 |
