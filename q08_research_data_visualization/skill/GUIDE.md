# 逐图核对

先从原工单和字段字典提取每幅图的真实要求。原 case.json 含 figure_specs 时直接采用。否则在配方顶层按图 ID 填 figure_specs，保留工单与字典引用，不能改输入文件。无该选项时沿用已有流程。各图的约束写在同一对象内。若某项条件没有依据，勿自行设定。请求和有效配方分别保存在 request.json 和 recipe.json。复跑用原请求和同一输入目录。运行时先执行 handoff.py scan，再按 SKILL.md 的 run、verify、finish 逐步核实。工单要求优先，交付前检查本案字段、附图和独立说明的许可范围。

## 研究问题与形状

goal 取 trend、association、distribution 或 comparison。先在 rules 中标清数值、日期、无序编码与标识符。允许自主选择时写 kind=auto。时间趋势用完整日期，有序测量用实际 x。无序比较避免连线，有误差定义时用均值点图。分布优先展示点与四分位数或共有分箱的直方图。相关用成对散点或字段矩阵。已有固定图型与目标冲突时停止并核实工单。仅在有明确间隔要求时填写 max_gap_days，大于阈值才断线。显式缺测始终断线。核对 encoding.json 和 SVG，字母 M 是新段开头，L 是实测点连接。对数要求正值，零起点柱形不可截轴。

## 来源与区间

按图设置 x、y、group、panel、unit 和 missing_group。缺少组别可按题意填 omit 或 reject。均值图必须给 error，sd 是样本标准差，sem 是样本标准差除以根号 n，ci95 是双侧 95% Student t 均值区间，none 表示无区间。后两种推断性表达只用于明确 design=independent 的独立单位。别把同一个人的多次测量当作多个人。若为模型区间、加权估计、配对或聚类设计，改用符合任务的专门方法并记录推导。
在 lineage.json 查看每组符号、图中序号、源字段、原值、分析值、行号及缺失原因。statistics.csv 逐组列出 n、统计口径、端点及行号。非汇总点图中的上下界为观测范围，箱线图中为须端。矩阵沿用每格明细。用 verify.py 加 --root 从原表重新读取并回算。

## 交付工艺

按每图 export 的 mm、dpi、font、font_pt、min_font_pt、formats 与 cvd 编制约束。尺寸为宽高毫米。formats 可指定 pdf、svg、png、tiff 或 tif。默认保留矢量和位图核验副本，合同限制文件清单时只交约定部分。多种版式或不同分辨率须分别运行。低分辨率预览按明确 dpi 及 png_role=preview 制作，并交付要求的最终成品。不擅自改指定字体，不把缩小字号当作长标签的处理方法。按渲染宽度在词间换行，单个不可拆分的名称溢出时需经授权改版。
查看 output_review.json 以及真实彩稿、灰度和红绿色觉预览。关注形状、线型、图例顺序、字体嵌入与边缘。预览仅辅助检查，不代表所有读者都能辨认。核验需要 PyMuPDF 与 Pillow，TIFF 采用同尺寸无损栅格转换。
