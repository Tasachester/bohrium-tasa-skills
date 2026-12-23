# 核对预期名册与实际转录

适用于工单明确提供预期完整键集合的汇总表。例如某统计年鉴应列出每个地区每个年份，转录后需要查清漏页、整组隔离和名册外记录。只有在名单的来源和粒度明确时才启用。核查结果单列，保持清洗表和隔离表原有的去向。

## 在配方中启用

下列片段放进 recipe。实际文件名、键、规范化方式和依据要按原件填写。其余数值规则照常配置。

~~~json
{
  "key": ["site","period"],
  "rules": {
    "site": {"type":"text","trim":true,"map":{"西区旧称":"西区"}},
    "period": {"type":"text"}
  },
  "roster": {
    "source": {"file":"register.csv","rename":{"地点":"site","年度":"period"}},
    "basis":"示例年鉴附录第 2 表范围，每个地点和年度只登记一次，附注确认西区别名。"
  }
}
~~~

- 名册用与主表相同的读取参数。原件应位于输入目录，来源进入 input-lock.json。SQL 查询须有固定顺序，已知行数时可加 expected_rows。多页主表可以用 sources。名册本身只接受一份表。
- 比较顶层 key 定义的**完整键**。两侧应用同一套 text 或 date 规则。文本编号保留前导零，默认不修剪、不忽略大小写、不猜别名。两侧及分表的同一键分量须有一致存储类型。空名册、无效或重复的名册键、规范化后碰撞、布尔或混合类型键均中止。名册列可重命名，勿用相似度、行序或数值读数配对。
- 不同层级的名册须先按字典明确对应关系。仅当合同定义了预期成员时才把缺口称为缺报。未列入名册的主表记录不自动剔除，缺报键不补行，不填值。

## 读数与追踪

roster.csv 先列名册中的键，再列名册外的键和主表无效键。列 key 为按 key 列序排列的规范值 JSON 数组。roster_row 指向名册原行。raw_key 保留名册原键，名册外取首条主表原键。source_rows、kept_rows、excluded_rows 为主表行号的 JSON 数组。按行号联查 snapshot.csv、decisions.csv 和 eligibility.csv。主表一个键可以有多个版本，按键计一次。

|status|判据|建议复查|
|---|---|---|
|matched|名册有键，至少一条主表记录保留|确认是否仍有待核或不可用读数|
|missing|名册有键，主表从未出现有效对应键|查原件和页码，确认适用范围|
|excluded|名册有键，所有对应主表行均被隔离|按 excluded_rows 查隔离原因|
|outside|主表有效键未在名册登记，无论其是否保留|检查录入、范围和字典版本|
|invalid_key|主表键不完整或无效，每条单列|回到源行确认身份|

roster.json 中 counts 提供上表五类计数。前三类之和应等于 expected。outside 按键，invalid_key 按行。observed_rows 为全部主表输入行数，kept_rows 包含所有保留行，包括名册外保留行。review_rows 标出仍待核的保留行。matched 只说明记录覆盖情况，可用于计算的读数须查 eligibility.csv。

在工单 result 中可用 `"coverage":"@json:run/roster.json#/counts"`，或 `"gaps":"@json:run/roster.json#/missing_keys"`。files 中可用 `{"coverage.csv":"roster.csv"}`。roster.json 含名册原键和来源元数据，按合同选择允许公开的字段。

核验时用 `python -B "$S/verify.py" run --root input --rerun` 重读两侧原件并复算覆盖情况。无原件时省略 --root 和 --rerun，只能根据保存的名册键、快照和决定核对内部一致性。

指定复合编号的交付格式时在 roster 内加 "separator":"/"。用 @json:run/roster.json#/missing_labels 和 @json:run/roster.json#/outside_labels 取得数组。原键包含分隔符或拼接后发生碰撞会中止。原始数组仍保留。
