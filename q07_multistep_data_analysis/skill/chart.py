"""Renderer with mark-to-row ledger and physical export checks."""
import math,hashlib,datetime,warnings
from handoff import sha,need,dump
import numpy as np
def chart(rows,c,out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.font_manager as fm
    import matplotlib.ticker as ticker
    from PIL import Image
    kind=c["kind"];x=c.get("x");y=c["y"];g=c.get("group");name=c.get("id","figure")
    need(name.replace("-","").replace("_","").isalnum(),"simple name required")
    dpi=c.get("dpi",350);need(dpi>=300,"journal preview requires at least 300 dpi")
    mm=c.get("mm",[170,110]);fs=c.get("font_pt",9);family=c.get("font","DejaVu Sans")
    fp=fm.findfont(fm.FontProperties(family=family),fallback_to_default=False)
    plt.rcParams.update({"font.family":family,"font.size":fs,"pdf.fonttype":42,"ps.fonttype":42,"svg.fonttype":"none",
        "svg.hashsalt":"measure","axes.spines.right":False,"axes.spines.top":False,"axes.edgecolor":"#425466",
        "axes.labelcolor":"#162939","xtick.color":"#33485B","ytick.color":"#33485B","axes.linewidth":.8})
    need(kind in ("scatter","line","time","box","mean","bar","hist"),"choose a supported chart or add a local renderer")
    need(kind not in ("line","time","scatter") or x,"x required")
    req=[k for k in (x,y,g) if k]
    data=[r for r in rows if all(r[k]!="" for k in req)]
    need(data,"no eligible points")
    levels=c.get("levels",sorted({r[g] for r in data})) if g else [""]
    need(len(set(levels))==len(levels) and len(levels)<=8,"split into facets with shared axes and palette")
    need(not g or set(levels)=={r[g] for r in data},"omitted or unexpected category")
    colors=c.get("colors",["#0069A5","#B6460B","#007C60","#86438D","#564622","#B73963","#494B80","#282C31"])
    markers="os^DvpXh";need(len(colors)>=len(levels),"palette too short")
    values=[float(r[y]) for r in data]
    need(all(math.isfinite(q) for q in values),"non-finite y")
    if c.get("log_y"):need(min(values)>0 and kind not in ("bar","hist"),"invalid logarithm or baseline")
    if kind=="hist":bins=np.histogram_bin_edges(values,bins=c.get("bins","fd"))
    fig,ax=plt.subplots(figsize=np.asarray(mm)/25.4,layout="constrained")
    ax.set_axisbelow(True);ax.grid(axis="y",color="#DEE5EA",linewidth=.55)
    if c.get("log_y"):ax.set_yscale("log")
    ledger=[];details=[];all_y=[]
    for j,k in enumerate(levels):
        group=[r for r in data if not g or r[g]==k]
        if kind=="time":group.sort(key=lambda r:datetime.datetime.fromisoformat(r[x]))
        if kind=="line":group.sort(key=lambda r:float(r[x]))
        yy=np.asarray([float(r[y]) for r in group]);n=len(yy)
        color=colors[j];marker=markers[j]
        item=dict(series=k,n=n,rows=[r["_row"] for r in group],color=color,marker=marker,values=yy.tolist())
        if kind in ("line","time","scatter"):
            xx=[datetime.datetime.fromisoformat(r[x]) if kind=="time" else float(r[x]) for r in group]
            if kind!="time":need(all(math.isfinite(v) for v in xx),"invalid x")
            if kind!="scatter":need(len(set(xx))==n,"aggregate repeated x before connecting")
            actual_x,actual_y=xx,yy
            if kind!="scatter":
                unsampled=[r for r in rows if (not g or r[g]==k) and r[y]=="" and r[x]!=""]
                need(not any(not r[x] for r in rows if not g or r[g]==k),"undated row: resolve x before drawing a line")
                absent=[datetime.datetime.fromisoformat(r[x]) if kind=="time" else float(r[x]) for r in unsampled]
                need(not set(absent)&set(xx),"resolve dates with observed and missing entries before drawing")
                observed=dict(zip(xx,yy))
                actual_x=sorted(set(xx)|set(absent))
                actual_y=np.array([observed.get(t,np.nan) for t in actual_x])
                item["breaks"]=[str(t) for t in absent]
                item["break_rows"]=[r["_row"] for r in unsampled]
            art=ax.plot(actual_x,actual_y,marker=marker,ls="none" if kind=="scatter" else ["-","--","-.",":"][j%4],
                        ms=3.8 if n<120 else 2.7,lw=1.1,color=color,alpha=.82,label=k)[0]
            need(np.array_equal(art.get_ydata(),actual_y,equal_nan=True) and list(art.get_xdata())==actual_x,"point drift")
            item["x"]=[str(v) for v in xx];all_y.extend(yy)
        elif kind=="hist":
            counts,edges,artists=ax.hist(yy,bins=bins,histtype="step",lw=1.6,ls=["-","--","-.",":"][j%4],color=color,label=k)
            need(sum(counts)==n,"bin coverage")
            item.update(counts=counts.tolist(),edges=edges.tolist());all_y.extend(counts)
        else:
            if kind=="box":
                geom=ax.boxplot([yy],positions=[j],widths=.53,showfliers=False,patch_artist=True,whis=1.5,
                    boxprops=dict(facecolor="white",edgecolor=color),medianprops=dict(color=color,lw=2))
                q=np.percentile(yy,[25,50,75])
                need(np.isclose(geom["medians"][0].get_ydata()[0],q[1]),"median drift")
                item.update(quartiles=q.tolist(),whiskers=[w.get_ydata()[-1] for w in geom["whiskers"]])
                jitter=[(int(hashlib.sha256(r["_row"].encode()).hexdigest()[:8],16)/2**32-.5)*.32 for r in group]
                ax.scatter(j+np.array(jitter),yy,marker=marker,s=8,color=color,alpha=.58,zorder=3);all_y.extend(yy)
            else:
                error=c["error"];need(error in ("sd","sem","ci95","none"),"declare error type")
                need(n>1 or error=="none","singleton interval")
                m=float(yy.mean());se=float(yy.std(ddof=1)/np.sqrt(n)) if n>1 else None
                if error=="ci95":
                    from scipy.stats import t
                    h=se*t.ppf(.975,n-1)
                else:h={"sd":float(yy.std(ddof=1)) if n>1 else None,"sem":se,"none":0.}[error]
                if c.get("log_y"):need(m-h>0,"interval crosses zero")
                if kind=="bar":
                    bar=ax.bar(j,m,color=color,width=.61,hatch=["","//","..","xx"][j%4],edgecolor="#263849")[0]
                    need(np.isclose(bar.get_height(),m) and bar.get_y()==0,"bar baseline or height")
                else:ax.plot(j,m,marker=marker,ms=7,color=color,mec="white",mew=.7,zorder=4)
                if error!="none":
                    bars=ax.errorbar(j,m,yerr=h,fmt="none",ecolor="#172F44",capsize=4,lw=1.1)
                    need(np.allclose(bars.lines[2][0].get_segments()[0][:,1],[m-h,m+h]),"interval drift")
                item.update(mean=m,error=error,lower=m-h,upper=m+h);all_y.extend([m-h,m+h])
        ledger.append(item);details.append((k or "All")+f" (n={n})")
    if kind in ("mean","bar","box"):
        ax.set_xticks(range(len(levels)),details,rotation=c.get("rotate",0))
        ax.set_xlim(-.58,len(levels)-.42)
    elif g:ax.legend(frameon=False,ncol=min(3,len(levels)),loc="lower center",bbox_to_anchor=(.5,1.01))
    if kind=="time":
        import matplotlib.dates as dt
        loc=dt.AutoDateLocator(minticks=3,maxticks=6);ax.xaxis.set_major_locator(loc);ax.xaxis.set_major_formatter(dt.ConciseDateFormatter(loc))
    ax.set_xlabel(c["xlabel"]);ax.set_ylabel(c["ylabel"])
    if c.get("panel"):ax.text(0,1.04,c["panel"],transform=ax.transAxes,fontweight="bold",ha="left")
    if "limits" in c:ax.set_ylim(*c["limits"])
    lo,hi=ax.get_ylim()
    need(lo<=min(all_y) and hi>=max(all_y) and (kind not in ("bar","hist") or lo<=0<=hi),"truncated axis or baseline")
    stem=out/name
    with warnings.catch_warnings(record=True) as ww:
        warnings.simplefilter("always")
        fig.canvas.draw();rend=fig.canvas.get_renderer()
        for axis in [ax.get_xticklabels(),ax.get_yticklabels()]:
            bb=[t.get_window_extent(rend) for t in axis if t.get_visible() and t.get_text()]
            need(not any(a.overlaps(b) for a,b in zip(bb,bb[1:])),"labels overlap: widen, rotate or facet")
        for ext in ("png","pdf","svg"):
            kw={"metadata":{"Date":None}} if ext=="svg" else {"metadata":{"CreationDate":None,"ModDate":None}} if ext=="pdf" else {}
            fig.savefig(stem.with_suffix("."+ext),dpi=dpi,facecolor="white",**kw)
        need(not any("Glyph" in str(w.message) or "constrained_layout" in str(w.message) for w in ww),"missing glyphs or overset canvas: change installed font or size")
    plt.close(fig)
    files={stem.with_suffix("."+e).name:sha(stem.with_suffix("."+e)) for e in ("png","pdf","svg")}
    with Image.open(stem.with_suffix(".png")) as im:
        need(all(abs(a-b)<2 for a,b in zip(im.size,np.asarray(mm)*dpi/25.4)) and abs(im.info["dpi"][0]-dpi)<.1,"physical export size")
        pixels=im.size
    pdf=stem.with_suffix(".pdf").read_bytes()
    embedded=b"/FontFile2" in pdf or b"/FontFile3" in pdf
    need(embedded,"PDF font not found")
    cap=c["caption"]+" "+", ".join(details)+f". Omitted for required fields: {len(rows)-len(data)}. "
    cap+=dict(sd="Mean ± one sample SD.",sem="Mean ± one standard error.",ci95="Mean with two-sided 95% Student t CI, independent units.",none="Mean, no uncertainty bars.").get(c.get("error"),"") if kind in ("mean","bar") else ""
    if kind=="box":cap+=" Median and linear quartiles. Whiskers extend to observations within 1.5 IQR. All observations shown with horizontal jitter."
    if kind=="hist":cap+=" Counts in shared bins. Last right endpoint included."
    if any(r.get("breaks") for r in ledger):cap+=" Lines break at explicitly missing responses."
    if c.get("log_y"):cap+=" Logarithmic y-axis."
    (out/(name+".txt")).write_text(cap,encoding="utf8")
    info=dict(config=c,caption=cap,series=ledger,omitted=[r["_row"] for r in rows if any(not r[k] for k in req)],
        ylim=[lo,hi],font_file=__import__("pathlib").Path(fp).name,pixels=pixels,dpi=dpi,pdf_font_stream=embedded,artifacts=files)
    dump(out/(name+".marks.json"),info)
    return dict(name=name,caption=cap,files=files,ledger=name+".marks.json")
