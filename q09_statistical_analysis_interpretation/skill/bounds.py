"""Bounds on group means in the eligible sample and descriptive influence of flagged rows."""
import csv
import itertools
import math
import statistics as st
from handoff import need


def _calculate(cfg, out, report):
    c = cfg["extension"]
    group, levels, y, unit = (c[k] for k in ("group", "levels", "y", "unit"))
    need(not set(c) - {"group","levels","y","unit","bounds","source","subject","design","independent"},
         "请核对扩展字段")
    need(isinstance(levels,list) and 2 <= len(levels) <= 30 and len(set(levels)) == len(levels)
         and all(isinstance(v,str) and v.strip() for v in levels), "按字典列出 2 至 30 个不同组名")
    need(isinstance(unit,str) and unit.strip().lower() not in
         ("","?","unknown","tbd","未知","待确认","na","n/a","不明"), "请确认单位")
    rule = cfg.get("rules",{}).get(y,{})
    need(rule.get("type","number") == "number" and rule.get("target_unit",unit)==unit,"结局类型或单位与字典不符")
    need(isinstance(c.get("design"),str) and c["design"].strip() and not cfg.get("melt")
         and c.get("independent",True) is True, "须确认每个分析单位只有一行，重复测量需另行处理")
    with (out/"cohort.csv").open(encoding="utf-8-sig",newline="") as f:
        pool = list(csv.DictReader(f))
    need(group != y and "_row" not in (group,y) and {y,group} <= set(pool[0]),"分组或结局字段无效")
    need({r[group] for r in pool} == set(levels),"组名缺失、漏列或指定组为空")
    if "subject" in c:
        need(c["subject"] not in (group,y,"_row"), "独立键必须来自样本标识")
        ids=[r[c["subject"]].strip() for r in pool]
        need(all(ids) and len(set(ids))==len(ids),"重复或空白对象键，先核对分析单位")
    bounds = c.get("bounds")
    if bounds is not None:
        need(isinstance(bounds,list) and len(bounds)==2 and
             all(type(x) in (int,float) and math.isfinite(x) for x in bounds)
             and bounds[0]<bounds[1] and isinstance(c.get("source"),str) and c["source"].strip(),
             "上下界须为预先给定且有出处的同单位有限数值")
    groups=[]
    partial=False
    for level in levels:
        rows=[r for r in pool if r[group]==level]
        valid=[(r["_row"],float(r[y])) for r in rows if r[y]!=""]
        missing=[r["_row"] for r in rows if r[y]==""]
        xs=[v for _,v in valid]
        need(all(math.isfinite(v) and (bounds is None or bounds[0]<=v<=bounds[1]) for v in xs),
             "已观测值超出申报上下界，请核对范围和单位")
        mu=st.fmean(xs) if xs else None
        limits=([mu,mu] if not missing else None)
        if missing and bounds:
            limits=[(math.fsum(xs)+len(missing)*b)/len(rows) for b in bounds]
        if mu is None or limits is None:
            partial=True
        flag=None
        if len(xs)>=4:
            q1,_,q3=st.quantiles(xs,n=4,method="inclusive")
            iqr=q3-q1
            if iqr>0:
                flag=[i for i,v in valid if v<q1-1.5*iqr or v>q3+1.5*iqr]
        rest=[v for i,v in valid if flag is not None and i not in flag]
        groups.append(dict(level=level,total=len(rows),n=len(xs),rows=[k for k,_ in valid],
                           missing_rows=missing,mean=mu,mean_bounds=limits,flagged_rows=flag,
                           mean_without_flags=st.fmean(rest) if rest else None))
    results=[]
    lines=[f"{y} 按 {group} 分组，单位为 {unit}。清洗后筛选出 {len(pool)} 行。"
           "区间为给定范围下样本均值差的可行界，未量化抽样误差，不能当作置信区间。"
           "该分析不覆盖筛除或隔离的样本，也不对原表插补或删除。"]
    if bounds:
        lines.append(f"允许缺失值落在 {bounds} {unit} 内，依据为 {c['source']}。")
    def fmt(v):
        return "不可估" if v is None else f"{v:.6g}"
    for g in groups:
        marks=g["flagged_rows"]
        lines.append(f"{g['level']} 组有效 {g['n']}/{g['total']}，均值 {fmt(g['mean'])}，"
                     f"1.5 IQR 标记数为 {len(marks) if marks is not None else '未评估'}。")
    for a,b in itertools.combinations(groups,2):
        def diff(k):
            return None if a[k] is None or b[k] is None else a[k]-b[k]
        obs,alt=diff("mean"),diff("mean_without_flags")
        left,right=a["mean_bounds"],b["mean_bounds"]
        span=[left[0]-right[1],left[1]-right[0]] if left and right else None
        sign="unknown" if span is None else "positive" if span[0]>0 else "negative" if span[1]<0 else "includes_zero"
        results.append(dict(levels=[a["level"],b["level"]],effect=obs,bounds=span,direction=sign,
                            without_flags=alt,flag_shift=None if alt is None else alt-obs,unit=unit))
        explain={"unknown":"缺失值没有预设范围，无法界定方向","positive":"下界仍为正",
                 "negative":"上界仍为负","includes_zero":"可行范围含零，方向未确定"}[sign]
        interval=f"[{fmt(span[0])}, {fmt(span[1])}]" if span else "不可估"
        lines.append(f"{a['level']} 减 {b['level']} 的观测均值差为 {fmt(obs)} {unit}，"
                     f"可行范围 {interval}，{explain}。仅作敏感性对照，去掉标记点后差值为 {fmt(alt)}。")
    if partial:
        lines.append("至少一组无有效值或缺少有据可查的范围，相关项保留为空。")
    return dict(status="partial" if partial else "ok",summary="\n\n".join(lines),groups=groups,
                results=results,bounds=bounds,source=c.get("source"),design=c["design"],
                input_rows=report["quality"]["input"],eligible=len(pool),unit=unit,outcome=y)


def run(cfg,out,report):
    try:
        return _calculate(cfg,out,report)
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        return dict(status="blocked",summary=f"暂停敏感性分析，请核对 {exc}",results=[])
