"""Lay out the speaker's claims inside true template slots. Units are points."""
import math, unicodedata as ud
from pptx.util import Pt
from pptx.enum.text import MSO_AUTO_SIZE, PP_ALIGN
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.dml.color import RGBColor
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
import media

def bounds(shape):
    if shape is None: return None
    vals = shape.left,shape.top,shape.width,shape.height
    return [round(x/12700,3) for x in vals] if all(v is not None for v in vals) and min(vals[2:])>0 else None

def locate(slide,row,role,allowed,used):
    idx = row.get("slots",{}).get(role,"auto")
    if idx is None: return None
    for s in slide.placeholders:
        if s.placeholder_format.idx in used: continue
        if idx!="auto" and s.placeholder_format.idx==idx:
            slot_type=str(s.placeholder_format.type).split()[0]
            if slot_type not in allowed:
                raise ValueError(f"wrong {role} placeholder type {slot_type} at {idx}")
            return s
    if idx!="auto":
        raise ValueError(f"no unique {role} placeholder {idx}")
    reserved={v for v in row.get("slots",{}).values() if type(v) is int}
    choices=[s for s in slide.placeholders if s.placeholder_format.idx not in used|reserved
             and str(s.placeholder_format.type).split()[0] in allowed and bounds(s)]
    if not choices: return None
    # Keep a specialised visual slot free for its own type.
    return max(choices,key=lambda s: (role.startswith("figure") and str(s.placeholder_format.type).split()[0]==allowed[0],
                                      s.width*s.height))

def measure(lines,box,pt,body):
    w,h=box[2:]
    def width(c):
        if ud.east_asian_width(c) in "FW": return 1
        if c in " .,il!()": return .29
        return .65 if c.isupper() else .54
    usable=max(w-12-(pt*.95 if body else 0),1)
    n=sum(max(1,math.ceil(sum(map(width,line))*pt/usable)) for t in lines for line in t.splitlines())
    return round(pt*(1.22*n+.23*(len(lines)-1))+7,2)

def label(slide,slot,box,lines,role,style,log):
    if not lines: return
    if not box or min(box[2:])<=0: raise ValueError(f"no room for {role}")
    box=list(map(float,box))
    inherited=slot is not None and bounds(slot)
    if slot is not None and slot.has_text_frame:
        shape=slot
        if not inherited or any(abs(a-b)>.05 for a,b in zip(box,inherited)):
            shape.left,shape.top,shape.width,shape.height=[Pt(x) for x in box]
    else:
        shape=slide.shapes.add_textbox(*(Pt(v) for v in box))
        shape.name=role
        if role in ("title","body"): log["warnings"].append(role+" uses fallback text box")
    frame=shape.text_frame
    frame.clear()
    frame.word_wrap=True
    frame.auto_size=MSO_AUTO_SIZE.NONE
    frame.margin_left=frame.margin_right=Pt(4)
    frame.margin_top=frame.margin_bottom=Pt(2)
    body=role=="body"
    default={"title":[32,30,28,26,24],"body":[22,20,18],"caption":[15,14],"footer":[12]}
    sizes=style.get(role,default[role])
    if isinstance(sizes,(int,float)): sizes=[sizes]
    for sz in sizes:
        needed=measure(lines,box,sz,body)
        if needed<=box[3]: break
    if needed>box[3]+1:
        log["warnings"].append(f"{role} likely overflow {needed:g}pt > {box[3]:g}pt, rephrase or change slot")
    for i,text in enumerate(lines):
        p=frame.paragraphs[0] if not i else frame.add_paragraph()
        p.text=text
        p.font.size=Pt(sz)
        p.space_after=Pt(0 if i==len(lines)-1 else sz*.23)
        p.space_before=Pt(0)
        p.line_spacing=1.05
        if slot is None:
            p.font.color.theme_color=MSO_THEME_COLOR.TEXT_1
            if role=="title": p.font.bold=True
        if role in ("caption","footer"):
            p.alignment=PP_ALIGN.CENTER if role=="caption" else PP_ALIGN.RIGHT
        if style.get("font"):
            p.font.name=style["font"]
        if style.get("east_asian"):
            props=p.font._element
            el=props.find(qn("a:ea"))
            if el is None:
                el=OxmlElement("a:ea")
                props.insert_element_before(el,"a:cs","a:sym","a:hlinkClick","a:hlinkMouseOver","a:extLst")
            el.set("typeface",style["east_asian"])
        col=style.get(role+"_color",style.get("color"))
        if col: p.font.color.rgb=RGBColor.from_string(col.lstrip("#").upper())
    log["text"].append(dict(role=role,pt=sz,box=box,estimated_height=needed,
                            slot=None if slot is None else slot.placeholder_format.idx,
                            shape=shape.shape_id))

def make(slide,row,plan,W,H,n,root,work,log):
    style={**plan.get("style",{}),**row.get("style",{})}
    boxes=row.get("boxes",{})
    used=set()
    def slot(role,types):
        s=locate(slide,row,role,types,used)
        if s is not None: used.add(s.placeholder_format.idx)
        return s
    title=slot("title",["CENTER_TITLE","TITLE"])
    tb=boxes.get("title") or bounds(title) or [.055*W,.04*H,.89*W,.145*H]
    label(slide,title,tb,[row["title"]],"title",style,log)
    lines=row.get("body",[])
    if isinstance(lines,str): lines=[lines]
    figs=[row["figure"]] if row.get("figure") else []
    figs.extend(row.get("extra_figures",[]))
    body=slot("body",["BODY","OBJECT","SUBTITLE"]) if lines else None
    # Keep compatible chart, table or picture slots. An explicit mapping takes
    # priority over auto assignment, including the later panels in a comparison.
    pictures=[]
    for k,fig in enumerate(figs,1):
        role="figure" if k==1 else f"figure{k}"
        typ="TABLE" if "table" in fig else "CHART" if "series" in fig else "PICTURE"
        allowed=[typ,"OBJECT"] + (["BITMAP"] if typ=="PICTURE" else [])
        if k==1:
            allowed.append("BODY")
        pictures.append(slot(role,allowed))
    pic=pictures[0] if pictures else None
    separate=(len(figs)>1 and all(bounds(obj) for obj in pictures)
              and (not lines or boxes.get("body") or bounds(body)) and not boxes.get("figure"))
    if len(figs)>1 and not separate:
        if any(row.get("slots",{}).get(f"figure{k}") is not None for k in range(2,len(figs)+1)):
            raise ValueError("each requested visual placeholder needs a distinct usable slot; "
                             "provide a separate body box or choose a wider layout")
        log["warnings"].append("shared visual area: only the first visual can inherit a placeholder")
    # Respect explicitly assigned slots. Otherwise use two real columns, or split one slot.
    y=max(.21*H,tb[1]+tb[3]+.018*H)
    area=[.055*W,y,.89*W,.9*H-y]
    bb=boxes.get("body") or bounds(body)
    fb=boxes.get("figure") or bounds(pic)
    if lines and figs and (not bb or not fb):
        x,y,w,h=bb or fb or area
        if "body" in boxes and not fb or "figure" in boxes and not bb:
            raise ValueError("specify both body and figure boxes when overriding a shared slot")
        gap=.02*W
        bw=(w-gap)*float(row.get("body_fraction",.38))
        bb=[x,y,bw,h]
        fb=[x+bw+gap,y,w-gap-bw,h]
        log["changes"].append("split shared area into text and visual regions")
    if lines: label(slide,body,bb or area,lines,"body",style,log)
    if figs:
        x,y,w,h=fb or area
        gap=.015*W
        each=(w-gap*(len(figs)-1))/len(figs)
        for j,f in enumerate(figs):
            try:
                target=pictures[j] if separate or not j else None
                default=bounds(target) if separate else [x+(each+gap)*j,y,each,h]
                a,b,c,d=f.get("box",default)
                cap=f.get("caption","")
                ch=f.get("caption_h",40) if cap else 0
                if not cap: log["warnings"].append("visual needs an explicit label/source")
                art=media.put(slide,f,[a,b,c,d-ch],target,root,work,log["issues"],log["warnings"])
                art["caption"]=cap
                log["figures"].append(art)
                if cap: label(slide,None,[a,b+d-ch,c,ch],[cap],"caption",style,log)
            except Exception as e:
                log["issues"].append(f"visual {j+1}: {type(e).__name__} {e}")
    ft=row.get("footer",plan.get("footer",""))
    if ft:
        ft=ft.replace("{n}",str(n)).replace("{N}",str(len(plan["slides"])))
        label(slide,None,boxes.get("footer",plan.get("footer_box",[.05*W,.933*H,.9*W,.054*H])),[ft],"footer",style,log)
    refs=list(dict.fromkeys(f"{e.get('file','')} {e.get('loc','')}" for e in row.get("evidence",[])))
    notes=row.get("notes","").strip()
    if not notes: log["issues"].append("speaker notes missing")
    if row.get("transition"): notes+="\n"+row["transition"]
    if row.get("qa"): notes+="\n\nQ&A  "+row["qa"]
    if refs and plan.get("refs_in_notes",True): notes+="\n\n"+" · ".join(refs)
    if row.get("uncertainty"): notes+="\n"+row["uncertainty"]
    slide.notes_slide.notes_text_frame.text=notes
    log["delivered_notes"]=notes
