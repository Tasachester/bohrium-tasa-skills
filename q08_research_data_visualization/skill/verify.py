"""Independent reconciliation on exported CSV, Markdown source values and chart ledgers."""
import sys,csv,math,statistics as st
from decimal import Decimal
from pathlib import Path
from handoff import need,sha,read,dump,inside
def tab(p):
    with p.open(encoding="utf-8",newline="") as f:return list(csv.DictReader(f))
def close(a,b):return math.isclose(a,b,abs_tol=1e-11,rel_tol=1e-10)
def check(p,root=None):
    p=Path(p);files=read(p/"hashes.json")
    need(set(files)>={"snapshot.csv","changes.csv","clean.csv","excluded.csv","report.json","quality.json","recipe.json","source.json","report.md","run.py","verify.py"},"incomplete run manifest")
    for k,h in files.items():need(sha(inside(p,k))==h,"file changed "+k)
    r=read(p/"report.json");q=r["quality"];raw=tab(p/"snapshot.csv");a=tab(p/"clean.csv");b=tab(p/"excluded.csv")
    ix={x["_row"]:dict(x) for x in raw};kept={x["_row"] for x in a};lost={x["_row"] for x in b}
    need(len(raw)==len(ix)==len(a)+len(b)==q["input"] and len(a)==q["output"] and len(b)==q["excluded"],"balance")
    need(not kept&lost and kept|lost==set(ix) and all(ix[x["_row"]]==x for x in b),"partitions")
    for c in tab(p/"changes.csv"):
        if c["reason"] in ("duplicate","key_conflict","missing_key","unknown_metric"):continue
        rec=ix[c["row"]];k=c["field"]
        need(rec[k]==c["before"],"stale prior value")
        rec[k]=c["after"]
    need(all(ix[x["_row"]]==x for x in a),"change journal cannot reconstruct clean table")
    for k,v in q["after"].items():
        need(v["blank"]==sum(not x[k].strip() for x in a),"blank count mismatch")
    recipe=read(p/"recipe.json")
    need(q==read(p/"quality.json") and r["input"]==read(p/"source.json"),"source or quality record drift")
    if root:
        sources=[r["input"],*r["evidence"],*(q["source"] for q in r["queries"])]
        if recipe.get("check"):sources.append(read(p/"reconcile.json")["database_or_table"])
        for s in sources:need(sha(inside(root,s["file"]))==s["sha256"],"changed source "+s["file"])
    if recipe.get("tests"):need(r["tests"]==read(p/"tests.json"),"test ledger drift")
    if recipe.get("charts"):
        need({"figures.json","cohort.csv","chart.py","publication.py","svgproof.py","recompute.py"}<=set(files),"missing figure resources")
        for entry in r["charts"]:
            name=entry["name"]
            if read(p/entry["ledger"])["config"].get("cvd"):
                from vision import check as preview
                vision=preview(p/name,verify=True)
                need(vision==entry.get("vision") and "vision.py" in files and
                     all(d["path"] in files for d in vision.values()),"color-vision evidence missing or stale")
            expected={name+ext for ext in (".png",".pdf",".svg",".gray.png")}
            need(expected<=set(entry["files"]) and {entry["ledger"],entry["caption_file"],*entry["files"]}<=set(files),"missing deliverable")
    if any(k in recipe for k in ("describe","tests","charts")):need((p/"cohort.csv").is_file(),"missing cohort")
    if (p/"cohort.csv").exists():
        table=tab(p/"cohort.csv");z={x["_row"]:x for x in table};need(len(z)==len(table),"cohort locator collision")
        predicates=recipe.get("filter_in",{})
        need(isinstance(predicates,dict) and all(isinstance(choices,list) and choices and
             all(isinstance(x,str) for x in choices) and a and k in a[0] for k,choices in predicates.items()),
             "invalid filter_in")
        expected=[row for row in a if all(row[k] in choices for k,choices in predicates.items())]
        if recipe.get("melt"):
            spec=recipe["melt"]
            expected=[{**row,spec["variable"]:field,spec["value"]:row[field],"_row":row["_row"]+":"+field}
                      for field in spec["columns"] for row in expected]
        need(table==expected,"cohort cannot be reconstructed")
        requests=[]
        for spec in recipe.get("describe",[]):
            by=spec.get("by",[])
            for group in sorted({tuple(row[k] for k in by) for row in table}):
                for field in spec["fields"]:requests.append((dict(zip(by,group)),field,spec.get("units",{}).get(field)))
        need(requests==[(s["group"],s["field"],s["unit"]) for s in r["summary"]],"summary grouping, units or coverage")
        for d in r["summary"]:
            subset=[x for x in table if all(x[k]==q for k,q in d["group"].items())]
            vals=[Decimal(x[d["field"]]) for x in subset if x[d["field"]]!=""]
            need(len(vals)==d["n"] and len(subset)==d["missing"]+d["n"],"cohort denominator")
            if vals:
                from recompute import quartiles
                nums=list(map(float,vals))
                need(min(nums)==d["min"] and max(nums)==d["max"] and close(d["q3"]-d["q1"],d["iqr"]),"range or IQR")
                flagged=[row["_row"] for row in subset if row[d["field"]] and not d["q1"]-1.5*d["iqr"]<=float(row[d["field"]])<=d["q3"]+1.5*d["iqr"]] if len(nums)>=4 and d["iqr"] else None
                need(flagged==d["outlier_rows"],"outlier list")
                need(close(float(sum(vals)/len(vals)),d["mean"]),"recomputed mean")
                need(close(st.stdev(nums),d["sd"]) if len(nums)>1 else d["sd"] is None,"sample SD mismatch")
                need(all(close(t,d[k]) for k,t in zip(("q1","median","q3"),quartiles(nums))),"summary quartile")
                need(d["source_rows"]==[x["_row"] for x in subset if x[d["field"]]!=""],"summary source rows")
        for t in r["tests"]:
            if t["method"]=="paired":
                u,v=[[float(z[k][t["outcome"]]) for k in part] for part in t["rows"]]
                need(len(u)==len(v)==t["n_pairs"]==t["df"]+1 and len(z)-2*len(u)==t["excluded"],"pair count")
                d=[a-b for a,b in zip(u,v)]
                need(close(st.mean(d),t["effect"]) and close(st.mean(d)*math.sqrt(len(d))/st.stdev(d),t["statistic"]),"paired difference")
            if t["method"] in ("welch","student"):
                u,v=[[float(z[k][t["outcome"]]) for k in part] for part in t["rows"]]
                diff=st.mean(u)-st.mean(v)
                need(close(diff,t["effect"]) and close(diff,(t["ci"][1]+t["ci"][0])/2),"effect or interval")
                need((t["p"]>=t["alpha"])==(t["ci"][0]<=0<=t["ci"][1]) or abs(t["p"]-t["alpha"])<1e-10,"two-sided test interval conflict")
        from recompute import verify_charts
        verify_charts(p,table,r,recipe)
        if recipe.get("charts"):
            from readout import publish
            need({"readout.py","readout.md","readout.json"}<=set(files),"missing chart readout")
            publish(p,r["charts"],verify=True)
        need(read(p/"descriptive.json")==r["summary"],"detached summary mismatch")
    from supplement import build as supplement_check
    supplement_check(p,recipe,r,verify=True)
    import hooks
    hooks.audit(p,recipe,r,root,verify=True)
    print("Verified",len(files),"hashes, rows",len(raw),len(a),len(b),"tests",len(r["tests"]),"charts",len(r["charts"]))
def demonstration(p):
    check(p)
    p=Path(p);raw=tab(p/"snapshot.csv");tested=tab(p/"clean.csv")
    need(len(raw)==14 and len(tested)==13 and [r["sample"].strip() for r in raw][-1]=="S13","example only")
    def values(rr):
        return [Decimal(x["reading"])/(1000 if x["unit"]=="mV" else 1) for x in rr if x["arm"]=="Test" and x["reading"] not in ("ND","")]
    u,v=values(raw),values(tested)
    need(len(u)==7 and len(v)==6 and sum(v)==33 and sum(u)==41,"example totals")
    print("Same source. Convert units only",len(u),str(sum(u)/len(u)),"+ dictionary deduplication",len(v),str(sum(v)/len(v)))
if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("run",type=Path);parser.add_argument("--root",type=Path);parser.add_argument("--example",action="store_true")
    args=parser.parse_args()
    if args.example:demonstration(args.run)
    else:check(args.run,args.root)
