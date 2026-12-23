"""A second path from row locators to aggregates, significance decisions and displayed marks."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, localcontext
import math
import statistics as st

from handoff import inside, read, sha, need

def close(a,b):
    return math.isclose(a,b,abs_tol=1e-11,rel_tol=1e-10)

def csv_rows(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))

def verify_population(clean, cohort, plan, saved):
    selected=[];failed=[]
    for row in clean:
        mismatch=[k for k,allowed in plan.get("filter_in",{}).items() if row[k] not in set(allowed)]
        if mismatch: failed.append({"row":row["_row"],"failed":mismatch})
        else: selected.append(row)
    need(saved["selected_rows"]==[r["_row"] for r in selected] and saved["filtered"]==failed
         and saved["input"]==len(clean) and saved["analysis_rows"]==len(cohort)
         and saved["selected"]==len(selected),"filter accounting differs")
    m=plan.get("melt")
    if not m:
        need(selected==cohort,"cohort is not the declared filtered population")
        return
    relation={r["_row"]:r for r in selected}
    expected=[(r["_row"],k) for k in m["columns"] for r in selected]
    need(len(cohort)==len(expected),"reshaped denominator")
    for r,(origin,col) in zip(cohort,expected):
        a=relation[origin]
        need(r["_row"]==origin+":"+col and r[m["variable"]]==col and r[m["value"]]==a[col]
             and all(r[k]==a[k] for k in a if k!="_row"),"reshaped value or provenance mismatch")

def quantile(z,fourths):
    i,r=divmod((len(z)-1)*fourths,4)
    return z[i] if not r else z[i]+(z[i+1]-z[i])*Decimal(r)/4

def verify_summaries(rows,summary,plan,cross):
    from index7 import indexer
    subset_for=indexer(rows)
    desired=[]
    for s in plan.get("describe",[]):
        by=s.get("by",[])
        groups=sorted(set(tuple(row[k] for k in by) for row in rows))
        for key in groups:
            desired.extend((dict(zip(by,key)),field,s.get("units",{}).get(field)) for field in s["fields"])
    need([(v["group"],v["field"],v["unit"]) for v in summary]==desired,"missing or mislabelled summary")
    checks={r["pointer"]:r for r in cross["checks"]}
    need(len(checks)==len(summary)==len(cross["checks"]),"SQL check count")
    with localcontext() as ctx:
        ctx.prec=60
        for i,d in enumerate(summary):
            field=d["field"]
            subset=subset_for(d["group"])
            valid=[r for r in subset if r[field]!=""]
            need(d["source_rows"]==[r["_row"] for r in valid],"summary row provenance")
            x=sorted(Decimal(r[field]) for r in valid);n=len(x)
            a=checks[f"/summary/{i}"]
            need(n==d["n"]==a["valid"] and len(subset)==a["rows"]==d["missing"]+n and
                 a["group"]==d["group"] and a["field"]==field,"SQL or summary denominator")
            if not x:
                need("mean" not in d and a["mean"] is None,"empty denominator")
                continue
            q1,med,q3=(quantile(x,j) for j in (1,2,3))
            mean=sum(x)/n
            expected=dict(q1=q1,median=med,q3=q3,mean=mean,min=x[0],max=x[-1],iqr=q3-q1)
            for k,v in expected.items():
                need(close(float(v),d[k]),f"independent {k} check failed: summary {i}")
                if k in ("mean","min","max"):need(close(float(v),a[k]),"SQL "+k+" mismatch")
            if n>1:
                sd=(sum((v-mean)**2 for v in x)/(n-1)).sqrt()
                need(close(float(sd),d["sd"]),"sample SD")
            else:need(d["sd"] is None,"singleton SD")

def verify_tests(rows,results,cfg):
    if not results:
        need(not cfg.get("tests"),"missing tests")
        return
    from scipy import stats
    families=defaultdict(list)
    need(len(results)==len(cfg["tests"]),"test count")
    for spec,res in zip(cfg["tests"],results):
        m,y=spec["method"],spec["y"]
        need(m==res["method"] and y==res["outcome"] and res["unit"]==spec["unit"],"test labels")
        if res.get("status")=="not_estimable":
            need(cfg.get("on_unavailable")=="record" and all(res[k] is None for k in ("p","p_adjusted","effect","ci")),"unavailable estimate")
            families[spec.get("family","main")].append(dict(p=1.,placeholder=True))
            continue
        val=None
        if m in ("pearson","spearman","slope"):
            x=spec["x"];g=spec.get("group")
            a=[r for r in rows if r[x] and r[y] and (not g or r[g]==spec["stratum"])]
            need(len(a)==res["n"] and [r["_row"] for r in a]==res["rows"],"paired numeric rows")
            if g:need(res["stratum"]==spec["stratum"],"association stratum")
            u,v=([float(r[k]) for r in a] for k in [x,y])
            if m=="slope": val=st.linear_regression(u,v).slope
            elif m=="pearson":val=st.correlation(u,v)
            else:val=st.correlation(stats.rankdata(u).tolist(),stats.rankdata(v).tolist())
        else:
            levels=spec["levels"]
            sets=[[r for r in rows if r[spec["group"]]==k and r[y]] for k in levels]
            need(res["levels"]==levels,"level order")
            if m=="paired":
                key=spec["pair_id"]
                byid=[{r[key]:r for r in rr} for rr in sets]
                ids=sorted(set.intersection(*(set(z) for z in byid)))
                need(ids==res["pairs"],"pair IDs")
                sets=[[z[k] for k in ids] for z in byid]
            need([[r["_row"] for r in rr] for rr in sets]==res["rows"],"test population")
            samples=[[float(r[y]) for r in rr] for rr in sets]
            if m in ("welch","student","paired"):
                alt=stats.ttest_rel(*samples) if m=="paired" else stats.ttest_ind(*samples,equal_var=m=="student")
                need(close(alt.statistic,res["statistic"]) and close(alt.pvalue,res["p"]),"t or p mismatch")
        if val is not None:need(close(val,res["effect"]),"association effect drift")
        family=spec.get("family","main")
        need(family==res["family"] and 0<=res["p"]<=1,"test family or p")
        families[family].append(res)
    for values in families.values():
        n=len(values);method=cfg.get("adjust","holm") if n>1 else "none"
        ordered=sorted(values,key=lambda r:r["p"])
        for rank,item in enumerate(ordered):
            if item.get("placeholder"):continue
            p=item["p"]
            if method=="holm":p=max((n-j)*v["p"] for j,v in enumerate(ordered[:rank+1]))
            elif method=="bh":p=min(n*v["p"]/(j+1) for j,v in enumerate(ordered) if j>=rank)
            elif method=="bonferroni":p*=n
            need(item["adjust"]==method and close(min(1,p),item["p_adjusted"]),"adjusted p mismatch")

def verify_marks(p,path,report):
    info=read(inside(p,path))
    need(info["artifacts"]==report["files"] and info["caption"]==report["caption"],"chart ledger/report mismatch")
    need(inside(p,report["name"]+".txt").read_text(encoding="utf8")==report["caption"],"changed caption")
    for name,h in report["files"].items():need(sha(inside(p,name))==h,"changed rendering "+name)
    for s in info["series"]:
        vals=s["values"]
        if "mean" in s:
            error=info["config"]["error"]
            h=0
            if error!="none":
                h=st.stdev(vals)
                if error!="sd":h/=math.sqrt(len(vals))
                if error=="ci95":
                    from scipy.stats import t
                    h*=t.ppf(.975,len(vals)-1)
            need(s["error"]==error and close(s["lower"],st.mean(vals)-h) and close(s["upper"],st.mean(vals)+h),
                 "wrong error bar definition or magnitude")

def verify_run(p,raw,clean,r,root=None):
    from run import narrative
    cfg=read(p/"recipe.json")
    checkpoint=read(p/"checkpoint.json")
    from stages import base
    need(checkpoint["recipe"]==base(cfg),"recipe differs from checkpoint")
    if "case.json" in checkpoint["inputs"]:
        need(r["case"]==read(p/"case_contract.json") and r["case"]["sha256"]==checkpoint["inputs"]["case.json"],"case drift")
    need(r["input"]==read(p/"source.json") and r["quality"]==read(p/"quality.json")
         and r["summary"]==read(p/"descriptive.json") and r["tests"]==read(p/"tests.json"),"report artifact mismatch")
    need((p/"report.md").read_text(encoding="utf8")==narrative(cfg,r),"markdown differs from source values")
    if root is not None:
        from stages import originals
        from records import table, reconcile
        need(originals(cfg,root)==read(p/"checkpoint.json")["inputs"],"originals changed")
        loaded,trace=table(root,cfg["source"])
        need(loaded==raw and trace==r["input"],"source replay differs")
        if cfg.get("check"):
            need(reconcile(root,cfg["check"],raw)==r["reconciliation"],"reconciliation replay differs")
    from records import clean as apply_rules
    rebuilt,excluded,journal,counts=apply_rules(raw,cfg)
    import json
    need(rebuilt==clean and excluded==csv_rows(p/"excluded.csv") and journal==csv_rows(p/"changes.csv"),
         "cleaning rules do not reconstruct exported data")
    need(r["quality"]==json.loads(json.dumps(counts)),"quality differs from replay")
    need(len(cfg.get("queries",[]))==len(r["queries"]),"query count")
    for item,job in zip(r["queries"],cfg.get("queries",[])):
        data=csv_rows(inside(p,item["file"]))
        need(len(data)==item["count"] and data[:5]==item["preview"],"query output")
        if root is not None:
            records,trace=table(root,job)
            need(records==data and trace==item["source"],"query replay differs")
    if any(k in cfg for k in ("describe","tests","charts")):
        cohort=csv_rows(p/"cohort.csv")
        need(read(p/"population.json")==r["population"],"population ledger")
        verify_population(clean,cohort,cfg,r["population"])
        verify_summaries(cohort,r["summary"],cfg,read(p/"crosscheck.json"))
        verify_tests(cohort,r["tests"],cfg)
        if r["tests"]:
            from recheck import calculated
            for spec,test in zip(cfg["tests"],r["tests"]):
                if test.get("status")!="not_estimable":calculated(test,spec,cohort)
        if r["tests"]:
            # In addition to the independent formulas, replay diagnostics, family
            # decisions, exact cohort labels and seeded bootstrap intervals.
            from inference import infer
            def equal(left,right):
                if isinstance(right,dict):return isinstance(left,dict) and left.keys()==right.keys() and all(equal(left[k],v) for k,v in right.items())
                if isinstance(right,list):return isinstance(left,list) and len(left)==len(right) and all(equal(a,b) for a,b in zip(left,right))
                if isinstance(right,float):return type(left) in (float,int) and math.isclose(left,right,rel_tol=1e-9,abs_tol=1e-14)
                return left==right
            need(equal(r["tests"],infer(cohort,cfg)),"test population, interpretation, diagnostics or interval differ on replay")
    need([x["id"] for x in cfg.get("charts",[])]==[x["name"] for x in r["charts"]],"chart coverage")
    for spec,item in zip(cfg.get("charts",[]),r["charts"]):
        need(read(inside(p,item["ledger"]))["config"]==spec,"chart changed from recipe")
        verify_marks(p,item["ledger"],item)
    checkpoint=read(p/"checkpoint.json")
    for name,h in checkpoint["files"].items():
        need(sha(inside(p,name))==h,"checkpoint changed "+name)
