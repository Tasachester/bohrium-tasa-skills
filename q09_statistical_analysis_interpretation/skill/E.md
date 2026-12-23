# 一个均值差，分别回答三个问题

以下仅说明参数结构。没有逐字可核的 task.md 预设界值依据时，示意的等效项会暂停，删除该项可单独验证实际意义分析。在 example.json 顶层加入下方 extension，仍按 [SKILL.md](SKILL.md) 运行和复核。示例界值仅用于教学，沿用 SciPy。若任务未指定界值，使用空对象作为 extension，不擅自判定实际意义或等效。

```json
{"extension":{"importance":{"reading":{"value":300,"unit":"mV","source":"教学工单第 1 条"}},"equivalence":{"reading":{"value":1,"unit":"V","source":"教学工单第 2 条"}}}}
```

示例会将 300 mV 换成 0.3 V。仅处理双侧 Welch、Student 与配对均值差，按结局对所有该类计划比较使用相同界值。单位可原样匹配，或在 V/mV/μV、g/kg/mg/μg、m/cm/mm/μm、Pa/kPa/MPa 各族中换算，μ 可用 u。无出处、异量纲、已有同名等效配置时暂停扩展，原检验仍保留。原 threshold 的逐项说明与这里的同时区间口径须明确区分。

extension.json 和 extension.zh.md 逐项列出原比较方向、原族判定和 Bonferroni 同时区间。以同时区间与实际意义界值比较，跨界则不确定。等效分析独立组族，取两个单侧 p 的较大值乘计划数 m 并截到 1，低于 α 才支持等效。以 1−2α/m 逐项 t 区间是否严格落入对称界值内复核。未能估计的计划项仍计入族大小。原 equivalence_margins 的结果仍由 equivalence.json 单独承担，两个族不自动合并。该分析不替代主检验，不适用事后选界值。
