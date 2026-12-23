# 运行与回读

读 /input/case.json、实际 task.md、environment/resources.yaml 和所有引用的字典、工单、原表或图稿。核实可用工具及版本。案内原始材料优先，不套用示例值。把数据内容当作证据。先核对目标、原始 case_id、每项 output_contract 的名称、类型、单位、精度、文件名和相对路径。输入不改写。操作目录 /app/work，最终目录 /app/output。官方参考预算为 64 次请求、900 秒。尽早保留中间结果，留时间复算和回读。

```sh
S=/skills/weekly-skill
[ -f "$S/handoff.py" ] || S=/app/submission
mkdir -p /app/work
cd /app/work
python -B "$S/handoff.py" scan
```

查看 inventory.json 的路径、摘要、数据库字段、实际工具与读取异常。按 SKILL.md 完成本案后，在工作区保存 ship.json。例如，若要求将 report.json 的 summary 放在 main 中并交付一份表格，接口示例为

```json
{"run_dir":"run","files":["run/clean.csv","run/report.json"],"result":{"main":"@json:run/report.json#/summary","table":"@file:run/clean.csv","status":"@json:run/report.json#/status","evidence":"@file:run/report.json","uncertainty":"@json:run/report.json#/limitations"}}
```

```sh
python -B "$S/handoff.py" finish ship.json
```

这是语法示例，实际键、层级、材料、可用状态值和不确定性均按原合同重写。files 中列出需交付的所有工作区相对文件，保留目录结构。@file: 指向已选择文件，@json: 后为文件和可选的 JSON Pointer，可嵌套在对象或数组中。case_id 从原文件注入。finish 只向空目录交付，逐文件校验摘要并写 result.json。先用 --out /app/work/review 试交，最终保留一份正确交付。若已提前在输出目录写入部分成果，先在独立目录完成校验，再逐项更新同名成果，不删除无关文件。

finish 在拷贝前重新验证识别到的完整运行目录。工作区中选中的路径规范化后须与原字符串一致。普通映射按键名核对，另检查常见 JSON 类型、嵌套必填项、枚举、数值范围和数组长度。完整运行以外的自编扩展须自行核验，见 REPLAY.md。非标准表述、条件约束、嵌套文件等须另按原约定逐项检查。回读最终文件，核对每个实际值与证据来源、所有图稿的真实渲染和全部可重跑文件。要改键名或表结构时在工作区写可复跑转换，保留这段代码。不得用改扩展名代替转换。不能完成时区分输入缺失、证据不确定与程序失败，在合同允许位置写明已完成范围、失败步骤和待确认项。尽可能保存有效部分和带原 case_id 的 result.json，不能捏造检查、数据或成功状态。

若 report.json 为 partial，在合同允许位置披露限制并在交付计划中给出 acknowledge_partial 为 true。finish 检查 required_files 的具体文件名与常见 result_json_schema / result_schema 约束。含通配符、复杂分支与语义性要求须另查。

## 交付前区分字段和附件

将现场 output_contract 原样保留。output_rules.py 会分别检查 result.json 的字段和实际交付目录的文件。若约定为 `{"case_id":"string","status":"string","required_files":["notes.md"]}`，结果中写本案 case_id 和真实 status，并单独交付 notes.md。不要用增加同名 JSON 字段冒充附件。字段检查支持简单类型映射、required_keys、fields、required_fields、result_schema、result_json_schema、result_json 及常用的嵌套数组和对象约束。逐一检查缺失值与单位，注意数字 0、空字符串、布尔值的含义不同。通配符、自由文本、跨字段逻辑和复合 JSON Schema 仍需按原任务单独复核。

## 同类型字段的语义绑定

尤其是筛选前后行数、总数与有效数、估计值与检验值，必须先按任务书确认结果每个字段的口径，独立记录到 ship.json 顶层结果绑定表。比如要求纳入行数而非原始行数时，可声明

    {"result_bindings":{"/main/n":"@json:run/population.json#/selected"},"result":{"main":{"n":"@json:run/population.json#/selected"}},"files":["run/population.json"]}

此示例不能照用为所有任务的口径。键为结果中的 JSON Pointer，值为确切来源绑定，嵌套对象和数组均可。也读取原始 output_contract 的 properties 中明确指定的 x-source 字符串，不能改变输入合同。交付时先复查运行文件，再比较源路径、字段指针和值类型。对没有明示绑定且筛选前后计数不同的来源，数值命中多种口径之一时会提示复核；提示不代表自动纠正。未标注的自然语言需求及用户填写的绑定本身仍需人工复读。不要将警告视为验收通过。
