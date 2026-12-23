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
    import design
    for name,h in files.items():need(sha(inside(p,name))==h,"file changed "+name)
    if design.verify_plan(p,root,files):return
    plan=read(p/"design.json")
    r=read(p/"report.json")
    import q9C
    expected=[] if plan["missing_margin_evidence"] else q9C.run(read(p/"recipe.json"),p,r)
    need(read(p/"equivalence.json")==expected,"equivalence replay mismatch")
    need(not plan["missing_margin_evidence"] or r["status"]=="partial","unavailable margin not disclosed")
    need({"report.json","report.md","quality.json","checkpoint.json","snapshot.csv","clean.csv","recipe.json"}<=set(files),"missing hashed artifacts")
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
    from verify_more import verify_run
    verify_run(p,raw,a,r,root)
    if (p/"cohort.csv").exists():
        table=tab(p/"cohort.csv");z={x["_row"]:x for x in table};need(len(z)==len(table),"cohort locator collision")
        for d in r["summary"]:
            subset=[x for x in table if all(x[k]==q for k,q in d["group"].items())]
            vals=[Decimal(x[d["field"]]) for x in subset if x[d["field"]]!=""]
            need(len(vals)==d["n"] and len(subset)==d["missing"]+d["n"],"cohort denominator")
            if vals:need(close(float(sum(vals)/len(vals)),d["mean"]),"recomputed mean")
        for t in r["tests"]:
            if t.get("status")=="not_estimable":continue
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
        for c in r["charts"]:
            g=read(p/c["ledger"]);cfg=g["config"];ids=g["omitted"][:]
            for m in g["series"]:
                ids+=m["rows"]
                if cfg["kind"] in ("time","line"):
                    absent=[x["_row"] for x in table if (not cfg.get("group") or x[cfg["group"]]==m["series"]) and x[cfg["y"]]=="" and x[cfg["x"]]!=""]
                    need(sorted(absent)==sorted(m["break_rows"]),"line bridges missing rows")
                if cfg["kind"] in ("line","scatter","time"):
                    from datetime import datetime
                    convert=datetime.fromisoformat if cfg["kind"]=="time" else float
                    need(m["x"]==[str(convert(z[k][cfg["x"]])) for k in m["rows"]],"horizontal coordinate mismatch")
                vals=[float(z[k][cfg["y"]]) for k in m["rows"]]
                need(vals==m["values"] and len(vals)==m["n"],"mark-to-row mismatch")
                if cfg.get("group"):need(all(z[k][cfg["group"]]==m["series"] for k in m["rows"]),"series swap")
                if "mean" in m:need(close(m["mean"],st.mean(vals)),"chart mean")
                if "quartiles" in m:need(close(m["quartiles"][1],st.median(vals)),"box center")
                if "counts" in m:
                    import numpy as np
                    need(sum(m["counts"])==len(vals) and np.histogram(vals,bins=m["edges"])[0].tolist()==m["counts"],"histogram")
            need(sorted(ids)==sorted(z),"omitted/double plotted rows")
    from brief import output
    need({"brief.zh.md","endpoints.json"}<=set(files),"untracked summary artifacts")
    cfg=read(p/"recipe.json")
    if "extension" in cfg or "extensions" in cfg:
        from bridge import attach
        need({"extension.json","extension.zh.md"}<=set(files),"missing verified extension")
        attach(cfg,p,r,verify=True)
    output(p,verify=True)
    print("Verified",len(files),"hashes, rows",len(raw),len(a),len(b),"tests",len(r["tests"]),"charts",len(r["charts"]))
def demonstration(p,root=None):
    check(p,root)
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
    parser.add_argument("run",type=Path)
    parser.add_argument("--example",action="store_true")
    parser.add_argument("--root",type=Path,help="reopen actual source and replay the declared read-only queries")
    args=parser.parse_args()
    (demonstration if args.example else check)(args.run,args.root)
