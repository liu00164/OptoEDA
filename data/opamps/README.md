# 运算放大器

5 款低噪声和 5 款高速，按主用途去重。低噪声组选自 ADI 手册明示低噪声的产品，高速组按 GBW 至少 20 MHz 或原厂高速说明选取。分类只用于组织候选，筛选以性能和适用条件为准。型号、封装、页码以及原厂链接见[来源索引](../../docs/device-sources.md)。

- AOL 的 V/mV 或 dB 按 [F-15](../../docs/formulas.md) 换算。GBW、单位增益频率和指定闭环增益下的带宽分别核对。OPA858IDSGR 最低增益 7 V/V，现有模型不适配。
- 以 supply_v、vcm_v、load_ohm、load_to 和 conditions 复核测试工作点。中点负载的线性窗口不直接映射为对地摆幅。单点噪声、低频峰峰值和短路电流供查证，不充当全频带白谱、RMS 或线性驱动。
- 资料核验日为 2026-12-24。model 保存原厂宏模型线索，端序和许可仍须核对。不含第三方模型文件，未运行 ngspice。

在仓库根目录运行 `.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --part OPA365AIDBVR` 查询原始证据及 SI 结果。
