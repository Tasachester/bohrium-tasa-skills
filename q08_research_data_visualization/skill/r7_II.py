"""Rebuild the mapping from original measurement to displayed group, n, interval and mark."""
import csv,io,json,math,statistics as st,datetime
from xml.etree import ElementTree as ET
from handoff import need,read
from records import table
from hooks import evidence
def prepare(c,s,cfg):
    for key in ("x","y","group","panel","error"):
        if key in s:need(s[key]==c.get(key),"brief disagrees with chart "+key)
    if c.get("error") or c["kind"] in ("bar","mean"):
        need("error" in s and s["error"] in ("sd","sem","ci95","none"),"explicit interval definition required")
        if s["error"] in ("sem","ci95"):need(s.get("design")=="independent","independent units not confirmed")
    if "unit" in s:
        y=c["y"];u=cfg.get("rules",{}).get(y,{}).get("target_unit") or cfg.get("units",{}).get(y)
        need(s["unit"]==u,"case unit mismatch")
    need(s.get("missing_group","omit") in ("omit","reject"),"unknown missing group policy")
def close(a,b):
    need(math.isclose(a,b,rel_tol=1.e-10,abs_tol=1.e-10),"recalculated statistic mismatch")
def review(out,root,cfg,specs,rows,verify):
    with (out/"snapshot.csv").open(encoding="utf8",newline="") as f:raw=list(csv.DictReader(f))
    source=read(out/"source.json")
    if root:
        original,meta=table(root,cfg["source"])
        need(raw==original and source==meta,"source does not reproduce snapshot")
    origin={r["_row"]:r for r in raw}
    fieldmap={v:k for k,v in source["mapping"].items()}
    rows_by_id={r["_row"]:r for r in rows}
    panels={v["id"]:v for v in read(out/"panels.json")["panels"]} if cfg.get("panel_set") else {}
    result={};stats=[];mean_marks=iter(read(out/"marks.json"))
    for c in cfg["charts"]:
        name=c["id"];s=specs[name];kind=c["kind"]
        d=read(out/(name+".marks.json"));note=(out/(name+".txt")).read_text(encoding="utf8")
        need(note==d["caption"],"detached caption")
        if kind=="corr":
            result[name]=dict(cells=d["cells"],fields={f:fieldmap.get(f,f) for f in c["fields"]},trace=source["file"])
            continue
        g,x,y=c.get("group"),c.get("x"),c["y"]
        keys=[k for k in (g,x,y) if k]
        missing={r["_row"]:[k for k in keys if not r[k]] for r in rows if not all(r[k] for k in keys)}
        if s.get("missing_group")=="reject":need(not any(g in fields for fields in missing.values()),"missing group forbidden by brief")
        need(list(missing)==d["omitted"] and f"Omitted for required fields: {len(missing)}." in note,"omission mismatch")
        unit=s.get("unit",cfg.get("units",{}).get(y))
        need(not unit or unit in note,"caption unit mismatch")
        xml=ET.parse(out/(name+".svg"));idx={e.get("id"):e for e in xml.iter() if e.get("id")}
        if c.get("panel"):need(any(c["panel"]=="".join(t.itertext()).strip() for t in xml.iterfind(".//{*}text")),"panel letter missing")
        panel=panels.get(name)
        if panel:need(panel["letter"]==c.get("panel",panel["letter"]) and panel["title"]==c["ylabel"],"panel title or letter")
        result[name]=dict(source=source["file"],sha256=source["sha256"],panel=c.get("panel"),unit=unit,missing=missing,groups=[])
        for j,sr in enumerate(d["series"]):
            group=sr["series"];mark="mark-"+str(j)
            subset=[r for r in rows if r["_row"] not in missing and (not g or r[g]==group)]
            if kind=="time":subset.sort(key=lambda r:datetime.datetime.fromisoformat(r[x]))
            elif kind=="line":subset.sort(key=lambda r:float(r[x]))
            ids=[r["_row"] for r in subset];vals=[float(r[y]) for r in subset];n=len(ids)
            need(mark in idx and ids==sr["rows"] and vals==sr["values"] and n==sr["n"] and f"{group or 'All'} (n={n})" in note,"missing series, n or observations")
            points=[]
            for i,rec in enumerate(subset):
                pos,_,melted=rec["_row"].partition(":")
                rawrow=origin[pos]
                def column(k):
                    if k in fieldmap:return k
                    if melted and k in (cfg["melt"]["value"],cfg["melt"]["variable"]):return melted
                    raise ValueError("unresolved derived field "+k)
                cells={k:dict(field=fieldmap[column(k)],raw=rawrow[column(k)],value=rec[k]) for k in keys}
                points.append(dict(source_row=pos,cohort_row=rec["_row"],index=i,fields=cells))
            record=dict(mark=mark,series=group,n=n,observations=points)
            summary=dict(figure=name,panel=c.get("panel"),series=group,mark=mark,field=y,unit=unit,n=n,omitted_in_figure=len(missing),mode=c.get("error") or kind,mean=None,half_width=None,lower=None,upper=None,q1=None,median=None,q3=None,rows="|".join(ids))
            if kind in ("mean","bar"):
                mode=s["error"];mu=math.fsum(vals)/n;h=0.
                if mode!="none":
                    need(n>1,"interval needs replicate units")
                    h=math.sqrt(math.fsum((v-mu)**2 for v in vals)/(n-1))
                    if mode!="sd":h/=math.sqrt(n)
                    if mode=="ci95":
                        from scipy.special import stdtrit
                        h*=float(stdtrit(n-1,.975))
                    record["error"]="error-"+str(j)
                    need(record["error"] in idx,"missing SVG error bar")
                    summary.update(half_width=h,lower=mu-h,upper=mu+h)
                summary["mean"]=mu
                ledger=next(mean_marks,None)
                need(ledger and (ledger["name"],ledger["group"],ledger["mode"],ledger["rows"])==(name,group,mode,ids),"detached mean record")
                need(ledger["unit"] in (None,unit) and mode==sr["error"],"statistic units or mode")
                for field,value in dict(mean=mu,lower=mu-h,upper=mu+h).items():
                    close(sr[field],value);close(ledger[field],value)
                if panel:
                    gg=panel["groups"][j]
                    need(gg["n"]==n and gg["rows"]==ids and gg["label"]==group,"panel population mismatch")
                    for k,v in zip(["mean","low","high"],[mu,mu-h,mu+h]):close(gg[k],v)
            elif kind=="box":
                q1,median,q3=st.quantiles(vals,n=4,method="inclusive") if n>1 else vals*3
                ok=[v for v in vals if q1-1.5*(q3-q1)<=v<=q3+1.5*(q3-q1)]
                lower=min([q1]+ok);upper=max([q3]+ok)
                for v,w in zip([*sr["quartiles"],*sr["whiskers"]],[q1,median,q3,lower,upper],strict=True):close(v,w)
                summary.update(lower=lower,upper=upper,q1=q1,median=median,q3=q3)
                from svgproof import points as path
                _,bottom=path(idx["data-frame"])[0];_,top=path(idx["data-frame"])[2]
                def sy(v):
                    a,b=d["ylim"]
                    if c.get("log_y"):a,b,v=map(math.log,[a,b,v])
                    return bottom+(top-bottom)*(v-a)/(b-a)
                for key,expected in [("whisker-low",[q1,lower]),("whisker-high",[q3,upper]),("median",[median,median]),("quartile",[q1,q1,q3,q3])]:
                    ref=key+"-"+str(j);coords=path(idx[ref])
                    need(len(coords)>=len(expected) and all(abs(pt[1]-sy(v))<1.e-4 for pt,v in zip(coords,expected)),"SVG box or whisker drift")
                    record[key]=ref
            elif kind=="hist":
                import bisect
                edges=sr["edges"]
                for point,v in zip(points,vals):point["bin"]=min(len(edges)-2,bisect.bisect_right(edges,v)-1)
                record["edges"]=edges;record["counts"]=sr["counts"]
            else:
                summary.update(lower=min(vals),upper=max(vals))
            record["statistics"]=summary
            stats.append(summary);result[name]["groups"].append(record)
    need(next(mean_marks,None) is None,"unmatched mean record")
    files=evidence(out,"lineage.json",result,verify)
    if stats:
        mem=io.StringIO();w=csv.DictWriter(mem,fieldnames=list(stats[0]),lineterminator="\n")
        w.writeheader();w.writerows(stats);f=out/"statistics.csv"
        if not verify:f.write_text(mem.getvalue(),encoding="utf-8-sig")
        need(f.read_text(encoding="utf-8-sig")==mem.getvalue(),"statistical table drift")
        files.append(f.name)
    return files
