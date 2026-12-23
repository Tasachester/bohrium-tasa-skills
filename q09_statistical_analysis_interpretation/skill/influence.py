"""Decimal sufficient statistics and incomplete-beta tails, separate from the primary t routine."""
import csv,math
from collections import defaultdict
from decimal import Decimal as D,localcontext
from handoff import need,read,dump
from decisions import expanded
from brief import num,label

TOL={"relative":1e-7,"absolute":1e-9,"p_relative":2e-7,"p_absolute":1e-14}
def check(a,b,key):
    prob=key in ("p","p_adjusted")
    need(math.isclose(a,b,rel_tol=TOL["p_relative" if prob else "relative"],abs_tol=TOL["p_absolute" if prob else "absolute"]),"independent check failed "+key)
    return abs(a-b)

def moments(xs):
    origin=xs[0]
    return len(xs),origin,sum(x-origin for x in xs),sum((x-origin)**2 for x in xs)
def drop(moment,x):
    n,o,s,q=moment
    return n-1,o,s-(x-o),q-(x-o)**2
def describe(m):
    n,o,s,q=m
    return o+s/n, (q-s*s/n)/(n-1) if n>1 else None
def estimate(parts,method,alpha):
    from scipy.special import betainc,betaincinv
    n=[m[0] for m in parts]
    mu,var=zip(*(describe(m) for m in parts))
    effect=mu[0] if method=="paired" else mu[0]-mu[1]
    v=dict(effect=float(effect),n=n,df=None,se=None,statistic=None,p=None,ci=None)
    if min(n)<2:
        return dict(v,reason="删后仅余一个观测，保留差值，无法估计方差")
    if method=="paired":
        s2=var[0]/n[0]
        df=D(n[0]-1)
    elif method=="student":
        df=D(sum(n)-2)
        s2=sum((k-1)*u for k,u in zip(n,var))/df*(D(1)/n[0]+D(1)/n[1])
    else:
        terms=[a/b for a,b in zip(var,n)]
        s2=sum(terms)
        df=s2**2/sum(a*a/(b-1) for a,b in zip(terms,n)) if s2 else D(0)
    if s2<=0:return dict(v,reason="删后标准误为零，无法推断")
    se=s2.sqrt()
    stat=effect/se
    d=float(df)
    # Two-sided Student tail is I_{df/(df+t²)}(df/2,1/2).
    p=float(betainc(d/2,.5,float(df/(df+stat**2))))
    u=float(betaincinv(d/2,.5,alpha))
    h=float(se)*math.sqrt(d*(1-u)/u)
    return dict(v,df=d,se=float(se),statistic=float(stat),p=p,ci=[float(effect)-h,float(effect)+h])

def one(rows,c,t):
    y=c["y"]
    key=c.get("pair_id") if c["method"]=="paired" else c.get("subject")
    paired=c["method"]=="paired"
    by=[[r for r in rows if r[c["group"]]==k and r[y]!=""] for k in c["levels"]]
    if paired:
        m=[{r[key]:r for r in part} for part in by]
        common=sorted(set(m[0])&set(m[1]))
        by=[[part[k] for k in common] for part in m]
    ids=[[r["_row"] for r in part] for part in by]
    need(t["rows"]==ids,"independent row reconstruction failed")
    arrays=[[D(r[y]) for r in part] for part in by]
    if paired:arrays=[[x-z for x,z in zip(*arrays)]]
    parts=list(map(moments,arrays))
    ref=estimate(parts,c["method"],t["alpha"])
    errors={k:check(ref[k],t[k],k) for k in ("effect","statistic","df","p","se")}
    errors["ci"]=max(check(a,b,"ci") for a,b in zip(ref["ci"],t["ci"]))
    loo=[]
    for g,xs in enumerate(arrays):
        for j,x in enumerate(xs):
            sub=parts[:]
            sub[g]=drop(parts[g],x)
            v=estimate(sub,c["method"],t["alpha"])
            loc=[a[j] for a in ids] if paired else [ids[g][j]]
            label_id=by[g][j][key] if key else None
            loo.append(dict(rows=loc,unit_id=label_id,change=v["effect"]-ref["effect"],**v))
    effects=[v["effect"] for v in loo]
    largest=max(loo,key=lambda a:abs(a["change"]))
    return dict(status="checked",unit=t["effect_unit"],outcome=y,levels=t["levels"],paired=paired,
                deletion_unit="complete_pair" if paired else "subject" if key else "row_under_independence_assumption",
                source_rows=ids,primary=ref,absolute_errors=errors,leave_one_out=loo,most_influential=largest,
                effect_range=[min(effects),max(effects)],opposite_sign=sum(x*ref["effect"]<0 for x in effects),
                unavailable_after_deletion=sum(v["p"] is None for v in loo))

def audit(folder,verify):
    cfg=read(folder/"recipe.json")
    tests=read(folder/"tests.json")
    groups=defaultdict(list)
    records=[]
    lines=["","## 独立复算与逐单位删一","","按原组序重建样本，配对时每次删除同一对象的两个时点。下列删一结果只描述敏感性，原始观测、主检验与校正方案均保留。删后 p 和区间仅为逐项诊断。"]
    if tests:
        with (folder/"cohort.csv").open(encoding="utf8",newline="") as s:rows=list(csv.DictReader(s))
    for i,(t,c) in enumerate(zip(tests,expanded(cfg))):
        groups[t["family"]].append(i)
        if t["status"]!="estimated":
            rec=dict(status="not_estimable",reason=t["reason"])
        elif c["method"] not in ("welch","student","paired"):
            rec=dict(status="outside_scope",reason="另见原方法的 verify.py 核对，未作两组均值差删一。")
        else:
            with localcontext() as ctx:
                ctx.prec=60
                rec=one(rows,c,t)
            high=rec["most_influential"]
            a,b=rec["effect_range"]
            name="整对" if rec["paired"] else "逐个独立单位" if c.get("subject") else "按行（以行独立为假设）"
            lines.append(f"- 第 {i+1} 项 {label(t['outcome'])}，复算主差值 {num(rec['primary']['effect'])} {label(t['effect_unit'])}。"
                         f"{name}删一共 {len(rec['leave_one_out'])} 次，差值范围 [{num(a)}, {num(b)}]。"
                         f"变化最大的是原行 {label(high['rows'])}，删后为 {num(high['effect'])}，变化 {num(high['change'])} {label(t['effect_unit'])}。"
                         f"方向反转 {rec['opposite_sign']} 次，删后推断不可用 {rec['unavailable_after_deletion']} 次。")
        records.append(dict(index=i,**rec))
    for family,indices in groups.items():
        p={j:records[j].get("primary",{}).get("p",tests[j]["p"] if tests[j]["p"] is not None else 1.) for j in indices}
        order=sorted(indices,key=p.get)
        n=len(indices)
        for k,j in enumerate(order):
            if records[j]["status"]!="checked":continue
            method=tests[j]["adjust"]
            if method=="holm":q=max((n-z)*p[order[z]] for z in range(k+1))
            elif method=="bh":q=min(p[order[z]]*n/(z+1) for z in range(k,n))
            elif method=="bonferroni":q=p[j]*n
            else:q=p[j]
            q=min(1.,q)
            rec=records[j]
            rec["primary"]["p_adjusted"]=q
            rec["absolute_errors"]["p_adjusted"]=check(q,tests[j]["p_adjusted"],"p_adjusted")
            rec["family_inputs_from_other_methods"]=[i for i in indices if records[i]["status"]=="outside_scope"]
    doc=dict(method="60-digit Decimal centered moments, beta tails and inverse beta quantiles. Independent cohort re-selection. Shared cleaned cohort and SciPy special functions.",tolerance=TOL,items=records)
    p=folder/"influence.json"
    if verify:need(p.name in read(folder/"hashes.json") and read(p)==doc,"sensitivity output changed")
    else:dump(p,doc)
    if not any(v["status"]=="checked" for v in records):return ""
    return "\n".join(lines)+"\n\n完整删一明细、复算误差及容差见 influence.json，计算代码见 influence.py。未检验其他缺失机制。\n"
