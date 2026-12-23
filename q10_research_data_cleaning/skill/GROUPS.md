# 按原表分层核对质量

在配方顶层加入 `group_qc`。分组列使用字典规定的规范值。实际指标、量值字段与目标单位始终分开。没有分组要求时可明确写 `"by":[]`，按指标、字段和单位核对。未启用本功能的工单沿用原流程。

~~~json
{
  "group_qc": {
    "by": ["site", "period"],
    "fields": ["estimate", "se"],
    "id": "rid",
    "basis": "按工单第 4 条分别报告各站点与时期的有效读数和缺测"
  }
}
~~~

- `fields` 中的字段须在每个已知指标下都有数值规则。不得兼作分组列。使用正确的指标字典并声明单位，缺乏量纲信息时先核实原件。
- 可选 `id` 指向原表中非空且唯一的记录编号，原文定位保留前导零。重复样品号不能唯一定位一行时，省略此项，沿用 `_row`。多来源行号含分区前缀。混合类型的身份列须先核对。省略 `basis` 时沿用配方依据。
- `grouped.json` 的 `groups` 数组每项是一组内一个量值字段的质量记录。缺失或无效的分组值在 `group` 中写为 null，按 `group_issues` 的原文和原因单列。未知指标保留原标签并按原规则隔离。未声明指标或目标单位时相应标签为空字符串。无输入的分组不生成虚拟记录。
- `grouped.csv` 按同一顺序输出，字典和数组列使用 JSON 文本。使用 UTF-8 读取，编号保留文本。核验时从快照、逐格台账、有效性和行去向重建两份结果。需要按合同改名时，将工单 `files` 设为 `{"qc.csv":"grouped.csv"}`。

## 计数与分母

每组 `input = retained + excluded`，`retained = eligible + unavailable + review`。有效真零 `zero` 是换算后 `eligible` 的子集。保留行中有待核标记时，以 `eligibility.csv` 的逐格状态为准。不可把未检出、低于检测限或待核读数计为零。多字段结果按字段分别核对，跨字段相加会重复计入同一来源行。

|字段|含义|
|---|---|
|missing、censored、range、invalid|输入格的缺测、删失、越界和无效分类。missing 包括字典定义的缺失码|
|bad_unit|单位列未被字典接受，或内嵌单位冲突。单位问题可与缺失、无效等并存|
|retained_ 加以上字段名|只统计保留行中的相应问题|
|missing_rate|missing 除以 input|
|retained_missing_rate、eligible_rate|retained_missing 或 eligible 除以 retained。分母为零时 JSON 为 null，CSV 留空|
|changed_cells、duplicate_rows|原词元与处置后文本不同的格数、参与重复键组的行数。包含排除行|
|ids、source_rows|原始编号与来源行号，按相同位置一一对应|
|zero_ids、review_ids、excluded_ids|有效零值、待核、隔离记录的编号|
|issue_ids、reason_ids|需追查的编号及按原因归档的编号。非有效格、排除行、分组异常和单位问题均可触发追查。一行可能有多个原因|

## 最小示例

复制随包的 `example.json` 到工作目录，顶层加 `"group_qc":{"by":["arm"],"fields":["reading"]}`。用 `python -B "$S/run.py" recipe.json --root "$S" --out grouped-demo` 和 `python -B "$S/verify.py" grouped-demo --root "$S" --rerun` 复算。此处 S 为技能目录。合成示例的 Test 组共 8 行，保留 7 行，6 个可用读数，1 个缺测，1 条等值重复被排除。

在真实工单中可使用如下片段。按本案改写完整条件并核对唯一命中，避免依赖分组顺序。

~~~json
{
  "select": {
    "valid": {
      "in": "grouped.json#/groups",
      "where": {"/group/arm":"Test", "/field":"reading", "/metric":"", "/unit":"V"},
      "get": "/eligible"
    }
  },
  "result": {"count": "$valid", "note": "保留行中可用 {{ $valid }} 个读数。"}
}
~~~

这里统计的是已发表汇总表的转录质量。不得由分组计数推断个体样本大小，不插补缺失。
