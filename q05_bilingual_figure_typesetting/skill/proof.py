"""Spatial gate on real model proposals and file-based checks. No text drawing or translation."""
from pathlib import Path
from PIL import Image,ImageChops,ImageOps,ImageFilter
import io,os,re,shutil,subprocess
from plan import load_image,require,sha
RESAMPLE=getattr(Image,"Resampling",Image).LANCZOS

def index(base,version):
    return next(v for v in base["versions"] if v["id"]==version)

def span_diff(a,b):
    require(a.size==b.size,"canvas size differs")
    parts=ImageChops.difference(a.convert("RGBA"),b.convert("RGBA")).split()
    diff=parts[0]
    for p in parts[1:]:diff=ImageChops.lighter(diff,p)
    return diff

def delta(a,b,rows):
    d=span_diff(a,b);total=a.width*a.height
    changed=total-d.histogram()[0]
    for row in rows:d.paste(0,tuple(row["slot"]))
    return dict(all_changed_pixels=changed,changed_outside_slots=total-d.histogram()[0],outside_bbox=d.getbbox())

def mask(base,v):
    m=Image.new("L",base["size"],0)
    for row in v["labels"]:m.paste(255,tuple(row["slot"]))
    return m

def spatial_mask(original,generated,base,v):
    allowed=mask(base,v)
    for row in v["labels"]:
        if row["background"]!="flat":continue
        slot=row["slot"]
        _,prior=bgdiff(original.crop(slot))
        _,proposal=bgdiff(generated.crop(slot))
        sensitive=prior.point(lambda p:255 if p>=3 else 0)
        fresh=proposal.point(lambda p:255 if p>=24 else 0)
        # Include the anti-aliased fringe. Discard incidental model noise in clear whitespace.
        pixels=ImageChops.lighter(sensitive,fresh).filter(ImageFilter.MaxFilter(5))
        allowed.paste(pixels,tuple(slot))
    return allowed

def on_white(a):
    white=Image.new("RGBA",a.size,"white")
    return Image.alpha_composite(white,a.convert("RGBA")).convert("RGB")
def bgdiff(a):
    im=on_white(a)
    border=[]
    for x in range(0,im.width,max(1,im.width//40)):
        border.extend([im.getpixel((x,y)) for y in (0,im.height-1)])
    for y in range(0,im.height,max(1,im.height//40)):
        border.extend([im.getpixel((x,y)) for x in (0,im.width-1)])
    rgb=tuple(sorted(c)[len(c)//2] for c in zip(*border))
    return rgb,span_diff(im,Image.new("RGB",im.size,rgb))
def count_above(im,t):return sum(im.histogram()[t+1:])
def line_regions(m):
    runs=[]
    for y in range(m.height):
        if not count_above(m.crop((0,y,m.width,y+1)),48):continue
        if not runs or y-runs[-1][1]>1:runs.append([y,y+1])
        else:runs[-1][1]=y+1
    return [r for r in runs if r[1]-r[0]>=2]
def ocr(im):
    """Keep raw readings. Never replace a recognition error with the expected string."""
    langs="chi_sim+eng"
    if shutil.which("tesseract"):
        buf=io.BytesIO();im.save(buf,format="PNG")
        for code in [langs,"eng"]:
            try:
                res=subprocess.run(["tesseract","stdin","stdout","-l",code,"--psm","6"],input=buf.getvalue(),capture_output=True,timeout=14)
                if not res.returncode:return {"engine":"Tesseract "+code,"text":res.stdout.decode("utf8","replace").strip()}
            except Exception:pass
    try:
        import fitz
        prefix=os.environ.get("TESSDATA_PREFIX")
        if not prefix:raise ValueError("local tessdata not configured")
        if not (Path(prefix)/"chi_sim.traineddata").exists():langs="eng"
        pix=fitz.Pixmap(fitz.csRGB,im.width,im.height,im.tobytes(),False)
        with fitz.open(stream=pix.pdfocr_tobytes(language=langs,tessdata=prefix),filetype="pdf") as d:
            return {"engine":"PyMuPDF/Tesseract "+langs,"text":d[0].get_text().strip()}
    except Exception as e:return {"engine":None,"text":None,"reason":str(e)[:140]}
def inspect_tile(original,new,row,out,i,recognize):
    a,b,c,d=row["slot"];x,y,u,w=row["box"]
    old=original.crop(row["slot"]);tile=new.crop(row["slot"])
    prev,source_mask=bgdiff(old);bg,m=bgdiff(tile)
    source_mask.paste(0,(x-a,y-b,u-a,w-b))
    busy=count_above(source_mask,38)
    metrics={"id":row["id"],"outside_old_box_ink":busy,"background_delta":max(abs(q-s) for q,s in zip(prev,bg)),
          "changed_pixels":tile.width*tile.height-span_diff(old,tile).histogram()[0]}
    issues=[];alerts=[]
    if not metrics["changed_pixels"]:issues.append("unchanged slot; verify the model actually replaced the old text")
    if row["background"]=="flat":
        if busy>max(5,.00025*tile.width*tile.height):issues.append("existing ink outside the old label; narrow the slot or protect graphics")
        if metrics["background_delta"]>12:issues.append("background mismatch at seam")
    else:alerts.append("complex background: verify texture, old letter removal, and object boundaries manually")
    upright=tile.rotate(row["angle"],expand=True)
    m=m.rotate(row["angle"],expand=True)
    spans=line_regions(m)
    ink=m.point(lambda x:255 if x>48 else 0).getbbox()
    h=[e-s for s,e in spans]
    metrics.update(ink_box_local=ink,line_heights=h,line_count=len(h),planned_count=len(row["layout"]["lines"]))
    if not ink and row["background"]=="flat":issues.append("no readable foreground")
    if ink:
        gap=min(ink[0],ink[1],m.width-ink[2],m.height-ink[3])
        metrics["margin_px"]=gap
        if row["background"]=="flat":
            if gap==0:issues.append("foreground touches slot boundary")
            elif gap<3:alerts.append("small margin")
            if len(spans)!=metrics["planned_count"]:alerts.append("line count differs from plan")
            if h and min(h)<row["layout"]["px"]*.48:alerts.append("small ink height, check superscripts and legibility")
            if len(spans)>1:
                metrics["min_gap"]=min(t[0]-s[1] for s,t in zip(spans,spans[1:]))
                if metrics["min_gap"]<3:alerts.append("check line separation")
        if row["anchor"] and row["angle"]==0 and row["align"]=="center":
            err=abs((ink[0]+ink[2])/2+a-row["anchor"][0])
            metrics["offset_x_px"]=err
            if err>max(6,tile.width*.12):alerts.append("check ownership relative to leader endpoint")
    scale=max(1,min(3,1700/max(upright.size)))
    def zoom(im):
        return im.resize((round(im.width*scale),round(im.height*scale)),RESAMPLE)
    image=zoom(on_white(upright))
    image.save(out/f"{i:03d}-new.png")
    zoom(on_white(old.rotate(row["angle"],expand=True))).save(out/f"{i:03d}-old.png")
    reading=ocr(image) if recognize else {"engine":None,"text":None,"reason":"disabled; direct observation required"}
    if not reading["text"]:alerts.append("independent transcription required")
    elif re.sub(r"\s+","",reading["text"])!=re.sub(r"\s+","","".join(row["layout"]["lines"])):
        alerts.append("OCR differs, inspect crop including punctuation, signs and units")
    metrics.update(ocr=reading,issues=issues,alerts=alerts)
    return metrics

def stage(source,candidate,base,v,out,mode,recognize,retained=None):
    original=load_image(source);generated=load_image(candidate)
    require(sha(source)==base["source_sha256"],"source file changed")
    require(candidate.read_bytes()!=source.read_bytes(),"no new candidate")
    W,H=original.size;w,h=generated.size
    error=abs(w/h/(W/H)-1)
    if mode=="direct":
        require(original.size==generated.size and Image.open(candidate).format=="PNG","direct mode needs original resolution PNG")
    require(error<=.015,"model changed aspect ratio or cropped. Re-edit with locked canvas")
    if generated.size!=original.size:generated=generated.resize(original.size,RESAMPLE)
    before=delta(original,generated,v["labels"])
    out.mkdir(parents=True,exist_ok=False)
    draft=out/v["file"]
    if mode=="direct":
        shutil.copyfile(candidate,draft)
    else:
        # The editor supplied all foreground and background pixels inside the authorized slots.
        # Copy from the original elsewhere. No new text or inferred content is introduced.
        active=spatial_mask(original,generated,base,v)
        composed=Image.composite(generated,original,active)
        for slot,previous in retained or []:
            composed.paste(previous.crop(slot),tuple(slot))
            active.paste(0,tuple(slot))
        active.save(out/"applied-mask.png")
        opts={k:original.info[k] for k in ("icc_profile","dpi") if k in original.info}
        if composed.getextrema()[-1]==(255,255):composed=composed.convert("RGB")
        composed.save(draft,format="PNG",**opts)
    new=load_image(draft);after=delta(original,new,v["labels"])
    require(after["changed_outside_slots"]==0,"non-target pixels changed; retry model or use allowed clipping")
    proofs=[inspect_tile(original,new,r,out,i,recognize) for i,r in enumerate(v["labels"],1)]
    issues=[p["id"]+": "+e for p in proofs for e in p["issues"]]
    return dict(version=v["id"],mode=mode,filename=v["file"],size=list(new.size),candidate_size=[w,h],
                candidate_sha256=sha(candidate),draft_sha256=sha(draft),original_sha256=sha(source),
                raw_after_scale=before,final=after,observations=proofs,issues=issues)
