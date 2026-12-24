"""Comparisons and explicit evidence channels. Unknowns never imply success."""
from rules import num,boolean,color,codec,key
import re,math,unicodedata

def canon(s):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",s).replace("−","-")).casefold()

def evaluate(r,m,record):
    d=r.values;checks={}
    def add(k,req,actual,passed,method=None):
        item={"required":req,"measured":actual,"pass":bool(actual is not None and passed)}
        if method:item["method"]=method
        if k in r.original:item["input_field"]=r.original[k]
        checks[k]=item
    def test(k,req,actual,f,note=None):
        add(k,req,actual,actual is not None and f(actual),note)
    def at_least(k,v,tol=1e-5,note=None):
        test(k,v,m.get(k),lambda x:x+tol>=num(v),note)
    add("file_name",r.name,m.get("file_name"),r.name==m.get("file_name"))
    add("format",r.format,m.get("format"),m.get("format")==r.format,"magic bytes and type-aware decoder")
    add("readable",True,m.get("readable",False),m.get("readable") and not m.get("repaired"),m.get("measurement"))
    test("page_count",d.get("page_count",1),m.get("page_count"),lambda x:x==num(d.get("page_count",1)))
    for k in ["nonblank","geometry_ok","visual_match","no_clipping"]:
        add(k,True,m.get(k),m.get(k) is True,"decoded image vs fresh source render and page limits")
    if r.eps:add("bounding_box",True,m.get("bbox_contains_hires"),m.get("bbox_contains_hires"))
    glyphs=record.get("glyph_warnings",[])
    add("missing_glyphs",0,len(glyphs)+m.get("missing_glyphs",0),not glyphs and not m.get("missing_glyphs") and m.get("readable"),
        "Matplotlib glyph warnings and PDF replacement characters when available; review visible symbols")
    for a,mm in zip(("width","height"),r.mm):
        k=a+"_mm"
        tol=num(d.get("tolerance_mm",12.71/r.dpi+.0005 if r.tiff else .36 if r.eps and not m.get("hires_box_pt") else .02))
        test(k,mm,m.get(k),lambda x:abs(mm-x)<=tol,f"absolute tolerance {tol:.6g} mm")
    if r.tiff:
        for a,p in zip(("width","height"),r.px):add(a+"_px",p,m.get(a+"_px"),m.get(a+"_px")==p)
        dpi=m.get("dpi_xy")
        add("dpi",r.dpi,m.get("dpi"),dpi and all(abs(v-r.dpi)<=num(d.get("dpi_tolerance",.01)) for v in dpi),
            "both resolution tags, adjusted for ResolutionUnit")
        test("compression",d.get("compression","lossless (default)"),m.get("compression"),
             lambda v:v==r.comp if "compression" in d else v in ("lzw","raw","deflate","packbits","group3","group4"),"TIFF tag 259")
    elif "dpi" in d or "min_dpi" in d:
        # A vector page has no global dpi. A pure vector page has no constrained raster placements.
        n=m.get("raster_images")
        if n==0:
            add("dpi",d.get("dpi",d.get("min_dpi")),{"raster_images":0,"applicable":False},True,
                "no bitmap placements; vector artwork has no global DPI")
        else:
            test("dpi",r.dpi,m.get("min_image_dpi"),lambda x:x>=r.dpi*.99,
                 "minimum decoded placement PPI. Source detail is tested separately")
    if "color_mode" in d or r.tiff:
        test("color_mode",d.get("color_mode",r.mode),m.get("color_mode"),lambda v:v==r.mode,
             "decoded mode or painted color operators; gray primitives permitted in RGB/CMYK")
    fonts=m.get("fonts") or []
    if not r.tiff and fonts:
        if not any(k in d for k in ("embed_fonts",)):
            add("embed_fonts",True,all(f["embedded"] for f in fonts),all(f["embedded"] for f in fonts))
        if not any(k in d for k in ("allow_type3","forbid_type3")):
            b=any(key(f["kind"]) in ("type3","type_3") for f in fonts);add("forbid_type3",True,not b,not b)
    if not r.alpha:
        add("opaque_output",True,not m.get("transparency") if "transparency" in m else None,not m.get("transparency"))
    native=record.get("native_sources",[])
    for k,v in d.items():
        if k in checks or k in ("tolerance_mm","dpi_tolerance","background"):continue
        if re.match(r"^(?:width|height)_(cm|inch|inches|in|pt)$",k):
            scale=dict(cm=10,pt=25.4/72).get(k.split("_")[-1],25.4)
            row=checks[k.split("_")[0]+"_mm"]
            add(k,v,row["measured"]/scale if row["measured"] is not None else None,row["pass"])
        elif k.startswith("max_file_size_"):
            factor={"bytes":1,"mb":1000000,"kb":1000,"mib":1048576}[k.split("_")[-1]]
            n=m.get("file_size_bytes")
            add(k,v,n/factor if n is not None else None,n is not None and n<=num(v)*factor,"stat size in bytes / "+str(factor))
        elif k in ("min_line_width_pt","min_font_size_pt","min_margin_mm","min_vector_paths"):
            if k=="min_vector_paths":test(k,v,m.get("vector_paths"),lambda x:x>=num(v))
            elif k=="min_line_width_pt" and r.tiff:
                at_least(k,v,1e-6,m.get("linewidth_method"))
            elif k=="min_font_size_pt" and r.tiff:
                sizes=[q["pt"] for q in record.get("labels",[])]
                add(k,v,min(sizes) if sizes else None,bool(sizes) and min(sizes)>=num(v) and m.get("visual_match"),
                    "source typesetting plus raster label-region check only; TIFF has no font metadata")
            else:at_least(k,v,.001)
        elif k=="min_dpi" and r.tiff:at_least(k,v,.01)
        elif k=="min_dpi" and not r.tiff:
            if m.get("raster_images")==0:add(k,v,{"applicable":False,"raster_images":0},True)
            else:test(k,v,m.get("min_image_dpi"),lambda x:x>=num(v)*.99)
        elif k=="min_image_dpi":
            if m.get("raster_images")==0:add(k,v,{"applicable":False,"raster_images":0},True,"no placed bitmap")
            elif r.tiff:test(k,v,m.get("dpi"),lambda x:x>=num(v)-.01)
            else:at_least(k,v,.01*num(v),"effective placement DPI including applied transformation")
        elif k=="bits_per_sample":test(k,v,m.get(k),lambda x:x==num(v))
        elif k=="single_page":test(k,v,m.get("page_count"),lambda n:n==1 or not boolean(v))
        elif k in ("allow_transparency","transparency","no_transparency","flatten_transparency"):
            alpha=m.get("transparency")
            ok=((boolean(v) or not alpha) if k=="allow_transparency" else
                (alpha==boolean(v) if k=="transparency" else (not boolean(v) or not alpha)))
            if k in ("flatten_transparency","no_transparency"):
                add(k,v,None if alpha is None else not alpha,ok,"absence of live transparency in exported artwork")
            else:add(k,v,alpha,ok,"presence of live transparency; permission does not require its use")
        elif k in ("vector_only","allow_raster","max_raster_images"):
            n=m.get("raster_images")
            ban=(boolean(v) if k=="vector_only" else not boolean(v)) if k!="max_raster_images" else False
            test(k,v,n,lambda n:n<=num(v) if k=="max_raster_images" else not ban or n==0,"number of placed bitmaps")
        elif k=="require_vector":
            n=m.get("vector_paths");test(k,v,n,lambda x:x>0 or not boolean(v),"painted paths")
        elif k=="text_searchable":
            s=bool(m.get("text","").strip());add(k,v,s,s or not boolean(v))
        elif k in ("embed_fonts","allow_type3","forbid_type3","font_type","font_family"):
            embedded=bool(fonts) and all(f['embedded'] for f in fonts)
            t3=any(key(f['kind']) in ("type3","type_3") for f in fonts)
            if k=="embed_fonts":add(k,v,embedded,embedded or not boolean(v))
            elif k in ("allow_type3","forbid_type3"):
                ban=not boolean(v) if k=="allow_type3" else boolean(v)
                add(k,v,not t3 if k=="forbid_type3" else t3,not ban or not t3,"inspect font resource types")
            elif k=="font_family":
                names=[f['name'] for f in fonts]
                if r.tiff:names=record.get("source_fonts",[])
                normalize=lambda s:re.sub("[^a-z0-9]","",s.lower())
                add(k,v,names,bool(names) and all(any(normalize(x) in normalize(name) for x in r.families) for name in names),
                    "source font resolution only for TIFF; PDF/EPS resource names otherwise")
            else:
                kinds=[f["kind"] for f in fonts]
                ok=all((f["kind"] in ("Type42","TrueType","CIDFontType2") or f.get("extension")=="ttf" or f["kind"]=="Type0" and f["embedded"])
                       if key(v) in ("42","type42","type_42","truetype","true_type","ttf") else key(f["kind"])==key(v) for f in fonts)
                add(k,v,kinds,bool(kinds) and ok)
        elif k=="required_text":
            expected=[v] if isinstance(v,str) else v
            if r.tiff or r.eps:
                pool=" ".join(t["text"] for t in record["labels"]) if m.get("visual_match") else ""
            else:pool=m.get("text","")
            found=[s for s in expected if canon(s) in canon(pool)]
            add(k,v,found,len(found)==len(expected),"source strings and decoded edge support for TIFF/EPS, extracted PDF text otherwise")
        else:add(k,v,None,False,"no verified rule; inspect requirement")
    if native:
        lim=num(d.get("min_image_dpi",d.get("min_dpi",d.get("dpi",0))))
        val=min(min(q["effective_dpi"]) for q in native)
        if lim:add("native_image_detail_dpi",lim,val,val>=lim*.99,"original array dimensions / plotted extent, no recovery by interpolation")
    for k,v in r.unknown.items():add(k,v,None,False,"unmapped requirement; resolve against original brief")
    if record.get("errors"):add("processing","no errors",record["errors"],False)
    return checks
