# 复跑接口与最小示例

学术演示稿生成与编辑 2.2。下文以整稿生成为主。给定原稿需局部修改、插图、更新数据或回滚时先读 [EDIT.md](EDIT.md)。脚本保存在 SKILL.md 同级，仅访问本地材料和工具。默认读取 /input，在 /app/work 建索引，/app/output 交付。改路径时指定 --root、--work、--out、--plan。输入目录保持只读。

## 环境

Python 3.10+。本地试验使用 Python 3.12、python-pptx 1.0.2、Pillow 13.0.0、PyMuPDF 1.26.7。新增回归在 Python 3.12.16、python-pptx 1.0.2、Pillow 13.0.0、PyMuPDF 1.26.6 和 LibreOfficeDev 26.8.0.0.alpha0 上运行。通用槽写入使用 python-pptx 的占位符替换接口，升级版本前需用实际模板回归。可在允许安装的自有环境用下列命令从 PyPI 安装。评测时优先使用资源清单中的环境和离线依赖，禁止依赖联网。

```sh
python -m pip install python-pptx==1.0.2 Pillow PyMuPDF
python -c "import pptx,PIL,shutil;print(pptx.__version__,PIL.__version__,shutil.which('soffice') or shutil.which('libreoffice'))"
```

自动导出使用系统 LibreOffice Impress 及其 PDF 过滤器，通过 PATH 找到 soffice 或 libreoffice，每次独立用户配置目录，转换超时 105 秒。Linux 可用系统包 libreoffice-impress、fontconfig、poppler-utils。PDF 优先 PyMuPDF，没有时使用 pdftoppm 和 pdfplumber 或 pdftotext，部分字体及区域检查会降级。优先使用模板字体，缺失时只在规则允许下指定替代并记录实际名称、字宽变化和原因。材料、字体和模板均由使用方提供，本包不分发字体、模型或论文。

## 可复用教学例

只在自有环境使用。S 指向本 Skill，目标目录 demo 必须是新目录。此例生成虚构的单设备试验、四页计划、16:9 模板与简化验收合约，无需下载论文。正式运行时使用真实输入，不调用 example.py。

```sh
python -B "$S/example.py" demo
python -B "$S/deck.py" scan --root demo/input --work demo/work
python -B "$S/deck.py" lint --root demo/input --work demo/work --plan demo/plan.json
python -B "$S/deck.py" build --root demo/input --work demo/work --plan demo/plan.json --out demo/out
# 逐页看原文、备注和导出件，按 PLAN.md 填写 demo/out/review.json 后执行
python -B "$S/finish.py" --root demo/input --out demo/out
```

示意输出节选为 `{"case_id":"synthetic-delay","presentation":"deck.pptx","preview":"deck.pdf"}`。预期 4 页，讲解预算 100 秒，第 3 页为原生表格，Control 36 ms、Treatment 24 ms，第 4 页只讨论单设备局限。互换表内两个数再 lint 应报告组别不符。真实演示用指定论文和模板，示例不计入平台对照。

也可以在新目录运行 `python -B "$S/example.py" trial --chart`，将前述 demo 换成 trial。第 3 页将改用 UTF-8 CSV 绑定的原生柱状图。进一步按 [EDIT.md](EDIT.md) 做第二轮定点修订。用 `python -B "$S/probe.py"` 可离线运行反例，无需 Office。正式案例不得使用示例数据。

## 新建和整体改版的计划字段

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

常见问题按下表处理。任务合约和原文优先。软件升级后先复跑教学例和互换数值的反例，再检查实际模板。

| 情况 | 操作与记录 |
|---|---|
| 加密或扫描件 | 只用授权的可读副本。先查物理页，OCR 标明引擎与疑字。图像公式可保留精确剪裁及变量解释，不能确认上标或单位时不转录成数量结论。 |
| 图框与素材 | regions.json 提供 PDF 中可提取的位图框和匹配文字块，矢量图可能没有位图框。渲染原页选裁剪区，保留刻度、图例与分图号。独立图片附 file 同名、loc 为 image 的 visual 证据，派生图保留原始输入及复跑命令。 |
| 版式过窄或槽位缺失 | 先预留显式指定的槽位，按需指定 body 与 figure 两框。优先原生占位符，通用对象槽里的图表可能用独立可编辑对象，见 changes.json。讲稿可承担细节，正文保留条件和证据。 |
| 图表提取失败 | 先尝试整张原图的清晰裁剪。若有精确源表，按数据生成原生表格并标来源。仍缺失时在页记录中说明具体缺图和受影响的主张。 |
| 导出异常 | check 只用于尚未产生复核表的原始构建。已生成 review.json 或验收记录后另用新目录重建，避免覆盖人工复核。不能用旧预览填补导出失败。 |
| 统计与口径 | 记录案例读取、生成、返修和复核的各段时间，标明实际改过的页。run.json 只计本次命令的局部耗时。未运行同条件对照时不写增益百分比。 |

plan.result 中用案例要求的真实字段名写值。脚本递归替换完整字符串 $deck、$pdf、$notes、$previews 为路径或路径列表，$evidence 为逐页证据，$changes 为改版记录，$layout 为版式核对，$render 为渲染报告，$slides 为计划页。case_id 取自案例，status 由运行状态决定。build 先查顶层字段，finish.py 再检查常见嵌套规则。详细说明见 PLAN.md。勿将未产生的文件写入结果。

- 原始材料缺失时列明缺项，保留已验证页面，不能以通用模板替代后声称成功。工具缺失先找资源清单对应的解释器和可执行路径。无法生成可编辑文件时至少保留真实页计划、来源、说明和故障日志。
- 需要另行转换时，在原构建目录对同一 PPTX 的真实导出件执行 `python -B "$S/deck.py" check --pdf /app/work/real-export.pdf`，自定义的 root、work、out、plan 参数沿用构建时的值。记录导出命令、引擎版本、源文件哈希。外部文件来源仍须核对。
- 读 run.json 的 issues、warnings、版本、耗时和哈希。结构检查回读绑定、形状、表格单元格、图表数据及备注；渲染检查核对页数、尺寸、数字、图片区域及可见字体。小于 110 ppi、图片比例偏差超过 2.5%、框交叠超过较小面积 12% 等是复查线索。核查真实渲染和案例容限后记录判断。图像区域比较只适用于未旋转、无透明层、无内部裁剪的普通位图。缺字和图例错置仍可能漏检。
- 复跑保留原输入及其校验值、plan.json、所用工具版本与自制媒体生成步骤。比较两个版本时固定输入、模板和导出环境，按页列出改动和残差。只有实际跑过的条件才能报告测量值。

## 固定条件与跨页检查

- `case.json` 顶层和 `constraints` 对象的已知限制同时生效。整数 `slide_count`、`min_slides`、`max_slides`、`max_slide_count` 控制页数；`seconds`、`duration_seconds`、`duration_minutes` 是数值上限，每页秒数为正。若 `template` / `starter` 是相对 PPTX 或 POTX 路径，计划应使用同一字符串。受众、特定语言、精确讲解时长与非结构化约束仍要逐项人工核对。
- 在 `structure.json` 看每页 `template_matches`、`bindings`、`visual_checks`、`saved_text`。通用槽实际插入后，检查占位符索引及可编辑图表、图片或表格，不能只有空槽和一个视觉上相似的悬浮对象。首图外的并列图、缺少合适专用槽或正文槽被分栏时可能使用独立对象，必须核对。几何是局部定位还是从版式继承，以回读结果为准。
- `consistency` 按相同版式比较新建标题和正文的占位符、位置及段落字号，页脚跨版式比较。不同规格是复核线索，并非一律出错。主题继承字号、组合形状、上下标的实际显示仍看导出件。逐页查看 PNG 时先查末页、最窄文本框和最长图注，最后核对全册标志、页码、颜色与图例。

## 数字、归属和导出核对

- source_checks.py 核查标题、正文、图注、讲稿等处可识别的常见物理量和百分比。正负号、单位、受支持的复合量（如 cm/s）应与本页引文一致。查 story.json 的 quantity_checks：located_literal 表示找到了字面量，refs 是本页原始 evidence 的序号，从 1 开始，并不证明分组或因果关系。
- 合理推导须注明原始 evidence 序号、公式、有效数字和理由。例如示意字段 `"quantity_review":[{"value":"92.5 mm","ref":1,"reason":"9.25 cm × 10 mm/cm，保留三位有效数字"}]`。该项仍标为 manual_review，须本人回查原文。来源未定位、单位不支持或推导无法确认时，回到原件核查，不要为通过脚本而添加说明。未带单位的数字、含千分位的数值、独立单位列、罕见复合单位或走样的 OCR 仍须人工逐项比对。
- 局部改字时不能只检查 new 片段。按页、形状、表格行列汇总同一目标的连续修改，以完整修改前后字段之差检查新增量，不强制重写未修改的旧数据。story.json 中的 quantity_checks 只报告被检查的部分；另核对每个组别的 bindings 和 data.json。
- 打开 render.json 检查每页 missing_text。对较长的可编辑语句，用其连续三个字符在整页 PDF 文本中的覆盖率定位大段缺失。低于 30% 时阻断定稿，先核对原页与导出件，不要仅凭页数和数字相同认定一致。文字转曲、拆字、复杂排版可能误报；短标签、细微改字或文本层被遮盖仍可能漏检，务必查看真实页面。

## 并排比较与数字复核

同页放原生图表和原表时，先从扫描结果确认两列是可用的 OBJECT、CHART 或 TABLE。第一项放在 figure，第二项放在 extra_figures[0]。两列无正文时可自动分配，也可指定 "slots":{"figure":2,"figure2":1}，让图在右、表在左。第三项起依次写 figure3、figure4。每项单独留 caption。各槽独立定位时不要再给整组 boxes.figure，单项的 box 可微调。显式槽位重复、缺失或类型不合时重选版式。正文占用一列而只剩一列时，可将论点移入标题、解释移入讲稿，或在允许时为正文单设 box。自动分配失败会记录共享区域警告，第二幅起可能成为独立对象。

重新打开后按 changes.json 的 shape 查 structure.json 中 visual_checks 的 placeholder 和 box。版式对象在 XML 中的顺序可能与读图顺序相反，脚本按真实形状 ID 核对。新建簇状柱图或条形图时，若数据全非负且有正值，默认把未指定的下界设为零。全非正且有负值时，对未指定上界作对称处理。显式边界保持原值，截断轴需说明。再看 data.json 每项 verified、图表刻度、最窄表格列以及页脚和图注是否互挡。

出现 numeric boundary 时给出包含正负号、数值和单位的完整原句，避免只截到数字尾部。手录图表会把类别、值、单位合起来查本页引文。数据只有原始表时优先按 data 绑定，保留可定位行段。对类似 “Control: 36 ms” 的短标签，owner_checks 对照本页已定位引文的同名、同单位值。多值歧义需核对时间点和分组，跨语言、无单位、图像内文字及语序变化仍要逐项查。

局部改动读取两列表格的整行，结合第一列组名检查改值。裸数替换带单位单元格会报告 measurement lost unit。若单位移入表头，须另查表头、来源和修订授权，不能声称该替换已自动核验。核对 story.json 的 owner_checks。

## 交付前区分字段和附件

将现场 output_contract 原样保留。output_rules.py 会分别检查 result.json 的字段和实际交付目录的文件。若约定为 `{"case_id":"string","status":"string","required_files":["notes.md"]}`，结果中写本案 case_id 和真实 status，并单独交付 notes.md。不要用增加同名 JSON 字段冒充附件。字段检查支持简单类型映射、required_keys、fields、required_fields、result_schema、result_json_schema、result_json 及常用的嵌套数组和对象约束。逐一检查缺失值与单位，注意数字 0、空字符串、布尔值的含义不同。通配符、自由文本、跨字段逻辑和复合 JSON Schema 仍需按原任务单独复核。


<a id="r11"></a>

# R11 的局部编辑入口

本版支持 联合定位、表图同源同步、多轮编辑与回退。原有 [R10a 说明](ADVANCE.md)和所有旧入口继续可用。先读取任务要求和真实文件，再用 deck.py scan 清点原稿、页序、组合、对象 ID 和摘要。没有原件、授权或足够证据时列出缺口，不要自行猜测。使用独立进程，根目录与输入、工作区和输出区分开。

```sh
python -B "$S/flow.py" lint --root /input --plan /app/work/plan.json --work /app/work/test --out /app/work/preview
python -B "$S/flow.py" produce --root /input --plan /app/work/plan.json --work /app/work/run --out /app/output
```

沿用原计划的 case_id、输出合同、时间、页序、证据、允许列表及 starter_sha256。若缺少 LibreOffice，按 [原流程](GUIDE.md) 实际导出，再以 flow.py check 传入相同参数及 --pdf 成稿导出件。局部修订另传 --before-pdf 相同引擎同版本的原件导出。检查 enhanced.json、expanded.json、enhanced-check.json 和输出中的逐页记录。命令非零只作部分交付。人工查看页面、源材料和讲稿后，填写原 review.json 并运行 finish.py。确认 result.json 保留原 case_id、全部要求和实际路径。下面均为语法示意，不附任何案例结果。

## 联合定位

在 edits 中使用 {"op":"locate","title":"原页标题","page":3,"shape":8,"group":[11,9],"edit":{"op":"cell","row":2,"col":2,"old":"12","new":"15","reason":"按原表更正"}}。标题按原稿精确匹配，group 为从外至内的组合 ID 链，空数组限定顶层。未指定 page 且仍有多个匹配时返回候选页，须人工指定页码或唯一 ID。明确页码、标题、对象或路径冲突时阻止编辑。protected_objects 和 locked_objects 可保护整个祖先或单个单元格，原有页面、对象和备注约束同时生效。

## 表图同源同步

在 edits 中使用 {"op":"sync_region","page":3,"table":8,"chart":12,"unit":"%","data":{"file":"readings.csv","sha256":"源文件摘要","category":"类别","columns":["结果 (%)"]},"reason":"同步修订后的实测数据"}。CSV 或 TSV 的首列键须与原表第一列一一对应。手写同页完整原始引文，值列使用数字且列名含单位，图表系列名须匹配。源表顺序可以不同。更新选中列的全部数据行，按原表次序同步同页图表。查 bindings 的来源行、旧值、新值、公式及嵌入工作簿摘要。不会删除目标之外相同的合法数字。无原生表头、合并单元格、缺失行或多工作表请先人工消歧。

## 多轮编辑与回退

顶层选定唯一 transaction_id，edits 中使用 {"op":"linked","page":3,"links":[{"old":"Figure 1","new":"Figure 2","shapes":[12],"notes":true},{"old":"旧来源","new":"新来源","shapes":[13],"notes":true}],"reason":"按更正材料同步编号与出处"}。每项只改列出的文本框和明确允许修改的备注，每个旧串应唯一。手写各页的新增证据和被影响的对象，其他引用页也应各列一条。范围不清、同义改写、图像内编号或多处重复时，先人工确认。

每轮独立工作区。查看工作区 before.pptx、transaction.json 中的 before、after、events、changed_parts 和退出状态。相同命令在相同目录重放会校验哈希并返回既有阶段退出码，不改文件。工作区和原件必须保留。用 versions.py restore 加副本路径、before 的 SHA-256 及新的目标路径恢复，绝不覆盖原件。第二轮显式复制第一轮确认稿到新输入，并在新计划指定新摘要、轮次及允许范围。上次未能生成收据或授权变更时先查原因，换工作区重新执行。

## 局限

使用原有 Python 依赖。需 Python 3.10 以上、python-pptx、Pillow、lxml、XlsxWriter。成对比对使用 PyMuPDF。图表必须是软件支持的单图层原生图表，复杂公式、转置键、图像、不同分母、重复行、特殊单位换算需先确认。模板和学术主张仍需核对。不能凭不同引擎间像素变化推断编辑越界。原包的文件和依赖说明见 [GUIDE.md](GUIDE.md)。
