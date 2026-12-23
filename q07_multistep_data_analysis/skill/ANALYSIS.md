# 分析字段与图稿参数

在 recipe.json 顶层配置。下述均为接口说明。以本题 example.json 中能运行的同名字段为起点。先读原案，未要求的环节可以省略。

- filter_in 是字段到允许值字符串数组的映射，字段之间取交集。melt 示例 `{"columns":["t0","t1"],"variable":"visit","value":"response"}` 将宽表转成长表并记录原行号和原列名。多时点必须保留受试对象键，不要把行数当作独立人数。cohort.csv 记录实际选择。
- describe 数组中每项示例 `{"by":["arm"],"fields":["reading"],"units":{"reading":"V"}}`。by 为空表示总体描述。以每指标非空数值为分母，报告 n、缺失、均值、样本 SD（n−1）、线性分位数、极值、IQR 和源行。组内 n≥4 且 IQR>0 时按 1.5 IQR 提示异常，不自动去除。缺失组名须单列核实。有效连续值须为有限数字，有未解析值先按工单处理。
- charts 是图件数组。每项填唯一 id、kind、y、可选 x、group、按实际标签列全的 levels、xlabel、ylabel、包含结论范围和数据说明的 caption、选择理由 rationale。散点 scatter、数值连线 line、日期 time 要填 x。时间应为可解析 ISO，先解决重复时点、分组和缺测断点。分布用 box（全点加箱线）或 hist（以 y 字段为分箱变量，横轴填变量和单位，纵轴填频数，bins 共用边界）。mean 点区间和 bar 必填 error 为 sd、sem、ci95 或 none。ci95 为独立样本均值的双侧 Student t 区间，不能替代配对差或组间对比区间。若要其他定义应单独按原案实现并用同一汇总表回算。
- 默认 mm=[170,110]，dpi=350，font_pt=9。可指定可用的 font、colors、panel、rotate、limits 和 log_y，禁止对非正数或条形基线使用对数。先检查字体文件是否覆盖所需字符。输出 id.png、id.pdf、id.svg、id.txt、id.marks.json。后者含颜色、源行、数据、有效计数、遗漏和误差或箱线定义。导出时检查轴界、标签、尺寸、字体流和真实像素。实际版本中全图排布、色觉与字体完整性仍需检查，不能仅凭脚本通过宣布无误。

## 推断配置

仅按设计启用 tests。顶层 alpha 默认 0.05，seed 默认 421，adjust 可为 holm、bh、bonferroni、none。每项声明 method、y、unit、design、rationale、可选 family。检验族按科学问题预定义，族内多项默认 Holm。levels 为有序字符串组名，差值按首组减次组。独立样本建议填 subject 检查重复 ID，须先核实抽样单位。分组时给 group 与 levels，paired 需要 pair_id。总体关联给 x，省略 group。组内关联声明 group 和单一 stratum，每层一项；多项按科学目的设置 family。subject 非空且一对数值只对应一个独立对象。写明所有单位和假设。tests.json 保存完整数值和证据，CI 是未按族校正的逐项区间，切勿将其与调整后 p 机械对齐。

- welch 为两组异方差 t，student 仅用于有合理等方差依据者。估计原单位均值差、SE、双侧 t 区间及补充标准化量 Hedges g 近似。paired 是配对差的单样本 t，仅完整且唯一的配对参与，另列缺对键和配对分母。
- anova、welch_anova、kruskal 用于多个独立组。经典与 Welch F 都附描述性 η²，后者不冒充加权模型参数。kruskal 报 H 和 (H−k+1)/(N−k)。mannwhitney 报双侧 U 及首组较大的概率差 Cliff δ。以上效应区间在组内重抽 3000 次取百分位数。若分布形状不同，秩检验不能直接称为中位数检验。
- pearson 使用 Fisher z 近似区间，spearman 的 p 是渐近结果、区间按行对抽样，slope 是带截距一元最小二乘，需核实线性、独立、残差和方差。样本很小、退化或重复严重时报告限制，按需另做精确或置换检验。接口范围外的分类、混合模型、模型验证、复杂方差或指定变换一律按现场要求另做，不偷换成上述方法。

比较多个组时明确 levels 的全部实际非空标签。仅做预设子集时声明 "contrast":true 并写选择理由。斜率需 x_unit，单位为响应单位除以预测量单位。内置有方向的对比只支持双侧检验，总体 F、H 取上尾。单侧任务须按指定方法扩展。
