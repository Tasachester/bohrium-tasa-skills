# 从原表到审计记录

Python 3.10+，仅标准库。在工作目录把下方两个代码块依次存入 my_task.py，运行 `PYTHONPATH=/skills/weekly-skill python -B my_task.py`。示例使用合成记录，实际操作按数据字典替换。保留原始标识、前导零和空格，缺失不能记为零。

~~~python
import decisions as d
import csv, tempfile
from pathlib import Path
from records import save
rows=[dict(id='01',sample='A',v='1.2',u='g',revision='2'),
      dict(id='02',sample='A',v='1200',u='mg',revision='1')]
uid=lambda r:r['id']
selected,events,absent=d.select(rows,uid=uid,key=lambda r:r['sample'],
    rank=lambda r:int(r['revision']),expected=['A','B'])
def read(r):
    return d.measure(r['v'],r['u'],factors={'mg':'0.001','g':'1'},missing={'ND':'missing'},lo=0)
print(events,absent,read(selected['A']))

# 实际使用时从本次交付的审计表回读，独立按原始记录重算 events。
sample_audit=[dict(id='02',action='superseded',winner='01',raw_value='1200',raw_unit='mg'),
              dict(id='01',action='selected',winner='01',raw_value='1.2',raw_unit='g')]
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/'audit.csv'
    save(path,sample_audit)
    with path.open(encoding='utf-8',newline='') as f:
        audit=list(csv.DictReader(f,strict=True))
counts=d.reconcile(rows,audit,uid=uid,decision=lambda r:r['action'],
    allowed={'selected','superseded','orphan'},original=[('v','raw_value'),('u','raw_unit')],
    events=events,winner=lambda r:r['winner'] or None)
print(counts)
~~~

示例中 01 入选，02 被替代，各一行，B 缺项。`expected` 接收不重复的完整合法键列表，缺省时无法判断登记范围。`complete=True` 要求名册内所有键有记录。记录 ID 必须唯一。ID 和键分别使用非空文本、整数或非空元组，各自结构和对应分量类型须一致，例如允许统一的 (文本, 整数)。名册与数据也须匹配。不同类型先核对字典，不强制转为同一种文字。

`rank` 按字典返回顺序一致的单值或元组，按最大者优先。最高优先级并列时需增加有依据的次序，不可用行序猜测。省略 rank 时拒绝名册范围内的重复键。`measure` 依次判定精确缺失词元、单位、数值、范围。非法读数返回原因和 None。十进制因子、界限建议给原始字符串。乘法按有效位数设置局部精度，无法精确表示时停止。默认闭区间，整数约束加 `integer=True`。不同判定顺序或带偏移的换算须另写规则。汇总表不得插补或推断个体统计量。

`events` 来自原始材料与权威规则，勿由待审表反推。传入后按 ID 逐行核对 status，再用可选的 `winner` 读取胜出 ID，孤立行返回 None。省略 winner 不核对胜者。省略 events 只能核对 ID 集合、映射的原文和标签合法性并计数，无法发现两行互换合法去向。另须核实优先级、规范值及单位。

## 导入与空值复原

使用 `rows,source=records.table(root,dict(file='raw.sqlite',sql='SELECT id,sample,v FROM raw ORDER BY id',key_columns=['id','sample']))`。SQL 只读，结果列名须唯一，使用真实主键和确定顺序。`_row` 是行号或查询序号。返回行均为文本，`key_columns` 按改名后的列检查原始类型。手写多表脚本应对每张表声明 ID 和键列，并在连接前按分量比对各表 `source['column_types']`，同名分区可用 `records.require_key_types(source,fields)`。文本快照本身无法区分数据库中的整数 1 与文本 '1'。

把 source 与快照一起保存。`source['null_rows']` 以字符串行号为键，值为该行所有显式 SQL NULL 或 JSON null 的列名，例如 `{"2":["v"]}`。多来源使用 `nulls=records.null_map(source)` 展开带前缀的行号。单表同样适用。读取时用 `None if 'v' in nulls.get(r['_row'],()) else r['v']`，空串和文本零保持原样。先按字典处理空值再调用 measure。JSON 缺省字段另见 absent_rows，Excel 空单元格见 blank_rows。直接调用 `records.reconcile(root,check,rows,source=source)` 比较镜像时须传来源才能识别源表中的空值。

## 比较候选版本

~~~python
print(d.impact(rows,uid=uid,events=events,classify=lambda r:(*read(r),'g')))
~~~

示例结果的 repeated_keys 为 1，affected_keys 为 0。两版单位不同但规范值相同。classify 要按同一字典返回状态、规范值及目标单位，返回的 alternatives 逐行记录每个落选版本与胜出记录的差异。只统计至少一版存在规范差异的键，缺项与失联项另列。原始读数仍应逐行保留，不能把规范值相同解释为原始记录完全一致。
