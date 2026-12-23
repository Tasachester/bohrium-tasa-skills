"""Fit categorical ticks and legends to the requested page, keeping the font and data fixed."""
import warnings,math
from handoff import need
from publication import normalized

def fit(fig,ax,c,details,levels):
    kind=c["kind"]
    comparative=kind in ("bar","box","mean")
    fs=c.get("font_pt",9)
    mm=c.get("mm",[170,110])
    tests=[];original=details[:]
    # Base design first. Only try rotations when they may improve legibility.
    candidates=[(False,c.get("rotate",0))]
    legend=(ax.get_legend() is not None)
    if comparative:
        if "rotate" in c:candidates.append((True,c["rotate"]))
        else:candidates.extend([(True,0),(False,90),(True,90)])
        if c.get("_formats"):
            candidates[1:1]=[(v,c.get("rotate",0)) for v in (.93,.81,.67)]
    elif legend:
        candidates=[(False,n) for n in range(min(3,len(levels)),0,-1)]
    elif kind!="time":candidates.append((True,0))
    for trial,(wrap,value) in enumerate(candidates):
        if comparative:
            names=[x.rsplit(" (n=",1)[0]+"\n(n="+x.rsplit(" (n=",1)[1] for x in original] if wrap else original
            if type(wrap)==float:
                from r7_III import wrap_labels
                names=wrap_labels(ax,fig,original,wrap)
            ax.set_xticks(range(len(levels)),names,rotation=value)
            need([normalized(v) for v in names]==[normalized(v) for v in original],"category text changed")
        elif legend:
            artist=ax.legend(frameon=False,ncol=value,loc="lower center",bbox_to_anchor=(.5,1.01),
                    handlelength=1.6,handletextpad=.45,columnspacing=1.05,borderaxespad=.2)
            need([v.get_text() for v in artist.get_texts()]==levels,"legend series dropped or reordered")
        # Use fewer numeric ticks if it is necessary to resolve crowded numeric axes.
        if (trial or mm[0]<105) and not comparative:
            from matplotlib.ticker import MaxNLocator
            if kind!="time" and not c.get("log_x"):
                ax.xaxis.set_major_locator(MaxNLocator(nbins=4,steps=[1,2,2.5,5,10]))
            if not c.get("log_y"):ax.yaxis.set_major_locator(MaxNLocator(nbins=5,integer=kind=="hist"))
        with warnings.catch_warnings(record=True) as ww:
            warnings.simplefilter("always")
            fig.canvas.draw()
            renderer=fig.canvas.get_renderer()
            need(not any("Glyph" in str(w.message) for w in ww),"missing glyphs: change font")
            reason=[]
            if any("constrained_layout" in str(w.message) for w in ww):reason.append("page")
            width,height=fig.bbox.width,fig.bbox.height
            x,y=ax.get_window_extent(renderer).size
            if min(x/width,y/height)<.27:reason.append("small plotting area")
            # Test only displayed labels. Locators can retain clipped ticks outside the data limits.
            artists=[ax.xaxis.label,ax.yaxis.label,ax.xaxis.offsetText,ax.yaxis.offsetText,*fig.texts]
            for axis,span in [(ax.xaxis,ax.get_xlim()),(ax.yaxis,ax.get_ylim())]:
                artists.extend(t.label1 for t in axis.get_major_ticks() if span[0]-1e-9<=t.get_loc()<=span[1]+1e-9)
            areas=[a.get_window_extent(renderer) for a in artists if a.get_visible() and a.get_text()]
            if legend:areas.append(artist.get_window_extent(renderer))
            if any(b.x0<0 or b.y0<0 or b.x1>width or b.y1>height for b in areas):reason.append("outside")
            if any(b.padded(.55).overlaps(u) for j,b in enumerate(areas) for u in areas[:j]):
                reason.append("overlap")
            rec=dict(trial=trial+1,rotation=value if comparative else 0,wrapped_counts=bool(comparative and wrap),
                     legend_columns=value if legend else 0,review=reason)
            tests.append(rec)
            if not reason:
                return dict(selected=rec,attempts=tests,axes_mm=[round(x*25.4/fig.dpi,2),round(y*25.4/fig.dpi,2)],
                            page_mm=mm,font_pt=fs,visible_boxes=len(areas))
    raise ValueError("labels do not fit requested page: split panels or use authorized short names. "+str(tests))
