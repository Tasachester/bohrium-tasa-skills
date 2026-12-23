"""Pairwise complete correlation cells with a lossless membership ledger."""
import csv
import math
import warnings
import numpy as np
from handoff import need, dump, sha
from publication import setup, exports, luminance


def matrix(rows,c,out):
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    fields=c["fields"];name=c["id"];method=c.get("method","pearson")
    need(name.replace("-","").replace("_","").isalnum(),"invalid chart name")
    need(2<=len(fields)<=14 and len(set(fields))==len(fields),"need 2–14 unique measurements")
    need("_row" not in fields and not set(c.get("exclude",[])) & set(fields),"ID or categorical field in matrix")
    need(not c.get("group") and not c.get("levels"),"filter each cohort explicitly for a separate matrix")
    need(method in ("pearson","spearman"),"unsupported correlation")
    need(not any(k in c for k in ("limits","log_x","log_y","vmin","vmax")),"correlation scale is fixed to [-1,1]")
    labels=[c.get("labels",{}).get(f,f) for f in fields]
    need(len(set(labels))==len(fields) and all(labels),"non-unique or blank display name")
    floor=c.get("min_pairs",3)
    need(isinstance(floor,int) and floor>=2,"minimum pair count must be at least two")
    cells=[];grid=np.full((len(fields),len(fields)),np.nan)
    for i,x in enumerate(fields):
        for j,y in enumerate(fields[:i+1]):
            rr=[r for r in rows if r[x]!="" and r[y]!=""]
            a,b=([float(r[f]) for r in rr] for f in (x,y))
            need(all(math.isfinite(v) for v in a+b),"invalid pair")
            reason="insufficient" if len(rr)<floor else "constant" if min(len(set(a)),len(set(b)))==1 else None
            value=None
            if reason is None:
                if method=="spearman":
                    from scipy.stats import rankdata
                    a,b=rankdata(a),rankdata(b)
                value=float(np.corrcoef(a,b)[0,1])
                need(math.isfinite(value),"nonfinite correlation")
                grid[i,j]=grid[j,i]=value
            cells.append(dict(x=x,y=y,n=len(rr),value=value,reason=reason,rows=[r["_row"] for r in rr]))
    need(np.isfinite(grid).any(),"no estimable cells")
    fp=setup(c,[labels,c.get("panel")])
    mm=c.get("mm",[170,110])
    fig,ax=plt.subplots(figsize=np.asarray(mm)/25.4,layout="constrained")
    cmap=LinearSegmentedColormap.from_list("correlation",["#8C3610","#FAFAF6","#064970"])
    cmap.set_bad("#D6D9DE")
    mesh=ax.pcolormesh(np.ma.masked_invalid(grid),vmin=-1,vmax=1,cmap=cmap,edgecolor="white",linewidth=.6)
    mesh.set_gid("matrix-fills")
    ax.set_aspect("equal");ax.invert_yaxis()
    ticks=np.arange(len(fields))+.5
    ax.set_xticks(ticks,labels,rotation=c.get("rotate",45),ha="right")
    ax.set_yticks(ticks,labels)
    ax.tick_params(length=0)
    symbol="Pearson r" if method=="pearson" else "Spearman rho"
    bar=fig.colorbar(mesh,ax=ax,shrink=.8,ticks=[-1,-.5,0,.5,1])
    bar.set_label(symbol)
    need(mesh.get_clim()==(-1,1),"scale drift")
    if c.get("panel"):fig.suptitle(str(c["panel"]),x=.015,ha="left",fontweight="bold")
    texts=[]
    for cell in cells:
        i=fields.index(cell["x"]);j=fields.index(cell["y"]);r=cell["value"]
        for row,col in sorted({(i,j),(j,i)}):
            label=("NA" if r is None else f"{r:.2f}")+("\nn="+str(cell["n"]) if len(fields)<=7 else "")
            background=cmap.get_bad() if r is None else cmap((r+1)/2)
            ink="white" if luminance(background)<.179 else "black"
            texts.append(ax.text(col+.5,row+.5,label,va="center",ha="center",gid=f"value-{row}-{col}",
                        fontsize=max(c.get("font_pt",9)-1,c.get("min_font_pt",7)),
                        color=ink))
    stem=out/name
    with warnings.catch_warnings(record=True) as warnings_seen:
        warnings.simplefilter("always")
        fig.canvas.draw();renderer=fig.canvas.get_renderer()
        boxes=[a.get_window_extent(renderer) for a in texts]
        need(all(z.width<ax.bbox.width/len(fields) and z.height<ax.bbox.height/len(fields) for z in boxes),
             "matrix values collide; increase mm or split matrix")
        for tickset in (ax.get_xticklabels(),ax.get_yticklabels()):
            b=[t.get_window_extent(renderer) for t in tickset]
            need(not any(a.overlaps(b) for a,b in zip(b,b[1:])),"matrix labels overlap: abbreviate or rotate")
        files,proof=exports(fig,stem,c,[*labels,symbol,c.get("panel")])
        need(not any("Glyph" in str(w.message) or "constrained_layout" in str(w.message) for w in warnings_seen),
             "missing glyph or layout failure")
    plt.close(fig)
    cap=(c["caption"]+f" {symbol}, pairwise complete; {len(rows)} candidate records. "
         f"NA = constant or fewer than {floor} eligible pairs. Fixed scale -1 to 1; no causal inference. "
         +"Measurement key: "+", ".join(f"{k}: {f}" for k,f in zip(labels,fields))+".")
    (out/(name+".txt")).write_text(cap,encoding="utf8")
    csvpath=out/(name+".cells.csv")
    with csvpath.open("w",newline="",encoding="utf8") as f:
        writer=csv.DictWriter(f,fieldnames=["x","y","n","value","reason"],extrasaction="ignore")
        writer.writeheader();writer.writerows(cells)
    files[csvpath.name]=sha(csvpath)
    data=dict(config=c,caption=cap,cells=cells,limits=[-1,1],order=fields,labels=labels,
              artifacts=files,font_file=fp,export_checks=proof,method=method)
    from svgproof import inspect_svg
    data["svg_proof"]=inspect_svg(out/(name+".svg"),data)
    dump(out/(name+".marks.json"),data)
    return dict(name=name,caption=cap,caption_file=name+".txt",files=files,ledger=name+".marks.json",
                export_checks=proof,svg_proof=data["svg_proof"],cell_table=csvpath.name,n_unique_cells=len(cells),
                undefined=sum(t["value"] is None for t in cells),rationale=c["rationale"])
