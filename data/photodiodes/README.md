# PIN 光电二极管

10 个独立订货型号。Hamamatsu G15553 系列三款、G12180 系列两款为 InGaAs PIN，S3399、S3883、S5971、S5972、S5973 为 Si PIN。见[逐项来源](../../docs/device-sources.md)和[数据规范](../../docs/device-evidence.md)。

- InGaAs 的 1550 nm 取表中典型值，最小值另列。1310 nm 单独读图。Si 的 850 nm 仅在同型号 840 和 860 nm 两个绝对响应度读数间插值。两类的响应度均未证实目标反偏，严格模式不代入。
- 以 `_2v5` 标记 2.5 V 处典型曲线点。端电容按整件计入，焊盘与 PCB 另算。表中 shunt 仅作查阅。暗流、速度与电容不可跨反偏借用。S5973 的冲突表值见 conflict 与 notes。
- 资料核验日为 2026-12-24。未确认立创编号及可发布模型。无在线依赖，不含厂家 PDF。

在仓库根目录运行 `.\.venv\Scripts\python.exe -X utf8 examples/frontend.py --part S5971` 查看原值、条件、图号和 SI 结果。
