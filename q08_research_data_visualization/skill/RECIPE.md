# 从现场数据到可回放产物

在 [交付流程](DELIVERY.md) 的工作目录执行。Python 3.10+，CSV、TSV、JSON、SQLite 和清洗校验只用标准库。旧式 .xls 用 xlrd，.xlsx 用 openpyxl，制图需 NumPy、Matplotlib、Pillow，推断和 t 区间需 SciPy。直接使用环境现有库。自测环境 Python 3.12.16、NumPy 2.3.5、SciPy 1.17.0、Matplotlib 3.10.8、Pillow 13.0.0、PyMuPDF 1.26.6、xlrd 2.0.1、openpyxl 3.1.5。缺包时优先使用现场等价实现并复核，否则明确受阻步骤。自编脚本使用相对路径。每次运行的真实版本在 versions.json。配置为 UTF-8 JSON，不写凭证。

## 最小调用与期望输出

```sh
python -B "$S/run.py" "$S/example.json" --root "$S" --out /app/work/demo
python -B "$S/verify.py" /app/work/demo --example
```

仅演示接口。example.csv 是自制教学表。sample 是样品键，arm 是组别，reading 是记录数值，unit 为 V 或 mV，time 为日期。定义 1000 mV 等于 1 V，ND 表示未检出，不能当零。按约定去除编号外侧空白，单位转换后全部内容相同才认定重复上传并保留首条。示意输出为 14 行输入、13 行保留、1 行进入排除表、1 个未检出。演示检查还会比较同一张表仅换算单位与再按键核对时的非空计数。不要把演示数据、演示口径和输出带入正式任务。

## 实际调用

1. 从原始数据字典、任务和工单创建 /app/work/recipe.json。以 example.json 为语法样例，彻底替换数据路径、字段、分组、规则和目的。先列必交文件，遇到额外需求在工作区扩展脚本并随结果提供。title、purpose、basis 写明主题、问题和具体依据页/表/行。references 填相对于 /input 的实际依据路径数组，保留摘要。limits 记录实际限制。
2. `source` 必含 file。CSV 默认为 UTF-8（含 BOM）、逗号、第一行表头，TSV 默认制表符。可指定 encoding、delimiter、从 1 开始的 header，或为无表头文件给 names。坏行或乱码先核对字节和分隔符，不能跳行或忽略解码错误。JSON 用 pointer 指向记录数组，JSONL 每行一个对象。xls 和 xlsx 明确指定 sheet（包括看似只有一个非空工作表的工作簿），读取缓存值，另查日期格式、公式与前导零。rename 为原列名到规范名的字典。_row 是原文记录终止行、表格行、JSON 顺序或查询结果序号，跨表引用还需保留原键。
3. SQLite 只读。先看 inventory.json 中真实的表、字段、声明类型和主键，再看空值、typeof、distinct、单位及前几行。指定 table 或明确 sql 和 params。查询需显式列名、排序和唯一键，不靠无序行号配对。queries 数组每项含 file、sql、可选 params 和 purpose。返回 query_1.csv 等与 queries.json。分组时同时算 COUNT(*) 与 COUNT(指标)，先验证粒度再 JOIN，检查未匹配、重复键和行数膨胀。多表可用有出处的只读连接查询。跨文件先单独落表，保留来源、映射和两侧未匹配清单，禁止自动内连接丢行。不同源表若是镜像，只选一个权威来源，不能追加为更多样本。可选 check 示例
```json
{"file":"records.sqlite","sql":"SELECT id, reading FROM records ORDER BY id","compare":["id","reading"],"numeric":["reading"]}
```
check 对比两端字段的含重复次数多重集。仅确认为同意义数值才转 Decimal，未声明字段保留原字符串。差异先查 reconcile.json。禁止为使结果通过删除差异，只有明确允许来源不同时才用 differences_allowed 并报告差异。
4. rules 的键是规范列名。默认不改未声明字段。type 可为 text、number、date。trim、nfkc、casefold、map 仅据字典启用，变更留痕。missing 映射标记到真实原因，空白单列。数值用 Decimal，按约定才启用 minus、decimal_comma、strip_suffix、scale、offset。日期给 format，核对时区。min 与 max 是目标单位的含端点范围。unit_column、factors 和 target_unit 必须同时使用，先换算再判断。actions 对 range、unknown_unit、invalid_number、censored、invalid_date、unknown_category 等明确配置 flag、retain、null 或 quarantine。flag 仅标记，不代表可参与运算。分析前必须解决所有未决标记或隔离。保留原始异常，不能用自动插补代替确认。
5. key 是真实复合键字段数组。compare_fields 指定用于判断内容一致的非技术字段，compare_numbers 只列数值字段。duplicates 默认 flag，conflicts 默认 quarantine。可选 first、last、quarantine、flag，要有明确理由与稳定行序。重复测量不等于重复上传。没有真实键不自动删除。空键或不明确映射须检查隔离表。
6. 在新目录执行并复核

```sh
python -B "$S/run.py" recipe.json --root /input --out run
python -B "$S/verify.py" run
```

读 progress.json 的最后阶段。失败保留中间文件，依据原始材料修复后换 run2 重试。成功仅代表计算完成，不能替代案例验收。用 snapshot.csv、clean.csv、excluded.csv、changes.csv、quality.json 复核行数守恒和逐格变更。表格重建失败先核对源键与变更顺序。report.json 提供结构化结果，report.md 按同一批数字生成。hashes.json 记录产物摘要，重跑比较关键数值和映射，运行耗时无需相等。原输入、recipe.json 和本批 .py 即可重跑。严格按题面确定交付范围。默认报告为计算底稿，应结合案例实际问题和要求的语言补写解释。代码、原表、字典、图稿均要有可追溯出处。不要把仅含演示输出的文件当成正式答案。

## 交付前

CSV 仅在核实物理空行没有科学记录后设置 source.skip_blank_lines 为 true。被跳过的行号保留在 source.json，含空字段的非空记录仍需按规则处理。对照 quality.json 中的 field_audit、disposition 与 unresolved。range 的目标值先换算到申报单位。非空 flag 需在分析前审定，对有依据保留的真实高值按工单改为 retain 并记述理由。未知量纲不混算。数值别名先按单位列规则映射，再按目标单位换算。

如需派生字段、联表、转换报告或修正图中文字，在工作区编写可复算步骤，校验数值后使用 [交付流程](DELIVERY.md) 显式绑定。示意值 `@json:run/report.json#/quality/output` 将引用实际清洗行数。最后在独立目录回读，核对结果、依据、代码、解释、错误状态和不确定性是否覆盖每个字段。

## 环境和迁移

自有环境可用 PyPI 准备依赖：`python -m pip install numpy matplotlib Pillow scipy PyMuPDF xlrd openpyxl`。运行时无需网络。制图的核心依赖为 NumPy、Matplotlib、Pillow；推断、t 区间和 Spearman 矩阵需要 SciPy，PDF 的真实页面检查需要 PyMuPDF，表格读取按格式选 Excel 依赖。缺 PyMuPDF 会产生明确的复核限制而非宣称已渲染。旧 .xls 是按单元格缓存值读取，不复算公式；日期序列号、前导零及自定义格式请查字典，不凭展示字符串猜测含义。模板代码、配方和结果使用 UTF-8，不附实际平台输入。必须先读数据字典，不把旧案例配置当作现场默认值。

每次升级导出库都要用自制 example.json 复跑 run.py 与 verify.py --example。改变字段、单位、配色或图件编号时重新运行，不手改图例、图注或账本。若更换软件版本后检查数字或字体细节变化，分别保存原版和新版，不覆盖原证据。

## 分组筛选

filter_in 使用清洗后的字符串做全值匹配，例如 `{"filter_in":{"arm":["AA","B"]}}` 保留 AA 和 B，排除 A。值必须是非空数组，组号也按源表格式写成字符串。没有筛选则省略。出图前后分别从清洗表核对入组记录，避免将短标签混入长标签。
