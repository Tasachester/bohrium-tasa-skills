# 按工单选择数值修订版

只有字典给出排序依据时才用 revision。下例是可直接保存为 recipe.json 的合成工单。物质含量按站点和指标定位。版号按数值升序，最高版胜出。同版只有在字典明确允许时才使用数值序号打破并列。若未授权，rank 只写 rev，最高并列会中止。id 是每条记录唯一的文本标识，保留前导零。可省略 id 退回物理行号。

~~~json
{
  "source":{"file":"source.csv"},
  "title":"批次修订核查",
  "purpose":"按字典修复转录，不做总体推断",
  "basis":"示例字典。毫克除以 1000 换算到克。允许零，未检出留空。",
  "key":["site","metric"],
  "revision":{"rank":["rev","seq"],"id":"rid","fields":["mass"],"basis":"示例工单第 2 条，版号最大，同版按序号最大"},
  "rules":{
    "site":{"type":"text","trim":true},
    "mass":{"type":"number","unit_column":"u","target_unit":"g","factors":{"g":"1","mg":"0.001"},
            "missing":{"ND":"not_detected"},"min":"0","max":"10","actions":{"unknown_unit":"quarantine"}}
  },
  "limits":["按原表逐格交付，缺失和越界数据不回填"]
}
~~~

~~~csv
rid,site,metric,rev,seq,mass,u
01,S1,A,9,1,250,mg
02,S1,A,10,2,0.25,g
03,S2,A,4,1,0,g
04,S2,A,5,1,ND,g
~~~

运行 `python -B "$S/run.py" recipe.json --root input --out run`，再运行 `python -B "$S/verify.py" run --root input --rerun`。示例有两个重复键，两个落选行，一个键受影响。S1 规范值相同。S2 入选 04，数值空，原来的零只在历史中保留。也可直接把配方放在 desk.py 工单的 recipe 内。

- rank 是按顺序比较的十进制原值列，须非空，优先级取最大。日期、文字优先级等请先按工单适配。revision 决定胜出行，优先于普通 duplicates/conflicts 策略。缺键隔离。有效键中先选胜者再决定能否保留。最新值越界可以隔离整行，不能退回旧值。若合同要求保留异常行且置空，按字典显式配置对应 actions 为 null。
- fields 指明需要比较的量值列。它们决定哪些字段影响结果，不要加入记录 ID、版本、单位或脚注列。同列多个指标的键须包含真实指标，按 metric.by_name 设量纲。核对 lineage.csv 每行的 action、winner_id、disposition、reasons。selected 表示版次胜出，实际可用性看 eligibility.csv。
- impact.json 的 alternatives 按落选行和字段各一项。previous 与 winner 是原行号，带 _id 的键为来源标识。affected_keys 跨字段去重，changed_rows 跨字段去重到落选行。状态改变、有效数值变化和删失原文差异单列，未检出不替换为零。删失阈值另见 limits.json，不能当观测值。unit_only 只表示有效数值换算等值，identical_reading 只表示读数和单位原文相同。
- 主键混用 SQL 文本和整数时先核对字典。输入 SQL NULL、空串都在 snapshot.csv 以空字段表示，必须配合 source.json 的 null_rows 复原。cells.csv 中显式空值为 source_null，空串为 blank。多来源使用分区前缀和行号定位。

## 按指定文件名交付

desk.py 工单的 files 可直接包含 `{"versions.csv":"lineage.csv","diff.json":"impact.json"}`，result 内用 `"@json:run/impact.json#/affected_keys"` 取值。若合同要求其他列名，可在 recipe 加入以下 exports，再在 files 选入 audit.csv。无需交付内部中间表时只保留在工作区。

~~~json
{"exports":{"audit.csv":{"from":"lineage","columns":{"rid":"id","winner":"winner_id","action":"action","raw":"raw:mass","unit":"raw:u","reason":"cell:mass:reason"}}}}
~~~

按合同交付 clean.csv 前再核实保留行与有效数值的分母。人工复核优先看最新行被排除、旧值有效而新版失效，以及单位改变且换算后仍有差异的记录。

## 最新快照与历史比较

字段须绑定 number 规则，有分指标规则时指标列必须进入主键。若版号列可能使用数值缺失码，请给它单独声明 missing 或 numeric_sentinels。原始排名须有效且未改变数值。仅允许非负整数字面量时在 revision 里加 `"unsigned":true`，不允许同键下任意版次重复时加 `"unique_rank":true`。多个 rank 字段按其组合判断。不能依据读数好坏选择旧行。

每个量值都有两个分母。用 impact.json 的 by_field 下相应字段查找。

- selected_qc 按胜出行和指标计数，无分组指标用空字符串作键。zero 是有效读数中数值为零的子集。这里报告逐格 QC，包含胜出但整行隔离的数据。下游计算只取 eligibility.csv 中 eligible 的值。
- transitions 将每条落选记录和胜者比较。same 和 changed 表示两者均有效时的等值和变值，lost 表示有效变无效，restored 表示恢复有效，unusable 表示两者均不可用。相同键有多个旧版时逐条计入。affected_keys 还计入缺失原因和删失标记变化，所以不能直接用 changed 替代。
- version_cells.csv 每个原行和字段各占一条。exports 的 from 可用 version_cells 或 selected_cells，后者只选 latest。导出时保留 field、id、winner_id、relation、value、target_unit、qc、disposition。多量值按字段分行，后续按需透视。

指定标签时给 revision 加 `"qc_map":{"ok":"usable","not_detected":"nd","blank":"missing","source_null":"missing","source_absent":"missing"}`。需覆盖出现的全部原因，保留 ok 映射并使其与其他值可区分，zero 保留给零值计数。无映射时直接使用原原因。JSON 原件中不存在的属性记为 source_absent。review_ids 保存最新待复核标识。工单 result 可混用结构化对象和标量文本，例如

~~~json
{"counts":"@json:run/impact.json#/by_field/mass/selected_qc","history":"@json:run/impact.json#/by_field/mass/transitions","note":"需查原件的记录为 {{ @json:run/impact.json#/by_field/mass/review_text }}。"}
~~~

示例中 mass 的 same 和 lost 各为 1，待核标识为 04。合成数据只演示接口。
