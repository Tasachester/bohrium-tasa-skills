# 将真实结果交到合同指定位置

先在 `/app/work` 读 inventory.json、case.json、实际任务与工单。核对原 case_id、合同每个键、层级、单位、有效位、允许状态、行序、空值和文件名。运行参数见 [SKILL.md](SKILL.md)。**默认底稿只是证据，不保证等于本案输出格式。**

## 1. 精确列名与状态

在 recipe.json 增加 `exports`。例如，工单要求逐记录保留来源和状态时，可参考以下片段，实际列名照原合同重写。

```json
{
 "exports":{"table.csv":{"from":"clean","columns":{
  "line":"_row","key":"decision:key","observed":"raw:value","treated":"value",
  "qc":"cell:value:reason","standard_unit":"cell:value:target_unit"
 }}}
}
```

`from` 可取 clean、excluded、snapshot、decisions、cells、changes、field_audit 或 metric_audit。普通字段从选中表取；有行号时用 `raw:列`、`decision:属性` 或 `cell:列:属性` 关联底稿。若需保留所有输入，选 snapshot 并从 decision:disposition 显示去向，不要把被排除的候选值当有效结果。映射状态可写 `{"get":"decision:disposition","map":{"kept":"保留","excluded":"排除"}}`，漏映射会停止。复杂派生、非 CSV 或需要数值类型的内联 JSON，单独写适配器、保存代码和精度核验，不可手抄改数。

## 2. 绑定实际文件

若需要按数值单元格逐一说明去向，可在 exports 中使用 `"from":"eligibility"`。字段包括 row、metric、field、key、source_token、source_unit、status、value、unit、cell_reason、cell_action、row_reason、review、selected_row 与 basis。四个互斥状态按顺序确定。整行隔离为 excluded，待核实行为 review，保留的空值为 unavailable，保留的非空异常为 review，其余已通过所配置检查的值为 eligible。仅最后一类在此表填入值，原始决策仍见 clean.csv 和 excluded.csv。eligibility.json 按指标、字段与目标单位分别列数值单元格数、真零与转换前后表示。未识别的指标不推测类型，另查 decisions.csv。此表用于核对交付数据，不自动批准下游统计。

下例只展示语法。若合同允许在 run/ 下交付全部可复算证据，工作区 `ship.json` 可采用：

```json
{
 "files":[],"runs":["run"],
 "result":{"table":"@file:run/table.csv","quality":"@json:run/quality.json#/field_audit",
 "retained":"@json:run/quality.json#/output","excluded":"@json:run/quality.json#/excluded",
 "review":"@json:run/quality.json#/unresolved","sources":"@json:run/report.json#/input",
 "uncertainty":"@json:run/report.json#/uncertainty","status":"partial"}
}
```

- `runs` 核验对应运行目录并复制其清单中的脚本、规则、版本、日志、结果和哈希；`files` 仅列额外的工作区相对文件，不能重复。合同若**指定输出根目录**或限制交付文件，先用可重跑脚本在工作区生成要求的根目录文件和可核验依据，显式用 files 选取；不能只引用不存在的路径。不要把无关输入、个人资料或演示结果带入交付。
- `@file:` 指实际选中的相对路径，`@json:文件#/指针` 可绑定真实数字和对象，`@csv:` 将已选 CSV 变为全字符串行数组，仅在合同匹配时使用。`case_id` 自动从原件注入。写真实状态与不确定性，只有全部验收完成才声明成功。

```sh
python -B "$S/handoff.py" finish ship.json --out /app/work/review
# 逐项回读 review/result.json、要求的所有表、日志与脚本。修订用新空目录。
python -B "$S/handoff.py" finish ship.json --out /app/output
```

默认输入根 `/input`、工作目录 `/app/work`，也可用 `--root` 与 `--work` 指定。finish 仅写空目录，并对复制内容校验摘要。若已有阶段输出，先在独立目录完成验收，再逐项更新同名成果，不删除无关文件。工具仅覆盖常见必需字段、基础类型、枚举、长度和范围约束，不能通读所有自然语言合同。人工检查漏键、单位、原文引用、运行失败、未知项及路径。不要因生成了 result.json 就宣称本案通过。

## 交付前区分字段和附件

将现场 output_contract 原样保留。output_rules.py 会分别检查 result.json 的字段和实际交付目录的文件。若约定为 `{"case_id":"string","status":"string","required_files":["notes.md"]}`，结果中写本案 case_id 和真实 status，并单独交付 notes.md。不要用增加同名 JSON 字段冒充附件。字段检查支持简单类型映射、required_keys、fields、required_fields、result_schema、result_json_schema、result_json 及常用的嵌套数组和对象约束。逐一检查缺失值与单位，注意数字 0、空字符串、布尔值的含义不同。通配符、自由文本、跨字段逻辑和复合 JSON Schema 仍需按原任务单独复核。


## 兼容分步工单

工单的 recipe.json 可以和手工投影的交付文件放在工作目录根部。此时计算底稿须位于 run 子目录，且配方与原件一致。handoff.py 将重新核验该底稿。单独放在工作目录根部的适配文件仍须由适配脚本按合同逐列回读。需要自动复核投影时，使用配方的 exports。底稿内的文件必须登记在清单，未完成的底稿不得交付。
