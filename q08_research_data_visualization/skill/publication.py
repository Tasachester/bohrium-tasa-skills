"""Final-file proof shared by the chart writer and the read-only verifier."""
import math
import re
import tempfile
import unicodedata
from pathlib import Path
from xml.etree import ElementTree as ET
from handoff import need, sha

PALETTE=["#0069A5","#B6460B","#007C60","#86438D","#564622","#B73963","#494B80","#282C31"]
MARKERS="os^DvpXh"
STYLES=["-","--","-.",":"]
HATCHES=["","//","..","xx","++","oo","--","**"]
_FONT_DIR=None


def setup(c,labels):
    """Prefer an actual embeddable TrueType fallback to a CFF-only collection."""
    global _FONT_DIR
    import matplotlib as mpl
    from matplotlib import font_manager as fm
    from matplotlib.ft2font import FT2Font
    family=c.get("font","DejaVu Sans")
    fp=fm.findfont(fm.FontProperties(family=[family]),fallback_to_default=False)
    fonts=[family]
    non_ascii={ord(t) for t in str(labels) if ord(t)>127}
    if non_ascii and non_ascii-set(FT2Font(fp).get_charmap()) and "font" not in c:
        try:
            import fitz
            if not _FONT_DIR:
                _FONT_DIR=tempfile.TemporaryDirectory(prefix="chart-font-")
                # On Windows the renderer can keep a loaded TrueType file open
                # until after TemporaryDirectory finalizers run. Release the
                # in-process font cache first, preserving the source font.
                import atexit, gc
                def release_font_handles():
                    cache = getattr(fm, "_get_font", None)
                    if hasattr(cache, "cache_clear"):
                        cache.cache_clear()
                    gc.collect()
                atexit.register(release_font_handles)
                p=Path(_FONT_DIR.name)/"cjk.ttf"
                p.write_bytes(fitz.Font(fontname="china-s").buffer)
                fm.fontManager.addfont(str(p))
            p=Path(_FONT_DIR.name)/"cjk.ttf"
            fonts.append(fm.FontProperties(fname=str(p)).get_name())
        except (ImportError,RuntimeError,AttributeError,OSError):
            fonts.extend(name for name in ("Noto Sans CJK SC","Noto Sans CJK JP","SimHei")
                         if any(f.name==name for f in fm.fontManager.ttflist))
    size=c.get("font_pt",9)
    need(size>=c.get("min_font_pt",7),"font below requested floor")
    mpl.rcParams.update({"font.family":fonts,"font.size":size,"pdf.fonttype":42,"ps.fonttype":42,
                         "svg.fonttype":"none","svg.hashsalt":"measure"})
    return Path(fp).name


def normalized(s):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",s).replace("−","-"))


def preflight(stem,c,labels,make_gray=False):
    """Reopen all three outputs. Dimensions in mm and raster metadata are distinct checks."""
    from PIL import Image, ImageChops
    mm=c.get("mm",[170,110]);dpi=c.get("dpi",350)
    need((dpi>=300 or (dpi>0 and dpi==c.get("_requested_dpi"))) and len(mm)==2 and min(mm)>0,"invalid physical target")
    labels=[normalized(str(t)) for t in labels if t]
    proof={"target_mm":mm,"target_dpi":dpi,"label_checks":len(labels)}
    with Image.open(stem.with_suffix(".png")) as image:
        image.load()
        resolution=image.info.get("dpi",[])
        need(image.format=="PNG" and len(resolution)==2 and all(abs(k-dpi)<.1 for k in resolution),"PNG DPI")
        need(all(abs(a-b*dpi/25.4)<1.1 for a,b in zip(image.size,mm)),"PNG dimensions")
        grayscale=image.convert("L")
        need(grayscale.getextrema()[0]<155 and grayscale.getextrema()[1]>225,"blank page")
        proof.update(pixels=list(image.size),dpi_xy=list(resolution))
        gray=stem.with_suffix(".gray.png")
        if make_gray:
            thumb=grayscale.copy()
            thumb.thumbnail((1300,960))
            thumb.save(gray)
        with Image.open(gray) as check:
            thumb=grayscale.copy()
            thumb.thumbnail((1300,960))
            need(check.mode=="L" and check.size==thumb.size and not ImageChops.difference(thumb,check).getbbox(),
                 "grayscale preview drift")
    root=ET.parse(stem.with_suffix(".svg")).getroot()
    view=list(map(float,root.attrib["viewBox"].split()))
    labels_svg=["".join(e.itertext()) for e in root.iter() if e.tag.endswith("}text")]
    need(labels_svg and all(abs(x*25.4/72-y)<.02 for x,y in zip(view[2:],mm)),"SVG editable text / size")
    text_svg=normalized(" ".join(labels_svg))
    need(all(t in text_svg for t in labels),"SVG label missing")
    proof.update(svg_viewbox=view,svg_texts=len(labels_svg))
    try:
        import fitz
    except ImportError:
        proof.update(pdf_rendered=False,review=["PyMuPDF missing: inspect PDF fonts, page size and rendering before delivery"])
        return proof
    with fitz.open(stem.with_suffix(".pdf")) as doc:
        need(doc.is_pdf and not doc.is_repaired and len(doc)==1,"PDF unreadable or unexpected page count")
        page=doc[0]
        bounds=[page.rect.width,page.rect.height]
        need(all(abs(x*25.4/72-y)<.02 for x,y in zip(bounds,mm)),"PDF dimensions")
        faces=[]
        for xref,ext,typ,name,*_ in page.get_fonts():
            size=len(doc.extract_font(xref)[3] or b"")
            need(size and typ!="Type3","unembedded or Type3 PDF font")
            faces.append({"name":name,"kind":typ,"embedded_bytes":size})
        need(faces,"no PDF fonts")
        chars=normalized(page.get_text())
        need("\ufffd" not in chars and all(t in chars for t in labels),"PDF label missing or broken")
        spans=[s for b in page.get_text("dict",flags=0)["blocks"]
                 for line in b.get("lines",[]) for s in line["spans"] if s["text"].strip()]
        smallest=min(s["size"] for s in spans)
        need(smallest+.02>=c.get("min_font_pt",7),"PDF font below floor")
        pix=page.get_pixmap(matrix=fitz.Matrix(2,2),colorspace=fitz.csGRAY,alpha=False)
        decoded=Image.frombytes("L",(pix.width,pix.height),pix.samples)
        need(decoded.getextrema()[0]<180,"blank PDF render")
        ref=grayscale.resize(decoded.size,Image.Resampling.LANCZOS)
        delta=ImageChops.difference(ref,decoded)
        deviation=sum(i*n for i,n in enumerate(delta.histogram()))/(pix.width*pix.height)
        need(deviation<22,"PDF/PNG render mismatch")
        proof.update(pdf_rendered=True,pdf_mm=[x*25.4/72 for x in bounds],pdf_fonts=faces,
                     min_font_pt=smallest,pdf_render_px=list(decoded.size),render_mae_gray=round(deviation,3))
    return proof


def exports(fig,stem,c,labels):
    for ext in ("png","pdf","svg"):
        kw={"metadata":{"Date":None}} if ext=="svg" else {"metadata":{"CreationDate":None,"ModDate":None}} if ext=="pdf" else {}
        fig.savefig(stem.with_suffix("."+ext),dpi=c.get("dpi",350),facecolor="white",**kw)
    proof=preflight(stem,c,labels,make_gray=True)
    files={stem.with_suffix("."+e).name:sha(stem.with_suffix("."+e)) for e in ("png","pdf","svg","gray.png")}
    if c.get("_formats"):
        from r7_III import extra
        extra(stem,c,files)
    return files,proof


def luminance(color):
    from matplotlib.colors import to_rgb
    rgb=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in to_rgb(color)]
    return sum(x*y for x,y in zip(rgb,(.2126,.7152,.0722)))


def palette_check(colors,kind):
    values=[luminance(col) for col in colors]
    return {"relative_luminance":values,
            "low_separation_pairs":[[i,j] for i,v in enumerate(values) for j,u in enumerate(values[:i]) if abs(v-u)<.08],
            "secondary_encoding":{"bar":"hatch + position","box":"marker + position","hist":"line style",
                                  "mean":"marker + position"}.get(kind,"marker"),
            "scope":"sRGB luminance heuristic + grayscale preview, not a color vision diagnosis"}
