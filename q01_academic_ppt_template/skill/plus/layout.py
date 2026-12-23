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
    def short_tail(text,pt):
        """Avoid an isolated final CJK character, without inserting hard breaks."""
        import re
        if '\n' in text:return False
        if not re.search(r"[\u3400-\u9fff]",text):
            if len(text.split())<4:return False
            def advance(ch):
                if ch in ' iljtfr.,:;!()':return .29
                if ch in 'mwMW':return .82
                return .63 if ch.isupper() else .53
            width=sum(map(advance,text))
            ratio=width*pt/max(1,box[2]-12)
            return .95<ratio<1.30
        width=sum(1 if ud.east_asian_width(ch) in 'FW' else .31 if ch.isspace() else .58 for ch in text)
        ratio=width*pt/max(1,box[2]-12)
        return .96<ratio<1.32
    for sz in sizes:
        needed=measure(lines,box,sz,body)
        if style.get('reading') and role=='title' and short_tail(lines[0],sz) and sz!=sizes[-1]:
            continue
        if style.get('reading') and body and sz!=sizes[-1] and any(short_tail(v,sz) for v in lines[1:]):
            continue
        if needed<=box[3]: break
    if needed>box[3]+1:
        log["warnings"].append(f"{role} likely overflow {needed:g}pt > {box[3]:g}pt, rephrase or change slot")
    reading = style.get('reading') is True and role in ('title','body')
    lead=sz
    if reading and body:
        from pptx.enum.text import MSO_VERTICAL_ANCHOR
        frame.vertical_anchor=MSO_VERTICAL_ANCHOR.MIDDLE
        for candidate in (34,32,30,28,26):
            if candidate<=sz:break
            if style.get('beside_data') and (candidate>28 or
                sum(1 if ud.east_asian_width(x) in 'FW' else .56 for x in lines[0])*candidate>box[2]-14):
                continue
            if short_tail(lines[0],candidate):continue
            projected=measure(lines[:1],box,candidate,False)+(
                measure(lines[1:],box,sz,False)+24 if len(lines)>1 else 0)
            if projected < .8*box[3] and box[2]>420:
                lead=candidate
                needed=projected
                break
    for i,text in enumerate(lines):
        p=frame.paragraphs[0] if not i else frame.add_paragraph()
        p.text=text
        p.font.size=Pt(sz)
        p.space_after=Pt(0 if i==len(lines)-1 else sz*.23)
        p.space_before=Pt(0)
        p.line_spacing=1.05
        if reading:
            p.alignment=PP_ALIGN.LEFT
            p.font.bold=not i
            if not i and body:
                p.font.size=Pt(lead)
            if body and i:p.space_before=Pt(min(16,max(0,(box[3]-needed)/len(lines))))
            props=p._p.get_or_add_pPr()
            props.set('marL','0')
            props.set('indent','0')
            props.insert_element_before(OxmlElement('a:buNone'),'a:tabLst','a:defRPr','a:extLst')
            if role=='title' and style.get('accent_title') and not style.get('title_color'):
                p.font.color.theme_color=MSO_THEME_COLOR.ACCENT_1
            if body and not i and lead>=26 and style.get('accent_title') and not (
                    style.get('color') or style.get('body_color') or '\n' in text):
                # Use genuine type runs; never reformat the reported quantity.
                import re
                pattern=r'(?<![\w.])([+\-−]?\d+(?:\.\d+)?(?:[eE][+\-]?\d+)?(?:\s*(?:%|‰|ms|mV|mm|kg|mg|Hz|kPa|秒|次|件|份|例))?)'
                pieces=re.split(pattern,text)
                if 1<len(pieces)<=9:
                    p.clear()
                    for index,piece in enumerate(pieces):
                        if not piece:continue
                        run=p.add_run()
                        run.text=piece
                        if index%2:run.font.color.theme_color=MSO_THEME_COLOR.ACCENT_1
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
        if body and style.get('comparison'):
            headline=i%2==0
            p.font.bold=headline
            p.space_before=Pt(33 if headline and i else 0)
            p.space_after=Pt(8 if headline else 0)
            if headline:
                scale=next((v for v in (34,31,28,25) if measure([text],box,v,False)<1.6*v),sz)
                p.font.size=Pt(scale)
                p.font.color.rgb=RGBColor.from_string('0B6472' if not i else '224E89')
                for run in p.runs:
                    run.font.color.rgb=p.font.color.rgb
                if style.get('wide') and '    ' in text:
                    name,reading=text.split('    ',1)
                    if measure([name+reading+'     '],box,scale,False)<1.6*scale:
                        p.clear()
                        p.add_run().text=name
                        p.add_run().text='\t'
                        v=p.add_run()
                        v.text=reading
                        v.font.size=Pt(scale+3)
                        props=p._p.get_or_add_pPr()
                        lst=OxmlElement('a:tabLst')
                        tab=OxmlElement('a:tab')
                        tab.set('algn','r')
                        tab.set('pos',str(int(Pt(box[2]-14))))
                        lst.append(tab)
                        props.insert_element_before(lst,'a:defRPr','a:extLst')
            else:
                p.font.size=Pt(sz)
    log["text"].append(dict(role=role,pt=sz,box=box,estimated_height=needed,lead_pt=lead,
                            slot=None if slot is None else slot.placeholder_format.idx,
                            shape=shape.shape_id))

def transition_suffix(row):
    """Return only a separate transition. Preserve the speaker's original script byte for byte."""
    cue=(row.get("transition") or "").strip()
    if not cue:
        return ""
    text=(row.get("notes") or "").rstrip()
    if text.endswith(cue):
        lead=text[:-len(cue)]
        if not lead.strip() or lead.endswith(("\n","\r")) or lead.rstrip().endswith(tuple("。！？.!?…")):
            return ""
    return "\n"+row["transition"]


def make(slide,row,plan,W,H,n,root,work,log):
    style={**plan.get("style",{}),**row.get("style",{})}
    palette=style.get("journal_palette",{})
    boxes=row.get("boxes",{})
    used=set()
    def slot(role,types):
        s=locate(slide,row,role,types,used)
        if s is not None: used.add(s.placeholder_format.idx)
        return s
    title=slot("title",["CENTER_TITLE","TITLE"])
    if style.get('journal'):
        boxes=dict(boxes)
        boxes['title']=[.05*W,.069*H,.9*W,.107*H]
        tag=slide.shapes.add_textbox(Pt(.054*W),Pt(.012*H),Pt(.87*W),Pt(.051*H))
        tag.name='Section'
        f=tag.text_frame
        f.auto_size=MSO_AUTO_SIZE.NONE
        f.margin_top=f.margin_bottom=f.margin_left=Pt(0)
        q=f.paragraphs[0]
        q.text=f"{n:02d}    /    "+row.get("section",row.get("role",""))
        q.font.size=Pt(15)
        q.font.bold=True
        q.font.color.rgb=RGBColor.from_string(palette.get("section","096C68"))
        q.font.name=style['east_asian']
        if palette:
            media.east_asian_font(q.font,style['east_asian'])
            for run in q.runs:media.east_asian_font(run.font,style['east_asian'])
    if style.get('wide'):
        boxes=dict(boxes)
        boxes.setdefault('title',[.05*W,.032*H,.9*W,.15*H])
        boxes.setdefault('body',[.05*W,.205*H,.9*W,.64*H])
    tb=boxes.get("title") or bounds(title) or [.055*W,.04*H,.89*W,.145*H]
    label(slide,title,tb,[row["title"]],"title",style,log)
    if style.get('wide'):
        # Native rules frame the heading and the source line on light backgrounds.
        from pptx.enum.shapes import MSO_CONNECTOR
        for fraction,ink,weight in ((.184,palette.get('rule','1F6680'),1.6),(.913,palette.get('footer_rule','BECFD7'),.85)):
            line=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Pt(.05*W),Pt(fraction*H),Pt(.95*W),Pt(fraction*H))
            line.line.color.rgb=RGBColor.from_string(ink)
            line.line.width=Pt(weight)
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
    if lines and style.get('journal') and not figs:
        from pptx.enum.shapes import MSO_CONNECTOR
        # A joined argument in the original content placeholder, with a separate visual cue.
        region=[.087*W,.218*H,.845*W,.64*H]
        span=min(.237,.068+sum(max(1,len(v)//29+1) for v in lines)*.043)
        edge=slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,Pt(.056*W),Pt((.538-span)*H),Pt(.056*W),Pt((.538+span)*H))
        edge.line.color.rgb=RGBColor.from_string(palette.get("rule","137D75"))
        edge.line.width=Pt(4)
        label(slide,body,region,lines,'body',style,log)
    elif lines: label(slide,body,bb or area,lines,"body",dict(style,beside_data=True) if style.get('journal') and figs else style,log)
    if figs:
        x,y,w,h=fb or area
        gap=.015*W
        each=(w-gap*(len(figs)-1))/len(figs)
        import partition
        grid=None if separate or row.get("panel_grid") is False else partition.arrange(figs,[x,y,w,h],gap,root,work,style,log)
        for j,f in enumerate(figs):
            try:
                target=pictures[j] if separate or not j else None
                default=bounds(target) if separate else [x+(each+gap)*j,y,each,h]
                if style.get('wide') and len(figs)==2 and separate:
                    default=[(.05 if j==0 else .535)*W,.207*H,(.455 if j==0 else .415)*W,.665*H]
                elif style.get('wide') and len(figs)==1 and not lines:
                    ht=min(.65*H,68*len(f['table'])+34) if 'table' in f else .65*H
                    default=[.05*W,.54*H-ht/2,.9*W,ht]
                a,b,c,d=f.get("box",grid[j] if grid else default)
                cap=f.get("caption","")
                from typography import adjust_caption
                ch=adjust_caption(f,c,d,style) if cap else 0
                if not cap: log["warnings"].append("visual needs an explicit label/source")
                if 'table' in f or ('pdf_table' in (f.get('data') or {}) and style.get('journal_palette')):
                    f={**{k:style[k] for k in ('font','east_asian','journal_palette') if style.get(k)},**f}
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
        import r1B
        r1B.number(slide,row.get("footer",plan.get("footer","")),n,len(plan["slides"]),log)
    refs=list(dict.fromkeys(f"{e.get('file','')} {e.get('loc','')}" for e in row.get("evidence",[])))
    notes=row.get("notes","").strip()
    if not notes: log["issues"].append("speaker notes missing")
    for item in row.get('differences',[]):
        notes+=f"\n{item['field']}   {item['target']} ({item['target_value']}) − {item['base']} ({item['base_value']}) = {item['difference']} {item['delta_unit']}"
        if 'magnitude_difference' in item:
            notes+=f"\n绝对值变化   |{item['target_value']}| − |{item['base_value']}| = {item['magnitude_difference']} {item['delta_unit']}"
    notes+=transition_suffix(row)
    if row.get("transition"):
        log["transition_delivery"]="included in script" if not transition_suffix(row) else "appended once"
    if row.get("qa"): notes+="\n\nQ&A  "+row["qa"]
    if refs and plan.get("refs_in_notes",True): notes+="\n\n"+" · ".join(refs)
    if row.get("uncertainty"): notes+="\n"+row["uncertainty"]
    slide.notes_slide.notes_text_frame.text=notes
    log["delivered_notes"]=notes
