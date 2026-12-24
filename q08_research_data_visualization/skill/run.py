"""Run an explicit case recipe against actual files. Never guesses which endpoint to test."""
import sys,csv,math,shutil,traceback,time,json,re,collections,statistics
from pathlib import Path
from handoff import read,need,dump,sha,inside,versions
from records import save,prepare,table,decimal
def quantiles(x):
    if len(x)==1:return (x[0],)*3
    return statistics.quantiles(x,n=4,method="inclusive")
def describe(data,s):
    by=s.get("by",[]);fields=s["fields"];result=[]
    groups=collections.defaultdict(list)
    for r in data:groups[tuple(r[k] for k in by)].append(r)
    for group,rows in sorted(groups.items()):
        for k in fields:
            valid=[(r["_row"],float(decimal(r[k]))) for r in rows if r[k]!=""]
            z=[v for _,v in valid];n=len(z)
            item=dict(group=dict(zip(by,group)),field=k,unit=s.get("units",{}).get(k),n=n,missing=len(rows)-n,
                      source_rows=[a for a,b in valid])
            if n:
                q,m,t=quantiles(z);iqr=t-q
                item.update(min=min(z),q1=q,median=m,q3=t,max=max(z),iqr=iqr,mean=statistics.mean(z),sd=statistics.stdev(z) if n>1 else None,
                  outlier_rows=[i for i,v in valid if v<q-1.5*iqr or v>t+1.5*iqr] if n>=4 and iqr else None)
                need(math.isclose(math.fsum(z)/n,item["mean"],abs_tol=1e-12,rel_tol=1e-12),"mean cross-check")
            result.append(item)
    return result
def query(root,settings,out):
    rec=[]
    for i,q in enumerate(settings):
        rows,log=table(root,q)
        file=f"query_{i+1}.csv";save(out/file,rows)
        rec.append(dict(file=file,source=log,count=len(rows),purpose=q["purpose"],preview=rows[:5]))
        dump(out/"queries.json",rec)
    return rec
def quality_report(q,s):
    out=["# "+s["title"],"",s["purpose"],"",
         f"Input {q['input']} · retained {q['output']} · excluded {q['excluded']}.",
         f"Repeated key groups {len(q['duplicates'])}. The excluded table preserves original values.",
         "","|Field|Empty before|Empty after|Distinct after|Normalized or changed cells*|Flagged reasons|",
         "|---|---:|---:|---:|---:|---|"]
    for k,b in q["before"].items():
        a=q["after"][k];d=q["issues_by_field"].get(k,{})
        out.append(f"|{k}|{b['blank']}/{b['n']}|{a['blank']}/{a['n']}|{a['distinct']}|{q['changed_by_field'].get(k,0)}|{d}|")
    out+=["","* Counts are change events across the initial rows, including quarantined rows. Blank counts use the indicated stage denominator. Issue codes include nonblank sentinels.",""]
    return out
def panel_unit_check(cfg):
    """Validate the declared y units only for an explicit shared panel set.

    A panel set is a semantic comparison group.  Requiring one declared unit
    across that group prevents a visually tidy panel from silently comparing
    unlike quantities.  Standalone charts keep the original per-axis checks.
    """
    panel=cfg.get("panel_set")
    if panel is None:
        return None
    need(isinstance(panel,list) and panel,"panel_set must be a nonempty chart-id list")
    need(len(panel)==len(set(panel)),"panel_set contains duplicate chart id")
    charts=cfg.get("charts",[])
    by_id={c.get("id"):c for c in charts if isinstance(c,dict) and c.get("id")}
    units={}
    for name in panel:
        need(isinstance(name,str) and name in by_id,"panel_set references missing chart "+str(name))
        c=by_id[name];field=c.get("y")
        need(isinstance(field,str) and field,"panel_set chart requires a y field "+name)
        unit=cfg.get("rules",{}).get(field,{}).get("target_unit") or cfg.get("units",{}).get(field)
        need(isinstance(unit,str) and unit.strip(),"panel_set chart lacks declared y unit "+name)
        units[name]=unit.strip()
    distinct=sorted(set(units.values()))
    need(len(distinct)==1,"panel_set y units differ: "+", ".join(f"{k}={v}" for k,v in units.items()))
    return dict(chart_ids=panel,units=units,shared_unit=distinct[0])
def main(cfg,root,out):
    need(not out.exists() or not list(out.iterdir()),"choose an empty run directory")
    need(root.resolve()!=out.resolve() and root.resolve() not in out.resolve().parents,"separate output and source")
    out.mkdir(exist_ok=True,parents=True)
    start=time.perf_counter();stage="setup";stages=[]
    def checkpoint(s):
        nonlocal stage
        stage=s;stages.append(dict(start=s,elapsed_s=round(time.perf_counter()-start,4)))
        dump(out/"progress.json",dict(stage=s,state="running",stages=stages))
    try:
        dump(out/"recipe.json",cfg);dump(out/"versions.json",versions())
        source=Path(__file__).resolve().parent
        for f in source.glob("*.py"):shutil.copyfile(f,out/f.name)
        checkpoint("read_dictionary")
        evidence=[dict(file=a,sha256=sha(inside(root,a))) for a in cfg.get("references",[])]
        need(cfg["basis"] and cfg["purpose"],"record rules and source locator")
        dump(out/"references.json",dict(basis=cfg["basis"],files=evidence))
        checkpoint("import_and_clean")
        rows,q=prepare(cfg,root,out)
        text=quality_report(q,cfg)
        checkpoint("queries")
        sql=query(root,cfg.get("queries",[]),out)
        for r in sql:text.append(f"{r['purpose']} — {r['count']} records in {r['file']}.")
        summary=[];tests=[];plots=[];limits=list(cfg.get("limits",[]))
        panel_units=panel_unit_check(cfg)
        if panel_units:
            text += ["", "Shared panel unit check: "+panel_units["shared_unit"]+" across "+", ".join(panel_units["chart_ids"])+"."]
        # Separate storage corrections from any case-authorized analytical population.
        if any(k in cfg for k in ("describe","tests","charts")):
            checkpoint("cohort")
            need(not q["unresolved"] and not q["unresolved_keys"],"resolve flagged values or key conflicts before analysis; see quality.json")
            filters=cfg.get("filter_in",{})
            need(isinstance(filters,dict),"filter_in must map columns to lists")
            for k,values in filters.items():
                need(rows and k in rows[0] and isinstance(values,list) and values and
                     all(isinstance(v,str) for v in values),"filter_in needs a known column and a nonempty list of exact strings")
            def include(r):return all(r[k] in values for k,values in filters.items())
            selected=[r for r in rows if include(r)]
            need(selected,"empty selected population")
            if cfg.get("melt"):
                spec=cfg["melt"];m=[]
                for k in spec["columns"]:
                    for r in selected:
                        need(spec["variable"] not in r and spec["value"] not in r,"melt would overwrite")
                        m.append({**r,spec["variable"]:k,spec["value"]:r[k],"_row":r["_row"]+":"+k})
                selected=m
            need(selected,"empty analysis set")
            save(out/"cohort.csv",selected)
            text+=["",f"Analysis rows {len(selected)}. Filters and reshaping are recorded in recipe.json."]
            checkpoint("summary")
            for spec in cfg.get("describe",[]):summary+=describe(selected,spec)
            dump(out/"descriptive.json",summary)
            for d in summary:
                text.append(f"- {d['field']} {d['group']} · valid n={d['n']}, missing={d['missing']}, mean={d.get('mean')}, sample SD={d.get('sd')}, median={d.get('median')}, unit={d['unit']}.")
            if summary:text+=["","Linear quartiles. 1.5 IQR flags are descriptive only. No IQR call if n < 4 or IQR = 0."]
            if cfg.get("tests"):
                checkpoint("inference")
                from inference import infer
                tests=infer(selected,cfg);dump(out/"tests.json",tests)
                for d in tests:
                    if "n_pairs" in d:
                        text.append(f"Complete pairs {d['n_pairs']}, unmatched IDs {d['unmatched']}, eligible group counts before matching {d['eligible_n']}.")
                    text+=["",f"### {d['method']} · {d['outcome']} {d.get('levels','')}",d["selection"],d["design"],
                        f"n={d['n']}. {d['effect_name']} = {d['effect']}, {d['interval_level']:.1%} pointwise interval {d['ci']}. Response unit {d['unit']}.",
                        f"Statistic {d['statistic']}, df {d.get('df','not applicable')}, raw p {d['p']}, {d['adjust']} p {d['p_adjusted']}.",d["interpretation"]]
                    if d["ci"] is None:limits.append("Interval unavailable for "+d["outcome"])
            checkpoint("visualization")
            for c in cfg.get("charts",[]):
                from chart import chart
                for k in ("x","y"):
                    field=c.get(k)
                    if not field:continue
                    unit=cfg.get("rules",{}).get(field,{}).get("target_unit") or cfg.get("units",{}).get(field)
                    if unit:
                        axis="x" if c["kind"]=="hist" else k
                        need(re.search(r"(?<![A-Za-z0-9])"+re.escape(unit)+r"(?![A-Za-z0-9])",c[axis+"label"]),"axis lacks declared unit for "+field)
                need(c["id"] not in [r["name"] for r in plots],"repeated chart id")
                need(c["rationale"].strip() and c["caption"].strip(),"declare rationale and caption")
                if c["kind"]=="corr":
                    numeric={k for k,v in cfg.get("rules",{}).items() if v.get("type")=="number"}
                    need(set(c["fields"])<=numeric-set(cfg.get("key",[]))-set(cfg.get("categorical",[])),
                         "declare quantitative matrix fields, exclude identifiers and class codes")
                rec=chart(selected,c,out);plots.append(rec)
                limits.extend(rec["export_checks"].get("review",[]))
                dump(out/"figures.json",plots)
                text+=["",f"![{rec['name']}]({rec['name']}.png)",rec["caption"],c["rationale"]]
        checkpoint("report")
        text+=["","## Scope and source",cfg["basis"],"Only configured rules have been applied. Inspect changes.csv and quality.json before interpretation."]+["- "+x for x in limits]
        (out/"report.md").write_text("\n".join(text)+"\n",encoding="utf8")
        report=dict(input=read(out/"source.json"),basis=cfg["basis"],quality=q,queries=sql,summary=summary,tests=tests,charts=plots,limitations=limits,panel_units=panel_units,
            status="computed_pending_case_review",evidence=evidence)
        dump(out/"report.json",report)
        need(read(out/"report.json")["quality"]==read(out/"quality.json"),"report drift")
        dump(out/"progress.json",dict(state="computed_pending_case_review",stages=stages,seconds=round(time.perf_counter()-start,4)))
        dump(out/"hashes.json",{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
        print("Computed",q["input"],q["output"],len(summary),"summaries",len(tests),"tests",len(plots),"charts")
    except Exception as e:
        dump(out/"progress.json",dict(state="partial",failed=stage,error=type(e).__name__,reason=str(e),stages=stages))
        raise
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("recipe",type=Path);p.add_argument("--root",type=Path,default=Path("/input"))
    p.add_argument("--out",type=Path,default=Path("/app/work/run"))
    a=p.parse_args();main(read(a.recipe),a.root,a.out)
