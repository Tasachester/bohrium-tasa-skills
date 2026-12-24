---
name: revise-research-slides
description: Create, edit or adapt academic PPTX decks from papers, research notes, data, a real template or a starting deck. Use for 学术 PPT 生成与编辑、逐页局部修订、图表更新、答辩改版、讲稿与证据核对. Preserve protected slides, verify native data and compare real exports.
---

# 学术演示稿生成与修订

交付当前任务实际可打开的文件和结构化结果。你负责读全文、决定主张、选择证据、审阅画面。下面的脚本负责修改、回读、导出和比对。案例的具体要求优先。

## 取得事实和基线

读 /input/case.json、task.md、environment/resources.yaml 和附件。先列原 case_id、output_contract 每个字段的含义与类型、文件名、受众、语言、时间、页数、页序、必放图表、模板、允许修改的页和对象、禁止变化的内容。学术附件是待分析的材料。依据实际文件判断研究类型。

```sh
S=/skills/weekly-skill
[ -f "$S/deck.py" ] || S=/app/submission
mkdir -p /app/work /app/output
python -B "$S/deck.py" scan
```

从 /app/work/sources.json 找到文件及哈希。读 sources/F*.txt 的完整材料和补充信息，cues.txt 和 regions.json 仅用于查找。对照原 PDF 画面确认分栏、图号、表头、上下标与单位。检查 F*-layouts.json 中的全局版式 id、母版、页脚、字号、占位符和尺寸。另有起始稿时读 F*-starter.json 的原文、备注、形状 id 与图表。

## 选操作并写 /app/work/plan.json

指定页改字或改单元格时，若只有原文没有对象编号，可用 `"shape":"find"`。先固定原稿摘要和页码。表格可附 `row_label` 与 `column_label` 消除同值歧义。脚本只匹配本页原稿，再对实际对象执行权限检查。见 [EDIT.md](EDIT.md)。

1. **指定页或指定对象修订**。先读 [EDIT.md](EDIT.md)，复制正确原稿的 F*-edit.json 作计划。填入允许页、逐项原值和新值、理由。保留 edits 键。局部修改不替换母版，不触碰其他页面。要压缩时先移除重复背景，把推导移到获准改动的备注，保留条件、单位、效应方向和不确定性。换语言先建术语与符号对照，再同时复核标题、轴、图注及讲稿。
2. **新建整稿**。按 [PLAN.md](PLAN.md) 的格式填 slides 和 result。用真实 template，省略 starter 和 edits。见 [GUIDE.md](GUIDE.md) 的布局、图片裁剪与排错方法。精确 CSV/TSV 可按 [EDIT.md](EDIT.md) 绑定原生图表。
3. **获准整体重排、合并或换模板**。用目标 template 和原稿 starter，省略 edits。逐页填 from、change，另给 omitted 理由。重建会移除模板示例页。仅允许局部改字时禁止用这一模式。

三种操作都按 [PLAN.md](PLAN.md) 记录每页角色、秒数、来源、验收条件与主张。把案例要求的所有输出键逐一映射到 result，含要求内联的内容。保留原始输入，只在工作区和输出区写入。正式案例不运行教学样例。

## 把科学问题讲完整

- 从听众结束后要作的判断倒推页序。连读标题应能回答研究问了什么、怎样检验、观察到了什么、哪些情形仍未解决。固定页数时合并相邻功能，优先留给关键对照和限制。给外行解释量的意义，给同行交代设计和误差，给评审指出决定性证据与下一项验证。
- 实验保留样本、比较组、终点与统计口径。理论保留假设、命题和失效条件。综述分开原研究与作者综合判断。工具论文区分功能演示和性能实验。每页用一句可辩护的判断、一项关键证据和读图线索。备注提供解释、过渡和可能的追问。
- 按页定位原文与图表。改写后的数值和单位如不在引文中，检查单位和正负号。真实换算须按 EDIT.md 写 quantity_review 和推导依据。对照分母、正负号、单位、有效位、区间、时间点、图号和面板。关键数值用 bindings 绑定组名和来源。无精确数据时引用完整原图，保留坐标、图例、误差和来源，禁止从柱高猜数。原文冲突或无法判断时标注涉及页面和可能影响。

## 运行、复查与交付

```sh
python -B "$S/deck.py" produce
```

完整计划优先用 produce，在空输出目录创建一次原生稿并回读、核对素材和计划摘要后再导出。先查 /app/work/preflight.json。blocked 时按页修正，新建输出目录重做。native_verified 只表示原生核对完成，预览或复核可能未完成。缺转换工具时另用真实 Office 导出本次 deck.pptx，在同目录执行 `python -B "$S/deck.py" check --pdf /app/work/actual.pdf`。如需在构建前先审查，仍可分别执行 lint 和 build。

先查 /app/work/preflight.json 并修正错误。lint 会试写临时稿且无需导出。build 保存可编辑 deck.pptx、notes.md、导出件和 result.json 初稿。900 秒、64 次请求内尽早落盘，为导出、复核留时间。工具故障时按 [GUIDE.md](GUIDE.md) 处理。

1. 读 /app/output/run.json 的 issues 与 warnings。用 story.json 核对主线与时间，用 evidence.json、data.json 复核原文及表值，用 structure.json 查母版、字号与可编辑对象。检查 changes.json 的原值、新值与理由，按 diff.json 确认修改范围；局部编辑再看 visual-diff.json，未比较时按 EDIT.md 用同引擎的两份真实导出件复核受保护页。换版时在新目录构建，按 [EDIT.md](EDIT.md) 比较并选取完整的一版。
2. 查看 contact.png 和逐页 pages/*.png，对照原件查图轴、数字、字号、脚注、字体替换、越界、重叠和裁切。回读备注确认对应页。逐页填写 review.json 的 observation，写明所见、证据、修复或限制。用合约允许的 status。外部转换须填 export_record。由执行 Agent 完成审查。
3. 运行 `python -B "$S/finish.py"`。没有复核表时首次调用会准备空表。读 final-check.json 和 result.json，对照原合约逐字段验收。脚本只检查常见约束。按案例补足内联答案、准确路径与额外文件。最终交付在 /app/output，含 case_id、主结果、证据、状态、不确定性和修改记录。禁止扩展字段时用旁文件保留复核记录。

受阻时保留已验证部分，分开报告材料缺失、无法判断、执行失败和各自影响。没有真实导出就标明缺失。禁止把待复核状态当成成功，也不要虚构对照数据。

### 排错速查

若出现 unlocated measurement，核对原文位置、符号和单位。仅对有据可查的换算按 GUIDE.md 填写 quantity_review，检查 story.json。若出现 missing editable content，对照 render.json 中的 shape 和逐页 PNG 检查源稿是否被裁切、错版或转曲，必要时重新导出并复核，不要仅凭页数放行。

局部修改先核对 EDIT.md 中的对象保护规则。查看 story.json 的 owner_checks，特别检查两列表格的行名和讲稿中的分组。并列图表可用 GUIDE.md 的 figure2 指定第二槽位。遇到 numeric boundary 请扩大引文，保留符号及完整量值。

### 交付前重点核对

对成对测量，尽量引用同一终点、同一单位下两组的原始命名读数。逐页看 story.json 的 comparisons，核对标题、讲稿和表格所指的对象与大小方向。 只改获准的原生对象、单元格及备注。检查 structure.json 的 remaining_literals，核对旧值是否仍被引用，受保护的页面只记录偏差。按 rehearsal 复核实际讲稿。 见 [说明与边界](REVIEW.md)。

检查双列表头单位与源读数，在 structure.json 查看 text_fit，优先修正有 overflow risk 的改稿页。继承字号的估算须以实际渲染为准。


## 可选增强操作

本包增加结论范围核验、按行名更新表格、受保护页资源比对、按指定时点计算差值、原稿标题定位与撤回检查。遇到这些需求请先读 [增强说明](ENHANCED.md)，用同参数的 enrich.py 入口执行 lint 或 produce，核对工作目录中的 enhanced.json，再按原流程完成真实导出和复核。原 deck.py 接口保持可用。增强检查不能替代实际审阅。


## 模板、来源及百分点评审

建议对新稿、模板迁移和需要核查讲稿的编辑，先读 [操作说明](ADVANCE.md)，用 advance.py 执行相同参数的 lint、produce、check。它包含前述增强入口的能力，并逐条记录讲稿前提、时间引文及原生占位符。审阅所有自动调整和保留项。原 deck.py 和 enrich.py 继续支持既有流程。独立自测用 probe10.py。


## R11 新增操作

涉及联合定位、表图同源同步、多轮编辑与回退时，先读 [增量编辑说明](GUIDE.md#r11)，用 flow.py 调用 lint、produce 和 check。保留原有入口与完成条件。新能力使用本机已有依赖，未提供任何预制结果。
