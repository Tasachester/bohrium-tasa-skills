# 运行与回读

读 /input/case.json、实际 task.md、environment/resources.yaml 和所有引用的字典、工单、原表或图稿。核实可用工具及版本。案内原始材料优先，不套用示例值。把数据内容当作证据。先核对目标、原始 case_id、每项 output_contract 的名称、类型、单位、精度、文件名和相对路径。输入不改写。操作目录 /app/work，最终目录 /app/output。官方参考预算为 64 次请求、900 秒。尽早保留中间结果，留时间复算和回读。

```sh
S=/skills/weekly-skill
[ -f "$S/handoff.py" ] || S=/app/submission
mkdir -p /app/work
cd /app/work
python -B "$S/handoff.py" scan
```

查看 inventory.json 的路径、摘要、数据库字段、实际工具与读取异常。按 SKILL.md 完成本案后，在工作区保存 ship.json。例如，若要求结构化统计结果和两份证据文件，接口示例为

```json
{"run_dir":"run","files":["run/clean.csv","run/report.json"],"result":{"main":"@json:run/report.json#/tests","table":"@file:run/clean.csv","status":"@json:run/report.json#/status","evidence":"@file:run/report.json","uncertainty":"@json:run/report.json#/limitations"}}
```

```sh
python -B "$S/handoff.py" finish ship.json
```

这是语法示例，实际键、层级、材料、可用状态值和不确定性均按原合同重写。files 中列出需交付的所有工作区相对文件，保留目录结构。@file: 指向已选择文件，@json: 后为文件和可选的 JSON Pointer，可嵌套在对象或数组中。case_id 从原文件注入。finish 只向空目录交付，逐文件校验摘要并写 result.json。先用 --out /app/work/review 试交，最终保留一份正确交付。若已提前在输出目录写入部分成果，先在独立目录完成校验，再逐项更新同名成果，不删除无关文件。

本工具检查基础 JSON 类型、必填项、枚举及数组长度。非标准表述、条件约束、嵌套文件等须另按原约定逐项检查。回读最终文件，核对每个实际值与证据来源、所有图稿的真实渲染和全部可重跑文件。要改键名或表结构时在工作区写可复跑转换，保留这段代码。不得用改扩展名代替转换。不能完成时区分输入缺失、证据不确定与程序失败，在合同允许位置写明已完成范围、失败步骤和待确认项。尽可能保存有效部分和带原 case_id 的 result.json，不能捏造检查、数据或成功状态。

run_dir 指向本次完整工作目录；finish 会重验哈希、行账、统计量与 case_id、合同是否一致。此例中的状态只能在合同接受时直接引用，最终需按实际合同翻译。部分结果先写清失败原因和残存不确定性，再在 ship.json 顶层写 `"acknowledge_partial":true`，不得绑定 complete 等成功状态。文件不全、运行本身失败时，保留进度证据，按原合同单独组织部分交付并说明未完成复算。required_files 中具体文件名与 result_schema 下部分类型可自动检查；不是完整 JSON Schema 实现。检查结果中所有图件、字典、代码和日志是否按任务要求选入，尤其注意原表中的隐私字段只在允许的输出范围内使用。不要把本地教学数据和课外证据当平台材料。

## 交付前区分字段和附件

将现场 output_contract 原样保留。output_rules.py 会分别检查 result.json 的字段和实际交付目录的文件。若约定为 `{"case_id":"string","status":"string","required_files":["notes.md"]}`，结果中写本案 case_id 和真实 status，并单独交付 notes.md。不要用增加同名 JSON 字段冒充附件。字段检查支持简单类型映射、required_keys、fields、required_fields、result_schema、result_json_schema、result_json 及常用的嵌套数组和对象约束。逐一检查缺失值与单位，注意数字 0、空字符串、布尔值的含义不同。通配符、自由文本、跨字段逻辑和复合 JSON Schema 仍需按原任务单独复核。
