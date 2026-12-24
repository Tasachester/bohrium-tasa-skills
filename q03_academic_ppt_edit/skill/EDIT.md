# 局部编辑、数据绑定与恢复

## 从原稿生成修改计划

运行 scan 后复制代表实际原稿的 F*-edit.json 至工作区 plan.json。它保留原始 SHA-256 和准确页数。逐项填 audience、seconds、version、allowed_pages、edits、slides 和 result。例如以下片段只改第 3 页。示意 id 和文字需换成 F*-starter.json 的实际值。

```json
{
  "version":"v2",
  "allowed_pages":[3],
  "edits":[
    {"op":"text","page":3,"shape":2,"old":"Results","new":"The candidate has a lower median error","reason":"Name the comparison for the review panel"},
    {"op":"cell","page":3,"shape":4,"row":3,"col":2,"old":"9.52 cm","new":"9.25 cm","reason":"Correct transposed digits against Table 1"},
    {"op":"notes","page":3,"old":"Read the reported numbers.","new":"Smaller means more accurate here. The median does not describe the worst trace.","reason":"Explain direction and scope"}
  ]
}
```

页、行、列从 1 开始。shape 为该页对象的 id，和占位符 idx、数组下标不同。每个操作必填 page、op、reason。按数组顺序应用，后续 old 用上一步的结果。text、notes、cell 的 old 必须是目标内唯一且精确的片段，换段用 `\n`，软换行用 `\u000b`。空白备注可用 old 为空串新增。合并单元格定位左上角。替换继承局部字符格式，跨样式替换和公式须回看。改错页、错版本、歧义匹配和触及动态域时先查原稿，不能通过取消限制来绕过。

slides 按原页序每页填 role、seconds、accept、evidence。需要时写 claim、finding、bindings 和能在备注中回读的 transition、qa、uncertainty。title、body、notes、layout 由保存稿提取，通常省略，显式提供将逐项核对。没有标题槽时核对第一段文本能否代表标题并另写 claim。受保护页原来没有备注且题目允许保留时可设顶层 retain_locked_notes=true，在结果列出限制。只对明确要求片段的任务设置 excerpt。编辑模式默认用原稿自身核对母版。要求同时符合另一模板时填 template 并检查签名是否匹配。出现冲突保留原稿和诊断。

## 三种视觉对象操作

- `picture` 需要 shape 和 file。替换单个内嵌位图，按比例放入原图框。PDF 必须另填 source_page 物理页码，可填 crop 与 alt。保留其他对象对原图的引用。原图注如需修改，另用 text。链接图、多媒体、SVG 备用图层需专门工具。
- `chart` 需要 shape 和 data 或同层 categories、series、unit。保留原图类型，限单绘图区折线、带标记折线、簇状柱形和条形。仅用于独占、单工作表、可完全重建的数据表。会替换工作簿，含计算、宏、其他业务数据、外链、复杂系列、误差线时不要用。核对轴上下限 min、max、格式、颜色和系列顺序。
- `add_figure` 在同页加一个原生图表、表格或引图。指定外框 box 和嵌套 figure。框单位为点，图注占框下方 caption_h 高度，默认 40。支持操作级 style。插入后核对图旁解释、来源和遮挡。示例为 `{"op":"add_figure","page":3,"box":[390,135,310,280],"figure":{"kind":"table","data":{"file":"pilot.csv","category":"Mode","columns":["Delay (ms)"]},"caption":"Table 1. Median delay"},"reason":"Show both values at source precision"}`。

## 用源表生成可编辑对象

生成模式的 figure、extra_figures 和上面的新增对象都可用下列写法。现有图表换数据时把 kind、unit、data 放到 chart 操作内。把对应输入表的 file、实际行号和原文放入同页 evidence，并引用研究材料中定义指标和样本的段落。

```json
{"kind":"column","unit":"ms","min":0,"caption":"Table 1. Median delay by mode (redrawn)",
 "data":{"file":"pilot.csv","category":"Mode","columns":["Delay (ms)"],"rows":["Control","Treatment"]}}
```

CSV/TSV 须为 UTF-8，首个非空记录为唯一列名。category 的每个值唯一。rows 选具体标签及顺序，省略表示全表。单位用列名末尾括号或 data.unit_column 列。优先一个单位一图。数值列提供有限数字，不自动乘百分比、填补缺测或换算量纲。原始小数精度有意义时用 table 或同时标精确值。复杂数据请保留原图和计算来源。

data-input.json 保留原始行段、列、文本和哈希。data.json 从保存的演示文件核对表格，或检查图表缓存、类别、轴单位、系列引用和嵌入工作簿。手工输入系列不享有源表绑定，须另查。对象换图要引用相同输入和物理页。派生文件以 @ 开始，相对工作区，记录上游文件及处理步骤。

## 版本链与交付

保留原稿只读。反复改稿时，可从同一原稿用累计操作在新目录重建。若需连续以上版为基准，建立工作区独立输入副本，保持材料相对路径，加入上版 PPTX 后重新扫描和固定哈希。每轮用新 --work、--plan 和 --out，保留修改理由及输出 SHA-256。原稿重建比较按页序，跨页合并与移动同时核查 from 和 omitted。

```sh
python -B "$S/versions.py" diff v1/deck.pptx v2/deck.pptx --allow 3 --before-pdf v1/deck.pdf --after-pdf v2/deck.pdf --out comparison.json
python -B "$S/versions.py" restore v1/deck.pptx "$VERIFIED_V1_SHA256" recovered.pptx
```

只有一方有 PDF 时省略两个 PDF 参数。省略 --allow 允许整稿变化，空 --allow 锁定所有页。差异包含页面、部件、前后校验值和有限数量的字段示例。对同一引擎与设置生成的两份真实 PDF，用 PyMuPDF 以 72 dpi 比较画面，查看变动像素数和包围框。元信息不能证明文件来源，须保存真实导出记录。恢复依赖保存的原文件与独立记录的哈希，不覆盖现有路径。交付时仅把选定完整版本放入输出目录，避免将旧 PDF 与新 PPTX 混合。

## 教学例的第二轮

按 GUIDE.md 在 demo/out 得到第一版，原示例命令也可以加 --chart。再执行下列命令。这里的 demo 只用于本地学习。

```sh
python -B "$S/example.py" demo --revision
python -B "$S/deck.py" scan --root demo/input --work demo/w2
python -B "$S/deck.py" lint --root demo/input --work demo/w2 --plan demo/edit.json
python -B "$S/deck.py" build --root demo/input --work demo/w2 --plan demo/edit.json --out demo/v2
python -B "$S/versions.py" diff demo/out/deck.pptx demo/v2/deck.pptx --allow 3 --before-pdf demo/out/deck.pdf --after-pdf demo/v2/deck.pdf --out demo/compare.json
```

示意结果为 `{"changed_pages":[3],"issues":[]}`。确认第 3 页标题明确指出延迟，讲稿限制为单台设备，其余三页无意外改动。填写 demo/v2/review.json 后再用 finish.py 指定 --root demo/input --out demo/v2 完成验收。

## 2.2 版的局部修订复核

1. 案例顶层与 constraints 中的 allowed_pages、protected_pages、locked_pages 是从 1 开始的整数数组。相互冲突时取最严格限制；不能删掉 starter 或 edits 逃避保护。保留原稿哈希、允许范围和每条指令的原值，不要把局部修改伪装成换模板。
2. lint 对新写入的常用物理量和百分比做字面比对，来源须是本页已定位的原文。例：原文为 9.25 cm，稿中为 92.5 mm，须在该页写 `"quantity_review":[{"value":"92.5 mm","ref":1,"reason":"原文 9.25 cm × 10 mm/cm；同一估计量，保留三位有效数字"}]`。ref 为本页 evidence 的 1 起始索引。保留警告并自行核算。此机制不能替代组别 bindings，也不能证明推导；局部替换会按整字段重读；独立单位列、未覆盖的复合单位、图像证据及数量归属须另行核查，不得用说明掩盖无来源数字。
3. build 在常规局部编辑后用相同 LibreOffice 配置另导出一次原稿，并在临时目录用 PyMuPDF 逐页比较。visual-diff.json 的 status 为 compared 时，查看 diff.json 中每页 visual.pixels、bbox 及部件变化；任何未授权变化都须核查。notes 编辑可不改变画面。动态日期、缺字和字体回退可能造成像素漂移。对外部 PDF 或转换工具不足的情况，状态为 unverified，须手工完成上节双 PDF 对照，不能声称像素一致。生成新稿或获准整册重排不做局部锁页比较。
4. 复核时若出现丢失预览或输入漂移，finish.py 会报告阻断。不要将 needs_review 当作完成状态。只在逐页查明来源、导出与演示效果后，按案例枚举写真实状态。

## 对象级保护

在 case.json 顶层或 constraints 中，形如 "protected_shapes":{"3":[4,7]} 的约束表示第 3 页对象 4、7 不得改动。locked_shapes 同义。若规定 "allowed_shapes":{"3":[2,4]}，只接受这些已列出的原对象，不能添加新图。页号从 1 开始，键为十进制字符串。对象 ID 取自 F*-starter.json 的 id，不能填占位符 idx。多项限制同时执行。备注不属于页面形状，仍受页级权限限制，另查题目是否允许修改备注。自然语言限制和其他结构需执行者单独核对。不要为方便操作改动 case.json。

## 用原文找对象

在既有 edits 中，text 或 cell 的 shape 可写为 "find"。页号、原稿摘要、精确原文、替换内容与原因仍必填。会展开组内对象，不扫描别页。表格省略行列号时按原文定位，可进一步限定第一列的 row_label、第一行的 column_label 或对象的 shape_name，均按原文精确匹配。显式行列号从 1 起算。例子如下。

```json
{"page":2,"op":"cell","shape":"find","row_label":"处理组","column_label":"随访时间","old":"6 周","new":"8 周","reason":"核对勘误表后的随访终点"}
```

操作前先查固定原稿，全部定位完再检查实际 shape ID 是否获准。一个字段中有多处相同片段、多个单元格命中或原文缺失都要人工确认。多个操作依次执行，依赖前一步新内容的操作请显式给出对象地址。检查 request.json 原始意图、plan.json 解析后的地址、changes.json 新旧值和 diff.json 的受影响页。确保替换后的量值有原始证据，不能仅因命中字符串就认定内容有据。
