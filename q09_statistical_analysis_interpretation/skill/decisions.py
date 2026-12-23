"""Bind design and denominators to the question; never branch on a favorable p."""
from itertools import combinations
from handoff import need


def expanded(cfg):
    specs=[]
    for c in cfg.get("tests",[]):
        specs.append(c)
        if "posthoc" in c:
            h=c["posthoc"]
            need(c["method"] in ("anova","welch_anova","kruskal") and h["method"] in
                 ("welch","student","mannwhitney") and h["family"] and h["rationale"],
                 "declare a supported posthoc method, family and rationale")
            for a,b in combinations(c["levels"],2):
                child={key:value for key,value in c.items() if key not in ("posthoc","threshold")}
                child.update(method=h["method"],family=h["family"],rationale=h["rationale"],
                             levels=[a,b],contrast=True)
                specs.append(child)
    return specs


def eligibility(rows,c,cfg):
    fields=set(rows[0])
    y=c["y"]
    need(y in fields and c.get("design") and c.get("rationale"),"state outcome, design and rationale")
    declared=cfg.get("rules",{}).get(y,{})
    need(c.get("unit") and c["unit"].strip() and c["unit"].strip().lower() not in
         ("unknown","?","tbd","未知","待确认"), "outcome unit unknown; confirm dictionary")
    need(declared.get("target_unit",c["unit"])==c["unit"],"outcome unit differs from dictionary")
    if c.get("alternative","two-sided")!="two-sided":
        raise ValueError("one-sided alternative not implemented; do not substitute")
    need(0<=c.get("max_missing",1)<=1,"invalid missing-rate threshold")
    if c["method"] in ("slope","pearson","spearman","ols"):
        need(not c.get("group"), "use a predeclared filter for within-group association")
        need(c.get("x") in fields,"missing predictor")
        required=[y,c["x"]]+c.get("covariates",[])+list(c.get("factors",{}))
        need(c["method"]=="ols" or len(required)==2,"adjusted association needs method ols")
        need(set(required)<=fields,"missing predictor")
        if c["method"] in ("ols","slope"):
            need(c.get("x_unit","").strip() not in ("","?","unknown","未知"),"declare predictor x_unit")
            declared_x=cfg.get("rules",{}).get(c["x"],{}).get("target_unit")
            need(not declared_x or declared_x==c["x_unit"],"predictor unit differs from dictionary")
        eligible=rows
    else:
        group=c.get("group")
        need(group in fields, "missing group")
        levels=c.get("levels")
        need(isinstance(levels,list) and all(isinstance(v,str) and v.strip() for v in levels),
             "levels must be an exact list")
        observed={r[group] for r in rows if r[group]}
        need(c.get("contrast") is True or not observed-set(levels),
             "unlisted groups; specify contrast:true for a planned subset")
        required=[y]
        eligible=[r for r in rows if r[group] in levels]
        if c["method"]=="paired":
            need(c.get("pair_id") in fields,"missing pairing ID field")
            keys=[(r[group],r[c["pair_id"]]) for r in eligible]
            need(len(keys)==len(set(keys)) and all(k[1].strip() for k in keys), "duplicate or empty pairing key")
    need(set(required)<=fields,"required field missing")
    if c.get("subject"):need(c["subject"] in fields,"missing independent ID field")
    valid=[r for r in eligible if all(r[k] for k in required)]
    if c.get("subject") and c["method"]!="paired":
        ids=[r[c["subject"]] for r in valid]
        need(all(v.strip() for v in ids) and len(set(ids))==len(ids),"repeated or missing independent ID")
    need(eligible,"no eligible observations")
    missing=len(eligible)-len(valid)
    need(missing/len(eligible)<=c.get("max_missing",1),"predeclared missing-rate limit exceeded")
    eligible_ids={r["_row"] for r in eligible}
    return {"eligible":len(eligible),"missing":missing,"outside_scope":len(rows)-len(eligible),
            "outside_rows":[r["_row"] for r in rows if r["_row"] not in eligible_ids],
            "missing_fraction":missing/len(eligible),"missing_rows":[r["_row"] for r in eligible
            if not all(r[k] for k in required)]}


def explain(t,c,cfg=None):
    units=t["unit"]
    method=t["method"]
    bound=t["ci"]
    if method in ("pearson","spearman","anova","welch_anova","kruskal","mannwhitney"):
        units="unitless"
    if method in ("slope","ols"):
        units += "/" + c["x_unit"]
    t["effect_unit"]=units
    t["diagnostics"]=[]
    for key in ("normality","residual_normality","brown_forsythe"):
        vv=t.get(key)
        if vv is None:continue
        for j,v in enumerate(vv if isinstance(vv,list) else [vv]):
            t["diagnostics"].append(dict(check=key,index=j+1,values=v,
              reading=("not estimable" if "p" not in v else
              "inspect departures" if v["p"] < t["alpha"] else "not rejected; assumption not established")))
    if method in ("anova","welch_anova","kruskal"):
        scope="Omnibus only: does not identify specific groups. The descriptive effect interval does not test this null."
    elif method=="mannwhitney":
        scope="Rank comparison, not necessarily a median shift."
    elif method in ("ols","slope","pearson","spearman"):
        scope="Association of "+t["x"]+" with "+t["outcome"]+"; not a causal effect."
    else:
        scope=f"{t['levels'][0]} minus {t['levels'][1]}."
    decision=("Evidence against the prespecified null" if t["p_adjusted"]<t["alpha"]
              else "Insufficient evidence against the null; not equivalence")
    practical="No prespecified practical threshold; importance undetermined."
    ext=(cfg or {}).get("extension")
    plan=(cfg or {}).get("extensions")
    if isinstance(plan,dict) and "extension" not in cfg:
        ext=plan.get("E")
    if (isinstance(ext,dict) and isinstance(ext.get("importance"),dict)
        and t["outcome"] in ext["importance"] and method in ("welch","student","paired")
        and c.get("threshold") is None):
        t["importance_ref"]="extension.json"
        practical="See extension.json for the planned practical threshold, unit checks and simultaneous interval status."
    if c.get("threshold") is not None:
        h=c["threshold"]
        need(h["unit"]==units and h["value"]>0 and h["source"],"threshold needs positive value, matching unit and source")
        t["practical_threshold"]=h
        if bound is not None:
            v=h["value"]
            practical="Pointwise interval vs |effect| threshold "+str(v)+" "+units+": "+(
                "entirely beyond." if bound[0]>v or bound[1]<-v else
                "entirely inside; not a formal equivalence test." if bound[0]>-v and bound[1]<v else "inconclusive.")
    interval=("unavailable" if bound is None else f"[{bound[0]:.6g}, {bound[1]:.6g}]")
    if isinstance(plan,dict) and t["p_adjusted"]>=t["alpha"]:
        decision="Insufficient evidence against the null"
        if method in ("welch","student","paired"):
            practical+=" This difference test alone establishes neither equivalence nor non-equivalence."
    t["practical"]=practical
    t["interpretation"]=(f"{scope} Estimate {t['effect']:.6g} {units}, {t['interval_level']:.1%} pointwise CI {interval}. "
                         f"{decision} at alpha={t['alpha']} ({t['adjust']}, family={t['family']}). "
                         +practical+" Check design and diagnostics; the CI is not an individual range.")
