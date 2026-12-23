"""One result per planned hypothesis, with denominators on the exact inferential sample."""
from handoff import read,dump,need
from brief import num,label,ptext
from decisions import expanded
import math,csv

def standard(t,by,seed):
    import numpy as np
    from scipy.stats import nct
    from scipy.optimize import brentq
    a=t["alpha"]
    if t["method"]=="paired":
        # Invert the sampling distribution of the paired t statistic with ncp = sqrt(n) * dz.
        z=t["statistic"]
        scale=math.sqrt(t["n_pairs"])
        def root(q):
            w=max(16,4*abs(z)+16)
            return brentq(lambda v:nct.cdf(z,t["df"],v)-q,-w,w)/scale
        info=dict(name="Cohen dz",estimate=t["dz"],method="配对差值的非中心 t 反演，假定独立正态差值",level=1-a,unit="1")
        try:info["ci"]=[root(1-a/2),root(a/2)]
        except (ValueError,RuntimeError,ArithmeticError):
            info.update(ci=None,reason="非中心 t 数值反演未收敛")
        return info
    # Same pooled SD and finite-sample approximation as the existing Hedges g field.
    info=dict(name="Hedges g (approx.)",estimate=t["hedges_g_approx"],method="组内分层百分位 bootstrap，共用合并 SD，异方差下仅供描述，小样本区间不稳定",
              level=1-a,unit="1",seed=seed,draws=4000)
    if max(map(len,by))>5000:
        return dict(info,ci=None,reason="超出重采样预算，主效应仍用原单位差和 t 区间",draws=0)
    rng=np.random.default_rng(seed)
    va,vb=map(np.asarray,by)
    n=len(va)+len(vb)
    vals=[]
    for j in range(40):
        x,y=[rng.choice(v,size=(100,len(v)),replace=True) for v in (va,vb)]
        sd=np.sqrt(((len(va)-1)*x.var(axis=1,ddof=1)+(len(vb)-1)*y.var(axis=1,ddof=1))/(n-2))
        ok=sd>0
        vals.extend(((x.mean(axis=1)[ok]-y.mean(axis=1)[ok])/sd[ok]*(1-3/(4*n-9))).tolist())
    info["valid"]=len(vals)
    if len(vals)<3800:return dict(info,ci=None,reason="超过 5% 重抽样的标准化分母为零")
    info["ci"]=np.quantile(vals,[a/2,1-a/2]).tolist()
    return info

def build(folder):
    report=read(folder/"report.json")
    cfg=read(folder/"recipe.json")
    q=report["quality"]
    tests=report["tests"]
    rows={}
    if tests:
        with (folder/"cohort.csv").open(encoding="utf8",newline="") as f:rows={r["_row"]:r for r in csv.DictReader(f)}
    data=[]
    lines=["","## 主结论与分析样本","","各项区间描述参数的不确定性。多重比较按原族校正后的 p 判定，逐项区间不代替族判断。"]
    for j,(c,t) in enumerate(zip(expanded(cfg),tests)):
        m=t["method"]
        paired=m=="paired"
        diff=m in ("paired","student","welch")
        assoc=m in ("ols","pearson","spearman","slope")
        y=t["outcome"]
        loc=f"report.json#/tests/{j}"
        direction=" 减 ".join(c["levels"]) if diff else (c.get("x","")+" 与 "+y if assoc else "按预设组序或总体检验")
        if paired:assumption="不同对象相互独立。配对差值近似正态，检查差值而非各时点边际分布。"
        elif m in ("welch","student"):assumption="各单位独立，组内近似正态。"+("允许异方差。" if m=="welch" else "另要求等方差。")
        else:assumption=c["design"]+" "+c["rationale"]
        item={k:t.get(k) for k in ("index","status","method","outcome","levels","family","family_size","alpha","adjust","effect","effect_name","effect_unit","ci","interval_level","interval_scope","statistic","df","p","p_adjusted","reason","n","rows","scope","diagnostics","practical","interpretation")}
        item.update(reference=loc,source=report["input"]["file"],design=c["design"],selection=c["rationale"],assumptions=assumption,
             direction=direction,unit=c.get("unit"),limitations=report["limitations"][:],groups=[],standardized=None,
             admission=dict(raw=q["input"],retained=q["output"],removed=q["disposition"]["excluded"],population="population.json",changes="changes.csv"))
        data.append(item)
        lines.extend(["",f"### {j+1}　{label(y)} · {label(direction)}","",label(assumption)])
        if t["status"]!="estimated":
            item.update(decision="unavailable")
            lines.append(f"无法估计，{label(t['reason'])}。保留在 {label(t['family'])} 族 {t['family_size']} 项内，未产生可报告的效应、区间或 p。")
            continue
        sig=t["p_adjusted"]<t["alpha"]
        item["decision"]="reject" if sig else "insufficient"
        if not sig:item["limitations"].append("证据不足，无法排除有实际意义的差异，不能据此认定等效。" if diff else "当前证据不足以拒绝原假设。")
        if assoc:item["limitations"].append("关联估计不能单独支持因果解释。")
        if t.get("summary") and c.get("levels"):
            used=set()
            for i,k in enumerate(c["levels"]):
                ss=t["summary"][i]
                eligible=t.get("eligible_summary",t["summary"])[i]
                ix=t["rows"][i]
                used.update(ix)
                inlevel=[r for r in rows.values() if r[c["group"]]==k]
                group=dict(level=k,rows=ix,available=eligible,analyzed=ss,raw_in_cohort=len(inlevel),
                           missing_rows=[r["_row"] for r in inlevel if not r[y]],not_analyzed=[r["_row"] for r in inlevel if r["_row"] not in ix])
                item["groups"].append(group)
                if paired:
                    lines.append(f"- {label(k)} 匹配前可用 {eligible['n']} 条，均值 {num(eligible['mean'])}，SD {num(eligible['sd'])}。"
                        f"完整对内 n={ss['n']}，均值 {num(ss['mean'])}，SD {num(ss['sd'])}，中位数 {num(ss['median'])} {label(t['unit'])}。")
                else:
                    lines.append(f"- {label(k)} 有效 n={ss['n']}，均值 {num(ss['mean'])}，SD {num(ss['sd'])}，中位数 {num(ss['median'])} {label(t['unit'])}，缺失 {len(group['missing_rows'])} 条。")
            item["admission"]["excluded_from_test"]=[r for r in rows if r not in used]
            if paired:
                item["admission"].update(pair_id=c["pair_id"],matched=t["pairs"],one_sided=t["unmatched"],n_pairs=t["n_pairs"])
                lines.append(f"只用 {t['n_pairs']} 个完整对。仅一侧有值的编号为 {label(t['unmatched'])}。")
        if diff:
            values=[[float(rows[r][y]) for r in g] for g in t["rows"]]
            if min(map(len,values))<10:item["limitations"].append("小样本下正态性诊断把握度有限，异常值可能显著影响均值。")
            v=standard(t,values,[cfg.get("seed",421),j,812])
            item["standardized"]=v
            ci="["+", ".join(map(num,v["ci"]))+"]" if v["ci"] else "不可用，"+v["reason"]
            lines.append(f"标准化效应 {v['name']} 为 {num(v['estimate'])}，{v['level']:.1%} 逐项区间 {ci}。{v['method']}。")
        ci="["+", ".join(map(num,t["ci"]))+"]" if t["ci"] else "不可用"
        desc="均值差" if diff else label(t["effect_name"])
        lines.append(f"{desc} {num(t['effect'])} {label(t['effect_unit'])}，{t['interval_level']:.1%} 逐项区间 {ci}。"
                     f"{'t' if diff else '统计量'}={num(t['statistic'])}，df={num(t.get('df'))}，原始 p={ptext(t['p'])}。"
                     f"{label(t['family'])} 族 {t['family_size']} 项，{label(t['adjust'])}，判定 p={ptext(t['p_adjusted'])}，α={num(t['alpha'])}。"
                     +("有反对预设原假设的证据。" if sig else "当前证据不足以拒绝原假设。"))
        if t.get("practical"):lines.append(label(t["practical"]))
        if item["limitations"]:lines.append("限制包括"+" ".join(map(label,item["limitations"])))
        lines.append(f"纳排与诊断见 conclusions.json#/items/{j}，原始行定位见 {loc}/rows。")
    return dict(case_id=report.get("case",{}).get("case_id"),items=data),"\n".join(lines)+"\n" if data else ""

def audit(folder,verify):
    doc,body=build(folder)
    p=folder/"conclusions.json"
    if verify:need(p.name in read(folder/"hashes.json") and read(p)==doc,"conclusion ledger changed")
    else:dump(p,doc)
    return body
