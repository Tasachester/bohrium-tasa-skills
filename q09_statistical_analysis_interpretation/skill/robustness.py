"""Bounded enumeration for a two-sided absolute mean contrast. No random draws or model switching."""
import csv,itertools,math
from decimal import Decimal
from handoff import dump,need,read
from brief import label,num

LIMIT=65536
BUDGET=262144

def count_cases(t,rows,remaining):
    paired=t['method']=='paired'
    a,b=map(len,t['rows'])
    if paired:need(a==b,'pair lengths')
    scheme='paired_sign_flip' if paired else 'fixed_group_size'
    assumption=('Independent paired differences symmetric around zero under the null, or valid within-pair randomization.'
                if paired else 'Exchangeable labels under the null with the given group sizes. Equal means alone do not imply exchangeability.')
    if (a>16 if paired else a+b>363):
        return dict(scheme=scheme,assumption=assumption,status='budget',permutations=None,exact_p=None)
    n=(1<<a) if paired else math.comb(a+b,a)
    if n>min(remaining,LIMIT):
        return dict(scheme=scheme,assumption=assumption,status='budget',permutations=n,exact_p=None)
    # Convert finite decimal tokens to common-scale integers once. Ties count as extreme.
    xs=[Decimal(rows[k][t['outcome']]) for group in t['rows'] for k in group]
    need(all(x.is_finite() for x in xs),'nonfinite measurement')
    parts=[x.as_tuple() for x in xs]
    ex=min(p.exponent for p in parts)
    if max(p.exponent-ex+len(p.digits) for p in parts)>240:
        return dict(scheme=scheme,assumption=assumption,status='precision',permutations=n,exact_p=None)
    units=[(-1 if p.sign else 1)*int(''.join(map(str,p.digits)))*10**(p.exponent-ex) for p in parts]
    x,y=units[:a],units[a:]
    if paired:
        differences=[l-r for l,r in zip(x,y)]
        observed=abs(sum(differences))
        draws=(abs(sum(w*d for w,d in zip(signs,differences))) for signs in itertools.product((-1,1),repeat=a))
    else:
        total=sum(units)
        observed=abs(b*sum(x)-a*sum(y))
        small=min(a,b)
        draws=(abs((a+b)*sum(sub)-small*total) for sub in itertools.combinations(units,small))
    extreme=sum(k>=observed for k in draws)
    need(0<extreme<=n,'enumeration count')
    return dict(scheme=scheme,assumption=assumption,status='conditional',permutations=n,
                extreme=extreme,exact_p=extreme/n,source_rows=t['rows'])

def audit(folder,verify):
    tests=read(folder/'report.json')['tests']
    rows={}
    if tests:
        with (folder/'cohort.csv').open(encoding='utf8',newline='') as f:
            rows={r['_row']:r for r in csv.DictReader(f)}
    remaining=BUDGET;results=[]
    lines=['','## 小样本条件敏感性','',
           '仅比较双侧绝对均值差。以下为未校正的条件诊断，不能替换预先指定的检验或检验族判定。'
           '独立组须在零假设下标签可交换，单有均值相等并不足够。配对要求独立差值在零点对称，或有组内随机化设计支持。假设不成立时不要解释这些概率。']
    for i,t in enumerate(tests):
        base=dict(index=i,pointer=f'report.json#/tests/{i}',method=t['method'],outcome=t['outcome'],
                  primary_p=t['p'],primary_adjusted_p=t['p_adjusted'],exact_p=None,permutations=None)
        if t['p'] is None:base['status']='not_estimable'
        elif t['method'] not in ('student','welch','paired'):base['status']='outside_scope'
        else:
            base.update(count_cases(t,rows,remaining))
            if base['status']=='conditional':
                remaining-=base['permutations']
                lines.append(f"- 第 {i+1} 项 {label(t['outcome'])}，穷举 {base['permutations']} 次，至少同样极端的有 {base['extreme']} 次，条件 p 为 {num(base['exact_p'])}。")
            else:lines.append(f"- 第 {i+1} 项超出穷举或精度上限，保留原分析。")
        results.append(base)
    obj=dict(results=results,per_test_cap=LIMIT,total_cap=BUDGET,evaluated=BUDGET-remaining,
             primary_unchanged=True,statistic='absolute mean difference',tail='two-sided, include ties')
    path=folder/'robustness.json'
    if verify:need(path.name in read(folder/'hashes.json') and read(path)==obj,'conditional enumeration drift')
    else:dump(path,obj)
    return '\n'.join(lines)+'\n' if len(lines)>4 else ''
