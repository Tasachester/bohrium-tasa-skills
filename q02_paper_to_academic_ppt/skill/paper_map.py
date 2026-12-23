"""Reconcile source regions, the planned narrative, native objects and final render."""
import math
import re
from media import source,digest

def _bounds(a):
    if not isinstance(a,(list,tuple)) or len(a)!=4 or any(type(n) not in (int,float) or not math.isfinite(n) for n in a):
        raise ValueError("need four finite fractional bounds")
    if not (0<=a[0]<a[2]<=1 and 0<=a[1]<a[3]<=1):raise ValueError("crop outside physical page")
    return a

def _covers(rect,inner):
    return all(x<=y+1e-5 for x,y in zip([rect[0],rect[1],inner[2],inner[3]],[inner[0],inner[1],rect[2],rect[3]]))

def _region(fig,page,record,warn):
    import fitz
    from story import ids
    c=record["crop"]
    W,H=page.rect.width,page.rect.height
    box=fitz.Rect(c[0]*W,c[1]*H,c[2]*W,c[3]*H)
    scale=min(1.8,900/max(box.width,box.height))
    pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),clip=box,colorspace=fitz.csGRAY,alpha=False)
    if not pix.width or not pix.height:raise ValueError("blank or uniform crop, check original region")
    from PIL import Image
    lo,hi=Image.frombytes("L",(pix.width,pix.height),pix.samples).getextrema()
    record["gray_range"]=[lo,hi]
    if lo==hi:raise ValueError("blank or uniform crop, check original region")
    if page.rotation:
        warn.append("rotated PDF, inspect crop and caption visually")
        return
    # A nearby caption is a positioning cue. It cannot establish scientific meaning.
    names=set(ids(fig.get("caption","")))
    candidates=[]
    for block in page.get_text("blocks"):
        if len(block)>6 and block[6]!=0:continue
        s=block[4].strip()
        if not re.match(r"^(?:Fig(?:ure)?\.?|Tab(?:le)?\.?|图|表)\s*[Ss]?\d",s,re.I):continue
        tag=next(iter(ids(s)),None)
        if not tag:continue
        x,y,u,v=block[:4]
        dx=max(0,box.x0-u,x-box.x1)/W
        dy=max(0,box.y0-v,y-box.y1)/H
        candidates.append((round(math.hypot(dx,dy),5),tag,[round(z/t,6) for z,t in zip((x,y,u,v),(W,H,W,H))]))
    matches=[a for a in candidates if a[1] in names or any(re.sub("[a-z]$","",n)==a[1] for n in names)]
    record["caption_candidates"]=sorted(candidates)[:6]
    if matches:
        delta=min(matches)[0]
        record["caption_gap"]=delta
        if (delta>.26 and box.get_area()/page.rect.get_area()<.12) or (delta>.12 and min(candidates)[0]<.03 and min(candidates)[1] not in names):
            if not fig.get("crop_review","").strip():
                raise ValueError("crop distant from cited caption. Check same-page panel or record crop_review for a confirmed exception")
            warn.append("manual crop exception must be checked against the source")
        elif delta>.10:warn.append("crop far from caption, confirm panel")
    elif names:warn.append("caption not isolated in PDF text, inspect original panel")
    marks=fig.get("crop_text",[])
    if not isinstance(marks,list) or any(not isinstance(s,str) or not s.strip() for s in marks):
        raise ValueError("crop_text must list exact PDF text anchors")
    for target in marks:
        hits=page.search_for(target)
        if not hits:raise ValueError("text anchor not extractable, record a reviewed box instead: "+target)
        if not any(box.contains(h) for h in hits):raise ValueError("text anchor outside crop: "+target)
    record["crop_text"]=marks

def inspect_figures(plan,root,work):
    records=[];errors=[];warnings=[]
    for i,row in enumerate(plan["slides"],1):
        figs=([row["figure"]] if row.get("figure") else [])+row.get("extra_figures",[])
        for j,f in enumerate(figs,1):
            item={"page":i,"ordinal":j,"caption":f.get("caption",""),"kind":f.get("kind","table" if "table" in f else "image")}
            records.append(item)
            if not f.get("file"):continue
            prefix=f"p{i} visual {j}: "
            try:
                name=f["file"]
                path=source(work,name[1:]) if name.startswith("@") else source(root,name)
                c=_bounds(f.get("crop",[0,0,1,1]))
                item.update(file=name,sha256=digest(path),crop=c)
                if f.get("source_sha256",item["sha256"])!=item["sha256"]:raise ValueError("wrong source digest")
                for region in f.get("keep_regions",[]):
                    if not _covers(c,_bounds(region)):raise ValueError("protected region omitted")
                item["keep_regions"]=f.get("keep_regions",[])
                if path.suffix.lower()!=".pdf":continue
                item["source_page"]=index=f["page"]
                if type(index)!=int or index<1:raise ValueError("invalid PDF page")
                try:import fitz
                except ImportError:
                    if f.get("crop_text"):raise ValueError("crop_text requires PyMuPDF")
                    warnings.append(prefix+"PyMuPDF unavailable, compare the crop to the actual page manually")
                    continue
                with fitz.open(path) as doc:
                    if index>len(doc):raise ValueError("PDF page outside source")
                    notes=[]
                    _region(f,doc[index-1],item,notes)
                    warnings.extend(prefix+s for s in notes)
            except Exception as e:errors.append(prefix+str(e))
    return dict(issues=errors,warnings=warnings,figures=records)

def reconcile(plan,story,changes,structure,render,data,diagrams):
    """Join by 1-based page, guarding against shifted rows and lost notes or references."""
    rows=[];issues=[];warnings=[]
    def index(report,label):
        items=report.get("pages",[])
        if [p.get("page") for p in items]!=list(range(1,len(plan["slides"])+1)):
            issues.append("missing or reordered "+label+" pages")
        return {p["page"]:p for p in items}
    st=index(story,"story");built=index(changes,"layout");objs=index(structure,"native");images=index(render,"preview")
    for i,row in enumerate(plan["slides"],1):
        s=st.get(i,{});b=built.get(i,{});o=objs.get(i,{});r=images.get(i,{})
        refs=s.get("references",[])
        if not refs:issues.append(f"p{i}: no references for the claim")
        if not b.get("delivered_notes") or not o.get("notes_chars"):issues.append(f"p{i}: no notes in output")
        if not o.get("editable_text_shapes"):issues.append(f"p{i}: no editable text")
        if s.get("range_s")!=[b.get("start_s"),b.get("end_s")]:issues.append(f"p{i}: speaking interval changed")
        visuals=[x for x in diagrams.get("figures",[]) if x["page"]==i]
        if len(visuals)!=len(b.get("figures",[])):issues.append(f"p{i}: missing planned visual")
        for spec,placed in zip(visuals,b.get("figures",[])):
            if "sha256" in spec and placed.get("sha256")!=spec["sha256"]:issues.append(f"p{i}: source file changed")
        rows.append(dict(page=i,role=s.get("role"),claim=s.get("claim"),seconds=s.get("range_s"),
                         next_question=s.get("story_to_next"),accept=s.get("acceptance"),sources=refs,
                         uncertainty=row.get("uncertainty",""),visuals=visuals,slide_part=o.get("slide"),
                         inference_checks=s.get("inference_checks",[]),
                         data_links=[v for v in data.get("links",[]) if v.get("page")==i],
                         layout=b.get("layout"),template_matches=o.get("template_matches",{}),
                         editable_text_shapes=o.get("editable_text_shapes",0),notes=b.get("delivered_notes"),
                         preview=r.get("preview"),review=r.get("warnings",[])+s.get("warnings",[])))
    return dict(pages=rows,issues=issues,warnings=warnings,seconds=story.get("seconds"),
                deck_sha256=changes.get("deck_sha256"),pdf_sha256=render.get("pdf_sha256"))
