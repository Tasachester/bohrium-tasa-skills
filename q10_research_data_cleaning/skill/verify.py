"""Independent checks on saved evidence. Optionally reproduce in a fresh, isolated directory."""
import argparse,collections,csv,decimal,json,subprocess,sys,tempfile
from pathlib import Path
from decimal import Decimal as D
from handoff import need,sha,read,inside
decimal.getcontext().prec=160
decimal.getcontext().traps[decimal.Inexact]=True

def tab(p):
    with p.open(encoding="utf-8",newline="") as f:
        r=csv.DictReader(f,strict=True)
        need(r.fieldnames and len(set(r.fieldnames))==len(r.fieldnames),"CSV headers")
        rows=list(r)
    need(not any(None in x or None in x.values() for x in rows),"CSV shape")
    return rows

def check(p,root=None,rerun=False):
    p=Path(p);files=read(p/"hashes.json")
    need(set(files)>={"snapshot.csv","clean.csv","excluded.csv","changes.csv","cells.csv","decisions.csv",
                      "report.json","quality.json","source.json","recipe.json","rules.json","report.md","field_audit.csv","metric_audit.csv"},"incomplete manifest")
    for k,h in files.items():need(sha(inside(p,k))==h,"file changed "+k)
    report=read(p/"report.json");q=read(p/"quality.json");cfg=read(p/"rules.json")
    from records import resolve,compiled_rules,normalized,clean,null_map,require_key_types
    from publish import project
    from eligibility import produce
    need({"eligibility.csv","eligibility.json","eligibility.py"}<=set(files),"missing numeric dispositions")
    need(produce(p,verify=True)==report["eligibility"],"numeric dispositions disagree with report")
    recipe=read(p/"recipe.json")
    import context10
    if root:need(read(p/"input-lock.json")==context10.context(recipe,root),"case or source digest changed")
    import provenance
    provenance.produce(p,verify=True)
    import transcription
    transcription.produce(p,verify=True)
    if root or not recipe.get("metric",{}).get("catalog"):
        need(resolve(recipe,root)==cfg,"compiled rule drift")
    expected_exports=project(p,cfg.get("exports"),verify=True)
    need(report["exports"]==expected_exports and all(x["path"] in files for x in expected_exports),"projection record drift")
    need(q==report["quality"] and report["input"]==read(p/"source.json"),"report or sources drift")
    raw=tab(p/"snapshot.csv");a=tab(p/"clean.csv");b=tab(p/"excluded.csv")
    compiled=compiled_rules(cfg,list(raw[0]))
    data={x["_row"]:x.copy() for x in raw};kept={x["_row"] for x in a};lost={x["_row"] for x in b}
    need(len(raw)==len(data)==len(a)+len(b)==q["input"] and len(a)==q["output"] and len(b)==q["excluded"],"balance")
    need(not kept&lost and kept|lost==set(data) and all(data[x["_row"]]==x for x in b),"partitions")
    need(q["disposition"]==dict(kept=[x["_row"] for x in a],excluded=[x["_row"] for x in b]),"row IDs")
    rows=tab(p/"decisions.csv");dec={s["row"]:s for s in rows}
    identity=list(cfg.get("key",[]))
    if cfg.get("revision",{}).get("id"):identity.append(cfg["revision"]["id"])
    require_key_types(report["input"],identity)
    from records import _mapped_rows
    aa,bb,edits,ledger,replayed,groups=clean(raw,cfg,null_map(report["input"]),_mapped_rows(report["input"],"absent_rows"))
    need(aa==a and bb==b and edits==tab(p/"changes.csv"),"replayed partitions or source corrections differ")
    need(replayed==rows and groups==q["duplicates"] and ledger==tab(p/"cells.csv"),"replayed decisions or cell evidence differ")
    if any("glyphs" in r for r in cfg.get("rules",{}).values()) or any("glyphs" in r or any("glyphs" in v for v in r.get("columns",{}).values()) for r in (cfg.get("metric") or {}).get("by_name",{}).values()):
        import glyphs10
        glyphs10.produce(p,cfg,root,verify=True)
    if "column_roles" in cfg or "roles" in (cfg.get("metric") or {}):
        import roles10
        roles10.produce(p,cfg,root,verify=True)
    if "roster" in cfg:
        import roster10
        roster10.produce(p,cfg,root,verify=True)
    if "group_qc" in cfg:
        import groups10
        groups10.produce(p,cfg,root,verify=True)
    if "balance_report" in cfg:
        import relations10
        relations10.produce(p,cfg,verify=True)
    from versions10 import publish_history
    need({"impact.json","lineage.csv"}<=set(files),"missing revision evidence")
    if cfg.get("revision"):need("version_cells.csv" in files,"missing transition table")
    publish_history(p,cfg,raw,rows,ledger,q,verify=True)
    need(len(rows)==len(data) and set(dec)==set(data),"decision coverage")
    for i,s in dec.items():
        need(s["disposition"]==("kept" if i in kept else "excluded") and bool(s["reasons"])==(i in lost),"exclusion reason")
    need(q["unresolved"]==[s for s in rows if s["review"] and s["row"] in kept],"review reconciliation")
    if cfg.get("revision"):
        ranks_set=set(cfg["revision"]["rank"])
        for c in ledger:
            if c["field"] in ranks_set and "missing_or_invalid_key" not in dec[c["row"]]["reasons"].split(";"):
                need(c["category"]=="valid" and D(c["before"])==D(c["after"]),"invalid source rank")
    for g in q["duplicates"]:
        ids=g["rows"];group=[dec[i] for i in ids]
        need(all(s["group"]==g["group"] and json.loads(s["key"])==g["key"] and s["survivor"]==g["survivor"] for s in group),"group identity")
        expected=set(ids) if g["policy"]=="flag" else {g["survivor"]} if g["survivor"] else set()
        if g["policy"]=="revision":
            ranks={i:tuple(D(data[i][f]) for f in cfg["revision"]["rank"]) for i in ids}
            highest=max(ranks.values())
            winners=[i for i in ids if ranks[i]==highest]
            need(winners==[g["survivor"]],"winner differs from source precedence")
            if dec[winners[0]]["disposition"]=="excluded":
                need("superseded" not in dec[winners[0]]["reasons"].split(";"),"winner marked superseded")
                expected=set()
        need(set(ids)&kept==expected,"duplicate resolution")
    need(q["duplicate_groups"]==sum(g["equal"] for g in q["duplicates"]) and q["conflict_groups"]==sum(not g["equal"] for g in q["duplicates"]),"group counts")
    original={(x["_row"],k):v for x in raw for k,v in x.items() if k!="_row"}
    events={}
    for c in tab(p/"changes.csv"):
        if c["field"]=="@rule":
            need(c["reason"] in (dec[c["row"]]["reasons"]+";"+dec[c["row"]]["review"]).split(";"),"untracked relationship QC")
            continue
        if c["field"]=="@key" and c["reason"] in ("duplicate","key_conflict","missing_key"):continue
        i,k=c["row"],c["field"]
        need(data[i][k]==c["before"] and (i,k) not in events,"stale or repeated edit")
        data[i][k]=c["after"];events[i,k]=c
    need(all(data[x["_row"]]==x for x in a),"change journal cannot reconstruct retained data")
    cells=tab(p/"cells.csv");lookup={(x["row"],x["field"]):x for x in cells}
    need(len(cells)==len(lookup)==len(original) and set(lookup)==set(original),"cell coverage")
    fields=collections.defaultdict(list);metrics=collections.defaultdict(list)
    for (i,k),z in lookup.items():
        fields[k].append(z)
        if z["kind"]=="number":metrics[z["metric"],k,z["target_unit"]].append(z)
        need(z["before"]==original[i,k] and z["after"]==data[i][k],"cell evidence differs from replay")
        need((z["reason"]=="ok")==((i,k) not in events),"missing or extra event")
        if (i,k) in events:need(all(events[i,k][t]==z[t] for t in ("reason","action","before","after")),"event mismatch")
        if z["category"]=="missing" or z["action"]=="null":need(not z["after"],"invented value")
        if z["action"]=="quarantine":need(i in lost,"quarantine leak")
        if (z["category"]=="missing" or z["reason"]=="below_limit") and z["unit_column"]:
            rule=compiled.get(z["metric"],cfg.get("rules",{}))[k]
            col=rule["unit_column"]
            actual=normalized(original[i,col],cfg.get("rules",{}).get(col,{}))
            need(actual==z["unit"] and original[i,col]==z["raw_unit"],"unit for missing observation")
            if actual not in rule["factors"]:
                blocked=rule.get("actions",{}).get("unknown_unit","quarantine")=="quarantine"
                need((not blocked or i in lost) and k+":unknown_unit" in
                     dec[i]["reasons" if blocked else "review"].split(";"),"untracked unit at missing token")
        if z["converted"]:
            rule=compiled.get(z["metric"],cfg.get("rules",{}))[k]
            from records import numstr
            text=normalized(original[i,k],rule)
            if rule.get("inline_units"):
                import r10A
                text,conflict=r10A.split(text,rule,z["unit"])
                need(not conflict,"redundant unit conflict")
            need(text==z["token"] and D(numstr(text,rule))==D(z["parsed"]),"numeric token / original mismatch")
            need(z["unit_column"]==rule.get("unit_column","") and z["target_unit"]==rule.get("target_unit",""),"unit declaration")
            factor=D(1);offset=D(0)
            if z["unit_column"]:
                u=z["unit_column"];raw_unit=original[i,u]
                unit=normalized(raw_unit,cfg.get("rules",{}).get(u,{}))
                need(z["raw_unit"]==raw_unit and z["unit"]==unit,"original unit")
                factor=D(str(rule["factors"][unit]));offset=D(str(rule.get("unit_offsets",{}).get(unit,0)))
            scale=D(str(rule.get("scale",1)))
            need(D(z["factor"])==factor*scale and D(z["offset"])==offset*scale+D(str(rule.get("offset",0))),"rule conversion mismatch")
            need(z["minimum"]==str(rule.get("min","")) and z["maximum"]==str(rule.get("max","")),"range declaration")
            n=D(z["parsed"])*D(z["factor"])+D(z["offset"])
            need(n==D(z["converted"]),"conversion arithmetic")
            outside=bool((z["minimum"] and n<D(z["minimum"])) or (z["maximum"] and n>D(z["maximum"])))
            noninteger=rule.get("integer",False) and n!=n.to_integral_value()
            need(noninteger==(z["reason"]=="noninteger") and (outside and not noninteger)==(z["reason"]=="range"),"QC bounds")
            if i in kept and z["after"] and z["category"] in ("valid","outlier"):
                need(D(z["after"])==n,"stored value")
                if z["unit_column"]:need(data[i][z["unit_column"]]==z["target_unit"],"stored unit")
    def verify_counts(sub,z):
        retained=[c for c in sub if c["row"] in kept]
        missing=sum(c["category"]=="missing" for c in sub)
        nulls=sum(not c["after"].strip() for c in retained)
        need(z["input"]==len(sub) and z["output"]==len(retained),"field denominators")
        need(z["input_missing"]==missing and z["input_blank"]+z["input_missing_codes"]==missing and z["output_blank"]==nulls,"field missing")
        need(z["input_missing_rate"]==missing/len(sub) and z["output_blank_rate"]==(nulls/len(retained) if retained else None),"field rates")
        need(z["output_valid"]==sum(c["category"]=="valid" for c in retained),"valid count")
        need(z["output_valid_zero"]==sum(c["category"]=="valid" and c["kind"]=="number" and D(c["after"])==0 for c in retained),"valid zero count")
        for code,key in [("outlier","range_violations"),("invalid","invalid"),("censored","censored")]:
            need(z[key]==sum(c["category"]==code for c in sub),key)
        need(z["changed_cells"]==sum(c["before"]!=c["after"] for c in sub),"changed count")
    need(set(fields)==set(q["field_audit"]),"field coverage")
    need(collections.Counter((z["metric"],z["field"],z["target_unit"]) for z in q["metric_audit"])==collections.Counter(metrics.keys()),"metric coverage")
    for k,v in q["field_audit"].items():
        verify_counts(fields[k],v)
        for stage,table in [("before",raw),("after",a)]:
            n=sum(not x[k].strip() for x in table)
            need(q[stage][k]["blank"]==n and q[stage][k]["n"]==len(table),"blank count mismatch")
    for z in q["metric_audit"]:verify_counts(metrics[z["metric"],z["field"],z["target_unit"]],z)
    for fname,items in [("metric_audit.csv",q["metric_audit"]),("field_audit.csv",[dict(field=k,**{j:v for j,v in item.items() if j not in ("reasons","actions")}) for k,item in q["field_audit"].items()])]:
        need(tab(p/fname)==[{k:"" if v is None else str(v) for k,v in x.items()} for x in items],"ledger drift "+fname)
    from audit import markdown,summarize
    rebuilt=json.loads(json.dumps(summarize(raw,a,b,rows,cells,groups,None)))
    if cfg.get("revision"):
        from versions10 import ACCOUNTING
        rebuilt["accounting"]=ACCOUNTING
    rebuilt["history"]=q["history"]  # independently replayed by publish_history above
    if "review11" in cfg:
        import review11
        review11.artifacts(p,cfg,rebuilt,verify=True)
    need(q==rebuilt,"quality details disagree with source replay")
    need(report["basis"]==cfg["basis"] and report["limitations"]==list(cfg.get("limits",[]))
         and report["uncertainty"]==q["alerts"],"report scope or uncertainty drift")
    import q10A,q10B,q10C
    for name,engine in (("limits",q10A),("undo",q10B),("collisions",q10C)):
        path=name+".json"
        expected=json.loads(json.dumps(engine.run(cfg,p,report)))
        need(path in files and read(p/path)==expected,"recomputed evidence mismatch "+path)
    need(markdown(q,cfg)==(p/"report.md").read_text(encoding="utf-8"),"Markdown drift")
    if root:
        src=report["input"]
        from records import combine
        raw_again,trace=combine(Path(root),cfg)
        need(raw_again==raw and trace==src,"snapshot does not match declared original input")
        additional=[v["source"] for v in report["queries"]]
        if cfg.get("check"):additional.append(read(p/"reconcile.json")["database_or_table"])
        for s in [*src.get("partitions",{"source":src}).values(),*report["evidence"],*additional,*([cfg["catalog_evidence"]] if cfg.get("catalog_evidence") else [])]:
            need(sha(inside(root,s["file"]))==s["sha256"],"changed source "+s["file"])
    if rerun:
        need(root,"provide original --root for a fresh rerun")
        with tempfile.TemporaryDirectory() as tmp:
            replica=Path(tmp)/"replica"
            # Run this installed Skill, not code from an untrusted artifact.
            proc=subprocess.run([sys.executable,"-B",str(Path(__file__).with_name("run.py")),str(p/"recipe.json"),"--root",str(root),"--out",str(replica)])
            need(proc.returncode==(0 if a else 2),"rerun failed")
            for name,h in files.items():
                if name not in ("progress.json","versions.json") and not name.endswith(".py"):
                    need(sha(replica/name)==h,"nonreproducible "+name)
    import panel10
    need(panel10.assemble(p)==read(p/"disposition-summary.json"),"partition report differs")
    import r10B
    need((p/"quality-review.html").read_text(encoding="utf8")==r10B.make(p),"readable report differs")
    print("Verified",len(files),"hashes; rows",len(raw),len(a),len(b),"; cells",len(cells),"; key groups",len(q["duplicates"]))

def demonstration(p):
    raw=tab(p/"snapshot.csv");tested=tab(p/"clean.csv")
    need(len(raw)==14 and len(tested)==13 and [r["sample"].strip() for r in raw][-1]=="S13","example only")
    def values(rr):
        return [D(x["reading"])/(1000 if x["unit"]=="mV" else 1) for x in rr if x["arm"]=="Test" and x["reading"] not in ("ND","")]
    u,v=values(raw),values(tested)
    need(len(u)==7 and len(v)==6 and sum(v)==33 and sum(u)==41,"example totals")
    print("Synthetic only. Unit conversion alone: 7 Test readings; dictionary-aware: 6. One non-detection preserved.")

if __name__=="__main__":
    arg=argparse.ArgumentParser();arg.add_argument("run",type=Path);arg.add_argument("--example",action="store_true")
    arg.add_argument("--root",type=Path);arg.add_argument("--rerun",action="store_true")
    args=arg.parse_args();check(args.run,args.root,args.rerun)
    if args.example:demonstration(args.run)
