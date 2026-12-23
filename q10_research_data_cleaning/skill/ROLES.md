# 位置量、差值和离散量分开换算

同一指标的均值、差值及标准差可共用单位目录。只有在数据字典明确其统计含义时启用 metric.roles。每个数值列恰好写一个角色及依据。这里不计算新的统计量。

~~~json
{"metric":{"field":"measure","value":["mean","sd","delta"],"by_name":{"temp":{"unit_column":"unit","target_unit":"C","factors":{"C":"1","K":"1"},"unit_offsets":{"K":"-273.15"},"min":"-60","max":"65"}},"roles":{"mean":{"kind":"level","basis":"表一均值"},"sd":{"kind":"spread","basis":"表一标准差"},"delta":{"kind":"difference","basis":"两期差值"}}}}
~~~

- level 使用完整的一次换算，适用于明确记录的数值和区间端点。spread 与 difference 只乘倍率，禁止平移。前者按非负量检查，后者允许正负。均值的物理上下限不会挪用于二者。按需在各自角色内写 min 和 max，单位为换算后的单位。
- 同样可和 metric.catalog 搭配。合成例中 300 K 与 2 K 的标准差分别转换成 26.85 C 和 2 C。缺失和删失走原有分支，输出 roles.json 保留角色、换算和逐项分类，规则来源见 rules.json 及原始目录。
- 不适用于方差、相关系数、复合量纲、跨单位非线性换算或未标明统计角色的表格。字典按指标给出不同的离散量边界时分配方运行。

## 没有指标列的宽表

每个列名直接标明统计量时，改用配方顶层的 "column_roles":{"avg":"level","sd":"spread","diff":"difference"}。各列仍需在 rules 单独写 type、basis、单位和倍率。只在位置列写平移量。宽表会拒绝在离散量或差值上指定非零平移，spread 默认下限为零。请核对 roles.json。
