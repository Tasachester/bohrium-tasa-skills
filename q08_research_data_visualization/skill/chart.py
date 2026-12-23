"""Renderer with mark-to-row ledger and physical export checks."""
import math,hashlib,datetime,warnings
from handoff import sha,need,dump
import numpy as np
from publication import PALETTE,MARKERS,STYLES,HATCHES,exports,setup,palette_check
def chart(rows,c,out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if c["kind"]=="corr":
        from matrixplot import matrix
        return matrix(rows,c,out)
    kind=c["kind"];x=c.get("x");y=c["y"];g=c.get("group");name=c.get("id","figure")
    need(name.replace("-","").replace("_","").isalnum(),"simple name required")
    dpi=c.get("dpi",350);need((dpi>=300 or (dpi>0 and dpi==c.get("_requested_dpi"))),"journal preview requires at least 300 dpi")
    mm=c.get("mm",[170,110]);fs=c.get("font_pt",9);family=c.get("font","DejaVu Sans")

    plt.rcParams.update({"font.family":family,"font.size":fs,"pdf.fonttype":42,"ps.fonttype":42,"svg.fonttype":"none",
        "svg.hashsalt":"measure","axes.spines.right":False,"axes.spines.top":False,"axes.edgecolor":"#425466",
        "axes.labelcolor":"#162939","xtick.color":"#33485B","ytick.color":"#33485B","axes.linewidth":.8})
    need(kind in ("scatter","line","time","box","mean","bar","hist"),"choose a supported chart or add a local renderer")
    need(kind not in ("line","time","scatter") or x,"x required")
    need(not x or kind in ("line","time","scatter"),"x would silently exclude records from this plot")
    req=[k for k in (x,y,g) if k]
    data=[r for r in rows if all(r[k]!="" for k in req)]
    need(data,"no eligible points")
    levels=c.get("levels",sorted({r[g] for r in data})) if g else [""]
    need(len(set(levels))==len(levels) and len(levels)<=8,"split into facets with shared axes and palette")
    need(not g or set(levels)=={r[g] for r in data},"omitted or unexpected category")
    fp=setup(c,[c["xlabel"],c["ylabel"],levels,c.get("panel")])
    need(kind!="hist" or len(levels)<=4,"more than four histogram groups: facet with shared bin edges")
    colors=c.get("colors",PALETTE)
    markers=MARKERS;need(len(colors)>=len(levels),"palette too short")
    values=[float(r[y]) for r in data]
    if c.get("log_x"):
        need(kind in ("scatter","line") and all(float(r[x])>0 for r in rows if r[x]),"invalid horizontal logarithm")
    need(all(math.isfinite(q) for q in values),"non-finite y")
    if c.get("log_y"):need(min(values)>0 and kind not in ("bar","hist"),"invalid logarithm or baseline")
    if kind=="hist":bins=np.histogram_bin_edges(values,bins=c.get("bins","fd"))
    fig,ax=plt.subplots(figsize=np.asarray(mm)/25.4,layout="constrained")
    ax.patch.set_gid("data-frame")
    if c.get("log_x"):ax.set_xscale("log")
    ax.set_axisbelow(True);ax.grid(axis="y",color="#DEE5EA",linewidth=.55)
    if c.get("log_y"):ax.set_yscale("log")
    for tag,axis in [("x",ax.xaxis),("y",ax.yaxis)]:
        if c.get("log_"+tag):
            from matplotlib.ticker import FuncFormatter, NullFormatter
            # Plain decimal/exponent labels avoid tiny superscripts in the embedded PDF.
            axis.set_major_formatter(FuncFormatter(lambda value,pos:f"{value:.6g}"))
            axis.set_minor_formatter(NullFormatter())
    ledger=[];details=[];all_y=[]
    for j,k in enumerate(levels):
        group=[r for r in data if not g or r[g]==k]
        if kind=="time":group.sort(key=lambda r:datetime.datetime.fromisoformat(r[x]))
        if kind=="line":group.sort(key=lambda r:float(r[x]))
        yy=np.asarray([float(r[y]) for r in group]);n=len(yy)
        color=colors[j];marker=markers[j]
        item=dict(series=k,n=n,rows=[r["_row"] for r in group],color=color,
             marker=marker if kind not in ("hist","bar") else None,values=yy.tolist())
        if kind=="bar":item["hatch"]=HATCHES[j]
        if kind in ("line","time","hist"):item["linestyle"]=STYLES[j%4]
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
            if c.get("_audit_line"):
                from r7_I import split
                matplotlib.rcParams["path.simplify"]=False
                actual_x,actual_y=split(c,actual_x,actual_y)
            art=ax.plot(actual_x,actual_y,marker=marker,ls="none" if kind=="scatter" else STYLES[j%4],
                        ms=3.8 if n<120 else 2.7,lw=1.1,color=color,alpha=.82,label=k)[0]
            need(np.array_equal(art.get_ydata(),actual_y,equal_nan=True) and list(art.get_xdata())==actual_x,"point drift")
            art.set_gid(f"mark-{j}")
            item["x"]=[str(v) for v in xx];all_y.extend(yy)
        elif kind=="hist":
            counts,edges,artists=ax.hist(yy,bins=bins,histtype="step",lw=1.6,ls=STYLES[j%4],color=color,label=k)
            artists[0].set_gid(f"mark-{j}")
            need(sum(counts)==n,"bin coverage")
            item.update(counts=counts.tolist(),edges=edges.tolist());all_y.extend(counts)
        else:
            if kind=="box":
                geom=ax.boxplot([yy],positions=[j],widths=.53,showfliers=False,patch_artist=True,whis=1.5,
                    boxprops=dict(facecolor="white",edgecolor=color),medianprops=dict(color=color,lw=2))
                for key,artist in zip(("quartile","median","whisker-low","whisker-high"),[geom["boxes"][0],geom["medians"][0],*geom["whiskers"]]):
                    artist.set_gid(f"{key}-{j}")
                q=np.percentile(yy,[25,50,75])
                need(np.isclose(geom["medians"][0].get_ydata()[0],q[1]),"median drift")
                item.update(quartiles=q.tolist(),whiskers=[w.get_ydata()[-1] for w in geom["whiskers"]])
                jitter=[(int(hashlib.sha256(r["_row"].encode()).hexdigest()[:8],16)/2**32-.5)*.32 for r in group]
                ax.scatter(j+np.array(jitter),yy,marker=marker,s=8,color=color,alpha=.58,zorder=3,gid=f"mark-{j}");all_y.extend(yy)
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
                    bar=ax.bar(j,m,color=color,width=.61,hatch=HATCHES[j],edgecolor="#263849")[0]
                    bar.set_gid(f"mark-{j}")
                    need(np.isclose(bar.get_height(),m) and bar.get_y()==0,"bar baseline or height")
                else:ax.plot(j,m,marker=marker,ms=7,color=color,mec="white",mew=.7,zorder=4,gid=f"mark-{j}")
                if error!="none":
                    bars=ax.errorbar(j,m,yerr=h,fmt="none",ecolor="#172F44",capsize=4,lw=1.1)
                    bars.lines[2][0].set_gid(f"error-{j}")
                    need(np.allclose(bars.lines[2][0].get_segments()[0][:,1],[m-h,m+h]),"interval drift")
                item.update(mean=m,error=error,lower=m-h,upper=m+h);all_y.extend([m-h,m+h])
        ledger.append(item);details.append((k or "All")+f" (n={n})")
    if kind in ("mean","bar","box"):
        ax.set_xticks(range(len(levels)),details,rotation=c.get("rotate",0))
        ax.set_xlim(-.58,len(levels)-.42)
    elif g:
        legend=ax.legend(frameon=False,ncol=min(3,len(levels)),loc="lower center",bbox_to_anchor=(.5,1.01))
        need([v.get_text() for v in legend.get_texts()]==levels,"legend order or missing label")
    if kind=="time":
        import matplotlib.dates as dt
        loc=dt.AutoDateLocator(minticks=3,maxticks=6);ax.xaxis.set_major_locator(loc);ax.xaxis.set_major_formatter(dt.ConciseDateFormatter(loc))
    ax.set_xlabel(c["xlabel"]);ax.set_ylabel(c["ylabel"])
    if c.get("panel"):fig.suptitle(str(c["panel"]),x=.015,ha="left",fontweight="bold")
    if "limits" in c:ax.set_ylim(*c["limits"])
    for tag,axis in [("x",ax.xaxis),("y",ax.yaxis)]:
        if c.get("log_"+tag):
            low,high=ax.get_xlim() if tag=="x" else ax.get_ylim()
            if high/low<25:
                from matplotlib.ticker import FixedLocator, MaxNLocator
                anchors=MaxNLocator(nbins=5).tick_values(low,high)
                axis.set_major_locator(FixedLocator([v for v in anchors if low<=v<=high]))
    lo,hi=ax.get_ylim()
    need(lo<=min(all_y) and hi>=max(all_y) and (kind not in ("bar","hist") or lo<=0<=hi),"truncated axis or baseline")
    if kind=="hist":
        need(np.all(np.diff(bins)>0),"non-increasing histogram breaks")
    stamp=[c["xlabel"],c["ylabel"],c.get("panel"),*levels]
    stem=out/name
    from fitlabels import fit
    layout_fit=fit(fig,ax,c,details,levels)
    from binding import annotate,overlap
    annotate(ax)
    with warnings.catch_warnings(record=True) as ww:
        warnings.simplefilter("always")
        fig.canvas.draw();rend=fig.canvas.get_renderer()
        for axis in [ax.get_xticklabels(),ax.get_yticklabels()]:
            bb=[t.get_window_extent(rend) for t in axis if t.get_visible() and t.get_text()]
            need(not any(a.overlaps(b) for a,b in zip(bb,bb[1:])),"labels overlap: widen, rotate or facet")
        ticks={axis:[t.get_text() for t in ticks if t.get_visible() and t.get_text()]
               for axis,ticks in [("x",ax.get_xticklabels()),("y",ax.get_yticklabels())]}
        files,proof=exports(fig,stem,c,stamp)
        need(not any("Glyph" in str(w.message) or "constrained_layout" in str(w.message) for w in ww),"missing glyphs or overset canvas: change installed font or size")
    plt.close(fig)
    cap=c["caption"]+" "+", ".join(details)+f". Omitted for required fields: {len(rows)-len(data)}. "
    cap+=dict(sd="Mean ± one sample SD.",sem="Mean ± one standard error.",ci95="Mean with two-sided 95% Student t CI, independent units.",none="Mean, no uncertainty bars.").get(c.get("error"),"") if kind in ("mean","bar") else ""
    if kind=="box":cap+=" Median and linear quartiles. Whiskers extend to observations within 1.5 IQR. All observations shown with horizontal jitter."
    if kind=="hist":cap+=" Counts in shared bins. Last right endpoint included."
    if any(r.get("breaks") for r in ledger):cap+=" Lines break at explicitly missing responses."
    if c.get("log_y"):cap+=" Logarithmic y-axis."
    if c.get("log_x"):cap+=" Logarithmic x-axis."
    cap+=f" Axes: {c['xlabel']} × {c['ylabel']}."
    cap+=overlap(ledger,c)
    (out/(name+".txt")).write_text(cap,encoding="utf8")
    info=dict(config=c,caption=cap,series=ledger,omitted=[r["_row"] for r in rows if any(not r[k] for k in req)],
        ylim=[lo,hi],xlim=list(ax.get_xlim()),scales=[ax.get_xscale(),ax.get_yscale()],tick_labels=ticks,
        font_file=fp,pixels=proof["pixels"],dpi=dpi,pdf_font_stream=bool(proof.get("pdf_fonts")),
        layout_fit=layout_fit,readability=palette_check(colors[:len(levels)],kind),export_checks=proof,artifacts=files)
    from svgproof import inspect_svg
    info["svg_proof"]=inspect_svg(out/(name+".svg"),info)
    dump(out/(name+".marks.json"),info)
    return dict(name=name,caption=cap,caption_file=name+".txt",files=files,ledger=name+".marks.json",
                export_checks=proof,svg_proof=info["svg_proof"],readability=info["readability"],n_plotted=len(data),
                omitted_count=len(rows)-len(data),encoding={"x":x,"y":y,"group":g,"kind":kind},
                rationale=c["rationale"])
