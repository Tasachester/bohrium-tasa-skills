# 论文转录和跨表核对

多行表头要在 source 或每个 sources 条目里设置 `"header":1,"header_rows":2,"names":["id","value","unit"]`。header 从 1 开始，header_rows 为实际占用的行数，names 严格按原列给出唯一字段名。空白合并格保留，不推断归属。source.json 记录表头原矩阵，首条数据仍用真实行号。支持 CSV、TSV、TXT 和工作簿。

若字段脚注可由原表或字典证明，在对应 number 规则设置 `"footnotes":{"†":"表注一","²":"附注二"},"basis":"表注规则位置"`。仅剥离已声明的末尾符号，重复、未知和未获授权的上标不自动拼成测量值。精确别名和缺失标记优先，形如 2×10² 的指数仍由 scientific_print 处理。标记和原文见 footnotes.json。禁止把普通数字当作脚注。

同粒度数据按 sources 合并，每项声明 id、file，列名差异用 rename 映射到同一字典。先确认键、测量语义和转换依据。不同口径分开运行。对换算后等价的数值用 compare_numbers 指出对应列，无法确认的同键冲突默认隔离。

先在 provenance.json 查看各来源的 input、kept、excluded，并逐项核对 by_unit 中每个来源、单位、字段的数值去向。cross_source_groups 记录跨源同键及保留行。只比较已通过前置质量检查的键。provenance.csv 给出原文件、原始列名、行号、单位、因子、偏移和下游状态。value 只在 eligible 时有数值，原值始终保留。

入口见 [SKILL.md](SKILL.md)。按原始合同指定文件交付。后续维护需同时验证原件回读、字段映射和衍生表，不能覆盖原表。
