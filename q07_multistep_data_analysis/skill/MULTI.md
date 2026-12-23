# 从原表到审计记录

Python 3.10+。以下均为示例，按实际数据字典替换。命令为 PYTHONPATH=/skills/weekly-skill python -B my_task.py。可在自己的工作区把以下代码另存 my_task.py 运行。原始标识保持文本，不擅自改大小写、填零、去空格或把缺失当零。records.table 返回的 _row 为原行或查询序号，SQL 还需保留真实主键。数据库只读，给结果列唯一名称。以 source 的 null_rows 区分 NULL 与空串。

~~~python
import decisions as d
rows=[dict(id='01',sample='A',v='1.2',u='g',revision='2'),
      dict(id='02',sample='A',v='1200',u='mg',revision='1')]
uid=lambda r:r['id']
selected,events,absent=d.select(rows,uid=uid,key=lambda r:r['sample'],
    rank=lambda r:int(r['revision']),expected=['A','B'])
def read(r):
    return d.measure(r['v'],r['u'],factors={'mg':'0.001','g':'1'},missing={'ND':'missing'},lo=0)
print(events,absent,read(selected['A']))
~~~

示例中 01 入选，02 仅保留在审计记录，B 缺项。expected 是唯一合法键的完整列表，复合键用元组。未提供时无法判断登记范围。complete=True 要求所有键有记录。rank 显式返回可比较值或元组，按字典给定先后次序比较，最大者优先。并列时需依据规则增加次序，不可用行序猜测。没有授权去重时省略 rank，重复即停止。键列和记录 ID 必须非空且类型统一。measure 按明确缺失词元、单位、数值、范围顺序判定，非法值返回原因和 None，数值用 Decimal，默认闭区间，整数约束加 integer=True。不同优先级、加性单位换算和插补请另写明确规则。

回读 CSV 生成的字典列表 audit 后用 d.reconcile(rows,audit,uid=uid,decision=lambda r:r['action'],allowed={'selected','superseded','orphan'},original=[('v','raw_value'),('u','raw_unit')]) 比较主键集合、原文和去向。再独立核对优先级是否选对、数值及单位是否正确。不能仅凭守恒认定处理无误。
## 重复测量和组间差

~~~python
obs=[dict(i=i,s=s,t=t,x=x) for i,(s,t,x) in enumerate([
 ('A',0,2),('A',1,5),('B',0,3),('B',1,4),('C',0,8)])]
pairs,log=d.paired(obs,uid=lambda r:r['i'],key=lambda r:r['s'],
 visit=lambda r:r['t'],value=lambda r:r['x'],levels=(0,1),replicates='error')
print(d.describe([p['change'] for p in pairs]),log)
~~~

示例中两对变化为 3、1，均值 2。C 只有首个时点，保留为 unpaired。处理前须先统一单位和有效范围。replicates='mean' 只在允许同对象、同访视内取均值时使用。标准差为样本标准差，单例返回 None。配对后用 d.sensitivity(pairs,uid=lambda p:p['key'],group=lambda p:groups[p['key']],value=lambda p:p['change'],contrast=('甲','乙')) 查看逐个删除的差值范围及原对象键。groups 须另据名册定义。每组不足两个独立对象时标记不可估计。只用于描述性影响诊断。
