# Q10 科研数据清洗与处理

## 版本

R11 ABC2。该版本在 R10 final3 的基础上加入字典驱动的分阶段校准、语义化缺失与删失处理、复合键冲突裁决和可复跑的逐格审计。

## 功能

- 按数据字典和工单逐指标核对字段、单位、量纲、有效范围和来源。
- 区分真实零、未知、未测、低于检出限、无效和待核值，保留原值与处置理由。
- 处理跨表复合键，区分精确重复、授权复测和待裁决冲突。
- 输出清洗表、隔离表、逐格变化、规则、质量汇总、来源绑定和回退补丁。

## 用法

进入 `skill/` 后阅读 `SKILL.md`、`RECIPE.md` 和 `DELIVERY.md`。典型流程：

```sh
python -B desk.py plan card.json --source data.csv
python -B desk.py run card.json --root /input --work /app/work --out /app/output
python -B verify.py /app/work/revision/run --root /input --rerun
```

使用 `case.json`、`task.md`、数据字典和原始表建立工单；将实际输入、规则、输出合同和来源摘要绑定后再运行。

## 限制

- 只修复有明确字典、工单或来源依据支持的转录与表示问题，不推断总体统计，不静默插补。
- 未知单位、无授权转换、来源冲突和无法解释的异常会被标记或隔离。
- 回退补丁恢复读入后的逻辑值和原行序，不能重建原始工作簿的格式、公式、合并单元格或字节。
- 依赖 Python 3.10 或更高版本；Excel 读取为可选的 `openpyxl` 依赖。

作品目录：
<https://github.com/Tasachester/bohrium-tasa-skills/tree/0f8b576729246c6b82ea3248a6cee6c90b004045/q10_research_data_cleaning>
