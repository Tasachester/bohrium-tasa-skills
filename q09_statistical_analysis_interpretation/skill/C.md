# 同一批完整观测上的粗斜率和调整斜率

当研究问题要求比较调整前后的线性关联时，先从字典核定观测单位、结局、主预测量和预设协变量。协变量有缺失时，直接比较两次常规拟合可能同时改变模型和样本。本扩展从清洗并筛选后的 `cohort.csv` 取共同完整行，在同一批行上拟合两个含截距的模型。原有 [OLS 入口](MODEL.md) 和主检验族照常保留。

仅用于独立观测、连续结局和数值预测量。分类编码不能直接作连续协变量。需要交互、非线性、重复、聚类、时间依赖或抽样权重时，保留描述结果并另选适用模型。是否独立须查设计和取样依据，个体键唯一不能证明独立。只在任务允许该对照时启用。

## 可复跑的合成示例

将下列合成数据存为工作区 `input/film.csv`。每行是一块独立薄膜，压力为 kPa，温度为摄氏度，厚度为微米。末行温度缺失。该示例仅用于演示。

```csv
id,pressure,temperature,thickness
1,1,20,9.5
2,2,20,7.6
3,3,23,13.1
4,4,22,10.6
5,5,25,14.6
6,6,26,15.2
7,7,26,15.6
8,8,28,18.0
9,9,,18.5
```

将下列配方存为 `film.json`。用于实际项目时，在[配方](RECIPE.md)中按真实任务替换字段、清洗规则、依据和单位，并保留主分析。

```json
{
  "title":"独立薄膜的压力与厚度",
  "purpose":"对照温度调整前后的压力斜率",
  "basis":"合成示例 film.csv，每个编号对应一块独立薄膜。温度空白按缺失处理。",
  "source":{"file":"film.csv"},
  "rules":{
    "pressure":{"type":"number","target_unit":"kPa"},
    "temperature":{"type":"number","target_unit":"degC"},
    "thickness":{"type":"number","target_unit":"um"}
  },
  "describe":[{"fields":["pressure","temperature","thickness"],
               "units":{"pressure":"kPa","temperature":"degC","thickness":"um"}}],
  "alpha":0.05,
  "extension":{
    "x":"pressure","y":"thickness","covariates":["temperature"],
    "x_unit":"kPa","unit":"um","covariate_units":{"temperature":"degC"},
    "subject":"id","design":"独立样本，每块薄膜仅测一次。预先指定温度为调整变量。"
  }
}
```

在工作区按 [SKILL.md](SKILL.md) 设置脚本目录 S，使用原入口和已有的 NumPy、SciPy 依赖。

```sh
python -B "$S/run.py" film.json --root input --out film-run
python -B "$S/verify.py" film-run --root input
```

示意结果见 `extension.zh.md`，全精度表见 `extension.json`。此例可用压力和厚度共有 9 行，温度缺失 1 行，两次拟合均用 8 行。粗斜率约 1.3071 um/kPa，调整斜率约 −0.7121 um/kPa，调整后逐项 95% 区间约为 [−1.704, 0.280]。压力的方差膨胀因子约 14.19。虽然两项点估计反向，小样本和压力与温度的高度相关使调整后的方向仍不确定。

## 复核方法和边界

- `extension` 要求 x、y、非空 covariates 数组、x_unit、unit 及 design。建议提供 subject 核对个体和 covariate_units 核对各协变量。来源有预设缺失上限时填 max_missing（0 到 1）。`independent:false`、展长数据、重复个体键、非数值、单位冲突、样本不足、秩亏、残差方差为零或单位杠杆会暂停比较。查看 blocked 的 reason，补齐证据后在新目录复跑。
- `total` 为筛选后的总行数。对照 n_available_xy、n、missing、missing_by_field、rows 和 excluded_rows 可查明缺失来源。按列缺失可能重叠，排除数只计算一次。结论仅适用于完整行，不假定缺失随机。
- `results[0]` 是粗模型，`results[1]` 是调整模型。effect 表示每增加一个 x 单位，条件均值的线性变化。HC3 标准误及双侧 t 近似沿用 model.py，残差自由度为完整行数减参数数。ci 是按顶层 alpha 的逐项区间。两项零斜率检验以独立于主分析的一个附加族做 Holm 校正，p 为原始值，p_adjusted 为校正值。若任务规定跨模型或跨结局的其他检验族，按任务另行联合校正后再解释。
- `delta` 为调整斜率减去粗斜率。将每个协变量对 x 的简单回归斜率乘以该协变量在全模型的系数并取负，其和应等于 delta。用 `decomposition` 核对这一恒等式，`sign_flip` 只标记两项点估计异号。分解依赖所选编码，不能证明混杂、机制或因果。这里未检验两斜率之差。
- `vif` 来自中心化且归一化的各预测量相关矩阵的逆矩阵对角线。检查 `scaled_condition_number`、残差诊断、杠杆及 Cook 距离。QR 复核斜率、标准误、区间和 p 值，另用删一公式核对 HC3 标准误与逐行删去后斜率变化向量的长度。`deletion` 列出最大绝对变动对应源行、带符号的变化、范围和变号行。请回查实际观测，程序不会剔除影响点。
