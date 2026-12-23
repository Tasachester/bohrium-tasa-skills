# 明确哪些独立组的均值有差异

当研究问题要求在同一结局上比较所有独立组、允许组间方差或样本量不同，可按预案加入 Games–Howell 双侧比较。按数据字典指定连续结局、单位、分组及组序，确认组内和组间独立，检查每组分布和离群点。若需总体比较，可在原有 tests 中另列 welch_anova。两者独立输出，完整保留原有校正和解读。预先选择本方法或其他指定事后检验，切勿事后挑选较小的 p 值。

## 合成示例

将以下独立器件的教学数据保存到空的 demo-input/readings.csv。每件测一次，读数单位 V。缺失留空。样本很小，仅检查流程。

```csv
id,batch,reading
1,A,2
2,A,3
3,A,4
4,A,5
5,B,4
6,B,6
7,B,8
8,B,10
9,C,3
10,C,4
11,C,5
12,C,6
13,C,
```

用如下 demo.json 运行原入口，S 指向本版本的 Skill 目录。

```json
{
  "title":"独立器件分批比较",
  "purpose":"按预设组序比较各批次平均电压",
  "basis":"合成示例，每件独立抽取且仅测量一次，空读数为缺测",
  "source":{"file":"readings.csv"},
  "rules":{"reading":{"type":"number","target_unit":"V"}},
  "describe":[{"by":["batch"],"fields":["reading"],"units":{"reading":"V"}}],
  "alpha":0.05,
  "extension":{
    "method":"games_howell","group":"batch","levels":["C","A","B"],
    "y":"reading","unit":"V","subject":"id","max_missing":0.2,
    "design":"器件独立抽取，每个 id 只出现一次"
  }
}
```

```sh
python -B "$S/run.py" demo.json --root demo-input --out demo-run
python -B "$S/verify.py" demo-run --root demo-input
```

核对 extension.json 和 extension.zh.md。示例中 C 组有效 4/5，A 与 B 各 4/4。三个均值差依次为 C 减 A 的 1 V、C 减 B 的 −2.5 V、A 减 B 的 −3.5 V。每个结果的 rows 分别给出两组在 cohort.csv 的源行键。检验前查看 groups 的分母、缺失行与 Shapiro–Wilk 诊断，以及 brown_forsythe 的中位数中心方差诊断。小样本正态性检验能力有限，诊断仅供复核。按组仅排除该结局的空值，组别和个体键仍须完整。查明缺失机制后再决定能否推广。

## 计算和复核

对计划的 k 组列出全部 k(k−1)/2 对。每组 v 为样本方差除以有效样本量，均值差 D 按 levels 前组减后组。每对的 se 为 √(v₁+v₂)，df 为 (v₁+v₂)² / [v₁²/(n₁−1)+v₂²/(n₂−1)]。p 为 |D|/se 对应的未校正双侧 Welch 概率，只供对照。p_adjusted 用学生化极差分布，以 k 和该对 df 计算 q = √2 |D|/se 的右尾概率。ci 为 D ± q临界值 × se / √2，按顶层 alpha 的 1−alpha 分位数构造近似同时区间。仅按 p_adjusted < alpha 作该族判定，不能把概率的数值下溢解释成零概率。不同结局或其他检验的族需另行规划。

依赖原有 Python、NumPy 和支持 studentized_range 的 SciPy。计算不涉及随机抽样。按[配方说明](RECIPE.md)记录版本。另行复核时，可在支持 equal_var 的 SciPy 中对每组有效数值调用 [tukey_hsd(*samples, equal_var=False)](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.tukey_hsd.html)，按同一组序核对 pvalue 与 confidence_interval(1-alpha)。方法来源见 [Games 与 Howell，1976](https://doi.org/10.3102/10769986001002113)。

## 极小尾概率

三组时用正值积分直接算右尾，避免用 1 减去接近 1 的概率。三个标准化正态对比的绝对值等价于二维标准正态在三条夹角 60° 的轴上的最大绝对投影。按最近轴把角度折到 [0, π/6]，对半径平方的二自由度卡方尾概率和共享的独立方差分母积分，得 (6/π) ∫ (1+q²/(2 df cos²θ))^(−df/2) dθ。等方差参考分布按每对的近似自由度求值，不改变 Games–Howell 的近似性质。library_sf 保留常规返回值供检查。

若 precision_warning 非空，p_adjusted 只作浮点记录，报告采用 p_bounds。对同一自由度的学生化极差，以指定一对为下界事件，以全部双侧对比的并集界为上界，故范围为单对双侧 p 至 min(1, p × 比较对数)。判定用未舍入的界，跨过 α 时暂停。单对也下溢时只说明数值精度限制。

## 何时暂停

需至少三个组、每组两个以上有效观测且样本方差为正。标签与实际组别须一一匹配。subject 指向原有个体标识，空键、重复键、将行号充当键、重复测量和展长数据不适用。没有个体键时，仅在材料明确逐行独立且能定位依据时才可省略 subject 并提供 independent_rows 的依据原文及位置。此时脚本无法排查重复个体。聚类、配对及其他依赖结构需要适用的模型。

每组可用 max_missing 预设允许缺失比例的上界，省略则仍报告缺失比例。若组内样本不足、方差为零、缺失超限或单位冲突，整族暂停，status 为 blocked，results 为空。检查 reason 与原始行后在新目录重跑，避免剔除困难组后缩小检验族。基础清洗遇阻时先查 progress.json。区间与判断只针对总体均值差，不推断等效、个体范围、实际价值或因果作用。
