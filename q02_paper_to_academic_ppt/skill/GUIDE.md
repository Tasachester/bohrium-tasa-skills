# 复跑接口与最小示例

论文转汇报版 2.0。优先从完整论文组织页序。可选输入起始稿。运行脚本保存在 SKILL.md 同级。脚本仅访问本地材料和工具。默认读取 /input，在 /app/work 建索引，/app/output 交付。改路径时指定 --root、--work、--out、--plan。输入目录保持只读。

## 环境

Python 3.10+。本地试验使用 Python 3.12、python-pptx 1.0.2、Pillow 13.0.0、PyMuPDF 1.26.7。可在允许安装的自有环境用下列命令从 PyPI 安装。评测时优先使用资源清单中的环境和离线依赖，禁止依赖联网。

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

## 计划字段

- template 是相对输入根目录的目标 .pptx 或 .potx。starter 是需改版的原稿。目标示例页会移除，全部新页绑定目标母版。若原稿也是目标模板，可用相同路径。每个 slide 用 from 指向一组原页号（从 1 开始），change 说明保留、调整或合并的内容；omitted 在计划顶层以原页号字符串为键记录获准省略的理由。需原位保留动画、链接、复杂组合或宏时另用允许的原生编辑工具并实际回放，脚本的重建方式不保证这些特性。
- layout 是扫描得到的全局数字 id，按母版再按版式遍历。slots 如 `{"title":0,"body":2,"figure":1}`，值为占位符 idx，null 表示停用。自动模式先选标题和面积最大的可用文字槽，再优先图片槽。使用不对称或多列版式时显式映射。缺槽时用有记录的文本框或在一个区域内分栏，body_fraction 默认 0.38。不得用空白母版冒充指定模板。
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

## 逐页定位与复测

先看 preflight.json 的问题页，再从 figures.json 核实图号、裁剪区域、原件指纹与图注距离。data-input.json 记录原表解析，data.json 回读实际表格或图表的缓存与内嵌工作簿。page-map.json 将每个主张与实际讲稿、图表、版式和预览串起来。案例明确指定文件名时须按约定另存同一份文件并核实路径及内容。修改输入、计划或源稿后新建输出目录重建，不能沿用先前的 review.json。

维护时可复制教学例，分别把第三页表格数值对调、在讲稿中多写一个无来源的百分数、把案例的 constraints.max_slides 改为 3。每次只改一项，在独立的 work 下重新 scan 和 lint，分别应报告数值归属、未定位量或页数问题。最后复跑未改的例子，核对 4 页、100 秒、第三页单元格及实际演讲者备注。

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
