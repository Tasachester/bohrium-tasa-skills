"""A second path from row locators to aggregates, significance decisions and displayed marks."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal, localcontext
import math
import statistics as st
from pathlib import Path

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
            subset=[row for row in rows if all(row[k]==v for k,v in d["group"].items())]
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
            if (p/"check-failure.json").is_file():
                from records import DatabaseReadError
                failure=read(p/"check-failure.json")
                need(r.get("check_failure")==failure and r.get("mirror") is None,"database failure report drift")
                try:
                    reconcile(root,cfg["check"],raw)
                except DatabaseReadError as exc:
                    need(dict(status="unavailable",file=exc.file,
                              format=cfg["check"].get("format",Path(exc.file).suffix.lower()[1:]),
                              operation=exc.operation,reason=exc.reason)==failure,
                         "database failure reason changed on replay")
                else:need(False,"database failure was not reproducible")
            else:
                need(reconcile(root,cfg["check"],raw)==r["mirror"],"reconciliation replay differs")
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
    if any(k in cfg for k in ("describe","tests","charts","extension","extensions")):
        cohort=csv_rows(p/"cohort.csv")
        need(read(p/"population.json")==r["population"],"population ledger")
        verify_population(clean,cohort,cfg,r["population"])
        verify_summaries(cohort,r["summary"],cfg,read(p/"crosscheck.json"))
        from recheck import reconcile_tests
        reconcile_tests(cohort,cfg,r["tests"])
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
