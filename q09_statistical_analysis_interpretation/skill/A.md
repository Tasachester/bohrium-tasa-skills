# 同一对变量在合并与分层后是否仍同向

适合每行一个独立对象、至少两个连续变量、事先确定比较范围的任务。先查原始字典、分层依据及散点图。若需要比较非线性、关联强度差异、条件相关或跟踪同一对象多次测量，请另建相应模型。层间的样本相关符号差异本身不构成交互作用检验。

## 可复跑的合成示例

在工作目录建一个单独的示例输入目录 demo-in，保存以下 demo.csv。每个编号对应一块独立试样，x 和 y 均以 mm 计。示例不代表正式案例。

```csv
id,batch,x,y
A1,A,1,6
A2,A,2,3
A3,A,3,5
A4,A,4,2
A5,A,5,1
B1,B,10,16
B2,B,11,15
B3,B,12,11
B4,B,13,13
B5,B,14,10
B6,B,15,
```

在工作目录保存 plan.json。

```json
{
  "title":"批次内与合并的线性关联",
  "purpose":"核对批次构成是否可能改变相关方向",
  "basis":"教学表 demo.csv，空白代表未测，独立试样两项测量均为 mm。",
  "source":{"file":"demo.csv"},
  "rules":{"x":{"type":"number","target_unit":"mm"},"y":{"type":"number","target_unit":"mm"}},
  "describe":[{"by":["batch"],"fields":["x","y"],"units":{"x":"mm","y":"mm"}}],
  "extension":{
    "fields":["x","y"],"group":"batch","levels":["A","B"],"subject":"id",
    "design":"独立试样各测一次，按批次分层并合并描述"
  }
}
```

沿用 [调用说明](SKILL.md) 中的 S 路径变量，在空输出目录运行。

```sh
python -B "$S/run.py" plan.json --root demo-in --out demo-run
python -B "$S/verify.py" demo-run --root demo-in
```

示意结果为 3 个计划比较。合并样本 10 对呈正相关，两层各 5 对均呈负相关。B6 缺少 y，仍保留在 x 的描述统计内。用原始表按层核对，合并的 10 对必须是两层完整样本的并集。方向变化应引导核查层间位置差异和样本构成，不能据此推断因果。

## 实际使用

- 在 extension.fields 中按字典列出连续变量，任意两列比较一次。类别即便编码为整数也不得放入 fields。字段单位沿用 rules 中的 target_unit，或在 extension.units 给出同名映射，例如 `{"x":"mm","y":"mm"}`。未知或冲突时先查证。无量纲量可写 unitless。
- design 写清独立性依据。有真实对象键时设置 subject，空键或重复键会阻断本扩展。没有键时需人工核对抽样单位。不要把同一对象的多行当成独立记录。
- 无分层要求时省略 group 和 levels。给出 group 后，默认纳入所有非空层，也可用 levels 列出事先规定的全部标签，未出现的预设层仍计入检验族。层标签缺失行同时排出合并与分层，另记 missing_group_rows。其余缺失逐对处理，不能把各对分母视为天然相同。可预设 extension.max_missing 为逐对缺失率上限，默认不设额外限制。
- 依赖沿用 [运行环境](RECIPE.md) 中的 SciPy。每对用 pearsonr 计算 r 与双侧零相关检验 p，等价 t 检验的自由度为 n−2。按顶层 alpha（默认 0.05）计算 Fisher z 逐项近似区间，标准误为 1/√(n−3)，两端通过 tanh 变回 r。完整对数不足 4、常数列、完全或精度范围内近完全相关时保留原因，停止该项推断。
- 合并和全部层的非对角、不重复变量对共同构成一个附加 Holm 族，独立于原 tests 的校正设置。无法估计的比较保留计划名额，输出空 p 值。校正使用未舍入值。若任务要求其他检验族、整体完整记录或单侧检验，须按原要求另算。
- 先看 extension.zh.md 的分母、方向、区间、原始和校正 p，再用 extension.json 中的 fields、matrices、results、reversals 回查。stratum 为 null 表示合并。rows 和 missing_rows 指向 cohort.csv 的 _row。方阵对角线仅在该列有不同取值时记自相关 1，不计入检验。不同变量对可能来自不同样本，矩阵可能不满足半正定性，勿直接用于矩阵求逆或主成分分析。
- reversals 只标记合并与至少一层方向相反且两侧 |r| 均超过 10⁻¹² 的配对，用于排除接近零时的符号噪声。all_strata 为真要求每个预设层均反向。未触发不代表排除了混杂。
- 逐对 Shapiro-Wilk 仅作边际诊断。即使边际检验未拒绝，仍需核查对象独立、二元正态、线性和异常点。合并多个层后尤其容易形成混合分布。若这些假设缺乏依据，仅作探索性描述，并按原任务补充合适的稳健方法。该扩展不改动原检验或等效分析。
