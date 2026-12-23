"""Preserve explicitly requested output specifications. Read back the files that will be sent."""
import re,math
from xml.etree import ElementTree as ET
from hooks import evidence
from handoff import read,need,sha
from PIL import Image,ImageChops
def prepare(c,s,cfg):
    request=s.get("export",{})
    for k in ("mm","dpi","font","font_pt","min_font_pt","cvd"):
        if k in request:
            need(k not in c or request[k]==c[k],"conflicting export specification "+k)
            c[k]=request[k]
    wanted=request.get("formats",["png","pdf","svg"])
    need(set(wanted)<={"png","pdf","svg","tiff","tif"} and wanted,"unsupported export format")
    if "dpi" in request:
        need(math.isfinite(request["dpi"]) and request["dpi"]>0,"invalid explicit raster density")
        c["_requested_dpi"]=request["dpi"]
    else:need("_requested_dpi" not in c,"missing explicit density in brief")
    need(min(c.get("mm",[170,110]))>0,"invalid page")
    c["_formats"]=wanted
    c["_role"]=request.get("png_role","final")
    if c["_role"]=="preview":need(set(wanted)&{"svg","pdf","tiff","tif"},"a preview needs a final output")
def wrap_labels(ax,fig,labels,fraction):
    # Measure the full string with the renderer. Keep every token and the group denominator.
    render=fig.canvas.get_renderer();font=ax.get_xticklabels()[0].get_fontproperties()
    max_width=ax.get_window_extent(render).width/len(labels)*fraction
    def measure(text):return render.get_text_width_height_descent(text,font,False)[0]
    def split(v):
        name,n=v.rsplit(" (n=",1)
        lines=[];line=""
        for word in name.split():
            candidate=(line+" "+word).strip()
            if line and measure(candidate)>max_width:
                lines.append(line);line=word
            else:line=candidate
        return "\n".join([*lines,line,"(n="+n])
    return [split(label) for label in labels]
def extra(stem,c,files):
    for ext in c.get("_formats",[]):
        if ext not in ("tif","tiff"):continue
        path=stem.with_suffix("."+ext)
        dpi=c.get("dpi",350)
        with Image.open(stem.with_suffix(".png")) as image:
            image.convert("RGB").save(path,format="TIFF",compression="tiff_lzw",dpi=(dpi,dpi))
        files[path.name]=sha(path)
def review(out,root,cfg,specs,rows,verify):
    import fitz
    result={}
    def family(a):return re.sub("[^a-z0-9]","",a.casefold())
    for c in cfg["charts"]:
        name=c["id"];d=read(out/(name+".marks.json"))
        ex=specs[name].get("export",{});target=ex.get("font") or c.get("font")
        dpi=c.get("dpi",350);mm=c.get("mm",[170,110]);min_pt=c.get("min_font_pt",7)
        xml=ET.parse(out/(name+".svg"));idx={e.get("id"):e for e in xml.iter() if e.get("id")}
        for attr,v in zip(("width","height"),mm):
            size=xml.getroot().get(attr)
            need(size.endswith("pt") and abs(float(size[:-2])*25.4/72-v)<.02,"SVG dimensions")
        labels=xml.findall(".//{*}text");styles=set()
        for el in labels:
            style=el.get("style","")
            match=re.search(r"font-family:\s*([^;]+)",style);size=re.search(r"font-size:\s*([0-9.]+)px",style)
            need(match and size and float(size[1])+.02>=min_pt,"SVG font or size unavailable")
            styles.add(match[1])
            if target:need(family(match[1].split(",")[0])==family(target),"SVG typeface mismatch")
        with fitz.open(out/(name+".pdf")) as pdf:
            page=pdf[0];w,h=page.rect.width,page.rect.height
            fonts=page.get_fonts();need(fonts and all(pdf.extract_font(f[0])[3] for f in fonts),"font not embedded")
            runs=[s for b in page.get_text("dict",flags=0)["blocks"] for line in b.get("lines",[]) for s in line["spans"] if s["text"].strip()]
            if target:need(all(family(s["font"]).startswith(family(target)) for s in runs),"PDF typeface mismatch")
            margin=min(min(a,b,w-z,h-v) for a,b,z,v in (s["bbox"] for s in runs))
            need(margin>=-.25,"PDF text extends beyond its page")
            if "font_pt" in ex:need(abs(min(s["size"] for s in runs)-ex["font_pt"])<=.05,"PDF body type size")
        with Image.open(out/(name+".png")) as png:
            base=png.convert("RGB")
            box=base.convert("L").point(lambda x:255 if x<245 else 0).getbbox()
            edge=[box[0],box[1],base.width-box[2],base.height-box[3]]
            need(min(edge)>0,"ink touches raster border, inspect crop")
            for ext in c["_formats"]:
                f=out/(name+"."+ext)
                need(f.is_file() and sha(f)==d["artifacts"][f.name],"required file absent or stale")
                if ext in ("tiff","tif"):
                    with Image.open(f) as image:
                        need(image.format=="TIFF" and image.size==base.size and image.n_frames==1 and all(abs(float(v)-dpi)<.1 for v in image.info["dpi"]) and ImageChops.difference(image.convert("RGB"),base).getbbox() is None,"TIFF differs from source raster")
        glyphs=[]
        if c["kind"] in ("scatter","time","line","box","mean"):
            for j in range(len(d["series"])):
                mark=idx["mark-"+str(j)].find(".//{*}use")
                glyph=idx[mark.get("{http://www.w3.org/1999/xlink}href")[1:]].get("d")
                need(glyph and glyph not in glyphs,"series depend on hue alone")
                glyphs.append(glyph)
        paths=["gray"]+(["deutan","protan"] if c.get("cvd") else [])
        for fmt in paths:
            with Image.open(out/(name+"."+fmt+".png")) as proof:
                low,high=proof.convert("L").getextrema();need(high-low>70,"blank appearance proof")
        result[name]=dict(formats=c["_formats"],png_role=c["_role"],mm=mm,dpi=dpi,svg_families=sorted(styles),pdf_families=sorted({s["font"] for s in runs}),pdf_text_margin_pt=round(margin,4),raster_margin_px=edge,distinct_marker_shapes=len(glyphs),proofs=paths,inspect="Review near-colour pairs, legend, line styles and actual proof at publication size.")
    return evidence(out,"output_review.json",result,verify)
