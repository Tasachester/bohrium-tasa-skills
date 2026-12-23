# 复跑接口与最小示例

11.6.1 的 [多栏原文入口](../SKILL.md) 使用 --journal。引用记录中的 region 和 bbox 从原 PDF 重新计算，逐页核对片段及完整单元格，无法确认续表时停止合并。明确点名两至四个组别时，结果页可并排展示一至两列原始读数。请同时核对整表、摘录列和文字中的组别。

表头单位可以支持同单位、同精度的原始单元格。程序只检查可明确定位的简单归属句。同名指标、多组并列、换算、推导、变化方向和跨章节推论要逐项回查原文。改稿后，结果页会引入表格片段，其他文字页会补引点名的行所在片段。要引用其他正文段落，请用 --plan 显式添加证据。以下为兼容接口。

增强版 11.5.2。逐页对应的重建、浅色宽幅排版及按键差额分析可按 [简稿入口](../SKILL.md) 执行。差额以目标减基准的顺序写入备注。含负数时另列两个绝对值之差，单位沿用该列差额单位。交付前请核对公式、单位及绝对值的科研含义。本文中的 S 指向本指南所在的 plus 目录，默认安装路径为 /skills/weekly-skill/plus。以输入中的实际页数、时长、模板槽位与证据为准。

### 同一数据的图表并排

双内容版式需要兼顾趋势和精确读数时，优先让两个原生对象共用一份数据。主 figure 为曲线，extra_figures 放原生表，两处 data 使用相同的 file、category、columns。写入对应占位符后核对图表缓存、嵌入工作簿、表格单元格与原始列。为每页引用完整数据行范围、论文图注和原文限定条件。短摘要只保留关键发现，原始读数在图表旁可查。若占位符偏窄，优先保留图例、负号、单位和必要的说明。跨时刻的观察不能当成独立样本。

## 长文起稿和修订

先核对论文正文与综述的边界。自动模式遇到至少 1200 字符且有三类可识别章节的文档时生成 WORK/reading-map.json 和 WORK/timing.json，按章节位置安排不同结果页，并保留完整限定语。逐页对照原件，核对否定、引文归属、研究对象和时间范围。文献目录和相关工作仅从起稿候选中排除，原件与索引保留。多栏断行、跨页句、附录和跨论文汇总需回到原页复核。缺少引文时从原文补入计划，避免借用历史数据。

长文初稿的 style.reading 使用原生占位符、首句与支持句两级字号。style.accent_title 使用主题强调色，深色背景、复杂母版或格式固定时按模板调整或禁用这两个选项。按任务要求排页码，特殊页脚需显式设置位置。用讲稿解释比较依据，核实数字的科学含义后按下文修订并完成终检。若时长有调整，从最终 changes.json 的各页结束时间减开始时间重算，初稿计时文件仅供参考。

## 起稿与数值核对

用 `python -B "$S/workflow.py" --root INPUT --work WORK --out OUT --auto-plan` 生成可编辑初稿。先看 WORK/workflow-report.json 的缺证和多来源提示。明确要求逐页沿用模板且页数一致时，可在自建工单中设 match_example_layouts 为 true。平台输入保留原样，复杂页面在计划中明确 layout 和 slots。方法证据缺失时补读原文，未来工作不能充当结果。等距时间图的箭头仅表示首末读数，核对全部中间点、负号、单位和趋势后再改写讲稿。

简单题注可以生成两列原生表。打开 evidence.json 中的 table_cells、count_owners，查每行和正文简短计数对应的引文序号。手填多列表需要同页引用从首行开始且含表头的完整 CSV 或 TSV 范围，首列名和行键、其余列名必须与源表一致，可换序。优先直接配置 figure.data。遇到 mismatch 应核对原始行列，ambiguous 和 unresolved 需缩小引文范围或核实键名。重复测量、别名、跨表合并、换算、区间或统计推断需另写推导并人工复核。

## 先选择计划方式

已读材料并写好计划时，用 python -B "$S/workflow.py" --root INPUT --work WORK --out OUT --plan PLAN。已有扫描索引可直接调用同目录的 deck.py produce。检查 WORK/workflow-report.json 或 WORK/preflight.json，再逐页核对 OUT/pages 与原件。确认无误后按下文填写 review.json 并执行 finish.py。记录具体的图、表、数字或版式观察，逐页填写。

起草时用 --auto-plan 代替 --plan PLAN，输出到独立草稿目录。多份 CSV 另用 --bindings FILE 提供示例形式 {"3":"lab/raw.csv","4":"lab/table.csv"}。自动模式只适合整册迁移与简单矩形数据，不能自动推断来源归属、图号或者因果。它按第一列唯一键排列，只在识别为等距时间时默认连线。不同任务要复核版式、时长、各组单位、有效数字和原始任务的每一个字段。编辑 WORK/plan.auto.json 另存为 PLAN，核实内容后移除 draft_only，换空目录重建再送审。只填复核表不能把自动初稿变成定稿。

主流程用 data.json 核对逐行值、图表和内嵌表格。独立的 studio.dataset 提供 lines、line_spans 和 records，分别为结束物理行、起止物理行和含表头的逻辑序号。studio.endpoint 只接受有限十进制与科学计数法，拒绝下划线、空值和可能将差异舍入为零的显示精度。原生数字图在浮点转换失真时请保留逐字表格。核验器区分 XML 缓存和工作簿的十六位有效数字序列化，不能据此推断科学归属。

## 环境

Python 3.10+。本次 Windows 验证使用 Python 3.12、python-pptx 1.0.2、Pillow 13、WPS 12、Poppler 和 pdfplumber。Linux 可用 LibreOffice 与 PyMuPDF。通用槽写入使用 python-pptx 的占位符替换接口，升级版本前需用实际模板回归。可在允许安装的自有环境用下列命令从 PyPI 安装。评测时优先使用资源清单中的环境和离线依赖，禁止依赖联网。

```sh
python -m pip install python-pptx==1.0.2 Pillow PyMuPDF
python -c "import pptx,PIL,shutil;print(pptx.__version__,PIL.__version__,shutil.which('soffice') or shutil.which('libreoffice'))"
```

自动导出使用系统 LibreOffice Impress 及其 PDF 过滤器，通过 PATH 找到 soffice 或 libreoffice，每次独立用户配置目录，转换超时 105 秒。Linux 可用系统包 libreoffice-impress、fontconfig、poppler-utils。PDF 优先 PyMuPDF，没有时使用 pdftoppm 和 pdfplumber 或 pdftotext，部分字体及区域检查会降级。优先使用模板字体，缺失时只在规则允许下指定替代并记录实际名称、字宽变化和原因。材料、字体和模板均由使用方提供，本包不分发字体、模型或论文。

## 一页接口演示，仅供试运行

以下内容均为虚构输入。准备一个可读的 target.pptx，假设其第 1 号版式为标题加正文（编号从 0 开始）。真实任务始终先 scan。下列命令可在有依赖的空目录执行，S 指向本指南所在的 plus 目录。

```sh
mkdir -p input work
python -c "from pptx import Presentation; Presentation().save('input/target.pptx')"
echo '{"case_id":"example","output_contract":{"presentation":"file","preview":"file","map":"array"}}' > input/case.json
echo 'In the pilot, the median delay was 8 ms across 12 trials on one device.' > input/pilot.txt
python -B "$S/deck.py" scan --root input --work work
cat > work/plan.json <<'JSON'
{
  "template":"target.pptx","audience":"实验室同事","count":1,"seconds":30,
  "result":{"presentation":"$deck","preview":"$pdf","map":"$evidence"},
  "slides":[{
    "layout":1,"role":"结果","title":"单台设备的中位延迟为 8 ms",
    "body":["试测共运行 12 次","该结果只覆盖一台设备"],
    "notes":"这里报告中位数。要判断设备间差异，还需在其他设备上重复测量。",
    "seconds":30,"uncertainty":"未测量设备间变异。",
    "evidence":[{"file":"pilot.txt","loc":"L1","quote":"In the pilot, the median delay was 8 ms across 12 trials on one device.","supports":"标题、重复次数与适用范围"}]
  }]
}
JSON
python -B "$S/deck.py" lint --root input --work work --plan work/plan.json --out out
python -B "$S/deck.py" build --root input --work work --plan work/plan.json --out out
```

示意输出节选（导出与检查成功的情况下）为 `{"case_id":"example","status":"needs_review","presentation":"deck.pptx","preview":"deck.pdf"}`，另有 map 数组、notes.md、逐页 PNG、证据和版式审计。此例不代表实际案例或评测成绩。

## 计划字段

- template 是相对输入根目录的目标 .pptx 或 .potx。starter 是需改版的原稿。目标示例页会移除，全部新页绑定目标母版。若原稿也是目标模板，可用相同路径。每个 slide 用 from 指向一组原页号（从 1 开始），change 说明保留、调整或合并的内容；omitted 在计划顶层以原页号字符串为键记录获准省略的理由。需原位保留动画、链接、复杂组合或宏时另用允许的原生编辑工具并实际回放，脚本的重建方式不保证这些特性。
- layout 是扫描得到的全局数字 id，按母版再按版式遍历。slots 如 `{"title":0,"body":2,"figure":1}`，值为占位符 idx，null 表示停用。自动分配前先预留显式槽位，再选标题和可用的文字槽。图表优先匹配专用类型，通用内容槽 OBJECT 会继承真实占位符索引；有图注时局部调整图框，给图注留位。使用不对称或多列版式时显式映射。缺槽时用有记录的文本框或在一个区域内分栏，body_fraction 默认 0.38。不得用空白母版冒充指定模板。
- boxes 可覆盖 title、body、figure、footer，均为点数 [左,上,宽,高]，相对模板页面左上角。共用区域手动调整时一并指定正文与图框。footer 如 `"{n} / {N}"`，可用 footer_box 调整位置，已有页码时避免重复。封面可单独设空串。style 可在整册及单页指定，如 `{"title":[32,30,28],"body":[22,20,18],"caption":[15,14],"footer":[12]}`。逐档估算排版，达到最小字号后提示复核，禁用自动缩小。模板规定固定字号时传单值。默认保留主题字族和配色，必要时用 font、east_asian、title_color、body_color、caption_color、footer_color（六位 RGB）。估计行高不能代替渲染。
- evidence 中 file 为原始材料路径。loc 使用物理 PDF 页 p2、原稿页 s3（含备注）、DOCX 段 d4、文本行 L4 或 L4-L7、单图 image。均从 1 开始。quote 逐字抄取短片段，只折叠空白，span 为折叠后字符的左闭右开区间。图像证据使用 visual 记录具体图号、区域、轴和所见，保留人工核对状态。supports 指向具体主张或图表。不要仅引用任务书作为科研事实。refs_in_notes 默认追加定位，备注需严格照录时设为 false，另交证据表。
- 单页图表写在 figure。并列追加同结构的 extra_figures 列表，按顺序等分或逐个指定 box。示意输入可选如下。

```json
{"file":"article.pdf","page":4,"crop":[0.06,0.2,0.94,0.64],"caption":"Fig. 2a  原图标题","alt":"图例和对照条件的文字说明","caption_h":40}
```

crop 依次为可视页左、上、右、下边界占比，保留坐标轴、分图标签和图例。file 也可为输入下 PNG/JPEG、索引提取的 @media/… 或工作目录的 @相对路径。优先原始高分辨率图，矢量图需另用可信本地工具转换并记录参数。保留原图来源和变换，切勿把整页截图当可编辑稿。原始数据支持时优先原生图表和表格，示意写法如下。

```json
{"kind":"column","categories":["A","B"],"series":{"Mean":[10,12]},"unit":"ms","min":0,"caption":"组均值，单位 ms"}
```
```json
{"table":[["组别","延迟 (ms)"],["A","10"],["B","12"]],"pt":16,"caption":"表 1  原始数据节选"}
```

支持 column、bar、line。避免将非等距横坐标当作等距类目，误差线等不可丢失的信息应保留原图或另写原生对象。图表的缓存数据须回查原数据，数字不能靠读柱高猜测。明确标注重绘和计算方式。

## 交付与排错

plan.result 中用案例要求的真实字段名写值。脚本递归替换完整字符串 $deck、$pdf、$notes、$previews 为路径或路径列表，$evidence 为逐页证据，$changes 为改版记录，$layout 为版式核对，$render 为渲染报告，$slides 为计划页。case_id 取自案例，status 由运行状态决定。build 粗查顶层必填项，finish.py 再检查常见嵌套字段、类型、枚举和长度。复杂约束及字段语义须逐项对照。勿将未产生的文件写入结果。

- 原始材料缺失时列明缺项，保留已验证页面，不能以通用模板替代后声称成功。工具缺失先找资源清单对应的解释器和可执行路径。无法生成可编辑文件时至少保留真实页计划、来源、说明和故障日志。
- 需要另行转换时，在原构建目录对同一 PPTX 的真实导出件执行 `python -B "$S/deck.py" check --pdf /app/work/real-export.pdf`，自定义的 root、work、out、plan 参数沿用构建时的值。记录导出命令、引擎版本、源文件哈希。外部文件来源仍须核对。
- 读 run.json 的 issues、warnings、版本、耗时和哈希。结构检查回读绑定、形状、表格单元格、图表数据及备注；渲染检查核对页数、尺寸、数字、图片区域及可见字体。小于 110 ppi、图片比例偏差超过 2.5%、框交叠超过较小面积 12% 等是复查线索。核查真实渲染和案例容限后记录判断。图像区域比较只适用于未旋转、无透明层、无内部裁剪的普通位图。缺字和图例错置仍可能漏检。
- 复跑保留原输入及其校验值、request.json（原计划）、plan.json（解析后）、所用工具版本与自制媒体生成步骤。比较两个版本时固定输入、模板和导出环境，按页列出改动和残差。只有实际跑过的条件才能报告测量值。

## 固定条件与跨页检查

- `case.json` 顶层和 `constraints` 对象的已知限制同时生效。整数 `slide_count`、`min_slides`、`max_slides`、`max_slide_count` 控制页数；`seconds`、`duration_seconds`、`duration_minutes` 是数值上限，每页秒数为正。若 `template` / `starter` 是相对 PPTX 或 POTX 路径，计划应使用同一字符串。受众、特定语言、精确讲解时长与非结构化约束仍要逐项人工核对。
- 在 `structure.json` 看每页 `template_matches`、`bindings`、`visual_checks`、`saved_text`。通用槽实际插入后，检查占位符索引及可编辑图表、图片或表格，不能只有空槽和一个视觉上相似的悬浮对象。首图外的并列图、缺少合适专用槽或正文槽被分栏时可能使用独立对象，必须核对。几何是局部定位还是从版式继承，以回读结果为准。
- `consistency` 按相同版式比较新建标题和正文的占位符、位置及段落字号，页脚跨版式比较。不同规格是复核线索，并非一律出错。主题继承字号、组合形状、上下标的实际显示仍看导出件。逐页查看 PNG 时先查末页、最窄文本框和最长图注，最后核对全册标志、页码、颜色与图例。

## 原表绑定与定稿

有精确 CSV / TSV 时，按列名和原始类别绑定，示意 `figure` 如下。原表首行为唯一列名，每个类别必须唯一；在本页 `evidence` 中另给这份原表的行号与引文。没有精确表值时用原图，禁止猜数。

```json
{"kind":"column","unit":"ms","min":0,"data":{"file":"timing.csv","category":"Mode","columns":["Delay (ms)"]},"caption":"表 1 数据重绘，中位延迟"}
```

将 kind 换成 table 可保留原表精度。图表支持 column、bar、line。data.rows 可指定行标签及顺序，data.unit_column 指定单位列。结果可用 `$data` 内联回读报告。若轴范围掩盖数值、源表改变、材料缺失或未引用对应 PDF 物理页，先修计划，不要用空值冒充交付。

`lint` 在临时目录写稿并回读，不运行 Office。通过后 `build` 正常生成真实导出和空白复核表；必要时可在填写前 `check --pdf …`。查看每页后仅填写 review.json 的逐页 observation、status 和外部转换的 export_record。按示例路径执行：

```sh
python -B "$S/finish.py" --root input --out out
```

没有复核表或内容不全时返回非零。检查 final-check.json、result.json 和实际文件；禁止附加字段的合约仅保留已声明的结果字段及 case_id。通用审计数据与真实产物另存旁文件。原输入或输出有变化时换新目录重建，不能把过期审阅记录移到新版本。局部锁页的案例不适合此整册重建流程。

## 数字、归属和导出核对

- source_checks.py 核查标题、正文、图注、讲稿等处可识别的常见物理量和百分比。正负号、单位、受支持的复合量（如 cm/s）应与本页引文一致。查 evidence.json 的 quantity_checks：located_literal 表示找到了字面量，refs 是本页原始 evidence 的序号，从 1 开始，并不证明分组或因果关系。
- 合理推导须注明原始 evidence 序号、公式、有效数字和理由。例如示意字段 `"quantity_review":[{"value":"92.5 mm","ref":1,"reason":"9.25 cm × 10 mm/cm，保留三位有效数字"}]`。该项仍标为 manual_review，须本人回查原文。来源未定位、单位不支持或推导无法确认时，回到原件核查，不要为通过脚本而添加说明。未带单位的数字、含千分位的数值、独立单位列、罕见复合单位或走样的 OCR 仍须人工逐项比对。
- PDF 图注标号须回到取图原文件同一物理页的 quote 或 visual。独立图片另用本文件的 image 定位。重绘时不要擅自改图号；说明改编出处。
- 打开 render.json 检查每页 missing_text。对较长的可编辑语句，用其连续三个字符在整页 PDF 文本中的覆盖率定位大段缺失。低于 30% 时阻断定稿，先核对原页与导出件，不要仅凭页数和数字相同认定一致。文字转曲、拆字、复杂排版可能误报；短标签、细微改字或文本层被遮盖仍可能漏检，务必查看真实页面。

## 并排比较与数字复核

同页放原生图表和原表时，先从扫描结果确认两列是可用的 OBJECT、CHART 或 TABLE。第一项放在 figure，第二项放在 extra_figures[0]。两列无正文时可自动分配，也可指定 "slots":{"figure":2,"figure2":1}，让图在右、表在左。第三项起依次写 figure3、figure4。每项单独留 caption。各槽独立定位时不要再给整组 boxes.figure，单项的 box 可微调。显式槽位重复、缺失或类型不合时重选版式。正文占用一列而只剩一列时，可将论点移入标题、解释移入讲稿，或在允许时为正文单设 box。自动分配失败会记录共享区域警告，第二幅起可能成为独立对象。

重新打开后按 changes.json 的 shape 查 structure.json 中 visual_checks 的 placeholder 和 box。版式对象在 XML 中的顺序可能与读图顺序相反，脚本按真实形状 ID 核对。新建簇状柱图或条形图时，若数据全非负且有正值，默认把未指定的下界设为零。全非正且有负值时，对未指定上界作对称处理。显式边界保持原值，截断轴需说明。再看 data.json 每项 verified、图表刻度、最窄表格列以及页脚和图注是否互挡。

出现 numeric boundary 时给出包含正负号、数值和单位的完整原句，避免只截到数字尾部。手录图表会把类别、值、单位合起来查本页引文。数据只有原始表时优先按 data 绑定，保留可定位行段。对类似 “Control: 36 ms” 的短标签，owner_checks 对照本页已定位引文的同名、同单位值。多值歧义需核对时间点和分组，跨语言、无单位、图像内文字及语序变化仍要逐项查。

若引文为 “We measured 36 ms for control.”，可在本页写 "bindings":[{"key":"Control","value":"36 ms","ref":1}]。这要求页面出现 “Control: 36 ms” 或等价的两列表格、分类图数据，第 1 条引文含相同量值。此时来源中的组别须人工核实。若引文采用 “Control: 36 ms” 的格式，可额外加 "source_key":"Control" 检查引文中的键值组合。核对 evidence.json 的 bindings 和 owner_checks。

## 交付前区分字段和附件

将现场 output_contract 原样保留。output_rules.py 会分别检查 result.json 的字段和实际交付目录的文件。若约定为 `{"case_id":"string","status":"string","required_files":["notes.md"]}`，结果中写本案 case_id 和真实 status，并单独交付 notes.md。不要用增加同名 JSON 字段冒充附件。字段检查支持简单类型映射、required_keys、fields、required_fields、result_schema、result_json_schema、result_json 及常用的嵌套数组和对象约束。逐一检查缺失值与单位，注意数字 0、空字符串、布尔值的含义不同。通配符、自由文本、跨字段逻辑和复合 JSON Schema 仍需按原任务单独复核。

## 整册匹配真实模板

各页可选 `"layout":"auto"`，仍须提供真实模板与完整页计划。若题面限制可选范围，按 scan 中全局编号填顶层或页级 `"layout_ids":[1,3]`，页级优先。可指定 `"slots":{"figure":2}` 等整数锁定某槽。只有需要的槽可锁定。存在明确版式、手动坐标或空槽需求时直接指定整数版式。

脚本为标题、正文和每件图表分别匹配实际占位符。排除重叠、超出画布和与小型固定装饰相撞的框，比较首选字号估算高度与可用图面积，偏好标题在上和从左到右的阅读顺序。每页最多自动分配六个槽，每一版式最多枚举一万种组合。复杂母版、跨栏表或无适配布局时改用显式布局。不会自动删段、改写结论、改变页数或更换模板。

在 data-input.json 查看 layout_choices，selected 为最终映射，alternatives 为至多三个备选。fit 仅用于页内方案排序。若预览显示断行过密，先用备选映射将 layout 和 slots 固定到原计划中，另选新目录重建；若仍不理想则人工压缩正文。大面积背景、图内文字与字体回退必须查看真实预览。


## 独立调用与模板控制

先读 case.json、task.md 和原件，确定权限、受众、时间、页数、输出字段及证据。自定义合同或需写复跑脚本时可直接调用独立模块，省去手写大型计划和调用多道命令。把本 Skill 路径加入 sys.path，import studio as st。完整流程见下文。示例参数必须换成输入中的实际数据。

- python -B /路径/studio.py 原件.pptx 看版式、对象 ID、几何、文字、表格、图表数据和备注。st.inventory(path) 返回同一字典。
- d=st.dataset(csv_path,"Group",["Estimate"],order=["A","B"]) 按唯一键排序，不猜行号。返回 table 二维字符串数组（含表头）、源行 lines、sha256 和 omitted。默认全量，明确允许子集才用 partial=True。复杂推导请自行计算，保留依据。spec=st.chart(d["table"],kind="column",min=0) 生成类别图配置。保留实际坐标尺度，避免截断。
- p=st.new(template_path) 保留指定母版、移除示例页。s=st.add(p,布局名或零起序号,讲稿,{占位符idx:文字}) 返回 python-pptx slide。可自行设置样式、位置和形状。用 s.shapes.title.text 填标题。保留指定源稿元素，页级依据写入讲稿或合同。
- obj=st.visual(s,spec,idx=1) 按槽位插入原生图，表格用 {"table":grid,"pt":16}。也可传 box=[x,y,w,h] 磅。图题及脚注另写。检查 obj["warnings"]，用 obj["shape"] 取 ID。p.save(str(output_path)) 后复核。
- proof=st.verify(path,[(页号,对象ID,spec)]) 比较落盘稿与目标表格或图表缓存和内嵌工作表。可用于自写演示稿，支持简单单表类别图。
- 以上独立模块不代写合同、来源和结论。逐项检查工单并生成真实 result.json。导出后逐页复核，宿主统一导出则标注状态，否则自行导出 PDF，再调用 render.export(path,out,pdf=actual_pdf) 验证或依下方完整命令执行。遇到来源歧义、无权限、无法复核请停下并明确记录。



### 数据图与结论同源

研究要求两组作差时，先明确时点、单位和顺序。若时间、甲组、乙组依次是 CSV 的三列，示例调用如下。实际批次改用有依据的列名与键。

~~~python
import studio as st
d=st.dataset(csv_path,'时间',['甲组','乙组'])
spec=st.chart(d['table'],kind='line')
r=st.endpoint(d,'甲组','乙组',key='24',places=1,unit='个百分点')
# 仅限原值按百分数记录。r['text'] 与 r['line'] 可供正文、备注、表格和来源记录共用
# 写盘后，按真实页码与原生形状编号复核
proof=st.verify(path,[(page,sid,spec)])
~~~

作差为后列减前列。用原始十进制数计算，四舍五入后非零变零会拒绝。独立检查图系列、类型、公式终点、单工作表、缓存索引和坐标裁切。仅适用从 A 列开始连续类别、首行系列名、数据无空缺的常规原生图。复杂图请保留原图并另行核对。讲稿语义、受保护页和渲染仍须按下文核实。

## 交付与核对

导出时检查未旋转原生表格。render.json 的 table_cells 给出具体行列及导出读数。数值换位应重新核查导出件。组合、旋转、字体替换、特殊换行或缺少定位信息时须人工对照。

在共享图片区按图像比例和表格需求尝试分栏与分行，可用页内 panel_grid=false 关闭。自动版式缺少足够的独立图槽时，只有允许多图共区才指定 shared_panels=true，此时只有第一图能继承原图槽。改用定制框时保留明确的坐标。

计划已完成且输入未变时，可在新目录用 python -B session.py --root INPUT --work NEW_WORK --out NEW_OUT --plan PLAN 扫描、生成、导出并检查，然后照常目视复核、运行 finish.py。若已单独 scan 则直接 produce，避免重复扫描。平台默认使用 LibreOffice。仅本机有 WPS 时可给 session.py 加 --office，在另一 PowerShell 7 终端等待 NEW_WORK/export/request.json 后运行 ./office.ps1 -Folder NEW_WORK/export -Deck NEW_OUT/deck.pptx（修订另加 -Starter 原始稿路径）。只打开可信本机 PPTX。未能自动导出则保留原稿，使用 check --pdf 复核实际 PDF。

原生表格继承指定的 font 与 east_asian，单表可按模板覆盖。未指定时保留主题选择；按导出件检查实际字体。整列数值的列名和数据同侧对齐。

区分中文图表序号与计量单位，仍逐一检查正文、表格和备注中的量值。逐行校对。对于逐行照录的表格，在 figure 中加 row_evidence（从 1 起的本页证据序号，证据含每行原文）。行内各字段应按表格顺序连续出现，分隔符可为逗号、竖线或制表符。仅用于逐字转录，不用于推导、换算或重排字段。

- 原生表格阅读版。默认依文字宽度分列、数值右齐、表头强调和垂直居中。表格内设 fit_columns=false 可保留原样。空间不足要求拆表，不降低指定字号。

- 动态页码。footer 里的 {n} 写成 PowerPoint slidenum 原生域。保留原模板页脚文本和版心，复核字段实际存在，固定总页数 {N} 只对应本次导出。

- 逐页核对迁移。把必须保留的原文片段列入 plan 的 retain 数组，每项含 from、text。脚本从旧稿逐页检索并核对目标原生对象。迁移表逐页列出源页、版式、主张和原文证据。

- 非对称母版。显式选好版式且有一张表和正文时，测量正文高度与各列需求，从未指定的并列内容槽中分配足够宽的区域给表。保留人工指定的 slots、boxes、figure.box，并在 plan.json 中记录分配依据。

以原题任务书为准。新配置项只填写原文、数据字典或授权操作明确支持的内容。不要把示例、调试文件或合同以外的报告放入最终交付目录。


## 执行时的补充检查

- 版式路由。允许 layout 为模板内唯一名称或 auto。按母版真实占位符逐页匹配，显式整数优先，冲突时停止。

- 整册标题排版。给定 uniform_titles 为允许的字号数组，逐版式测量可用尺寸，为同一版式选最大共同可读字号，无解退回改文案。

- 图表引文回查。对 Table/Figure/图/表 与补充编号自动核对页内图题和证据引文，输出逐图索引。多源混排仍要人工核对。

新增约束须来自实际材料，不可擅自推定。





增强脚本和本指南同级。Windows 仅处理可信本地文件。未找到 LibreOffice 时尝试已安装的 WPS 或 PowerPoint，使用其本机权限，回执绑定输入和导出摘要。实际字体、图例和分组含义须逐页复核。
