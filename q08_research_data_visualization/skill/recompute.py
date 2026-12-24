"""Reconstruct figure claims from cohort.csv without calling the plotting routines."""
import bisect
import csv
import datetime
import math
import statistics as st
from handoff import need, read, sha, inside
from publication import PALETTE,MARKERS,STYLES,HATCHES,preflight


def close(a,b):return math.isclose(a,b,abs_tol=1e-10,rel_tol=1e-9)


def quartiles(vals):
    return st.quantiles(vals,n=4,method="inclusive") if len(vals)>1 else vals*3


def ranks(vals):
    ordered=sorted(vals)
    return [(bisect.bisect_left(ordered,v)+bisect.bisect_right(ordered,v)+1)/2 for v in vals]


def matrix_check(p,rows,c,d):
    fields=c["fields"]
    names=[c.get("labels",{}).get(k,k) for k in fields]
    need(d["order"]==fields and d["labels"]==names and d["limits"]==[-1,1],"wrong matrix scale or order")
    need(d["method"]==c.get("method","pearson"),"correlation method")
    pairs=[(x,y) for i,x in enumerate(fields) for y in fields[:i+1]]
    need(pairs==[(t["x"],t["y"]) for t in d["cells"]],"missing or duplicate matrix cell")
    with (p/(c["id"]+".cells.csv")).open(encoding="utf8",newline="") as f:
        tab=list(csv.DictReader(f))
    need(len(tab)==len(pairs),"cell CSV length")
    for (x,y),cell,exported in zip(pairs,d["cells"],tab):
        subset=[r for r in rows if r[x] and r[y]]
        need(cell["rows"]==[r["_row"] for r in subset] and cell["n"]==len(subset),"matrix denominator")
        a,b=([float(r[k]) for r in subset] for k in (x,y))
        reason="insufficient" if len(subset)<c.get("min_pairs",3) else "constant" if len(set(a))==1 or len(set(b))==1 else None
        need(cell["reason"]==reason,"matrix NA reason")
        if reason:need(cell["value"] is None,"invalid correlation filled")
        else:
            if d["method"]=="spearman":a,b=ranks(a),ranks(b)
            need(close(st.correlation(a,b),cell["value"]),"independent correlation mismatch")
        need(all(exported[k]==("" if cell[k] is None else str(cell[k])) for k in ("x","y","n","reason","value")),
             "matrix CSV drift")
    return [*names,"Pearson r" if d["method"]=="pearson" else "Spearman rho",c.get("panel")]


def series_check(rows,c,d):
    x=c.get("x");y=c["y"];g=c.get("group");kind=c["kind"]
    eligible=[r for r in rows if all(r[k] for k in (x,y,g) if k)]
    want={r["_row"] for r in eligible}
    need(d["omitted"]==[r["_row"] for r in rows if r["_row"] not in want],"unjustified omission")
    levels=c.get("levels",sorted({r[g] for r in eligible})) if g else [""]
    need([e["series"] for e in d["series"]]==levels and (not g or set(levels)=={r[g] for r in eligible}),"level order or count")
    need(d["scales"]==["log" if c.get("log_"+a) else "linear" for a in "xy"],"axis type")
    ymin,ymax=d["ylim"];xmin,xmax=d["xlim"]
    if kind in ("bar","hist"):need(ymin<=0<=ymax,"zero baseline")
    for i,mark in enumerate(d["series"]):
        cohort=[r for r in eligible if not g or r[g]==levels[i]]
        val=datetime.datetime.fromisoformat if kind=="time" else float
        if kind in ("time","line"):cohort.sort(key=lambda r:val(r[x]))
        need(mark["rows"]==[r["_row"] for r in cohort] and mark["n"]==len(cohort),"plotted row selection")
        values=[float(r[y]) for r in cohort]
        need(values==mark["values"],"plotted y values")
        need(mark["color"]==c.get("colors",PALETTE)[i],"series colour")
        if kind not in ("bar","hist"):need(mark["marker"]==MARKERS[i],"marker")
        if kind=="bar":need(mark["hatch"]==HATCHES[i],"bar pattern")
        if kind in ("line","time","hist"):need(mark["linestyle"]==STYLES[i%4],"line style")
        shown=values
        if kind in ("scatter","time","line"):
            xx=[val(r[x]) for r in cohort]
            need([str(z) for z in xx]==mark["x"],"plotted x values")
            if kind=="time":
                from matplotlib.dates import date2num
                xx=date2num(xx)
            need(xmin<=min(xx)<=max(xx)<=xmax,"horizontal clipping")
            if kind!="scatter":
                absent=[r for r in rows if (not g or r[g]==levels[i]) and not r[y] and r[x]]
                need([r["_row"] for r in absent]==mark["break_rows"] and
                     [str(val(r[x])) for r in absent]==mark["breaks"],"bridged missing visit")
        if kind=="hist":
            edges=mark["edges"]
            if isinstance(c.get("bins"),list):need(edges==c["bins"],"bin specification")
            need(edges==d["series"][0]["edges"] and xmin<=edges[0] and edges[-1]<=xmax,"inconsistent or clipped bins")
            counts=[0]*(len(edges)-1)
            for v in values:
                need(edges[0]<=v<=edges[-1],"value outside bins")
                j=min(len(counts)-1,bisect.bisect_right(edges,v)-1);counts[j]+=1
            need(mark["counts"]==counts,"incorrect histogram cells")
            shown=counts
        if kind=="box":
            q=quartiles(values);width=1.5*(q[2]-q[0])
            need(all(close(a,b) for a,b in zip(q,mark["quartiles"])) and len(mark["quartiles"])==3,"incorrect quartiles")
            whiskers=[min([q[0]]+[v for v in values if v>=q[0]-width]),
                      max([q[2]]+[v for v in values if v<=q[2]+width])]
            need(len(mark["whiskers"])==2 and all(close(a,b) for a,b in zip(whiskers,mark["whiskers"])),"whisker drift")
        if kind in ("bar","mean"):
            mean=st.mean(values);n=len(values);error=c["error"]
            half=0 if error=="none" else st.stdev(values)
            if error in ("sem","ci95"):half/=math.sqrt(n)
            if error=="ci95":
                from scipy.stats import t
                half*=t.isf(.025,n-1)
            need(mark["error"]==error and close(mean,mark["mean"]) and close(mean-half,mark["lower"])
                 and close(mean+half,mark["upper"]),"wrong mean or error endpoints")
            shown=[mean-half,mean+half]
        need(ymin<=min(shown)+1e-9 and max(shown)<=ymax+1e-9,"vertical clipping")
    return [c["xlabel"],c["ylabel"],c.get("panel"),*levels]


def verify_charts(p,rows,report,recipe):
    charts=report["charts"]
    need(len(charts)==len(recipe.get("charts",[])),"missing figure")
    panel=recipe.get("panel_set")
    if panel is not None:
        need(isinstance(panel,list) and panel,"panel_set must be a nonempty chart-id list")
        need(len(panel)==len(set(panel)),"panel_set contains duplicate chart id")
        by_id={c.get("id"):c for c in recipe.get("charts",[]) if isinstance(c,dict) and c.get("id")}
        units={}
        for name in panel:
            need(isinstance(name,str) and name in by_id,"panel_set references missing chart "+str(name))
            field=by_id[name].get("y")
            need(isinstance(field,str) and field,"panel_set chart requires a y field "+name)
            unit=recipe.get("rules",{}).get(field,{}).get("target_unit") or recipe.get("units",{}).get(field)
            need(isinstance(unit,str) and unit.strip(),"panel_set chart lacks declared y unit "+name)
            units[name]=unit.strip()
        distinct=sorted(set(units.values()))
        need(len(distinct)==1,"panel_set y units differ: "+", ".join(f"{k}={v}" for k,v in units.items()))
        need(report.get("panel_units")==dict(chart_ids=panel,units=units,shared_unit=distinct[0]),"shared panel unit ledger")
    if charts:need(charts==read(p/"figures.json"),"chart index drift")
    for entry,c in zip(charts,recipe.get("charts",[])):
        name=c["id"]
        need(entry["name"]==name and entry["ledger"]==name+".marks.json","figure index")
        d=read(inside(p,entry["ledger"]))
        need(d["config"]==c,"mark configuration drift")
        labels=matrix_check(p,rows,c,d) if c["kind"]=="corr" else series_check(rows,c,d)
        from svgproof import inspect_svg
        need(inspect_svg(p/(name+".svg"),d)==entry["svg_proof"]==d["svg_proof"],"SVG proof drift")
        need(entry["rationale"]==c["rationale"] and entry["caption_file"]==name+".txt","figure description")
        if c["kind"]=="corr":
            need(entry["n_unique_cells"]==len(d["cells"]) and entry["undefined"]==sum(x["reason"] is not None for x in d["cells"]),"matrix summary")
        else:
            need(entry["n_plotted"]==len(rows)-len(d["omitted"]) and entry["omitted_count"]==len(d["omitted"]),"figure counts")
            need(entry["encoding"]=={k:c.get(k) for k in ("x","y","group","kind")},"encoding drift")
            need(entry["readability"]==d["readability"],"readability drift")
        need(entry["caption"]==d["caption"]==inside(p,name+".txt").read_text(encoding="utf8"),"standalone caption drift")
        need(d["artifacts"]==entry["files"] and all(sha(inside(p,k))==v for k,v in entry["files"].items()),"wrong chart asset")
        measured=preflight(p/name,c,labels)
        need(measured==entry["export_checks"]==d["export_checks"],"physical export mismatch")
