"""Measurements are made from delivered bytes, never by echoing savefig arguments."""
import hashlib,re,math,subprocess,shutil
from pathlib import Path
from PIL import Image
import numpy as np
from art import ghost,gs

def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as fp:
        for b in iter(lambda:fp.read(1048576),b''):h.update(b)
    return h.hexdigest()

def tiff(path,m):
    codecs={1:"raw",3:"group3",4:"group4",5:"lzw",6:"jpeg",7:"jpeg",8:"deflate",32946:"deflate",32773:"packbits"}
    with Image.open(path) as im:
        if im.format!="TIFF":raise ValueError("not a TIFF")
        t=im.tag_v2;im.load()
        unit=t.get(296);dpi=[float(t.get(k,0))*{2:1,3:2.54}.get(unit,0) for k in (282,283)]
        bits=t.get(258,(1,))
        m.update(format=im.format,page_count=im.n_frames,width_px=im.width,height_px=im.height,
            dpi_xy=dpi,resolution_unit=unit,color_mode={"L":"GRAY","1":"1"}.get(im.mode,im.mode),
            compression_tag=t.get(259),compression=codecs.get(t.get(259),str(t.get(259))),
            bits_per_sample=int(bits[0]) if isinstance(bits,tuple) else int(bits),photometric=t.get(262),
            alpha_channel="A" in im.getbands(),icc_present=bool(im.info.get("icc_profile")),
            transparency="A" in im.getbands() and im.getchannel("A").getextrema()[0]<255,
            vector_paths=0,raster_images=1,measurement="Pillow full pixel decode and TIFF IFD")
        if min(dpi)>0:
            m.update(width_mm=im.width/dpi[0]*25.4,height_mm=im.height/dpi[1]*25.4,dpi=min(dpi))
        if "A" in im.getbands():
            a=Image.new("RGB",im.size,"white");a.paste(im,mask=im.getchannel("A"));return a
        return im.convert("RGB")

def gs_image(src,dest,eps=False):
    ghost([*(["-dEPSCrop"] if eps else []),"-sDEVICE=png16m","-r144","-dTextAlphaBits=4","-dGraphicsAlphaBits=4",
        "-dFirstPage=1","-dLastPage=1","-sOutputFile="+str(dest),src])
    with Image.open(dest) as im:return im.convert("RGB")

def colormode(channels):
    if 4 in channels and 3 in channels:return "MIXED"
    if 4 in channels:return "CMYK"
    if 3 in channels:return "RGB"
    if 1 in channels:return "GRAY"

def pdf(path,m,work):
    try:import fitz
    except ImportError:return pdf_alt(path,m,work)
    with fitz.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or not len(doc):raise ValueError("not a readable PDF")
        page=doc[0];w,h=page.rect.width,page.rect.height
        if min(w,h)<=0:raise ValueError("empty PDF page")
        pix=page.get_pixmap(matrix=fitz.Matrix(*([min(2.5,2400/max(w,h))]*2)),alpha=False)
        im=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
        m.update(format="PDF",page_count=len(doc),width_mm=w/72*25.4,height_mm=h/72*25.4,
            media_box_pt=list(page.mediabox),crop_box_pt=list(page.cropbox),repaired=doc.is_repaired,
            measurement="PyMuPDF decoded first page, resources, text, placements and painted paths")
        fonts=[]
        for xref,ext,kind,name,alias,enc,*rest in page.get_fonts(full=True):
            embedded=False;size=0
            if xref:
                try:size=len(doc.extract_font(xref)[-1] or b"")
                except Exception:pass
                embedded=size>0
                if kind=="Type3":embedded=doc.xref_get_key(xref,"CharProcs")[0] not in ("null","none")
            fonts.append(dict(name=name,kind=kind,embedded=embedded,bytes=size,extension=ext))
        m["fonts"]=fonts
        images=page.get_image_info(xrefs=True);records=[];channels=set()
        for a in images:
            A,B,C,D,E,F=a['transform'];ww=math.hypot(A,B);hh=math.hypot(C,D)
            if ww*hh:
                records.append(dict(px=[a["width"],a["height"]],box=list(a["bbox"]),dpi=[72*a["width"]/ww,72*a["height"]/hh]))
            channels.add(a.get("colorspace"))
        m["images"]=records;m["raster_images"]=len(images)
        if records:m["min_image_dpi"]=min(min(i['dpi']) for i in records)
        paths=page.get_drawings();widths=[];opacity=[];n=0
        for p in paths:
            if p.get("type") not in ("s","fs","f"):continue
            n+=1
            if p.get("type") in ("s","fs") and p.get("color") is not None:
                widths.append(float(p["width"]))
            for k in ("fill_opacity","stroke_opacity"):
                if p.get(k) is not None:opacity.append(p[k])
        m["vector_paths"]=n
        if widths:m["min_line_width_pt"]=min(widths)
        m["stroke_count"]=len(widths)
        text=page.get_text("dict",flags=0)
        spans=[s for b in text["blocks"] for line in b.get("lines",[]) for s in line["spans"] if s["text"].strip()]
        m["text"]=page.get_text()
        m["missing_glyphs"]=sum(s["text"].count("\ufffd") for s in spans)
        m["text_beyond_page"]=[s["text"] for s in spans if min(s["bbox"][:2]) < -1 or s["bbox"][2]>w+1 or s["bbox"][3]>h+1]
        if spans:m["min_font_size_pt"]=min(s["size"] for s in spans)
        alpha=any(v<.999999 for v in opacity)
        states=[]
        streams=[page.read_contents() or b""]
        for xr in range(1,doc.xref_length()):
            obj=doc.xref_object(xr,compressed=True)
            if "/Subtype/Form" in obj and doc.xref_is_stream(xr):streams.append(doc.xref_stream(xr))
            if re.search(r"/SMask\s*(?:\d+|<<)",obj):alpha=True
            if "/ExtGState" in obj or re.search(r"/(?:ca|CA)\s",obj):
                states.extend(float(v) for v in re.findall(r"/(?:ca|CA)\s+([\d.]+)",obj))
            for label,k in [("/DeviceCMYK",4),("/DeviceRGB",3),("/DeviceGray",1)]:
                if label in obj and "/Subtype/Image" in obj:channels.add(k)
        for stream in streams:
            for op in re.findall(rb'(?<!\S)(rg|RG|K|k|g|G)(?!\S)',stream):channels.add({b'rg':3,b'k':4,b'g':1}[op.lower()])
        m["graphics_state_alpha_values"]=sorted(set(states))
        m["transparency"]=alpha or any(0<v<.999999 for v in states)
        m["color_mode"]=colormode(channels) or ("GRAY" if spans or paths else None)
        m["color_channels_seen"]=sorted(x for x in channels if x)
        return im

def pdf_alt(path,m,work):
    """Fallback for an environment with Poppler/Ghostscript but no PyMuPDF."""
    try:from pypdf import PdfReader
    except ImportError:from PyPDF2 import PdfReader
    d=PdfReader(str(path));p=d.pages[0];w,h=float(p.cropbox.width),float(p.cropbox.height)
    out=work/"poppler"
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm","-r","144","-singlefile","-png",str(path),str(out)],check=True,capture_output=True,timeout=90)
        with Image.open(out.with_suffix(".png")) as a:im=a.convert("RGB")
    else:im=gs_image(path,work/"ghost.png")
    m.update(format="PDF",page_count=len(d.pages),width_mm=w/72*25.4,height_mm=h/72*25.4,
             text=p.extract_text() or "",measurement="pypdf resource and top-level stream check, external render")
    fonts=[];alpha=False;channels=set();images=0;seen=set()
    def walk(res):
        nonlocal alpha,images
        if res is None:return
        res=res.get_object()
        def group(name):return res[name].get_object().values() if name in res else []
        for f in group("/Font"):
            f=f.get_object();kind=str(f.get("/Subtype",""))[1:]
            base=f["/DescendantFonts"][0].get_object() if "/DescendantFonts" in f else f
            desc=base["/FontDescriptor"] if "/FontDescriptor" in base else {}
            embedded=any(k in desc and len(desc[k].get_object().get_data()) for k in ("/FontFile","/FontFile2","/FontFile3"))
            fonts.append(dict(kind=kind,name=str(f.get("/BaseFont","")),embedded=bool(embedded or "/CharProcs" in f)))
        for s in group("/ExtGState"):
            s=s.get_object()
            alpha=alpha or any(0<float(s.get(k,1))<1 for k in ["/ca","/CA"]) or str(s.get("/SMask","/None"))!="/None"
        for x in group("/XObject"):
            obj=x.get_object()
            if id(obj) in seen:continue
            seen.add(id(obj))
            if obj.get("/Subtype")=="/Image":
                images+=1;alpha=alpha or "/SMask" in obj
            if "/Resources" in obj:walk(obj["/Resources"])
    walk(p["/Resources"])
    m.update(fonts=fonts,transparency=alpha,raster_images=images)
    ops=p.get_contents()
    if not hasattr(ops,"operations"):
        try:from PyPDF2.generic import ContentStream
        except ImportError:from pypdf.generic import ContentStream
        ops=ContentStream(ops,d)
    lw=1.;sz=[];widths=[];stack=[];n=0;scale=1.;placed=[]
    matrix=np.eye(3)
    for args,op in ops.operations:
        if op==b"q":stack.append((lw,scale,matrix))
        if op==b"Q" and stack:lw,scale,matrix=stack.pop()
        if op==b"cm":
            a,b,c,e,f,g=map(float,args)
            scale*=math.sqrt(abs(a*e-b*c))
            matrix=matrix@np.array([[a,c,f],[b,e,g],[0.,0.,1.]])
        if op==b"Do":
            obj=p["/Resources"]["/XObject"][args[0]].get_object()
            if obj.get("/Subtype")=="/Image":
                width,height=[float(v) for v in np.linalg.norm(matrix[:2,:2],axis=0)]
                cs=str(obj.get("/ColorSpace"))
                for lab,channels_count in (("DeviceRGB",3),("DeviceCMYK",4),("DeviceGray",1)):
                    if lab in cs:channels.add(channels_count)
                if min(width,height)>0:
                    px=[int(obj["/Width"]),int(obj["/Height"])]
                    placed.append(dict(px=px,dpi=[72*px[0]/width,72*px[1]/height]))
        if op==b"w":lw=float(args[0])
        if op in (b"S",b"s",b"B",b"B*",b"b",b"b*"):widths.append(lw*scale)
        if op in (b"S",b"s",b"B",b"B*",b"b",b"b*",b"f",b"f*"):n+=1
        if op==b"Tf":sz.append(float(args[1]))
        if op.lower() in (b"g",b"rg",b"k"):channels.add(len(args))
    m.update(vector_paths=n,color_mode=colormode(channels) or "GRAY")
    if placed:
        m["images"]=placed;m["min_image_dpi"]=min(min(x["dpi"]) for x in placed)
    if widths:m["min_line_width_pt"]=min(widths)
    if sz:m["min_font_size_pt"]=min(sz)
    return im

def eps(path,m,work):
    data=path.read_bytes()
    if b'EPSF-' not in data[:100]:raise ValueError("not EPS")
    s=data.decode("latin1")
    def box(tag):
        rows=re.findall(r"^%%"+tag+r":\s*([^\r\n]+)",s,re.M)
        for v in rows[::-1]:
            if v.strip()!="(atend)":
                try:return [float(x) for x in v.split()[:4]]
                except ValueError:pass
    b=box("BoundingBox");hi=box("HiResBoundingBox")
    if not b or len(b)!=4:raise ValueError("EPS bounding box missing")
    x,y,u,v=hi or b
    if u<=x or v<=y:raise ValueError("invalid EPS bounds")
    m.update(format="EPS",bounding_box_pt=b,hires_box_pt=hi,width_mm=(u-x)/72*25.4,height_mm=(v-y)/72*25.4,
             bbox_contains_hires=b[0]<=x+.01 and b[1]<=y+.01 and b[2]>=u-.01 and b[3]>=v-.01,
             transparency=False,measurement="EPS DSC and executable body",page_count=1)
    names=re.findall(r"^%%Begin(?:Resource:\s*font|Font:)\s+(\S+)",s,re.M)
    types=re.findall(r"/FontType\s+(\d+)\s+def",s)
    if not names and types and "/CharStrings" in s:
        names=re.findall(r"/FontName\s+/([^\s/]+)\s+def",s)
    if "42" in types and not re.search(r"/sfnts\s*\[",s):
        raise ValueError("Type 42 resource without an embedded font program")
    m["eps_font_resources"]=names;m["eps_font_types"]=types
    body=s.split("%%EndProlog")[-1]
    m["eps_setlinewidth_pt"]=[float(v) for v in re.findall(r"(?m)^\s*(\d+(?:\.\d+)?)\s+setlinewidth\b",body)][:100]
    if not gs():
        m.update(fonts=[dict(name=k,kind="Type"+(types[i] if i<len(types) else "?"),embedded=True) for i,k in enumerate(names)])
        m["vector_paths"]=len(re.findall(r"(?m)^\s*(?:stroke|fill|eofill)\s*$",body))
        raise RuntimeError("EPS header inspected only. Ghostscript required to verify display")
    im=gs_image(path,work/"eps.png",True)
    proxy=work/"eps-probe.pdf"
    ghost(["-dEPSCrop","-sDEVICE=pdfwrite","-dAutoRotatePages=/None","-dEmbedAllFonts=true","-sOutputFile="+str(proxy),path])
    p={};pdf(proxy,p,work)
    for k in ("raster_images","images","min_image_dpi","min_line_width_pt","min_font_size_pt","text","vector_paths","color_mode","stroke_count"):
        if k in p:m[k]=p[k]
    m["measurement"]+=" + Ghostscript EPSCrop PNG; stroke, text and path observations via interpreted PDF proxy"
    m["proxy_fonts"]=p.get("fonts",[])
    m["fonts"]=[dict(name=k,kind="Type"+(types[i] if i<len(types) else "?"),embedded=True) for i,k in enumerate(names)]
    if not names and types and "/CharStrings" in s:
        m["fonts"]=[dict(name="PS resource",kind="Type"+kind,embedded=True) for kind in types]
    used=set(re.findall(r"(?m)^/(\S+)\s+[\d.]+\s+selectfont",body))
    m["eps_unembedded_fonts"]=sorted(used-set(names))
    for name in m["eps_unembedded_fonts"]:m["fonts"].append(dict(name=name,kind="external",embedded=False))
    if re.search(r"\bsetcmykcolor\b",body):m["color_mode"]="CMYK"
    elif re.search(r"\bsetrgbcolor\b",body):m["color_mode"]="RGB"
    return im

def inspect(path,work,m):
    m.update(file_name=path.name,file_size_bytes=path.stat().st_size,sha256=digest(path))
    with path.open("rb") as fp:magic=fp.read(24)
    if magic.startswith(b"%PDF-"):return pdf(path,m,work)
    if magic.startswith(b"%!PS"):return eps(path,m,work)
    return tiff(path,m)
