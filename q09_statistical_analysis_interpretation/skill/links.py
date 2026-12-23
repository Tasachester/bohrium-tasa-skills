"""Relate results only when their variables and underlying observations line up."""
from collections import defaultdict
from html import escape
from math import isclose
from decisions import expanded


def label(x):
    return escape(str(x)).replace("\n"," ").replace("\r"," ").replace("|","&#124;")


def connect(cfg, modules):
    pairs=defaultdict(list)
    notes=[]
    plan=cfg["extensions"]
    specs=expanded(cfg)
    # Store each estimate in a fixed orientation, retaining its original index.
    for k in ("B","D","E"):
        doc=modules.get(k,{})
        for j,r in enumerate(doc.get("results",[])):
            field=doc.get("outcome") or r.get("outcome")
            if r.get("effect") is None or r.get("method")=="paired":
                continue
            if k=="E":
                group=specs[r["test"]]["group"]
            else:
                group=plan[k]["group"]
            levels=r["levels"]
            a,b=sorted(levels)
            valid=r.get("rows")
            if k=="D":
                by={v["level"]:v["rows"] for v in doc["groups"]}
                valid=[by[level] for level in levels]
            ids=dict(zip(levels,valid))
            pairs[(field,group,a,b)].append(
                (k,j,r["unit"],sorted(ids[a]),sorted(ids[b]),r["effect"]*(1 if levels[0]==a else -1)))
    comparisons=[]
    for (field,group,a,b),values in pairs.items():
        if len({v[0] for v in values})<2:
            continue
        first=values[0]
        aligned=all(v[2:5]==first[2:5] and isclose(first[5],v[5],rel_tol=1e-9,abs_tol=1e-11) for v in values)
        comparisons.append(dict(outcome=field,group=group,orientation=[a,b],aligned=aligned,
            sources=[f"/modules/{v[0]}/results/{v[1]}" for v in values],
            n=[len(first[3]),len(first[4])] if aligned else None))
    if comparisons:
        mismatch=sum(not v["aligned"] for v in comparisons)
        notes.append(f"有 {len(comparisons)} 对均值差可跨模块核查。统一组序后，"
                     f"{len(comparisons)-mismatch} 对的有效行、单位和点估计一致。"
                     "多组同时区间、缺失可行范围与等效区间回答不同问题，不能互相替换。")
        if mismatch:
            notes.append("发现不一致，暂停综合判断。请检查 cross_checks 中的来源、样本与单位。")
    ac=None
    a,c=modules.get("A",{}),modules.get("C",{})
    if a.get("group") and c.get("status")=="ok":
        pair=next((v for v in a["results"] if v["stratum"] is None and v["r"] is not None and
                   {v["x"],v["y"]}=={c["x"],c["y"]}),None)
        if pair:
            flag=next((v for v in a["reversals"] if (v["x"],v["y"])==(pair["x"],pair["y"])),None)
            ac=dict(pooled_n=pair["n"],model_n=c["n"],same_rows=set(pair["rows"])==set(c["rows"]),
                    group=a["group"],reversed_in=flag["strata"] if flag else [])
            notes.append(f"A 的合并相关使用 {pair['n']} 行，C 的两个模型使用 {c['n']} 行。"
                         +("有效行相同。" if ac["same_rows"] else "有效行不同，比较时要考虑缺失造成的样本变化。"))
            if flag and a["group"] not in c["covariates"]:
                notes.append(f"按 {label(a['group'])} 分层后，部分或全部样本相关与合并方向相反。"
                             f"C 调整了 {label('、'.join(c['covariates']))}，未纳入该分层变量。"
                             "不能将调整斜率直接解释为各层内部的变化。")
    return dict(contrasts=comparisons,association=ac,notes=notes,
                conflict=any(not c["aligned"] for c in comparisons))
