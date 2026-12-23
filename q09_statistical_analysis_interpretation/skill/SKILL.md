---
name: interpret-research-estimates
description: 按数据字典对科研表格和 SQLite 执行可复核的清洗、描述统计、推断和结果解读。适用于独立组、配对、分层相关、异方差多组比较、调整回归、缺失敏感性与预设界值判断。
---

## 先核对观测单位

新工单的两组均值比较先写 study。运行前把设计原句放入 quote，原题的纳排及分析政策原句放入 policy。键 dictionary 指向 references 中原始 JSON 字典，在输入为非结构化资料时，可用 definition 登记手录字典，并以 source 指向 references 中实际读过的资料文件。字典示意如下，示意键名和阈值不能当作实际题面。

~~~json
{"structure":"paired","unit_of_analysis":"仪器","id":"instrument","group":"visit","levels":["after","before"],"labels":{"after":"复测","before":"初测"},"fields":{"signal":{"meaning":"输出电压","unit":"V","unit_column":"u","factors":{"V":"1","mV":"0.001"}}},"duplicate_key":["upload"],"duplicate_policy":"confirm","outcomes":["signal"],"adjust":"none","alpha":0.05}
~~~

独立组用 independent，配对须按 id 两时点对齐。字段需逐项定义，重复上传只有字典与配方都授权 first 且逐字段相同时才可保留首条。可选 max_incomplete 仅据工单填，分母是独立单位，不能用行数代替。此模式聚焦一个预定检验族和两组长表。多时点、未建模簇、方向或单位不清时先交付可核验的 partial 和 design.json，不提交猜测的主效应。请根据字典核对源行，补充材料后用新目录重跑。结局单位、独立性、引用的科学含义仍需阅读原件核实。没有结构化 study 的旧配方按原方法复核，不能据此宣称已完成严格设计审查。

仅在原任务明确预设有科学依据的对称界值且单位一致时加作等效分析。source 应逐字引用含结局名、界值、单位和依据的 task.md 原句。缺少可核准原句则保留主分析并暂停该附加项。不得事后设界值。运行前确认 design.json 记录了正确的计划，交付时附上该文件。

## 核查每条主结论

同一入口生成 conclusions.json 与中文底稿的主结论章节。用 conclusions.json#/items/0 读取首项，按下标逐条核对分析样本、组别描述、检验族、诊断、区间、来源和限制。配对给出匹配前及完整对的两套分母。主效应为原单位均值差和原 t 区间。配对另给 Cohen dz 的非中心 t 反演区间。独立组以原版近似 Hedges g 配同组内重抽样的百分位区间。使用 NumPy 的固定种子，每组有放回，4000 次。无效重抽超过 5% 或单组超过 5000 条时不报该补充区间。小样本和异方差下谨慎解读标准化量，不用附加区间替代校正后的主判断。其他检验保留原效应指标，缺自由度不填零。

## 核对关键结果的稳定性

同一入口产生 influence.json。配对 t、Welch 与合并方差 t 从 cohort.csv 按键和组序另行取数，用 60 位 Decimal 中心矩重算效应、标准误、自由度与统计量。用 SciPy 正则化不完全 beta 函数和反函数计算双侧概率与逐项区间。逐族重建校正 p，其他方法沿用已验证的原始 p 并列明下标。绝对容差 1e−9、相对 1e−7，p 对应为 1e−14、2e−7。每个独立单位删一次，完整对同时删去两行，逐条保留源行、估计、变化及不可用原因。缺唯一编号时仅能在有据可查的行独立假设下作条件诊断。删一不决定纳排，不选择最小 p，不推断未观测值。超出范围的模型仍按原方法复核。

## 按研究问题选择附加分析

在原配方顶层用 extensions 指定所需项。先核实设计、字段与单位。读[组合示例和交付规则](EXTRA.md)，只打开相关说明。旧单项 extension 配方仍可直接运行。

- [A](A.md) 计算合并和分层相关，检查逐对缺失及方向反转。
- [B](B.md) 对异方差独立多组给出 Games–Howell 比较和同时区间。
- [C](C.md) 在相同完整行上比较粗斜率与协变量调整后的 HC3 斜率。
- [D](D.md) 评估缺失和离群点对样本均值差的影响。
- [E](E.md) 结合预设界值与原比较，分开解读差异、实际意义和等效。

沿用 run.py 和 verify.py。查看 extension.json 的 modules、extension.zh.md 及 brief.zh.md。附加项失败时保留其他结果并标注 partial。不同检验族不能择优报告。

## 执行时的补充检查

- 独立两组均值差的分组删一法。jackknife.json 按独立样本层分别重算删一值和方差贡献，标识最大影响行，保留所有观测。只作稳健性诊断。

- 按原检验族重算均值差的 Bonferroni 同时区间。simultaneous.json 额外报告整族覆盖下界、区间和是否跨零，保留既有校正 p 和单项区间。

- 预设对称界值的双单侧检验。仅对有 equivalence_margins 的两组均值差启用，按结局填写 delta、unit、source，输出 equivalence.json。等效族另行 Bonferroni 校正，原差异检验不变。

沿用下方原入口。仅依据任务与源文件设置选项，附加清单与证据一起交付，空清单表示不适用。



# 先确定估计对象，再计算与解读

常规运行会自动完成检验族与设计风险复核、小样本穷举敏感性分析。先读 brief.zh.md 中的复核结果，具体假设见[解读边界](REVIEW.md)。不适用于未说明依赖结构的聚类或生存模型。

需要解释均值差是否由单个极端值推动，或展示多项预设均值差的同时区间时，在配方顶层加 `"sensitivity":true`，见[效应稳定性](SENSITIVITY.md)。该选项只做附加诊断，正式检验仍须采用原题的假设、方向和校正口径。无该需求时无需打开。

按 [交付流程](DELIVERY.md) 扫描原件，读真实任务、字段和单位。按[案例核对](CASES.md)识别实际数据、变体、镜像表和观测单位。先写下问题、目标总体或描述范围、分析单位、纳排条件、响应和解释变量、配对键、组序与差值方向、检验族、单双侧、α、区间水平、实际意义阈值和输出字段。未知内容逐项标注。不得为追求显著性反复改方法。

**首次执行**：从 /input/case.json 逐项摘出 output_contract，读实际 task.md 和引用文件；不要套用示例字段。明确统计单位与研究设计后写工作配方。先扫描再执行，下列命令都以工作区为当前目录：

```sh
S=/skills/weekly-skill
[ -f "$S/run.py" ] || S=/app/submission
mkdir -p /app/work
cd /app/work
python -B "$S/handoff.py" scan
# 读清原始依据后写 recipe.json；首次只设描述和必要查询，复核后用新目录执行推断
python -B "$S/run.py" recipe.json --root /input --out run
python -B "$S/verify.py" run --root /input
# 按实际合同绑定 ship.json，设置 run_dir 为 run；检查 partial 后再交
python -B "$S/handoff.py" finish ship.json
```

1. 按[配方](RECIPE.md)核对原始值、字段映射、SQLite 声明与实际类型、缺失编码、重复测量和不可能值。未检测不当零，异常值先标记并回溯。输出总数、排除原因、各组及各终点有效 n。汇总表不能伪装为个体观测。先跑描述统计和相关诊断，确认适用后再运行推断。
2. 依据[方法说明](ANALYSIS.md)和[选择与解释](DECISIONS.md)设置 tests。核查独立性来源、分布、残差、极端点与方差，报告检验统计量和具体诊断值、样本量与局限。配对按键对齐，重复/聚类结构不能当独立样本。未指定推断且研究设计无法支持时仅给可核实描述和缺失条件。不得把数据字典里的组号当连续剂量。
3. 多组对比可用 posthoc 明确方法和预设检验族；需要数值协变量或分类混杂调整时见[新增接口](MODEL.md)。不要把缺失、无法估计或未授权的分析报成阴性结论。执行 run.py 后回读 tests.json、descriptive.json 与实际表图。每项列估计对象、组序、样本量、单位、方法与选择理由、效应和区间、统计量、适用的自由度、原始与校正 p、校正族及限制。核查方向、CI 与同口径检验的一致性，写出设计允许的解释。未提供最小有意义效应就不自行设置。若需作图，展示原始分布或效应区间，与报告数据同源。
4. 独立复算关键端点，运行 verify.py，按 [交付流程](DELIVERY.md) 交付。报告要直接回答研究问题并列出不能推出的结论、需补充条件、源行和运行依据。方法无法计算应写明原因，不填造零效应或 p 值。

若 report.json.status 是 partial：逐项检查 not_estimable 的 reason；可依据原始字典修正真错误后重新运行，不能因为显著性改变选择。无法修复时交付可复核的部分及原因，缺失的 p、效应和区间保持 null。模型、图表、脚本环境失败时看 progress.json 的失败阶段与已存文件，不伪造完成状态。正式交付按题目语言和精度重写底稿，保留原始证据与可运行代码。

**运行前核对三处容易改变估计的设置。** 查看 inventory.json 的真实格式和 sheet。旧版 .xls 需 xlrd，按原名 rename，注意尾空格。无表头用 names，核对类别列与数值列顺序。检查 filter_in 和 levels 的精确字符串数组，确认组序、是否预设子集对比。确认每个 target_unit 与汇总 units、检验 unit 和斜率 x_unit 一致。交付前运行 verify.py 加 --root /input，逐项回查样本去向、区间、图件和限制。

**优先从现成表格和结论交付。** run.py 同步写出中文分析底稿 brief.zh.md 与全精度 endpoints.json。逐项查看组序、有效 n、估计值、区间、诊断与检验族，按任务逐条回答研究问题。例 `@json:run/endpoints.json#/estimates/0/effect` 绑定首项效应，source_rows 指向 report.json 的源行数组。仅在案例要求相符时采用。正文默认约六位有效数字，判定始终用未舍入值。另存任务要求的精度、语种和领域解释，不能直接改写受校验的底稿。交付中文稿时连同引用的 PNG、数据和可复算文件，verify.py 在接受摘要后还会重新生成两份文件逐字核对。
