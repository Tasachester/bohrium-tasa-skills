"""Preserve population decisions and a version-pinned boundary before visualization."""
from collections import defaultdict
from pathlib import Path
import math
import shutil
import sqlite3
from handoff import need, dump, read, inside, sha, versions
from records import save

def select(rows,cfg,out):
    predicates=cfg.get("filter_in",{})
    need(isinstance(predicates,dict),"filter_in must be a mapping")
    for col,values in predicates.items():
        need(col in rows[0] and isinstance(values,list) and values and all(isinstance(x,str) for x in values),
             f"filter_in.{col} requires a nonempty list of exact strings")
    selected=[]; rejected=[]
    for row in rows:
        failed=[k for k,allowed in predicates.items() if row[k] not in allowed]
        if failed:
            rejected.append({"row":row["_row"],"failed":failed})
        else:
            selected.append(row)
    audit={"input":len(rows),"selected":len(selected),"filtered":rejected,"filters":predicates,
           "melt":cfg.get("melt"),"selected_rows":[r["_row"] for r in selected]}
    dump(out/"population.json",audit)
    need(selected,"empty selected population")
    if cfg.get("melt"):
        m=cfg["melt"];cols=m["columns"]; keys=(m["variable"],m["value"])
        need(isinstance(cols,list) and cols and len(set(cols))==len(cols)
             and set(cols)<=set(rows[0])-{"_row"},"duplicate, reserved or unknown melt columns")
        need(len(set(keys))==2 and all(k.strip() and k not in rows[0] for k in keys),"melt would overwrite")
        selected=[{**r,keys[0]:k,keys[1]:r[k],"_row":r["_row"]+":"+k} for k in cols for r in selected]
    need(len(set(r["_row"] for r in selected))==len(selected),"cohort locator collision")
    audit["analysis_rows"]=len(selected)
    dump(out/"population.json",audit)
    save(out/"cohort.csv",selected)
    return selected

def sql_crosscheck(rows,summary):
    """A second aggregation path, not a query against the organizer's source database."""
    result=[]
    indexes=defaultdict(list)
    for i,d in enumerate(summary):
        indexes[(tuple(d["group"]),d["field"])].append(i)
    db=sqlite3.connect(":memory:")
    try:
        for (group,field),idx in indexes.items():
            import json
            db.execute("CREATE TABLE calc (g TEXT NOT NULL, v REAL)")
            db.executemany("INSERT INTO calc VALUES (?,?)",
                           ((json.dumps({k:r[k] for k in group},sort_keys=True),
                             float(r[field]) if r[field]!="" else None) for r in rows))
            sql="SELECT g,COUNT(*),COUNT(v),AVG(v),MIN(v),MAX(v) FROM calc GROUP BY g ORDER BY g"
            aggregates={k:(a,b,c,d,e) for k,a,b,c,d,e in db.execute(sql)}
            need(set(aggregates)=={json.dumps(summary[i]["group"],sort_keys=True) for i in idx},"SQL group coverage")
            for i in idx:
                d=summary[i];n,valid,mean,lo,hi=aggregates[json.dumps(d["group"],sort_keys=True)]
                need((valid,n-valid)==(d["n"],d["missing"]),"SQL denominator mismatch")
                if valid:
                    need(lo==d["min"] and hi==d["max"] and
                         math.isclose(mean,d["mean"],rel_tol=1e-10,abs_tol=1e-11),"SQL summary drift")
                result.append(dict(pointer=f"/summary/{i}",field=field,group=d["group"],rows=n,
                                   valid=valid,mean=mean,min=lo,max=hi,sql=sql))
            db.execute("DROP TABLE calc")
    finally:
        db.close()
    return {"method":"Independent in-memory SQLite over cohort.csv semantics. Empty values mapped to NULL.",
            "checks":result,"tolerance":{"rel":1e-10,"abs":1e-11}}

def originals(cfg,root):
    names={cfg["source"]["file"],*cfg.get("references",[])}
    if cfg.get("check"): names.add(cfg["check"]["file"])
    for spec in cfg.get("queries",[]): names.add(spec["file"])
    for f in ("case.json","task.md"):
        if (root/f).is_file(): names.add(f)
    for n in list(names):
        if (root/n).suffix.lower() in (".db",".sqlite",".sqlite3"):
            need(not Path(str(inside(root,n))+"-wal").exists(),"use a consistent frozen database snapshot (WAL present)")
    return {n:sha(inside(root,n)) for n in sorted(names)}

def base(cfg):
    return {k:v for k,v in cfg.items() if k not in ("charts","title","limits")}

def seal(cfg,root,out,initial):
    need(initial==originals(cfg,root),"inputs changed during computation")
    files={p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()
           and p.name not in ("progress.json","recipe.json","checkpoint.json")}
    dump(out/"checkpoint.json",dict(stage="analysis",inputs=initial,files=files,recipe=base(cfg),versions=versions()))

def resume(cfg,root,out,prior,initial):
    prior=Path(prior).resolve()
    audit=read(inside(prior,"checkpoint.json"))
    need(audit.get("stage")=="analysis","no reusable analysis checkpoint")
    need(audit["inputs"]==initial and initial==originals(cfg,root),"inputs changed: recompute")
    need(audit["recipe"]==base(cfg),"upstream recipe changed: recompute")
    need(audit["versions"]==versions(),"software versions changed: recompute")
    need(all(sha(p)==audit["files"].get(p.name) for p in out.glob("*.py")),"program version changed: recompute")
    for name,h in audit["files"].items():
        need(name==Path(name).name and name not in ("recipe.json","progress.json","checkpoint.json"),"invalid checkpoint file")
        need(sha(inside(prior,name))==h,"changed checkpoint artifact "+name)
    for name,h in audit["files"].items():
        if not name.endswith(".py") and name!="versions.json":
            shutil.copyfile(prior/name,out/name)
            need(sha(out/name)==h,"failed checkpoint copy "+name)
    dump(out/"checkpoint.json",audit)
    dump(out/"resume.json",{"checkpoint_sha256":sha(prior/"checkpoint.json"),
                             "reused":sorted(audit["files"]),"rerun":["visualization","report"]})
