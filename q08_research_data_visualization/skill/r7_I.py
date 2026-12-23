"""Bind the question and declared measurement scales to visible encoding, including line topology."""
from handoff import need,read
from hooks import evidence
from xml.etree import ElementTree as ET
import re,datetime,math
def prepare(c,s,cfg):
    goal=s["goal"];x=c.get("x");y=c.get("y");g=c.get("group")
    rules=cfg.get("rules",{})
    numeric={k for k,r in rules.items() if r.get("type")=="number"}-set(cfg.get("categorical",[]))-set(cfg.get("key",[]))
    date=rules.get(x,{}).get("type")=="date"
    for field in ("x","y","group"):
        if field in s:need(c.get(field)==s[field],"unexpected field "+field)
    if goal=="trend":
        need(date or x in numeric,"trend requires a date or quantitative x")
        options=["time" if date else "line"]
        concept="Ordered x positions preserve measured spacing. A category axis would distort intervals."
    elif goal=="association":
        if c.get("fields"):
            need(set(c["fields"])<=numeric,"non-quantitative matrix fields")
            options=["corr"]
        else:
            need(x in numeric and x!=y,"association needs two distinct quantitative fields")
            options=["scatter"]
        concept="Paired measurements. A connecting line would impose an order."
    elif goal=="distribution":
        options=["box","hist"] if g else ["hist","box"]
        concept="Quartiles with raw points or counts on common bins. An average alone hides the spread."
    elif goal=="comparison":
        need(g,"comparison requires a grouping field")
        options=["mean","bar"] if s.get("error") is not None else ["box"]
        if options[0]=="mean":
            need(c.get("error",s["error"])==s["error"],"comparison error definition")
            c["error"]=s["error"]
        concept="Separate groups at labelled positions. No line between unordered groups."
    else:raise ValueError("unrecognized research goal")
    if c["kind"]=="auto":c["kind"]=options[0]
    need(c["kind"] in options,"chart incompatible with research goal")
    need(c["kind"]=="corr" or y in numeric,"non-quantitative response")
    if c.get("log_x"):need(c["kind"] in ("scatter","line"),"log x needs a quantitative axis")
    if c.get("log_y"):need(c["kind"] not in ("bar","hist"),"logarithm would hide the zero baseline")
    if "limits" in c:
        lo,hi=c["limits"];need(lo<hi and (not c.get("log_y") or lo>0),"invalid or inverted axis")
        if c["kind"] in ("bar","hist"):need(lo<=0<=hi,"bar/count must include zero")
    if "max_gap_days" in s:
        gap=s["max_gap_days"]
        need(c["kind"]=="time" and isinstance(gap,(float,int)) and math.isfinite(gap) and gap>0,"invalid time gap")
        c["_gap_days"]=gap
        note=f"Lines also break across intervals longer than {gap:g} days."
        if note not in c["caption"]:c["caption"]+=" "+note
    else:need("_gap_days" not in c,"gap must be explicitly requested")
    c["_audit_line"]=c["kind"] in ("line","time")
    if concept not in c["rationale"]:c["rationale"]+=" "+concept
def split(c,xs,ys):
    import numpy as np
    if not c.get("_gap_days"):return xs,ys
    xx=[];yy=[]
    for x,y in zip(xs,ys):
        if xx and (x-xx[-1]).total_seconds()>86400*c["_gap_days"]:
            xx.append(xx[-1]+(x-xx[-1])/2);yy.append(np.nan)
        xx.append(x);yy.append(y)
    return xx,np.array(yy)
def review(out,root,cfg,specs,rows,verify):
    result={}
    for c in cfg["charts"]:
        name=c["id"];spec=specs[name];d=read(out/(name+".marks.json"));kind=c["kind"]
        item=dict(goal=spec["goal"],kind=kind,why=c["rationale"],group=c.get("group"),x=c.get("x"),y=c.get("y"),fields=c.get("fields"),scales=d.get("scales"),lines=[])
        result[name]=item
        if kind=="corr":continue
        for axis in "xy":
            lo,hi=d[axis+"lim"]
            need(lo<hi and (not c.get("log_"+axis) or lo>0),"invalid final limits")
        if kind in ("bar","hist"):need(d["ylim"][0]<=0<=d["ylim"][1],"baseline clipped")
        if kind not in ("time","line"):continue
        index={e.get("id"):e for e in ET.parse(out/(name+".svg")).iter()}
        x,y,g=c["x"],c["y"],c.get("group");gap=spec.get("max_gap_days")
        convert=datetime.datetime.fromisoformat if kind=="time" else float
        for j,series in enumerate(d["series"]):
            subset=sorted((r for r in rows if not g or r[g]==series["series"]),key=lambda r:convert(r[x]))
            expected=[];events=[];last=None;missing=False
            for r in subset:
                if not r[y]:missing=True;continue
                t=convert(r[x])
                delta=None if last is None else (t-last).total_seconds()/86400 if kind=="time" else t-last
                reason="first" if last is None else "missing" if missing else "gap" if gap and delta>gap else "continuous"
                op="L" if reason=="continuous" else "M"
                expected.append(op);events.append(dict(row=r["_row"],x=r[x],step=delta,reason=reason,op=op))
                last=t;missing=False
            art=index["mark-"+str(j)];path=art.find("{*}path")
            need(path is not None,"missing line")
            vertices=re.findall(r"([ML])\s+([-.+eE0-9]+)\s+([-.+eE0-9]+)",path.get("d"))
            markers=art.findall(".//{*}use")
            need([v[0] for v in vertices]==expected and len(vertices)==len(markers),"SVG line connectivity disagrees with observations")
            need(all(abs(float(u.get(a))-float(v[i]))<1e-4 for u,v in zip(markers,vertices) for i,a in enumerate("xy",1)),"line not at observations")
            item["lines"].append(dict(series=series["series"],maximum_days=gap,segments=expected.count("M"),events=events))
    return evidence(out,"encoding.json",result,verify)
