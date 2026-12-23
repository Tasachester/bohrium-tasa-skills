# 从实际数据生成可复查的均值报告

本扩展适用每条测量等权、按指标排除缺测、总体算术均值和有效率图。先读本案 task.md、case.json 和字典。若任务有分组推断、配对、多种图、特别的文件名、任意字段组合或不允许附加产物，按 [原流程](SKILL.md) 用 desk.py，或用 run.py 和 handoff.py 组合。请先确认适用性。停在部分结果时不要声称完成。

## 运行

Python 3.10 及以上。扩展的 CSV、嵌套 JSON、SQLite、SVG 与复核仅需标准库。其他入口的可选依赖见 [RECIPE.md](RECIPE.md)。在工作目录保存 UTF-8 的 plan.json，运行以下命令。工作目录与输出目录须互不嵌套且均为空。失败后查看 work/study/failure.json 及 run/progress.json。确认数据、查询及字典后换新目录重跑。

~~~sh
python -B /skills/weekly-skill/study.py /app/work/plan.json --root /input --work /app/work/study --out /app/output
~~~

以下是演示。若 data.csv 有 sample,eligible,x 三列，依次为 01,Y,4 和 02,Y,ND，字典规定 ND 表示缺测，可填写下列工单。示例的两条纳入测量有一条有效，合计和均值均为 4 N，可用率为 50%。请按真实输入另写字段，不能用示例代答。

~~~json
{
  "identifiers":["sample"],
  "metrics":{"x":"N"},
  "recipe":{
    "source":{"file":"data.csv"},
    "title":"测量载荷","purpose":"计算可用读数的均值。",
    "basis":"按字典筛选 Y，ND 缺测。","references":["dictionary.md"],
    "key":[],"rules":{"x":{"type":"number","missing":{"ND":"missing"}}},
    "filter_in":{"eligible":["Y"]},
    "describe":[{"fields":["x"],"units":{"x":"N"}}],
    "limits":["仅代表有读数的测量。"]
  }
}
~~~

原材料应包含 case.json、task.md、字典和数据。对于嵌套 JSON，source 可用 {"file":"data.json","pointer":"/payload/records"} 定位记录数组。使用唯一测量键，不把对象重复测量当成独立对象。仅用一个无分组 describe，列名和单位与 metrics 同序。字段别名控制在 16 字符内。负值处理、单位转换等均要按字典显式设置。空群体停止，单项无有效值则该项均值和合计为 null，状态为 partial。

默认交付 result.json、report.md、figure.svg、metrics.csv、clean.csv 和 run.log。输出保留 case_id、status、sources、changes、uncertainty、raw_n，main.included 为筛选纳入行数，main.metrics 逐项列 field、unit、n、missing、total 和 mean。raw_n 指查询返回或读取的测量行数。图按有效数除以纳入数，均值按合计除以有效数。结果字段有差异时，可在工单顶层 result 明确写出全部需要的字段，按 @json:values.json#/included 等引用所需值。自定义文字与键的科学含义需独立复核。仅当合同允许额外证据文件时设 deliver_evidence 为 true。默认将完整证据保留在工作目录，run/ 下有原值快照、清洗记录、计算规则、程序、版本和摘要。保留原输入、工单和程序后更换空目录可复跑。

## 行身份和分母

identifiers 要给出不随行序变化的完整测量键。按精确原文保留前导零，空键或重复键会停止。identities.json 在清洗前固定键、行和来源。disposition.csv 记录逐行决定及改变。lineage.json 的 stages 可逐步检索，metrics 下的 contributions 是每项均值的逐行贡献，键指向 identities，missing 列出缺测。样本标识可能敏感，按合同控制交付。

有 run_dir 的原生交接也核对 raw_n、included、n_included、selected_n、analysis_rows 等常见计数，包含嵌套对象和数字常量。若字段表示其他分层或子集，请按字典为其设置显式 result_bindings 或 x-source。自定义字段和布尔标志不按名称推断。

## 显式关系与查询回读

涉及连接时，recipe.source 应对实际 SQLite 执行只读投影，保留父表全部原列和 add 指定的明细列。先连接，筛选放在 filter_in。计划顶层 relation 示例为
~~~json
{"left":{"file":"lab.sqlite","table":"roster"},"right":{"file":"lab.sqlite","table":"measurements"},"on":{"site":"site","sid":"sid"},"add":{"rid":"rid","x":"x"},"child":["rid"],"basis":"dictionary.md","cardinality":"1:m","coverage":"both"}
~~~
父侧主键必须唯一。1:1 要求两侧主键唯一，1:m 要求每个父键内的 child 唯一。两侧须全覆盖。支持分别指定 CSV 或有序的只读 SQLite 投影，与实际提取按所有列和重复次数核对。优先指定有原始主键的稳定顺序。join.json 和 join-rows.csv 记录投影、父子位置、连接数、未匹配键和重复键。align9.py 复用表清点、字段校验和独立 SQL 核查。若连接倍增先核实测量粒度，禁止靠 DISTINCT 消除冲突。缺字段检查真实表结构和字典。更正后重新执行整条命令。未给 relation 时此项检查不运行。

## 审定快照与复算

程序先核对原有分析与 SQL 交叉检查，再将输入、清洗表、筛选、版本和结果固定在 snapshot.json。独立的 recount.py 重新从清洗表筛选，用十进制复算，核对默认结果、表、报告与 SVG 几何。交付后可再运行
~~~sh
python -I -B /skills/weekly-skill/recount.py --root /input --work /app/work/study --out /app/output
~~~
查看工作目录的 recount.json。标题、单位、图表或来源漂移需重做，不能仅更新摘要。该检查依赖本地可信工作目录，对自定义 result 只保证文件和合同检查。不会替代字典审阅或对原始 SQL 设计的独立审查。
