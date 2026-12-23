# 复核同一行的分项与总计

只有字典确认各分项互斥、合计覆盖同一范围、单位可加时，才在配方顶层填写 `balances`。本功能逐行复核，不推断个体情况、不反求缺项、不汇总不同层级的均值。各列先按原有规则换算、检查合法范围，随后检查合计，最后仍由原工单决定去重与版次。

下面是合成配方片段。人数列均为无量纲整数。比例均以百分数记录，`u` 的值必须是 `%`。实际字段及容差以来源为准。

~~~json
{
  "rules": {
    "a": {"type":"number","integer":true,"min":"0"},
    "b": {"type":"number","integer":true,"min":"0"},
    "n": {"type":"number","integer":true,"min":"0"},
    "x": {"type":"number","unit_column":"u","target_unit":"%","factors":{"%":"1"},"min":"0","max":"100"},
    "y": {"type":"number","unit_column":"u","target_unit":"%","factors":{"%":"1"},"min":"0","max":"100"}
  },
  "balances": [
    {"id":"subtotal","parts":["a","b"],"total":"n","tolerance":"0","basis":"示例字典第 1 条，分类人数之和等于同组总人数","action":"quarantine","unavailable":"flag"},
    {"id":"shares","parts":["x","y"],"constant":"100","unit":"%","tolerance":"0.1","basis":"示例字典第 2 条，舍入后允许相差 0.1 个百分点","action":"flag","unavailable":"flag"}
  ]
}
~~~

- 分项至少两列且不能重复。指定一个独立总计列 `total`，或用 `constant` 指定同单位的常量。容差为必填的非负绝对误差。常量和容差用整数或十进制字符串。核验条件为分项和与预期值之差的绝对值小于等于容差。
- 同一检查内所有列均需绑定数值规则并采用相同目标单位。无单位列只适用于字典已确认同口径的分项。可用 `unit` 进一步限定目标单位。若同列含不同指标，在检查对象中加 `"metrics":["指定指标名"]`，名称须见指标字典。多条检查使用不同的 `id`，允许文字、数字、点、连字符和下划线。
- 缺失、删失、无效或越界的字段使该项无法核验。即使配置了保留越界原值，也不参与计算。超容差默认整行隔离，无法核验默认整行待复核。两种情形可分别用 `action`、`unavailable` 指定 `quarantine` 或 `flag`。待核行的数值不会进入可用集合。若通过 desk.py 交付仍有待核的结果，按原工单明确标为部分完成并说明原因。
- 人数 2、3、6 触发 `balance_violation:subtotal`，差值为 −1。比例 33.3 与 66.6 在边界内通过。一个分项为真零可照常计算，删失值 <1 则记为 `balance_unavailable:shares`。通过时不添加事件。
- 在 `decisions.csv` 查看原行的隔离或待核原因。在 `changes.csv` 筛选 `@rule`，`before` 中的 JSON 给出规范值、预期值、带符号差值和容差，或列明无法核验的字段与原因。`after` 留空，因为规则不改动原数值。原文和换算过程见 `cells.csv`，依据见 `rules.json`。用原有 `verify.py` 加 `--root` 和 `--rerun` 复核。

## 直接按工单导出

配方顶层加入 "balance_report":{"id":"rid"}，指定非空唯一标识。exports 的列值 "balance:sum" 绑定 id 为 sum 的检查，取 pass、violation、unavailable 或 not_applicable。完整依据保留在 balances.json 和 changes.csv。

默认情况下，待核行仍须披露为 partial。仅当原合同明确规定“缺项标注并逐行披露即属完成”时，工单顶层可以加入 "disclose_unavailable":{"check":"sum","basis":"工单的原文定位"}。这一例外只适用于唯一指定检查的缺项标记。result.uncertainty 必须用 {{ @json:run/balances.json#/checks/sum/unavailable_text }} 动态列出标识。超差 ID 可用同路径的 violation_text。不能据此把待核单元格转为可用，其他待核原因和没有保留记录时仍要求部分完成。
