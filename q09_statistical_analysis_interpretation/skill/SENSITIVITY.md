# 复核均值差对单个观测的依赖

对独立样本 Welch 或 Student 均值差，以及按键对齐的成对均值差，可选逐一剔除诊断。仅当原问题涉及稳健性、对比区间或异常记录影响时启用。先按原研究设计确定分析单位、组序、单位和检验族。其他统计量不套用该算法。

## 最小复跑

复制示例配方到工作区，顶层加入 `"sensitivity": true`。下例是教学输入，S 和工作目录按 [SKILL.md](SKILL.md) 设置。

```sh
python -B -c "import sys,json,pathlib; d=json.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf8')); d['sensitivity']=True; pathlib.Path('diagnose.json').write_text(json.dumps(d),encoding='utf8')" "$S/example.json"
python -B "$S/run.py" diagnose.json --root "$S" --out diagnose
python -B "$S/verify.py" diagnose --root "$S"
```

查看 sensitivity.json 与 brief.zh.md。示例均值差为 2 V，删一后应在 1.5 至 2.5 V 之间。真实任务请用现场配方和数据，在交付映射中按需明确加入文件。

## 如何解读

- 独立组逐条去除一个有效观测，重新估计首组减次组。配对设计同时去掉同一配对键下两行。原始数据与主分析均不更改。以总和减去该项后除以新分母，只需线性次数计算。若样本极小，删去后仅剩单项仍可计算点估计，不能据此计算可靠方差。
- omissions 保存被省略行的定位、重算估计和相对完整估计的变化。low、high 是删一点估计的极值，不是置信区间。most_influential 记录绝对变化最大的首个位置，平局可查全部记录。符号翻转需回到原始值和采样设计复核，不构成删行授权。
- bonferroni_ci 另按主检验的标准误和自由度，使用 t 的上尾 α/(2m) 临界值。m 包括该族按计划展开的所有比较，即使某个端点无法估计也不缩减。对支持的双侧均值差提供保守的族区间，Welch 使用近似参考分布。这不替换 Holm、BH 或其他指定校正及原逐项区间。不能由两个区间重叠与否推断等效。

缺少分组依据、组内样本量不足、常量或单位冲突时先查看 tests.json。not_applicable 表示方法未覆盖或未能估计，不能当作效应为零。
