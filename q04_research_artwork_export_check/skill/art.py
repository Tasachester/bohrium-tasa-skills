"""Run the supplied artist factory. Keep data coordinates, labels, axes, and original panels."""
import os,sys,math,importlib.util,contextlib,shutil,subprocess
from pathlib import Path
import numpy as np
from PIL import Image
import matplotlib as mpl
mpl.use("Agg",force=True)
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib import colors,font_manager
from matplotlib.text import Text
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.collections import Collection
from matplotlib.image import AxesImage

def gs():
    return next((shutil.which(x) for x in ("gs","gswin64c","gswin32c") if shutil.which(x)),None)

def ghost(args):
    if not gs():raise OSError("Ghostscript not installed")
    p=subprocess.run([gs(),"-dSAFER","-dBATCH","-dNOPAUSE","-dQUIET",*map(str,args)],timeout=110,capture_output=True)
    if p.returncode:raise RuntimeError((p.stdout+p.stderr).decode("utf8","replace")[-700:])
    return p.stderr.decode("utf8","replace")[-400:]

def create(path,r):
    cwd=Path.cwd();argv=sys.argv[:];src=path.resolve()
    sys.path.insert(0,str(src.parent))
    try:
        os.chdir(src.parent);sys.argv=[src.name]
        spec=importlib.util.spec_from_file_location("_artwork_factory",src)
        module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module
        spec.loader.exec_module(module)
        fig=module.make_figure()
    finally:
        sys.argv=argv;sys.path.pop(0);os.chdir(cwd)
    if not isinstance(fig,Figure):raise TypeError("make_figure() must return a matplotlib.figure.Figure")
    mpl.rcParams.update({"pdf.fonttype":42,"ps.fonttype":42,"pdf.use14corefonts":False,
        "ps.useafm":False,"savefig.bbox":None,"savefig.pad_inches":0,"pdf.compression":9,
        "savefig.transparent":False,"ps.usedistiller":None})
    canvas=FigureCanvasAgg(fig)
    orig=fig.get_size_inches()
    fig.set_size_inches(*r.dimensions(orig),forward=False)
    fig.set_dpi(min(180, max(72,int(1800/max(fig.get_size_inches())))))
    canvas.draw()
    return fig

def stroke_widths(fig,r):
    n=0
    target=r.lw+(72/r.dpi if r.lw and r.tiff else 0)
    for a in fig.findobj():
        if not a.get_visible():continue
        if isinstance(a,Line2D):
            if 0<a.get_linewidth()<target:
                a.set_linewidth(target);n+=1
            if a.get_markeredgewidth() is not None and 0<a.get_markeredgewidth()<target:
                a.set_markeredgewidth(target);n+=1
        elif isinstance(a,Collection):
            widths=np.array(a.get_linewidths())
            if np.any((widths>0)&(widths<target)):
                a.set_linewidths(np.where(widths>0,np.maximum(target,widths),0));n+=1
        elif isinstance(a,Patch) and 0<a.get_linewidth()<target:
            a.set_linewidth(target);n+=1
    return n

def choose_font(families):
    for family in families:
        try:
            font_manager.findfont(font_manager.FontProperties(family=[family]),fallback_to_default=False)
            return family
        except ValueError:pass
    return None

def text_boxes(fig):
    renderer=fig.canvas.get_renderer();W,H=fig.canvas.get_width_height()
    out=[]
    for a in fig.findobj(Text):
        if not a.get_visible() or not a.get_text().strip() or a.axes is not None and not a.axes.get_visible():continue
        b=a.get_window_extent(renderer)
        if not np.isfinite(b.extents).all() or min(b.width,b.height)<=0:continue
        out.append(dict(text=a.get_text(),pt=float(a.get_fontsize()),
                       box=[round(float(x),6) for x in (b.x0/W,1-b.y1/H,b.x1/W,1-b.y0/H)]))
    return out

def layout(fig,r,record):
    fam=choose_font(r.families)
    if r.families and not fam:record["warnings"].append("No requested family found. Check installed fonts.")
    record["chosen_family"]=fam
    fallback={}
    if not r.families:
        from matplotlib.ft2font import FT2Font
        chars={ord(c) for a in fig.findobj(Text) if a.get_visible() for c in a.get_text() if ord(c)>127}
        if chars:
            options=["Noto Sans CJK SC","Source Han Sans SC","WenQuanYi Zen Hei","Microsoft YaHei","SimHei","Arial Unicode MS","DejaVu Sans","STIXGeneral"]
            for name in options:
                try:
                    p=font_manager.findfont(font_manager.FontProperties(family=[name]),fallback_to_default=False)
                    fallback[name]=chars.intersection(FT2Font(p).get_charmap())
                except Exception:continue
    used_fallback=set()
    resolved={}
    record["adjusted_strokes"]=stroke_widths(fig,r)
    def fonts():
        for a in fig.findobj(Text):
            if fam:a.set_fontfamily(fam)
            elif fallback and any(ord(c)>127 for c in a.get_text()) and not a.get_usetex():
                target={ord(c) for c in a.get_text() if ord(c)>127}
                try:
                    props=a.get_fontproperties()
                    path=font_manager.findfont(props)
                    if path not in resolved:resolved[path]=chars.intersection(FT2Font(path).get_charmap())
                    if target-resolved[path]:
                        new=next((name for name,covered in fallback.items() if target<=covered),None)
                        if new:a.set_fontfamily([new]);used_fallback.add(new)
                except Exception:pass
            if a.get_fontsize()<r.fs:a.set_fontsize(r.fs)
    fonts()
    if not r.alpha:
        for bg in [fig.patch,*[ax.patch for ax in fig.axes if ax.axison and ax.get_frame_on()]]:
            if bg.get_visible() and bg.get_facecolor()[3]<1:
                bg.set_facecolor(r.values.get("background","white"));bg.set_alpha(1)
    fig.canvas.draw()
    if hasattr(fig,"set_layout_engine"):fig.set_layout_engine(None)
    pad=[(r.margin+1.8)/m for m in r.mm]
    # Affinely reposition the axes as a group. Keep shared axes, colorbars and insets aligned.
    for i in range(5):
        fonts();fig.canvas.draw();text=text_boxes(fig);b=[t["box"] for t in text]
        for ax in fig.axes:
            if not ax.get_visible():continue
            q=ax.get_position();b.append([q.x0,1-q.y1,q.x1,1-q.y0])
        if not b:break
        x0,y0=np.min(np.asarray(b)[:,:2],axis=0);x1,y1=np.max(np.asarray(b)[:,2:],axis=0)
        l,bottom,right,top=[float(max(0,x)) for x in (pad[0]-x0,pad[1]+y1-1,pad[0]+x1-1,pad[1]-y0)]
        if max(l,bottom,right,top)<.001:break
        if max(l+right,bottom+top)>.65:break
        for ax in fig.axes:
            p=ax.get_position(original=True)
            ax.set_position([l+(1-l-right)*p.x0,bottom+(1-bottom-top)*p.y0,p.width*(1-l-right),p.height*(1-bottom-top)])
        for a in [*fig.texts,*fig.legends]:
            if isinstance(a,Text) and a.get_transform() is fig.transFigure:
                x,y=a.get_position();a.set_position((l+x*(1-l-right),bottom+y*(1-bottom-top)))
        record["layout_iterations"]=i+1
    fonts();record["adjusted_strokes"]+=stroke_widths(fig,r);fig.canvas.draw()
    record["labels"]=text_boxes(fig)
    record["fallback_fonts"]=sorted(used_fallback)
    record["native_sources"]=[]
    for a in fig.findobj(AxesImage):
        shape=a.get_array().shape;bb=a.get_window_extent()
        if min(bb.width,bb.height)>0 and a.get_visible():
            record["native_sources"].append({"pixels":[int(shape[1]),int(shape[0])],
              "effective_dpi":[round(float(n*fig.dpi/d),3) for n,d in zip((shape[1],shape[0]),(bb.width,bb.height))]})
    record["outside_labels"]=[x["text"] for x in record["labels"] if min(x["box"][:2])<-.002 or max(x["box"][2:])>1.002]
    record["stroke_targets"]=[]
    for ax in fig.axes:
        if not ax.get_visible():continue
        for obj in [*ax.spines.values(),*ax.lines]:
            if not obj.get_visible() or obj.get_linewidth()<=0 or str(obj.get_linestyle()).lower() in ("none",""," "):continue
            try:
                pts=obj.get_transform().transform(obj.get_path().vertices)/fig.get_size_inches()/fig.dpi
                ds=np.linalg.norm(np.diff(pts,axis=0),axis=1)
                if len(ds)==0:continue
                for i in np.argsort(ds)[::-1][:6]:
                    if not np.isfinite(ds[i]) or ds[i]<.01:continue
                    x,y=pts[i:i+2].copy().T;y=1-y
                    record["stroke_targets"].append([float(x[0]),float(y[0]),float(x[1]),float(y[1]),float(obj.get_linewidth())])
            except Exception:continue

def flatten(fig,r,record):
    """Remove live alpha for vector output by preblending colors on a known opaque field."""
    n=0
    def mix(c,bg):
        nonlocal n
        c=np.array(colors.to_rgba(c),float)
        if 0<c[3]<1:
            n+=1;c[:3]=c[:3]*c[3]+np.array(bg)[:3]*(1-c[3]);c[3]=1
        return tuple(c)
    for a in fig.findobj():
        if not a.get_visible():continue
        ax=getattr(a,"axes",None)
        bg=ax.get_facecolor() if hasattr(ax,"get_facecolor") else fig.get_facecolor()
        if isinstance(a,Collection):
            # Do not disconnect the ScalarMappable from its scale.
            if a.get_array() is not None and not isinstance(a.get_alpha(),(float,int,type(None))):continue
            fc=a.get_facecolors();ec=a.get_edgecolors()
            if any(np.any((c[:,3]>0)&(c[:,3]<1)) for c in [fc,ec] if len(c)):
                a.set_alpha(None)
                if len(fc):a.set_facecolors([mix(c,bg) for c in fc])
                if len(ec):a.set_edgecolors([mix(c,bg) for c in ec])
        elif isinstance(a,Patch):
            fc,ec=a.get_facecolor(),a.get_edgecolor()
            if any(0<c[3]<1 for c in (fc,ec)):
                a.set_alpha(None);a.set_facecolor(mix(fc,bg));a.set_edgecolor(mix(ec,bg))
        elif isinstance(a,(Line2D,Text)):
            explicit=a.get_alpha()
            if explicit==0:a.set_visible(False);continue
            c=colors.to_rgba(a.get_color(),alpha=explicit)
            if 0<c[3]<1:
                marker=[colors.to_rgba(v,alpha=explicit) for v in (a.get_markerfacecolor(),a.get_markeredgecolor())] if isinstance(a,Line2D) else None
                a.set_alpha(None);a.set_color(mix(c,bg))
                if marker:
                    a.set_markerfacecolor(mix(marker[0],bg));a.set_markeredgecolor(mix(marker[1],bg))
        elif isinstance(a,AxesImage):
            arr=a.get_array()
            if arr.ndim==3 and arr.shape[-1]==4:
                unit=255 if arr.dtype.kind in "iu" else 1
                alpha=arr[:,:,3:4].astype(float)/unit
                a.set_data((arr[:,:,:3]*alpha+np.array(bg)[:3]*unit*(1-alpha)).astype(arr.dtype));n+=1
    if n:
        record["warnings"].append("Preblended alpha over background. Inspect overlaps against the original preview.")
        record["preblended_colors"]=n

def preview(fig):
    fig.canvas.draw()
    return Image.fromarray(np.array(fig.canvas.buffer_rgba())).convert("RGB")

def recolor_eps(src,dest,mode):
    """Convert only Matplotlib's literal color operators in a vector-only body."""
    import re
    text=src.read_bytes().decode("latin1").replace("\r\n","\n")
    head,sep,body=text.partition("%%EndProlog")
    if not sep or re.search(r'\b(?:colorimage|image|setcolorspace|shfill|setpattern)\b',body):return False
    def color_command(m):
        vals=list(map(float,m[1].split()))
        if len(vals)==1:vals=vals*3
        if len(vals)!=3:return m[0]
        if mode=="GRAY":
            return f"{sum(x*y for x,y in zip(vals,(.299,.587,.114))):.7f} setgray"
        peak=max(vals)
        inks=[1-x/peak if peak else 0 for x in vals]+[1-peak]
        return " ".join(f"{v:.7f}" for v in inks)+" setcmykcolor"
    body=re.sub(r"(?m)^[ \t]*((?:[\d.]+[ \t]+){1,3})(?:setgray|setrgbcolor)[ \t]*$",color_command,body)
    if "setrgbcolor" in body or mode=="CMYK" and "setgray" in body:return False
    dest.write_bytes((head+sep+body).encode("latin1"))
    return True

def write(fig,r,dest,work,record):
    bg=r.values.get("background",fig.get_facecolor())
    if r.tiff:
        fig.set_dpi(r.dpi);fig.canvas.draw()
        im=Image.fromarray(np.array(fig.canvas.buffer_rgba()))
        if list(im.size)!=r.px:raise ValueError(f"Agg pixel geometry {im.size} vs target {r.px}")
        if r.mode!="RGBA":
            matte=Image.new("RGB",im.size,tuple(round(v*255) for v in colors.to_rgb(bg)))
            matte.paste(im,mask=im.getchannel("A"));im=matte
        if r.mode=="GRAY":im=im.convert("L")
        elif r.mode=="CMYK":im=im.convert("CMYK")
        elif r.mode=="1":im=im.convert("L").point(lambda v:255 if v>=128 else 0,mode="1")
        elif r.mode=="RGBA" and not r.alpha:im.putalpha(255)
        comp={"deflate":"tiff_adobe_deflate","lzw":"tiff_lzw","jpeg":"jpeg"}.get(r.comp,r.comp)
        if comp not in ("raw","packbits","tiff_lzw","tiff_adobe_deflate","group4","jpeg","group3"):raise ValueError("unsupported compression "+r.comp)
        im.save(dest,format="TIFF",compression=comp,dpi=(r.dpi,r.dpi))
        if "compression" not in r.values and any(k.startswith("max_file_size_") for k in r.values):
            alt=work/"deflate.tiff"
            im.save(alt,format="TIFF",compression="tiff_adobe_deflate",dpi=(r.dpi,r.dpi))
            record["lossless_sizes_bytes"]={"lzw":dest.stat().st_size,"deflate":alt.stat().st_size}
            if alt.stat().st_size<dest.stat().st_size:
                alt.replace(dest);r.comp="deflate"
        return
    if not r.alpha:flatten(fig,r,record)
    fmt=r.format.lower()
    grayscale=r.mode=="GRAY"
    convert=r.mode=="CMYK" or grayscale
    src=work/("native."+fmt) if convert else dest
    fig.savefig(src,format=fmt,dpi=r.dpi,transparent=r.alpha_required,facecolor="none" if r.alpha_required else bg,
                bbox_inches=None,pad_inches=0)
    if convert:
        if r.eps and recolor_eps(src,dest,r.mode):
            record["color_conversion"]="Vector EPS scalar color operands converted to "+r.mode+" (device values, no ICC proof)"
            return
        model="Gray" if grayscale else "CMYK"
        args=["-sDEVICE="+("eps2write" if r.eps else "pdfwrite"),"-sColorConversionStrategy="+model,
              "-dEmbedAllFonts=true","-dSubsetFonts=true","-dAutoRotatePages=/None","-dDownsampleColorImages=false",
              "-dDownsampleGrayImages=false","-dDownsampleMonoImages=false","-sOutputFile="+str(dest)]
        if r.eps:args+=["-dEPSCrop","-dNOEPS","-r3600"]
        ghost([*args,src])
        record["color_conversion"]="Ghostscript "+model
