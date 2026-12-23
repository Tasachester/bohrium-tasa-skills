"""Run one attributed, declared cleaning recipe. Keep partial evidence on failure."""
import argparse,shutil,time
from pathlib import Path
from handoff import read,need,dump,sha,inside,versions
from records import save,prepare,table
from audit import markdown

def main(cfg,root,out):
    need(not out.exists() or not list(out.iterdir()),"choose an empty run directory")
    need(not out.resolve().is_relative_to(root.resolve()),"separate output and source")
    out.mkdir(exist_ok=True,parents=True)
    start=time.perf_counter();stages=[]
    def checkpoint(s):
        stages.append(dict(start=s,elapsed_s=round(time.perf_counter()-start,4)))
        dump(out/"progress.json",dict(stage=s,state="running",stages=stages))
    try:
        checkpoint("setup")
        dump(out/"recipe.json",cfg);dump(out/"versions.json",versions())
        source=Path(__file__).resolve().parent
        for f in source.glob("*.py"):shutil.copyfile(f,out/f.name)
        import context10
        initial=context10.context(cfg,root)
        dump(out/"input-lock.json",initial)
        checkpoint("read_dictionary")
        refs=[dict(file=a,sha256=sha(inside(root,a))) for a in cfg.get("references",[])]
        need(cfg["basis"] and cfg["purpose"] and cfg["title"],"record scope, rules and source locator")
        need(not any(cfg.get(k) for k in ("describe","tests","charts")), "aggregate repairs only; no pooling, imputation or population inference")
        dump(out/"references.json",dict(basis=cfg["basis"],files=refs))
        checkpoint("import_and_clean")
        rows,q=prepare(cfg,root,out)
        checkpoint("numeric_cell_disposition")
        from eligibility import produce
        use=produce(out)
        if "balance_report" in cfg:
            import relations10
            relations10.produce(out,read(out/"rules.json"))
        if any("glyphs" in r for r in cfg.get("rules",{}).values()) or any("glyphs" in r or any("glyphs" in v for v in r.get("columns",{}).values()) for r in (cfg.get("metric") or {}).get("by_name",{}).values()):
            import glyphs10
            glyphs10.produce(out,read(out/"rules.json"),root)
        if "column_roles" in cfg or "roles" in (cfg.get("metric") or {}):
            import roles10
            roles10.produce(out,read(out/"rules.json"),root)
        if "roster" in cfg:
            import roster10
            roster10.produce(out,read(out/"rules.json"),root)
        if "group_qc" in cfg:
            import groups10
            groups10.produce(out,read(out/"rules.json"),root)
        import provenance
        provenance.produce(out)
        import transcription
        transcription.produce(out)
        checkpoint("queries")
        sql=[]
        for i,req in enumerate(cfg.get("queries",[]),1):
            data,log=table(root,req)
            need(len(data)==req.get("expected_rows",len(data)),f"query {i}: unexpected row count")
            name=f"query_{i}.csv";save(out/name,data,[*log["mapping"].values(),"_row"])
            sql.append(dict(file=name,source=log,count=len(data),purpose=req["purpose"]))
            dump(out/"queries.json",sql)
        checkpoint("project_case_columns")
        from publish import project
        exports=project(out,cfg.get("exports"))
        checkpoint("report")
        (out/"report.md").write_text(markdown(q,cfg),encoding="utf8")
        state="computed_pending_case_review" if rows else "partial_no_retained_rows"
        report=dict(input=read(out/"source.json"),basis=cfg["basis"],quality=q,queries=sql,limitations=list(cfg.get("limits",[])),
                    status=state,evidence=refs,uncertainty=q["alerts"],exports=exports,eligibility=use)
        import q10A
        dump(out/"limits.json",q10A.run(read(out/"rules.json"),out,report))
        import q10B
        dump(out/"undo.json",q10B.run(read(out/"rules.json"),out,report))
        import q10C
        dump(out/"collisions.json",q10C.run(read(out/"rules.json"),out,report))
        dump(out/"report.json",report)
        import panel10
        dump(out/"disposition-summary.json",panel10.assemble(out))
        import r10B
        (out/"quality-review.html").write_text(r10B.make(out),encoding="utf8",newline="\n")
        need(read(out/"report.json")["quality"]==read(out/"quality.json"),"report drift")
        dump(out/"progress.json",dict(state=state,stages=stages,seconds=round(time.perf_counter()-start,4)))
        need(initial==context10.context(cfg,root),"input changed during execution")
        dump(out/"hashes.json",{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()})
        print(state,"input",q["input"],"kept",q["output"],"excluded",q["excluded"],"review",len(q["unresolved"]))
        if not rows:raise SystemExit(2)
    except Exception as e:
        dump(out/"progress.json",dict(state="partial",failed=stages[-1]["start"] if stages else "setup",
            error=type(e).__name__,reason=str(e),stages=stages))
        raise

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("recipe",type=Path);p.add_argument("--root",type=Path,default=Path("/input"))
    p.add_argument("--out",type=Path,default=Path("/app/work/run"))
    a=p.parse_args();main(read(a.recipe),a.root,a.out)
