"""Case-deletion diagnostics for prespecified differences, without changing decisions."""
from collections import Counter
from math import fsum,isclose,isfinite
import csv
from handoff import read,dump,need
from brief import label,num
def effect_stability(t,rows,m):
    from scipy.stats import t as student
    ids=t['rows']
    vectors=[[float(rows[k][t['outcome']]) for k in group] for group in ids]
    n1,n2=map(len,vectors)
    a,b=map(fsum,vectors)
    full=a/n1-b/n2
    need(isclose(full,t['effect'],abs_tol=1e-10,rel_tol=1e-9),'source effect changed')
    shifts=[]
    def add(keys,estimate):
        shifts.append(dict(rows=keys,effect=estimate,delta=estimate-full))
    if t['method']=='paired':
        need(n1==n2,'pair mismatch')
        diff=[x-y for x,y in zip(*vectors)]
        total=fsum(diff)
        for i,d in enumerate(diff):
            add([ids[0][i],ids[1][i]],(total-d)/(n1-1))
    else:
        for key,x in zip(ids[0],vectors[0]):add([key],(a-x)/(n1-1)-b/n2)
        for key,y in zip(ids[1],vectors[1]):add([key],a/n1-(b-y)/(n2-1))
    vals=[v['effect'] for v in shifts]
    margin=float(student.isf(t['alpha']/(2*m),t['df']))*t['se']
    need(isfinite(margin),'unstable family interval')
    return dict(method=t['method'],family=t['family'],levels=t['levels'],family_size=m,
                effect=full,unit=t['effect_unit'],low=min(vals),high=max(vals),
                omissions=shifts,most_influential=max(shifts,key=lambda a:abs(a['delta']))['rows'],
                opposite_signs=any(v*full<0 for v in vals),
                bonferroni_ci=[t['effect']-margin,t['effect']+margin],
                family_alpha=t['alpha'],pointwise_alpha=t['alpha']/m)
def extension(folder,verify):
    flag=read(folder/'recipe.json').get('sensitivity',False)
    need(type(flag) is bool,'sensitivity requires true/false')
    if not flag:return ''
    tests=read(folder/'tests.json')
    need(tests,'sensitivity requires tests')
    with (folder/'cohort.csv').open(encoding='utf8',newline='') as f:rows={r['_row']:r for r in csv.DictReader(f)}
    sizes=Counter(t['family'] for t in tests)
    data=[]
    lines=['','## 均值差的逐一剔除诊断','','仅复算剔除后的点估计，配对设计每次同时去掉一对。保留原始主分析，不据此删除观测或改变检验方法。下列 Bonferroni 区间按计划检验族的完整大小计算，使用原 t 参考分布，与主分析逐项区间、校正 p 分开解读。']
    for i,t in enumerate(tests):
        lines+=['',f"### {i+1}. {label(t['outcome'])}（{label(t['method'])}）",'']
        if t.get('status')=='not_estimable' or t['method'] not in ('welch','student','paired'):
            data.append(dict(status='not_applicable',test=i))
            lines+=['此项未能估计或不是支持的均值差，不作删一诊断。']
            continue
        z=effect_stability(t,rows,sizes[t['family']])
        z.update(status='computed',test=i)
        data.append(z)
        lo,hi=z['bonferroni_ci']
        lines+=[f"按 {label(t['levels'][0])} 减 {label(t['levels'][1])}，删一后估计范围 {num(z['low'])} 至 {num(z['high'])} {label(z['unit'])}。"
                +('至少一次符号与主分析相反。' if z['opposite_signs'] else '未见与主估计符号相反的值，仍需结合样本量判断。'),
                f"绝对变化最大的一次涉及行 {label(z['most_influential'])}。族 {label(z['family'])} 共 {z['family_size']} 项，"
                f"α = {num(z['family_alpha'])} 的 Bonferroni 区间为 [{num(lo)}, {num(hi)}]。详见 sensitivity.json#/{i}。"]
    file=folder/'sensitivity.json'
    if verify:need(file.name in read(folder/'hashes.json') and read(file)==data,'sensitivity drift')
    else:dump(file,data)
    return '\n'.join(lines)+'\n'
