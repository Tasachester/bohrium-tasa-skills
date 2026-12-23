# 五项组合版

按工单选用下列独立选项。

- 密集散点计数。在连续线性散点的图配置加入 `"density_bins":[16,12]`。

- 共享纵轴面板。在配方顶层加入 `"panel_set":["length","width"]`，使用两幅现有 mean 图的 ID。

- 相关矩阵分块。在 corr 图配置加入 `"matrix_tiles":5`。

- 中文图注与逐项溯源。在配方顶层加入 `"caption_book":true`。

- 印刷栏宽与透明导出。在配方顶层加入 `"press":{"width_mm":85,"min_pt":7}`。



先出原图，再按需要启用补充项，默认关闭。

**密集散点计数**　当大量点重合时，同时交付原始散点和二维计数图。横纵各 2 至 60 格，末格含右端点。按平方根色阶显示频数，白色为空格。所有组汇总，分组比较仍需原图。两轴都须变化。cloud.density.svg、cloud.density.png、cloud.density.pdf、cloud.density.txt 和 cloud.density.json，cloud 为图 ID。以 cells 中的 rows 回查 cohort.csv。

**共享纵轴面板**　仅比较同单位、同组序、同误差定义、独立观测的 2 至 4 幅线性均值图。按原要求声明 units、group、levels 和 error，使用 sd、sem 或 ci95。请勿用于配对数据推断、显式纵轴限值或混合模型。超过五组或标签碰撞须重新设计。panels.svg、panels.pdf、panels.png、panels.txt 与 panels.json。以每组 rows 和上下端点核对面板号与共用尺度。

**相关矩阵分块**　适合 8 至 14 个指标。按原顺序均衡分块，每边上限可设为 3 至 6。每格使用该对有效行，保留固定色标。提供简短唯一 labels 并保留全称索引。原矩阵仍需能成功导出。matrix.tile-1-1.svg 等逐块图件、matrix.tiles.txt 与 matrix.tiles.json，matrix 为图 ID。按 i、j 从零检索，核对 n、r、reason 和 rows。

**中文图注与逐项溯源**　适合每幅图需要独立中文图注的任务。原始 caption、组名和轴名沿用配方，建议按目标语种填写。仅报告入图观测和明确指定的描述统计，不能仅凭相关系数推断因果。人工检查原始图注的领域含义。captions.md、captions.json 和每图的 .zh.txt。按 groups 或 cells 的 rows 查 cohort.csv，缺失字段另见 missing 或逐对 n。

**印刷栏宽与透明导出**　需要 PyMuPDF。按实际 PDF 字号和指定栏宽计算，检查小字并给出建议最小宽度。只把原 SVG 的白色图底和轴底设为透明，适合浅色底。relayout 时应按目标宽度重新出图或分面。样张不替代投稿原件。press.md、press.json、各图 .clear.svg 与 .column.png。检查 scaled_pt、small_spans 以及真实 300 dpi 灰度打样。

 当目标字号不足时额外尝试按指定栏宽重画，见 *-column.fit.json 和 press.md。manual 表示需要分块或人工重排。设置 reflow 为 false 可仅做检查。 若顶层 press.width_mm 为 85，分块 PDF 宽 85 mm，每边最多四格，图内字号为 8 pt。安装 PyMuPDF 后按行、列顺序另合并为 .tiles.pdf，逐页比对渲染。

在 report.json 中按 supplement_A 至 supplement_E 查看文件索引。

按 [配方](RECIPE.md) 和 [交付](DELIVERY.md) 使用。先运行原例验证环境，再对满足条件的真实配方启用扩展。

~~~sh
python -B run.py recipe.json --root /input --out run
python -B verify.py run --root /input
~~~

输出示例仅说明文件名。结果见 run/supplement_*.json，内含各文件摘要。交付计划选 verified_run 时附带全部扩展和源代码。保留每次输出，改用新的空目录重跑。若扩展无法通过，读 progress.json，先验证基础图并按原合同说明缺口。

本地验证环境为 Python 3.12、NumPy 2.3.5、Matplotlib 3.10.8、SciPy 1.18.1、Pillow 13.0.0、PyMuPDF 1.26.7。安装示例为 python -m pip install numpy matplotlib scipy Pillow PyMuPDF，表格按需增加 openpyxl 或 xlrd。
