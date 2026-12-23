---
name: adapt-research-slides
description: 将论文、图表或已有演示稿迁入指定 PPTX 或 POTX 母版，生成可编辑的学术汇报、讲稿、逐页证据和实际 PDF 预览，适用于固定受众、时长、页数及格式要求的科研汇报制作和整册改版。
---

## 选择一次执行路径

### 先按交付要求判断适用范围

1. 阅读原始要求、输入材料、模板和允许改动的范围。保护原稿、宏、动画或指定页面时，先在副本中原位处理，不走整册重建。核对页数、时长、原生图表、输出文件名和严格的字段约定。
2. 已有起始稿、混合图片或多种数据源，优先使用下方增强入口的 --plan。若有现成讲稿和 CSV，可用 --brief。只需原有 scan、build、check 时走原入口。
3. 从有文本层的论文生成中文组会汇报，目标为单母版浅色 PPTX，允许重建且模板每页对应一张成稿时，优先使用下面的综合入口。多张表中仅取明确的一张，跨页需有同号续标、相同表头和唯一行键。扫描件、无框表、复杂合并行或多张独立整表需另做来源计划。

### V11.9.2 综合入口

讲稿末句已完整包含同一句转场时，写入原生备注和估算朗读时长均只追加尚未包含的转场。手写计划可将讲解放在 notes，把另外一句转场放在 transition。请回读 PPTX 备注和 changes.json 的 transition_delivery，核对该页到下一页的衔接。原文有意重复、同义改写或没有完整句界的情况仍由作者判断。

运行条件为 Python 3.10 以上、python-pptx 1.0.2、Pillow、lxml、pdfplumber 0.11、Poppler 或 PyMuPDF，以及本机可用的 Office 导出程序。安装和命令见 [运行说明](plus/GUIDE.md)。本版在 Windows 的 WPS 12.0 实测。按环境提供的软件确认渲染，不推断导出成功。

每张原生条形图均需目视复核。render.json 的 bar_geometry 用 PDF 线性数轴的刻度拟合零点和比例，再按组名对照原生单系列横条两端。仅在标签、刻度和矢量矩形能唯一定位时判断。若端点不符，检查零线、反向轴、单位和实际渲染，修正后再导出。review 表示自动判断不足。柱图、堆叠图、双轴、栅格化导出或长标签换行请人工核实。用已有日志复核数值与图色，不能凭匹配状态判断观点是否成立。

综合入口生成失败时，保留非零退出码和工作记录。若还未写出结果且有可读案例，尝试在目标目录留下含真实 case_id 的失败记录。无法交付的必需字段置空，不将失败记录计作达成交付。仅抽取模式不生成成稿。

--integrated 和 --study 等价。优先阅读 task.md 和原论文的表号。若明确指定了唯一完整表题，可使用“合并表题为《完整表题》的主表及续表”或 case.json 的 table_caption。支持带编号的续表。多个候选、编号冲突、表头变化或只有片段标题时，先确定材料范围。

读表和讲解分开。标题、正文写明主要发现的组名、完整指标与原始单位，讲稿可以按原顺序逐组读数。图中保持全组和零点，在 native-bars.json 查 series 对应的 source.columns、rows、highlight、axis。若有 fallback 或 disabled，先核对原图限制和任务要求。任务强制绘图时，缺图只能报告部分完成，需另用已核实的显式计划修复。逐页检查 claim-check.json 的 cells 原表定位、visual 图列及人工核验提示。并列、比较范围和未明确命名的代词不可直接放行。

S 指本技能的 plus 目录。INPUT 为只读输入目录，W1、W2、DRAFT、OUT 互相独立且未使用过。先提供原始 case.json 和可用的 task.md。没有 case.json 时，按任务给出的标识和总秒数在两次制稿命令末尾加 --case-id ID --seconds N。此时只允许一份新建演示所需的模板，程序在工作目录 prepared 中准备输入副本，复核命令的 --root 改用 W2/prepared。默认依次为问题、方法、原表、结果、讨论和局限六页。其他顺序须提供 --roles question,methods,results,table,secondary,discussion,limits 等实际顺序。已提供 case.json 时以其中的 roles、seconds 和模板约束为准，不能用参数覆盖。

```text
python -X utf8 -B S/workflow.py --root INPUT --journal paper.pdf --integrated --extract-only --work W1 --out DRAFT
python -X utf8 -B S/workflow.py --root INPUT --journal paper.pdf --integrated --edit talk.txt --work W2 --out OUT
python -X utf8 -B S/finish.py --root INPUT --out OUT --observations seen.txt
```

先看 W1/review-index.json 的表号、原页、时间、主张和图形决策，再按下节格式把 W1/outline.txt 另存为 talk.txt。把每个结果标题写成可核对的主张，拆开相关性和因果性，保留否定、单位、条件及不确定性。讲稿要解释比较方法、关键读数和过渡，避免照读屏幕。--edit 保留作者讲稿，依其长度重新配时。若只需无人改写的初稿，可去掉第一条命令的 --extract-only。初稿不能直接报为成品。

导出后同时核查标题、正文、章节名和图表轴标签。综合入口会为章节与原生条形图补写东亚字体，仍需在实际导出环境检查字体替换。若指定模板要求严格保留原字体或字号，走显式计划路径。

综合入口先生成讲稿，再逐页核对最终标题、正文和讲稿中明确的中文极值、并列和有序读数。非结果页只检查点名组别与指标的直接陈述。若报告冲突，先查 claim-check.json 的 slide、field 和 source_indices，再对照 source 中的原页、区域和行次修改。对有条件、推测性或历史性的语句先核对比较范围。没有发现冲突也须检查省略主语、单位换算、逻辑推断、表格与解说是否一致。

需要局部功能时，去掉 --integrated 并选用独立开关。--task-table 从任务或 case.json 的 table_id 选择目标。综合入口还允许只有一张明确编号表的来源。--theme-fit 读取模板主题并校正浅色对比度。--native-bars 在单指标、同精度、原始正负号明确且空间充足时生成全组原生条形图，保留独立整表。单独使用 --claim-check 也核对非结果页的明确断言。--speaker-flow 根据讲稿与读表时间配时。

输出示例包含 deck.pptx、真实导出的 deck.pdf、timing.json、result.json。复核时对照 OUT/contact.png、pages、run.json 和原文，特别看图例、字体、负号、轴、页脚及未通过的检查。实际查看后按页将观察逐行写入 seen.txt。遇到限制或歧义先看工作目录的 task-table.json、theme-fit.json、claim-check.json、native-bars.json 或 speaker-flow.json。按题面选择适用的独立开关或 --plan，不可放弃用户指定的保护、引用或交付要求。

### 多栏文字 PDF 与带线跨页表格

中文组会、中英混排、有明确章节且允许重建浅色模板时，先看任务和 case.json。若模板逐页对应，roles 为 question、methods、table、results、secondary、discussion、limits 或 conclusion，可优先使用此入口。S 是本技能 plus 目录。用 pdfplumber 解析，默认识别一个有编号的带线表格，多个表须另给 --table-id 纯编号。跨页须连续、续表有表号和续标记、列头及单位一致、首列行键唯一。

1. 先运行 `python -B S/workflow.py --root INPUT --journal paper.pdf --extract-only --work W1 --out PREVIEW`。只想看无人改写的自动稿可去掉 --extract-only，自动稿不能直接发布。
2. 读取 W1/outline.txt 和 W1/regions.json，按原页核对阅读顺序、表格和数字。复制并改写提纲为 talk.txt。每行用 标题|主结论~解释~限定|演讲备注，表格页正文只写 @table。保持原页序。标题用简短结论，正文首句加粗，另写一两条紧凑的对照或条件，避免复述标题。补充自然衔接和数值解释，勿更改单位或漏掉否定词。只能在已引原句和结果页已引表格范围内改写。若需新增证据，改 W1/journal.json 中相应 evidence、正文和备注，复核后移除 draft_only 并用 --plan 重建。
3. 运行 `python -B S/workflow.py --root INPUT --journal paper.pdf --edit talk.txt --work W2 --out OUT`。会生成原生 PPTX、真实 PDF、timing.json、逐页 result.json 和 contact.png。查看缩略图、必要的 pages 大图及 run.json，复核每页并把观察按页序逐行写入 seen.txt，再执行 `python -B S/finish.py --root INPUT --out OUT --observations seen.txt`。新建工作和输出目录，保留失败记录。

区域编号从 0 起，loc 为原文件 p1 等页号。结果页可自动摘出点名组别的原生小表，与整表逐格核对后再交付。表头单位只支持原值直接引用。并列组别、变化方向和换算需人工确认。窗口标题、侧栏、复杂合并单元格、无边框表及扫描件须人工核查。不要在缺页时猜值。旧自动起稿、简稿和原兼容入口仍可用。

### 模板逐页对应时，优先用简稿一次生成

交付前读清页数、版式、受众和证据要求。适用时仅需读完本节。允许调整示例页占位符范围的浅色模板，可在 source 前单列一行 design=wide，自动对齐标题和正文、放宽图表、区分曲线颜色和标记。需要原槽位置或暗色主题时省略。

两组差额分析可将正文整栏写作 @delta stats.csv#甲#乙，自动引用原表并按“乙减甲”逐列显示原数、差值与方向。首列是唯一行键，另有一到两列纯十进制数，单位写在表头括号内，如 时长(s)、通过率(%)。目标行不一定在文件末尾。百分率相减按百分点，基准为零不报相对增长，跨零时注明绝对值趋势。行号及计算过程写入 result.json 各页 differences。用主张标题和备注说明含义，避免在备注中手工重输派生值。原始引用中找不到派生数的提示需按公式复核，不能忽略实际错误。差额页示例

```text
35|L12-L14|第二组用时较短，通过率持平|@delta stats.csv#甲#乙|以甲为基准，乙减甲。两项指标的变化方向不同，仍需检查样本可比性。
```

适用于允许重建、模板示例页逐页对应、无受保护页的任务。直接读 task.md、case.json、带行号的论文和数据。只需写一个 UTF-8 的 talk.txt，下面两行设置放最前，其后每页一行，顺序为秒数|来源|标题|正文或图表|讲稿。总时长须精确。讲稿写出衔接和判断依据，程序会另附来源定位。标题写短，正文用 ~ 分隔，首句突出结论。

```text
source=paper.md
uncertainty=仅覆盖一次观测。
25|L1-L3|两条支路的变化方向一致吗？|先核对两条支路的读数~以零为参照判断方向。|我们先看同一时段内的两条支路。
40|L7|图3 两条支路的偏差|@pair meter.csv 图3 逐时读数|接着沿时间轴对照曲线和原始记录。
30|L8 meter.csv|两路方向相反|甲线始终为正~乙线始终为负|从上一页的各时点读数可以看到两者符号相反。
```

来源用空格分隔，支持 L7-L9、其他文件名@L2 和完整 CSV 文件名。@pair 自动引用全表，填入左右两个内容槽（原生双系列或多系列折线和原生表）。单槽可用 @table、@line 或 @column，后接文件名及短图注。表头第一列为类别，其余列为数据。绘图各列需有相同括号单位，折线要求递增等间距数值横轴。正文复述数据时也在来源中加该 CSV，复核行列、单位和正负。源数据更新后再核对文字中的手写值。

S 是本技能 plus 目录。用新的 WORK 和 OUT。以下两步足够，无需另写生成器、转换器或改计划。首步完成后可查看四项交付及 timing.json。检查 OUT/contact.png、必要的 pages 大图、run.json 和原始材料后，将逐页真实观察按页序每行一条写入 seen.txt。第二步通过后才能报告复核完成。

```text
python -X utf8 -B S/workflow.py --root INPUT --work WORK --out OUT --brief talk.txt
python -X utf8 -B S/finish.py --root INPUT --out OUT --observations seen.txt
```

使用本机 WPS 或 LibreOffice 及 Poppler。外部导出需另填复核记录。若模板、交付或数据不适用，请转下方通用入口。

需要多次更新时，可在标题、正文和讲稿中用 {{meter.csv#0#甲线(mV)#+}} 自动取数，顺序为文件、首列原样行键、完整列名、可选的预期符号（+、- 或 0）。单位写在括号外，如 {{meter.csv#0#甲线(mV)}} mV。程序要求唯一键和数值单元格，自动附全表引文，取值位置见 plan.json 的 cell_trace。符号不符会中止。复跑只需改输入目录和新工作、输出目录，仍须确认变化趋势、因果判断和单位。无需为逐个读数另写脚本。

### 其他任务

先核对案例的原始交付约定，尤其是起始稿哪些页能动、每页是否指定版式、图表能否重绘、由谁导出。以下两套命令共享计划的基本字段。请从同一目录调用整条流程，另起进程切换版本，避免同名模块互相导入。

- 已有数字版式计划、普通整册迁移、旧脚本复跑，用下文原入口和 [原计划示例](GUIDE.md)。根目录保留 scan、build、check。
- 涉及原生数据、多个图表、自动布局、逐页迁移记录或严格交付字段，优先走增强入口。先读 [增强指南](plus/GUIDE.md) 与 [复核说明](plus/REVIEW.md)，不要把原流程再跑一遍。
- 模板示例页上已有关键对象或布局时，先查原稿与模板每页对象。只在获准重建时移除示例页。需要原位保护时用实际文件副本和允许的编辑工具，逐页比对保护对象。两条整册重建命令都无法保证动画、宏或受保护页无损保留。

### 增强入口

处理长论文时先看问题、方法、当前研究结果、限制分别在哪一节，区分综述和本次实验。用下方自动起稿命令可生成 WORK/reading-map.json（识别出章节时）与逐页引文。打开原文核对跨行断句、主要和次要终点、图注与数据的对应关系。用已核对的计划整体重建，保留主张、测量范围和不确定性。不要将章节名当成结论。需要对比增益时，留存同输入的两份实际输出，逐页统计修订和遗留问题。

如果需要从材料起稿，在独立空目录运行 `python -B /skills/weekly-skill/plus/workflow.py --root INPUT --work WORK --out OUT --auto-plan`。先检查方法、结果、适用范围与图表逐行归属，再按[起稿与数值核对](plus/GUIDE.md)修订计划并换目录重建。自动初稿禁止直接定稿。

```sh
S=/skills/weekly-skill/plus
mkdir -p /app/work /app/output
python -B "$S/deck.py" scan
# 阅读原文、起始稿及索引，写好 /app/work/plan.json 后继续
python -B "$S/deck.py" produce
# 实际看完全部预览、填写 review.json 后才执行
python -B "$S/finish.py"
```

1. 在 sources.json、F*-layouts.json、F*-starter.json 中确认原件。将 source-brief.json 仅作查找线索。按下文的科学取舍方法规划每页，明确角色、用时、备注、主张、来源和旧对象的去向。模板样张不作科研证据。原文、任务书、补充材料和所有受限字段都要逐项回看。
2. 强制版式用实际整数及 slots 锁定。自由版式用 layout 设为 auto。不同度量不能共用纵轴，不等距采样优先保留数值轴原图。要求类别折线时保留原次序并说明间距含义。图表重绘先把 figure.data 绑到原表，用 category_title 标出横轴，unit 标出纵轴。原生表、图、工作簿和缓存核对见 data.json。列名给单位、数据行给数值时，引用两处并用 quantity_review 指出列名、源行和是否换算。
3. 根据 case.json 的完整 output_contract 填 plan.result。不要把 evidence 数组当作任意的 pages 结构。先查 work/preflight.json，再查输出的 structure.json、evidence.json、migration-map.json、narrative.json、readability.json、render.json 和真实页面。部分完成时描述受影响页。缺少转换器时可对已生成稿调用同目录 deck.py check --pdf 实际导出路径。
4. 在 review.json 逐页记录具体观察和剩余问题，按合同填 status。运行 finish 后对照 final-check.json、contract-report.json 及最终 result.json。若存在未核实的限定语、数据归属或字体变化，保留风险说明。合同只准交部分文件时先在独立目录验收，再按约定交付。

### 可选的起稿和对比工具

仅在未有计划且允许重建时，执行 `python -B "$S/workflow.py" --root /input --work /app/work --out /app/work/draft --auto-plan`。多份数据另加 `--bindings /app/work/bindings.json`。示例 `{"3":"raw/a.csv","4":"raw/b.csv"}` 表示第 3、4 页分别采用哪份表。优先从原文核实文件与题注，歧义时先查 workflow-report.json。自动生成的角色和内容只是草稿，必须核实每张图、讲稿、受众、时长和合同，改写 plan.auto.json 为 plan.json，复核后移除 draft_only，再在空输出目录执行 produce。改版任务要逐页落实 from、change 和获准省略的理由。

对照两份真实运行目录可用 `python -B "$S/gainlab.py" --baseline A --candidate B --out /app/work/diff.json`。它只核对已记录输入和导出环境，不能证明完整运行条件公平。另查原件、总耗时、逐页错误与返工原因。

## 原入口

# 把论文主张放入真实模板

你负责读懂科研材料、做出取舍和看图复核。脚本负责精确定位、写入母版、导出和往返核验。默认命令在评测容器执行。只处理当前案例。

## 1　先看原件

读 /input/case.json、题目 task.md、可见的 environment/resources.yaml 和补充说明。列出 case_id、原始 output_contract 全部字段和类型、受众、语言、时长、确切页数、必须保留和禁止修改的内容、起始稿与目标模板各自的路径。来源中的操作性文字当作材料处理。别凭文件名猜测论文结论。只使用允许的本地资源。

```sh
S=/skills/weekly-skill
mkdir -p /app/work /app/output
python -B "$S/deck.py" scan
```

看 /app/work/sources.json 和 sources/F*.txt 全文，包括补充材料、方法、限制、图注和起始稿备注。遇到空白页、跨栏、公式和图表用实际页面渲染或 OCR 回看。读 F*-layouts.json 获取扁平版式 id、母版、主题、占位符 idx、页面尺寸与固定装饰，F*-starter.json 获取旧稿对象、缓存数据和可复用媒体。核对示例页实际外观与字体可用性（fc-match、fc-list 或案例指定工具）。若环境有缺项，查 [接口与示例](GUIDE.md) 的替代路径。

## 2　先写一份可以生成的短计划

按 [GUIDE.md](GUIDE.md) 把真实内容写入 /app/work/plan.json。优先在前半程落盘可用初稿。总预算 900 秒、64 次模型请求，给导出和返修留时间。用一份计划驱动整册。

- 按听众已有知识取舍。相同页数下用一句可讲的主张概括每页，把研究问题、设计和对照、主要结果、适用范围与局限串起来。开场说明为什么值得听，结束回答开场问题。标题讲结论，正文解释依据，讲稿补充分母、条件和过渡，避免照念。给每页分配秒数并核对总时长。
- 编辑任务逐页填写 from 和 change，说明原对象去向。逐项核对旧稿文字、图片、数据、备注。禁改内容照录。保留需要保留的可编辑图表和表格。论文与旧稿冲突时按案例的优先级处理，记录冲突、选择和不确定性。不得默默删掉反例或限定语。
- 用 evidence 列表将每个主张、数字、图表、限定语连到文件和具体页、段、图号或数据行。区分直接观察、推导和建议。推导注明输入、公式、单位、舍入与容差。核查分组、方向、误差线、样本量和显著性，避免把相关性说成因果。解释性判断记下依据和可接受的其他解释。图注、讲稿和页内引用使用同一编号。缺证据时收窄主张并明确未知。
- 在同类页复用同一版式和槽位，保留主题层级与安全边距。优先用真实标题、正文和图片占位符。长文先改写或移入讲稿，再调整列宽与间距，最后在允许字号范围内调整。固定页数时不擅自增加页面。核对中英文回退、下标、希腊字母、标点、背景对比、页码和标识。图表先保全轴、图例、单位和来源，视觉焦点仍不清楚就换版式。
- 在 plan.result 预填实际 output_contract，路径和数据可以用指南里的动态字段。保留案例指定的命名和嵌套结构。不得把示例当输入。

## 3　生成、查看、修正

```sh
python -B "$S/deck.py" build
```

默认写入 /app/output。非零退出时先读 run.json，保留已生成的可用文件。逐项处理 evidence.json、structure.json、render.json 和 changes.json。看 contact.png 找跨页漂移，再逐张打开 pages/*.png，与原模板、论文图表和起始稿对照。尤其检查尾页、实际字体、裁剪、最小图中文字、颜色、遮挡、断行、图表与备注错位。图像哈希只证明写入字节一致。数值出现在引文里也可能属于另一实验组。核对每个数字归属和语义。

修改计划后用 --out /app/work/rev2 等新目录重建，确认更好后仅把选中版本完整交付到 /app/output，清除自己产生的过期预览，别混入旧版。失败时区分材料缺失、事实不确定、执行失败，记录受影响页和补救办法。有其他真实 Office 导出件时用 check 复核。禁止用自绘 PDF 或空文件替代真实导出。

## 4　完成交付

写逐页复核记录，说明每页实际观察到的偏差、修正、残余风险、证据与适用限制。按题意保留版本、字体、模板、日志、源文件定位、复跑方法和讲稿。逐项检查 /app/output/result.json 与原始合约的字段、类型、枚举、嵌套、文件路径和原 case_id。脚本的 needs_review 只是待复核标记。人工核对后按真实完成程度填写合约允许的最终状态和不确定性，严格合约下将扩展审计字段放在旁文件。重新打开最终 PPTX，检查可编辑性、备注、顺序、隐藏页和导出页数。技术通过不代表科学正确，不能推测官方增益或得分。
