# 从来源到结果：四条边界

1. **样本口径**。先核对来源、数据字典、版本及 SQL 每一行代表什么。没有真实键时不因数值相同去重。有真实键且确认是重复上传，可给 `duplicates:"first"` 和依据；无法确定时默认 flag 会阻止分析。不得用空 compare_fields 将所有同键记录判成相同。筛选用 `"filter_in":{"species":["A"]}`；字符串不是候选列表。population.json 列出未入组的源行和失败字段。melt 的列名必须唯一，记录号后缀保留时点；长格式行数不是受试对象数。
2. **估计对象**。总体相关不带 group。组内 Pearson、Spearman 或 slope 各层各写一项，例如 `{"method":"pearson","x":"x","y":"y","unit":"V","group":"arm","stratum":"A","subject":"id","design":"每个独立设备一对值","rationale":"层内线性关联","family":"within"}`。如存在重复对象、配方或批次聚类，先确认设计；不能删掉 subject 假装独立。相关不能当作因果。身份、类别和单位由字典判定，程序不猜。重复测量模型、非线性拟合、模型验证没有默认实现，按工作单另写可复核代码。
3. **复算与出图**。crosscheck.json 独立用内存 SQLite 聚合分析人群的总数、有效数、均值、极值，不等同于对源数据库的实际查询。需要源 SQL 时以 queries 列出只读语句、参数、目的和可选 expected_rows。查询失败读 query-failure.json、progress.json；零行默认要求人工确认。镜像比较保留多重集差和代表行，不能据此唯一识别哪个重复个体应删。SQL NULL 与空串导出均为空白，null_rows 记录原始位置；若任务须区分，查询时显式投影空值分类。SQLite 要求静态完整快照；存在 WAL 时不直接复用，先取得一致版本。
4. **交付边界**。运行目录只放程序产物。verify.py 默认检查本地结果与结构化报告、正文模板、分组分母、逐行筛选、四分位数、标准差、常用检验和误差条；`--root` 还会复读实际表和指定只读 SQL。MD 数字从同一报告生成，模板比对不能替代科研解释。对照报告中的 JSON Pointer 看源行、限制和假设。置信区间、分布形态、分层是否合理、图形及科学判断仍须另查。若需论述或翻译，请生成另一份有出处的解释文件，不要直接改运行目录。handoff.py 自动复算其识别到的运行目录，不会自动证实目录之外的独立分析；以原验收表逐项核对。

## 完整命令

默认 `S=/skills/weekly-skill`，工作目录 /app/work。写配方和 ship.json 时只使用当前案例的真实字段。交付例见 DELIVERY.md。建议在开始时将任务书、字段字典等可用依据加入 references。

```sh
python -B "$S/handoff.py" scan --root /input --work /app/work
python -B "$S/run.py" recipe.json --root /input --out run
python -B "$S/verify.py" run --root /input
python -B "$S/handoff.py" finish ship.json --root /input --work /app/work --out /app/output
```

出现失败时先看 progress.json。仅当已生成 checkpoint.json 且只改了 charts、title 或 limits 时，在**新目录**尝试下列流程：

```sh
python -B "$S/run.py" corrected.json --root /input --out rerun --resume-from run
python -B "$S/verify.py" rerun --root /input
```

验证输入、上游配方、软件版本、程序及冻结文件摘要。成功时 resume.json 列出复用范围；改了数据、口径、列名、查询、筛选或检验必须全量重跑。不要用未核实的他人检查点。确认修正结果后更新 ship.json 所有引用到新目录，勿混合旧图。若输入缺失、证据不确定或执行失败，分别记录问题、影响范围和可复核部分。若要交付部分成果，另建目录导出核实过的子集，按真实状态填原合同，不能把未完运行冒充完整运行。
