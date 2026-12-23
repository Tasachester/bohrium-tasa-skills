# 在同一张分析表上回答多个问题

只选择任务预先指定或有设计依据的分析。所有模块共享清洗、筛选、单位字典和 cohort.csv。若研究对象、缺失规则、纳排或分析单位需改变，请分别建立配方。独立性要从现场设计核实。重复测量和聚类不能仅靠行号作独立样本。

|问题|extensions 的键|输入与边界|
|---|---|---|
|相关方向会随分层改变吗|[A](A.md)|连续 fields，按 group 分层，逐对处理缺失|
|异方差的多组在哪些组对有差异|[B](B.md)|独立三组以上，指定 games_howell 和组序|
|共同完整样本上调整协变量后斜率如何变化|[C](C.md)|连续 x、y 和数值 covariates，给出 HC3 区间|
|缺测和离群点会改变样本均值差方向吗|[D](D.md)|两组以上。缺测上下界须先验给定且有出处|
|差异、实际意义和等效分别能确认到哪一步|[E](E.md)|沿用 tests 的 Welch、Student 或配对均值差。无预设界值时传空对象|

## 可直接复跑的组合示例

此例未附有等效界值的原始任务，运行时省略 E 的 equivalence。其他任务只有在 task.md 明确给出有依据的界值时才可添加等效分析，须逐字标明依据。

复制 example.json 到工作区，把下面对象的 extensions 字段并入原有顶层，存为 combo.json。保留原 source、rules、describe、tests、charts 等字段。界值仅供教学，正式任务不可套用。使用 [SKILL.md](SKILL.md) 定义的 S。

```json
{
  "extensions": {
    "D": {"group":"arm","levels":["Test","Control"],"y":"reading","unit":"V",
          "subject":"sample","design":"合成器件清洗后一台一行",
          "bounds":[0,10],"source":"示例量程假设"},
    "E": {"importance":{"reading":{"value":400,"unit":"mV","source":"教学工单第 1 条"}}}
  }
}
```

```sh
python -B "$S/run.py" combo.json --root "$S" --out combo
python -B "$S/verify.py" combo --root "$S"
```

示意输出应同时包含 D 的缺失可行范围和 E 的判定。未检出值仍为空。原差异检验、同时区间与删一诊断保留。D 的可行范围仅针对当前样本，E 的区间包含抽样不确定性。各方法按各自的预设检验族作判断，不得从多个方法中挑有利者，或声称全部检验共享同一错误率控制。若任务要求跨模块联合校正，另行制定统一检验族并复算。

## 兼容与交付

合并输出中的 cross_checks 会将 B、D、E 可比的独立组均值差转为相同方向，核查实际行号、单位及点估计，保留各自区间定义。A 与 C 对同一变量对分析时，另外核对分母和分层方向。发现冲突应回查数据与计划，不能仅凭扩展结果覆盖主检验。

- 单版的顶层 extension 配方可直接使用，输出字段保持原样。多项用 extensions，按字母键放各单版 extension 的内容，每项一次。两个入口不能同时使用。没有附加分析时同时省略。依赖见 [RECIPE.md](RECIPE.md)，无需联网或安装其他服务。
- 多项结构用 extension.json 的 modules 取原结果。results 是模块目录。比如 `@json:run/extension.json#/modules/B/results` 绑定 B 的全部对比。保留 extension.zh.md 和 brief.zh.md、源表行键及程序，并按现场合同交付。verify.py 会重算各项并核对中文稿。需要不同语言或精度时另存可复算译稿。
- 逐项核查 ok、partial 和 blocked，后两者必须披露原因。检查 report.json 的整体状态。出现不可估项时仍交付可验证部分，遵循 [DELIVERY.md](DELIVERY.md) 的部分交付要求。修正设置后在新目录重跑。不要擅自删样本、改阈值或忽略受阻项。
