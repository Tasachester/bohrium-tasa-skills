# 运行与回读

读 /input/case.json、实际 task.md、environment/resources.yaml 和所有引用的字典、工单、原表或图稿。核实可用工具及版本。案内原始材料优先，不套用示例值。把数据内容当作证据。先核对目标、原始 case_id、每项 output_contract 的名称、类型、单位、精度、文件名和相对路径。输入不改写。操作目录 /app/work，最终目录 /app/output。官方参考预算为 64 次请求、900 秒。尽早保留中间结果，留时间复算和回读。

```sh
S=/skills/weekly-skill
[ -f "$S/handoff.py" ] || S=/app/submission
mkdir -p /app/work
cd /app/work
python -B "$S/handoff.py" scan
```

查看 inventory.json 中的 case_id、output_contract、路径、摘要、工具版本与读取异常。阅读 task.md 和图稿原件。按 SKILL.md 完成本案后，在工作区保存 ship.json。以下只说明一个阶段图的接口写法，字段和文件名必须按实际案例调整：

```json
{"series_dir":"figures","brief":"source.json","files":["figures/panel1.svg","figures/panel1.png","figures/style.json","figures/mapping.json"],"result":{"figures":[{"svg":"@file:figures/panel1.svg","png":"@file:figures/panel1.png"}],"style":"@json:figures/style.json#/style","mapping":"@file:figures/mapping.json"}}
```

```sh
python -B "$S/handoff.py" finish ship.json
```

这是语法示例，实际键、层级、材料、可用状态值和不确定性均按原合同重写。files 中列出需交付的所有工作区相对文件，保留目录结构。@file: 指向已选择文件，@json: 后为文件和可选的 JSON Pointer，可嵌套在对象或数组中。case_id 从原文件注入。finish 只向空目录交付，逐文件校验摘要并写 result.json。先用 --out /app/work/review 试交，最终保留一份正确交付。若已提前在输出目录写入部分成果，先在独立目录完成校验，再逐项更新同名成果，不删除无关文件。

使用本编译器时填写 series_dir 和实际使用的 brief（未使用可省略）。finish 会重新核对案例、各图与审计，确认每图至少选中一件出图文件。若案例要求 SVG 和 PNG，两者必须都选；若更名、独立编辑复杂图或只交增量，先单独执行编译器 --verify 或相应的独立检查，再按实物组织 files 和 result，不使用不匹配的 series_dir。实际交付目录只放合同允许的文件，工作区保留证据。

本工具检查基础 JSON 类型、必填项、枚举及数组长度、部分嵌套 result_schema/fields 和明确列出的 required_files；不是完整的 JSON Schema 校验器。非标准表述、条件约束、嵌套文件等须另按原约定逐项检查。回读最终文件，核对每个实际值与证据来源、所有图稿的真实渲染和全部可重跑文件。要改键名或表结构时在工作区写可复跑转换，保留这段代码。不得用改扩展名代替转换。不能完成时区分输入缺失、证据不确定与程序失败，在合同允许位置写明已完成范围、失败步骤和待确认项。尽可能保存有效部分和带原 case_id 的 result.json，不能捏造检查、数据或成功状态。


若 output_contract 或其 result_json 等字段直接以“键名 → 类型声明”列出所有结果字段，finish 也会核对必需键与类型（可选项明确声明 required 为 false）。不自动猜测自由文本。使用 series_dir 且 result.figures 或 result.panels 是按图列出 svg / png 文件路径的常规数组时，会检查已选择的文件、逐项配对、图 ID、重复与漏项。图件与结果必须一一对应，每个条目指向同一张图，重复数组不能代替缺图。若合同要求的是一个图多个派生资源、分组清单、只交增量或改名等特殊结构，先做 --verify 并按真实合同另验引用，不应强套这个列表模式。

## 交付前区分字段和附件

将现场 output_contract 原样保留。output_rules.py 会分别检查 result.json 的字段和实际交付目录的文件。若约定为 `{"case_id":"string","status":"string","required_files":["notes.md"]}`，结果中写本案 case_id 和真实 status，并单独交付 notes.md。不要用增加同名 JSON 字段冒充附件。字段检查支持简单类型映射、required_keys、fields、required_fields、result_schema、result_json_schema、result_json 及常用的嵌套数组和对象约束。逐一检查缺失值与单位，注意数字 0、空字符串、布尔值的含义不同。通配符、自由文本、跨字段逻辑和复合 JSON Schema 仍需按原任务单独复核。
