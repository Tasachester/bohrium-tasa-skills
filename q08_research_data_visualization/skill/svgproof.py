"""Inspect plotted SVG coordinates, independent of Matplotlib's artist transforms."""
import datetime
import hashlib
import math
import re
from xml.etree import ElementTree as ET
from handoff import need


def points(element):
    path=element.find(".//{*}path")
    need(path is not None,"missing SVG path")
    d=path.attrib["d"]
    return [(float(x),float(y)) for x,y in re.findall(r"[ML]\s+([-.+eE0-9]+)\s+([-.+eE0-9]+)",d)]


def check_matrix(index,d):
    from matplotlib.colors import LinearSegmentedColormap,to_hex
    from publication import luminance
    n=len(d["order"])
    fills=index["matrix-fills"].findall(".//{*}path")
    need(len(fills)==n*n,"SVG matrix coverage")
    palette=LinearSegmentedColormap.from_list("matrix_check",["#8C3610","#FAFAF6","#064970"])
    contrasts=[]
    def fill(el):
        match=re.search(r"fill:\s*(#[0-9a-fA-F]{6})",el.get("style",""))
        return match.group(1).lower() if match else "#000000"
    for cell in d["cells"]:
        r=cell["value"]
        label="NA" if r is None else f"{r:.2f}"
        expected=[label]+([f"n={cell['n']}"] if n<=7 else [])
        color="#d6d9de" if r is None else to_hex(palette((r+1)/2))
        i,j=(d["order"].index(cell[k]) for k in ("x","y"))
        for row,col in {(i,j),(j,i)}:
            texts=index[f"value-{row}-{col}"].findall(".//{*}text")
            need([t.text for t in texts]==expected,"SVG correlation label or count")
            need(fill(fills[row*n+col])==color,"SVG matrix fill")
            for t in texts:
                lo,hi=sorted((luminance(fill(t)),luminance(color)))
                contrasts.append((hi+.05)/(lo+.05))
    need(min(contrasts)>=4.5,"matrix text contrast")
    return dict(cells=n*n,min_text_contrast=round(min(contrasts),3))


def inspect_svg(path,d):
    index={e.get("id"):e for e in ET.parse(path).iter() if e.get("id")}
    kind=d["config"]["kind"]
    if kind=="corr":return check_matrix(index,d)
    frame=points(index["data-frame"])
    left,bottom=frame[0];right,top=frame[2]
    need(left<right and top<bottom,"invalid SVG frame")
    def fraction(v,axis):
        a,b=d[axis+"lim"]
        if d["scales"]["xy".index(axis)]=="log":
            v,a,b=map(math.log10,[v,a,b])
        return (v-a)/(b-a)
    errors=[]
    def compare(expected,actual):
        need(len(expected)==len(actual),"SVG point count")
        for (x,y),(u,v) in zip(expected,actual):
            ex=left+fraction(x,"x")*(right-left)
            ey=bottom+fraction(y,"y")*(top-bottom)
            errors.append(max(abs(ex-u),abs(ey-v)))
    for i,s in enumerate(d["series"]):
        g=index[f"mark-{i}"]
        if kind=="bar":
            compare([(i-.305,0),(i+.305,0),(i+.305,s["mean"]),(i-.305,s["mean"])],points(g))
        elif kind=="hist":
            edges=s["edges"];expected=[(edges[0],0)]
            for a,b,k in zip(edges,edges[1:],s["counts"]):expected.extend([(a,k),(b,k)])
            compare(expected+[(edges[-1],0)],points(g))
        else:
            from matplotlib.colors import to_hex
            uses=g.findall(".//{*}use")
            actual=[(float(u.get("x")),float(u.get("y"))) for u in uses]
            need(all("fill: "+to_hex(s["color"]) in u.get("style","") for u in uses),"SVG marker color")
            if kind=="mean":expected=[(i,s["mean"])]
            elif kind=="box":
                xs=[i+(int(hashlib.sha256(k.encode()).hexdigest()[:8],16)/2**32-.5)*.32 for k in s["rows"]]
                expected=list(zip(xs,s["values"]))
            else:
                if kind=="time":
                    from matplotlib.dates import date2num
                    xs=date2num([datetime.datetime.fromisoformat(t) for t in s["x"]])
                else:xs=list(map(float,s["x"]))
                expected=list(zip(xs,s["values"]))
            compare(expected,actual)
        if kind in ("bar","mean") and s["error"]!="none":
            compare([(i,s["lower"]),(i,s["upper"])],points(index[f"error-{i}"]))
    need(errors and max(errors)<.01,"SVG coordinate mismatch")
    from binding import audit
    return dict(positions=len(errors),max_error_pt=round(max(errors),6),tolerance_pt=.01,semantic=audit(index,d))
