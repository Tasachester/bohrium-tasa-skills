# 规则协议与最小调用 · v2

Python 3.10+。CSV、TSV、JSON、JSONL、SQLite 和核验只用标准库。Excel 读取可选 openpyxl 3.1（仅在允许的环境安装）；缺少时说明限制。按相对路径运行，无外部服务或随机过程。每次运行使用**独立空目录，不能在输入目录内**。不在技能安装目录写文件。

## 接口自测，非正式结果

在自备目录运行以下命令，令 S 为解压后的技能目录绝对路径。

```sh
python -B "$S/run.py" "$S/example.json" --root "$S" --out demo
python -B "$S/verify.py" demo --root "$S" --example --rerun
python -B "$S/run.py" "$S/long.json" --root "$S" --out long-demo
python -B "$S/verify.py" long-demo --root "$S" --rerun
```

第一组为自编电压表：14 行输入，13 行保留，1 行重复排除，ND 不是零。第二组为自编汇总表和逐指标目录，20 行输入，11 行保留，9 行排除；首行全角 １２０ milligram 映射为 0.120 g；另见 [METRICS.md](METRICS.md)。不要把这些材料带入实际结果。

## 实际配方

有明确数值版次时另见[修订工单](VERSIONS.md)。revision 优先于普通的重复和冲突策略，使用 fields 比较统一量纲的有效数值和不可用原因。有效主键在整行排除前定版。明确缺失的版次、最高优先级并列或量值缺少数值规则均中止。

对排版造成的转录问题，只在工单明确授权时使用数值规则 `"scientific_print":true` 和 `"decimal_spaces":true`，并为该字段写 `basis`。前者在 NFKC 前识别 `1.25×10⁻³` 或 `1.25×10^-3`，后者移除紧邻小数点或逗号且两侧是数字的空白。小数逗号仍需显式声明 decimal_comma。独立上标、下标数字不能直接经 NFKC 并入测量值。若确认为脚注，按工单在 map 中列出精确原词元及对应读数。保留原文与规范词元，verify 带 --root 会从原表复读快照并独立比较转换前数值。

以 `long.json` 或 `example.json` 为接口示例，不是默认规则。必须重写 `title`、`purpose`、`basis`（定位到工单条目/字典行、表号、分层和处理理由）、`source`、`rules`。在 `references` 填实际字典、论文或工作单相对于输入根的路径；`limits` 列出对下游统计、作图、解释的限制。原始文件 SHA-256 和运行版本另存。默认不做插补、统计推断或作图。

- **导入。** `source.file` 是输入根内的相对路径。CSV 默认 UTF-8（可带 BOM）、逗号；TSV 默认制表符。按实情配置 `encoding`、`delimiter`、从 1 起的 `header` 或无表头文件的 `names`。只在有依据时启用 `skip_blank_lines`，记录被跳过的物理空行。列数异常、错误解码、空表、重复或保留字段名会中止；先修适配器再跑，不能跳过脏行。JSON 用 `pointer` 指向扁平记录数组，数字按原文读取；JSONL 每行一对象。Excel 需选 `sheet`；公式默认阻断，仅在核准缓存值后使用 `accept_cached_formulas`。合并表头、显示格式和数值型前导零须对照原件另行适配。源文件原字节以输入为准，snapshot 是按列映射后的原值，不替代原件。
- **多来源。** `rename` 将原列名映射到统一列名。相同粒度、同字段、应纵向合并的分区可用 `sources:[{"id":"A","file":"a.csv"},{"id":"B","file":"b.tsv","rename":{"sample_id":"id"}}]` 替代 `source`；`_row` 为来源 ID 和原行号，如 A:2。单源 CSV 指记录终止行，工作表指表行，JSON/查询按记录顺序计数。真实键不能依赖 `_row`。同份资料的镜像切勿纵向叠加。
- **字段。** `rules` 的键用规范列名，类型 `type` 为 text、number 或 date。非空文本默认原样保留；按需依次做 `nfkc`、`trim`、`casefold`、`map`（精确别名），`allowed` 校验类别。不能把区分大小写的单位盲目小写化。日期指定 `format`，如 `%Y-%m-%dT%H:%M%z`，保留时区；拒绝无效日期。必要时保留单独源行、表号和列号作引用。保留字段名 `_row`、`@key`、`@rule` 不用作输入字段。
- **缺失与异常。** 空字符串或纯空白标为 blank；`missing` 映射词元到原因，例如 `{"ND":"not_detected","-999":"sentinel"}`。默认精确匹配；若工单认定 -999.0 同义才加 `numeric_sentinels`。不等号开头的值标 censored 并留原阈值。默认缺失、删失置空，不删除记录；无效数字、未知单位/指标、乱码、日期错误、非整数计数、范围违规默认隔离。按工单用 `actions` 覆盖 reason，如 `{"range":"retain","invalid_number":"null","unknown_unit":"flag"}`。retain 只用于有依据保留的真实极值等，不允许把无效值标作有效。flag 表示待复核，不能参与运算；null 将值置空；quarantine 保留整行原件到排除表。未知指标、缺失/无效键强制隔离。输出空白率不是输入缺失率。
- **数字。** Decimal 解析科学计数，拒绝不安全的精度损失。仅据工单启用 `minus`（Unicode 负号）、`decimal_comma`、`thousands`（严格三位分组）、`strip_suffix`（明确后缀）、`integer`、`scale`、`offset`、`min`、`max`。不擅自识别百分比、千分位、小数逗号或附带单位。单位见 [METRICS.md](METRICS.md)。有效位以原始词元和精确换算记录为准，若要求固定显示位数需另外输出展示层，不回写计算值。
- **键。** `key` 数组须是真实复合键，没有确认的键就不删。QC 通过后，按 `compare_fields`（默认所有非技术列）、`compare_numbers`（只有明示列按数值等价）判内容；空值保留原因、删失保留阈值。排除技术流水号时不能排除条件、单位与统计量类型。等值组 `duplicates` 默认 flag，异值组 `conflicts` 默认 quarantine；可选 first、last、flag、quarantine、prefer。使用前二者须有明确稳定顺序。prefer 还需 `priority:{"field":"source_kind","order":["verified","copy"]}`；最高优先级并列或无命中则整组隔离，绝不取均值。
- **数据库。** SQLite 只读；从 inventory.json 确认真实表、主键与类型后给 `table` 或有明确字段、排序与稳定键的 `sql` 和 `params`。可用 `check:{"file":"copy.sqlite","sql":"SELECT id,v FROM t ORDER BY id","compare":["id","v"],"numeric":["v"]}` 比对原始行多重集，默认差异中止；工单允许才设 `differences_allowed`，需解释差异。可追加 `queries` 数组，每项含来源配置和 `purpose`，查看 queries.json。对齐前后核对粒度、空值、重复、未匹配和行数膨胀，查询失败不得写成零结果。
- **失败。** progress.json 记录阶段、实际耗时与错误。全部隔离返回码 2，保留空输出表、完整隔离、日志与 `partial_no_retained_rows`，不可当作成功。空表、冲突目录或输入失败返回非零，不自动替换数据或改原件。无写权限时改用有权限的独立工作路径。普通运行成功也只表示 computed_pending_case_review。

<a id="review11"></a>
## 按字典复核指定长表

下例仅说明格式，不对应平台材料。在 recipe 内设置 "review11": {"dictionary":"dictionary.json","features":"ABC"}，并把 dictionary.json 放入 references。功能字母可以只选本版可用的一个。沿用原工单的 title、purpose、basis、references、source 或 sources、rules 与 metric。只支持同粒度分表、一个指标名列和一个测量值列。多值列、散布量、版本优先级、有歧义的复测或非线性换算需另依字典处理，不直接套用。旧入口不设 review11 时不读取扩展。不得改源文件或凭空指定规则。

按原材料给出下面的 JSON 字典字段。示例字段名可映射，来源及摘要必须取自实际材料。sources 数组与配方来源对象逐项一致，单表时也放一个对象。metric 的 field、value 对应 metric_column、value。source_sha256 以文件相对路径为键，值为原始字节的 SHA-256，可用 hashlib.sha256(path.read_bytes()).hexdigest()。读取前固定，拒绝再次导入已改写的清洗表。只对真实原件核准摘要。

若原字典是说明文档、CSV 或其他结构，保持 /input 只读。把 review11.dictionary 设为原件相对路径，references 引用该原件。把经核对的下述字典对象放在工单中 review11.transcription，增加 locator 字段定位到页、段或表行。同时把原字典字节的 SHA-256 放入 review11.authority_sha256。复查须回对原文，摘要只能识别材料变动，不能证明转录内容正确。

~~~json
{"sources":[{"file":"table.csv"}],"metric_column":"item","value":"result","unit_column":"u"}
~~~


### A 量纲和分步校准

补入 source_sha256 和 metrics。不要同时写 metric.by_name、旧 catalog 或数值规则内的倍率。每一单位先乘 factor 加 offset，再在目标单位按 steps 顺序逐次乘 scale 加 offset，最后应用 limits 闭区间。目标单位的单位转换本身必须恒等。每一步必须写明依据，比例须为正。仅接受整数或十进制字符串，拒绝隐式浮点近似。示例片段如下。

~~~json
{"metrics":{"mass":{"dimension":"mass","target":"g","units":{"g":{"dimension":"mass","factor":"1","offset":"0"},"mg":{"dimension":"mass","factor":"0.001","offset":"0"}},"steps":[{"id":"drift","scale":"1.01","offset":"0","basis":"表下注 2"}],"limits":["0","10"]}}}
~~~

evidence11.json 的 A 给出逐步路径和阈值方向。limits.json 单列删失界限。只由字典核对量纲与单位合法性，不能证明原字典给出的物理常数正确。未提供数字的检出标记没有可算的阈值。不得将阈值写入测量值列。

### B 语义和异常处理

在字典加入如下形式的公用词元表。不得重叠或包括零和带数字的界限。不要同时配置 missing、map、numeric_sentinels 或分指标覆盖动作。须声明各指标的上下界。超界默认隔离，明确授权保留待核时在测量字段 actions 中设 range 为 flag，统计只使用 eligibility.csv 中 eligible 的值。

~~~json
{"semantics":{"unknown":["?"],"not_measured":["NM"],"below_limit":["BLQ"],"basis":"码表第 2 行"}}
~~~

evidence11.json 的 B 按格区分录入缺失、空白、未测、区间删失、原值真零和换算后才为零。前者看 raw_zero，输出是否为零查看 output_zero，真实原值零可能被校准为非零。分母同时保留隔离行，报告中 input 与 eligible、excluded、review、unavailable 核对，output_zeros 是可用值子集。空值从不替换为均值或零。

### C 跨表复测与冲突

按下列形式填复合键与复测依据。metadata 仅列出可忽略的来源标签。键须包含指标，复测号保留前导零。配方不要再声明去重策略和键，复测列不得自动改写。先做逐行质控，同一复测号对比除 metadata 外的全部字段。规范化后数值相同仍保留来源差异。删失表述不一致时保守隔离。适用于字典明确要求等值时按分表及行顺序留首行、冲突全隔离的情形。

~~~json
{"key":["site","item"],"replicate":{"field":"repeat","allowed":["01","02"],"metadata":["source_id"],"basis":"附表复测说明"}}
~~~

evidence11.json 的 C.groups 区分原始载荷精确重复、规范等值、冲突待裁决、不同授权复测。复测统计在各号内部去重后进行。C.fields 的 before 为原值，normalized 是本行处理值，after 是胜出行字段值，无胜出行时为 null。selected_source 定位胜出来源，所有淘汰行仍在 excluded.csv。不得把重复来源元数据或冲突行当作补值来源。

### 回退和失败

输入物理表不覆盖。undo.json 记录行序和差异，结合 clean.csv 与 excluded.csv 还原读入后文本字段。原编码、二进制表示、工作表样式和公式必须查原件。证据矛盾、字典缺项或材料不适配时停止，保留 progress.json 并披露缺项。不要把运行底稿或示例作为正式结果。扩展只需标准库，仍保留原有可选依赖。
