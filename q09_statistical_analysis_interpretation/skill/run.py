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
    need(isinstance(by,list) and isinstance(fields,list) and fields and
         len(fields)==len(set(fields)) and len(by)==len(set(by)) and
         set(fields+by)<=set(data[0])-{"_row"},"invalid summary fields or grouping")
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
        try:
            rows,log=table(root,q)
            if "expected_rows" in q:
                need(len(rows)==q["expected_rows"],f"query {i+1}: unexpected row count")
            file=f"query_{i+1}.csv";save(out/file,rows,[*log["mapping"].values(),"_row"])
            rec.append(dict(file=file,source=log,count=len(rows),purpose=q["purpose"],preview=rows[:5]))
            dump(out/"queries.json",rec)
        except Exception as exc:
            dump(out/"query-failure.json",dict(index=i+1,file=q.get("file"),sql=q.get("sql"),reason=str(exc),
                 status="failed",completed=i))
            raise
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

def narrative(cfg,report):
    """Render from verified numeric values only. Never substitute a prior run's text."""
    text=quality_report(report["quality"],cfg)
    for r in report["queries"]:
        text.append(f"{r['purpose']} — {r['count']} records in {r['file']}.")
    if report.get("population"):
        pop=report["population"]
        text+=["",f"Before filtering: {pop['input']}; selected {pop['selected']}; "
                  f"filtered out {len(pop['filtered'])}; analysis rows {pop['analysis_rows']}. "
                  "See population.json for excluded rows and reshape decisions."]
    if report.get("mirror"):
        mirror=report["mirror"]
        text.append(f"Mirror match: {mirror['match']}. Surplus occurrences: source {mirror['only_source']}, "
                    f"mirror {mirror['only_check']}. See reconcile.json.")
    text.extend([report["quality"]["key_policy"],
                 f"Identical-content groups retained: {len(report['quality']['repeated_content'])}. No automatic deletion by content."])
    summary=report["summary"]
    for i,d in enumerate(summary):
        text.append(f"- {d['field']} {d['group']} · valid n={d['n']}, missing={d['missing']}, mean={d.get('mean')}, "
                    f"sample SD={d.get('sd')}, median={d.get('median')}, unit={d['unit']}. "
                    f"Range [{d.get('min')}, {d.get('max')}], IQR={d.get('iqr')}, "
                    f"flagged n={len(d['outlier_rows']) if d.get('outlier_rows') is not None else 'not evaluated'}. "
                    f"[report.json#/summary/{i}; source_rows in cohort.csv]")
    if summary:text+=["","Linear quartiles. 1.5 IQR flags are descriptive only. No IQR call if n < 4 or IQR = 0. "
                         "SQL cross-checks in crosscheck.json use the analytic population, not the raw database."]
    for i,d in enumerate(report["tests"]):
        if d.get("status")=="not_estimable":
            text.extend(["",f"### {d['method']} · {d['outcome']} {d.get('levels')}",
                         f"Not estimable: {d['reason']}. Family {d['family']} retains {d['family_size']} planned tests."])
            continue
        if "n_pairs" in d:
            text.append(f"Complete pairs {d['n_pairs']}, unmatched IDs {d['unmatched']}, eligible group counts before matching {d['eligible_n']}.")
        label=f"{d['group']}={d['stratum']}" if "stratum" in d else d.get("levels","")
        text+=["",f"### {d['method']} · {d['outcome']} {label}",d["selection"],d["design"],
               f"n={d['n']}. {d['effect_name']} = {d['effect']}, {d['interval_level']:.1%} pointwise interval {d['ci']}. Response unit {d['unit']}.",
               f"Statistic {d['statistic']}, df {d.get('df','not applicable')}, raw p {d['p']}, {d['adjust']} p {d['p_adjusted']}.",d["interpretation"],
               f"Source rows and diagnostics: report.json#/tests/{i}."]
        if "scope" in d:
            text.extend([f"Analysis denominators: {d['scope']}. Family size {d['family_size']}.",
                         "Diagnostics: "+str(d["diagnostics"])])
        else:
            text.append("Diagnostics: "+str({k:d[k] for k in ("normality","brown_forsythe","residual_normality") if k in d}))
        if d.get("warning"):text.append(d["warning"])
        text.extend(d.get("warnings",[]))
        if d["method"]=="ols":
            text.append(f"Other terms: {d['covariates']}, references {d['references']}. {d['covariance']} SE. R²={d['r2']:.6g}. Influence flags: {len(d['influence'])}.")
    for c,rec in zip(cfg.get("charts",[]),report["charts"]):
        text+=["",f"![{rec['name']}]({rec['name']}.png)",rec["caption"],c["rationale"],f"Mark sources: {rec['ledger']}."]
    if report.get("check_failure"):
        f=report["check_failure"]
        text+=["",f"数据库镜像核对未完成：{f['file']} 在 {f['operation']} 阶段失败，原因为 {f['reason']}。主源已独立保留，未用镜像补造或替换观测；请修复数据库后重跑核对。"]
    text+=["","## Scope and source",cfg["basis"],
           "Only configured rules have been applied. Inspect changes.csv and quality.json before interpretation."]+["- "+x for x in report["limitations"]]
    return "\n".join(text)+"\n"

def main(cfg,root,out,resume_from=None):
    import stages
    need(not out.exists() or not list(out.iterdir()),"choose an empty run directory")
    need(root.resolve()!=out.resolve() and root.resolve() not in out.resolve().parents,"separate output and source")
    out.mkdir(exist_ok=True,parents=True)
    start=time.perf_counter();stage="setup";history=[]
    def checkpoint(s):
        nonlocal stage
        stage=s;history.append(dict(start=s,elapsed_s=round(time.perf_counter()-start,4)))
        dump(out/"progress.json",dict(stage=s,state="running",stages=history))
    try:
        dump(out/"recipe.json",cfg);dump(out/"versions.json",versions())
        source=Path(__file__).resolve().parent
        for f in source.glob("*.py"):shutil.copyfile(f,out/f.name)
        checkpoint("read_dictionary")
        need(cfg["basis"] and cfg["purpose"] and cfg["title"],"record title, rules and source locator")
        checkpoint("import_and_clean")
        initial=stages.originals(cfg,root)
        case_summary={}
        if (root/"case.json").is_file():
            case=read(inside(root,"case.json"))
            case_summary=dict(case_id=case["case_id"],sha256=initial["case.json"],output_contract=case.get("output_contract",{}))
            dump(out/"case_contract.json",case_summary)
            need(cfg.get("case_id",case["case_id"])==case["case_id"],"case_id mismatch")
        checkpoint("predeclare_design")
        import design
        plan=design.audit(cfg,root)
        dump(out/"design.json",plan)
        if plan["status"]=="blocked":
            design.pause(plan,cfg,root,out,case_summary,history)
            return
        analysis=any(k in cfg for k in ("describe","tests","charts","extension","extensions"))
        if resume_from:
            checkpoint("validate_checkpoint")
            stages.resume(cfg,root,out,resume_from,initial)
            if cfg.get("charts"):need((out/"cohort.csv").is_file(),"no existing cohort: recompute")
        else:
            evidence=[dict(file=a,sha256=initial[a]) for a in cfg.get("references",[])]
            dump(out/"references.json",dict(basis=cfg["basis"],files=evidence))
            rows,q=prepare(cfg,root,out)
            checkpoint("queries")
            query(root,cfg.get("queries",[]),out)
            summary=[];tests=[]
            if analysis:
                checkpoint("cohort")
                need(not q["unresolved"] and not q["unresolved_keys"],"resolve flagged values or key conflicts before analysis; see quality.json")
                selected=stages.select(rows,cfg,out)
                checkpoint("summary")
                for spec in cfg.get("describe",[]):
                    for k in spec["fields"]:
                        target=cfg.get("rules",{}).get(k,{}).get("target_unit")
                        need(not target or spec.get("units",{}).get(k)==target,"summary unit differs from dictionary")
                    summary+=describe(selected,spec)
                dump(out/"crosscheck.json",stages.sql_crosscheck(selected,summary))
                if cfg.get("tests"):
                    checkpoint("inference")
                    from inference import infer
                    tests=infer(selected,cfg)
            dump(out/"descriptive.json",summary)
            dump(out/"tests.json",tests)
            checkpoint("seal_analysis")
            stages.seal(cfg,root,out,initial)
        checkpoint("visualization")
        q=read(out/"quality.json")
        plots=[]
        if cfg.get("charts"):
            from chart import chart
            with (out/"cohort.csv").open(encoding="utf8",newline="") as stream:
                selected=list(csv.DictReader(stream))
            for c in cfg["charts"]:
                need(c["id"] not in [r["name"] for r in plots],"repeated chart id")
                plots.append(chart(selected,c,out))
        checkpoint("report")
        tests=read(out/"tests.json");summary=read(out/"descriptive.json")
        limits=list(cfg.get("limits",[]))
        for d in tests:
            if d.get("status")=="not_estimable":
                limits.append(f"{d['method']} {d['outcome']}: {d['reason']}. Unavailable test retained in family, no observed p.")
            elif d["ci"] is None:limits.append("Interval unavailable for "+d["outcome"])
        if q["unresolved"] or q["unresolved_keys"]:limits.append("Cleaning flags unresolved; do not use for inference")
        def optional(name,default):return read(out/name) if (out/name).exists() else default
        mirror=optional("reconcile.json",None)
        check_failure=optional("check-failure.json",None)
        if mirror and not mirror["match"]:limits.append("Reported source mismatch: "+cfg["check"]["difference_reason"])
        if check_failure:
            limits.append(f"数据库镜像核对失败（{check_failure['file']}）：{check_failure['reason']}。主分析未使用该镜像，修复后应重跑核对。")
        state="partial" if check_failure or q["unresolved"] or q["unresolved_keys"] or any(d["ci"] is None for d in tests) else "computed_pending_case_review"
        report=dict(case=case_summary,input=read(out/"source.json"),basis=cfg["basis"],quality=q,queries=optional("queries.json",[]),
                    summary=summary,tests=tests,charts=plots,limitations=limits,population=optional("population.json",None),
                    mirror=mirror,status=state,evidence=read(out/"references.json")["files"])
        if check_failure:
            report["check_failure"]=check_failure
        import q9A
        dump(out/"jackknife.json",q9A.run(cfg,out,report))
        import q9B
        dump(out/"simultaneous.json",q9B.run(cfg,out,report))
        import q9C
        if plan["missing_margin_evidence"]:
            state=report["status"]="partial"
            report["limitations"].append("请补充原任务中有意义的预设等效界值、单位和出处。主分析保留，等效族暂停。")
            dump(out/"equivalence.json",[])
        else:
            dump(out/"equivalence.json",q9C.run(cfg,out,report))
        if "extension" in cfg or "extensions" in cfg:
            from bridge import attach
            attach(cfg,out,report)
            state=report["status"]
        dump(out/"report.json",report)
        (out/"report.md").write_text(narrative(cfg,report),encoding="utf8")
        from brief import output
        output(out)
        need(read(out/"report.json")["quality"]==read(out/"quality.json"),"report drift")
        need(initial==stages.originals(cfg,root),"source changed before delivery")
        dump(out/"progress.json",dict(state=state,stages=history,seconds=round(time.perf_counter()-start,4)))
        dump(out/"hashes.json",{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
        print(state,q["input"],q["output"],len(summary),"summaries",len(tests),"tests",len(plots),"charts")
    except Exception as e:
        dump(out/"progress.json",dict(state="partial",failed=stage,error=type(e).__name__,reason=str(e),stages=history))
        raise
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("recipe",type=Path);p.add_argument("--root",type=Path,default=Path("/input"))
    p.add_argument("--out",type=Path,default=Path("/app/work/run"))
    p.add_argument("--resume-from",type=Path,help="reuse sealed analysis; only charts, title and limits can change")
    a=p.parse_args();main(read(a.recipe),a.root,a.out,a.resume_from)
