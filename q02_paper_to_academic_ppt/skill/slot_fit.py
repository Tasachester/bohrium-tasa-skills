"""Fit a misplaced visual inside a real second template slot without moving locked text."""
import math
import media,template,layout

def _valid(a):
    return (isinstance(a,(tuple,list)) and len(a)==4 and
            all(type(t) in (int,float) and math.isfinite(t) for t in a) and min(a[2:])>0)
def _inside(a,b):
    return all(a[i]>=b[i]-.05 and a[i]+a[i+2]<=b[i]+b[i+2]+.05 for i in (0,1))
def _touch(a,b):
    return all(min(a[i]+a[i+2],b[i]+b[i+2])-max(a[i],b[i])>.05 for i in (0,1))

def process(p,root,case):
    if p.get('auto_fit') is not True:return p
    if p.get('edits'):raise ValueError('do not reposition a scoped edit')
    prs=template.open_deck(media.source(root,p['template']))
    w,h=prs.slide_width/12700,prs.slide_height/12700
    canvas=[0,0,w,h]
    layouts=[l for m in prs.slide_masters for l in m.slide_layouts]
    for i,r in enumerate(p['slides'],1):
        r.pop('fit_report',None)
        f=r.get('figure')
        if not f or not r.get('body') or r.get('extra_figures') or r.get('auto_fit') is False:continue
        boxes=r.get('boxes',{})
        box=f.get('box',boxes.get('figure'))
        if box is None:continue
        if not _valid(box):raise ValueError(f'p{i} invalid visual box')
        lid=r['layout']
        if type(lid)!=int or not 0<=lid<len(layouts):raise ValueError('invalid layout index')
        l=layouts[lid]
        slots=r.get('slots',{})
        choices=[o for o in l.placeholders if str(o.placeholder_format.type).split()[0] in
                 ('BODY','OBJECT','PICTURE','TABLE','CHART','BITMAP') and layout.bounds(o)]
        def matches(o,role):
            k=slots.get(role,'auto')
            return k=='auto' or k==o.placeholder_format.idx
        text=[o for o in choices if matches(o,'body') and
              str(o.placeholder_format.type).split()[0] in ('BODY','OBJECT') and
              o.placeholder_format.idx!=slots.get('figure')]
        if not text:raise ValueError(f'p{i} no free body slot, choose a two-column layout')
        # Mirror the original largest-slot choice for body unless the author bound it.
        body=max(text,key=lambda o:o.width*o.height)
        bb=boxes.get('body') or layout.bounds(body)
        obstacles=[bb]
        for o in l.placeholders:
            if 'TITLE' in str(o.placeholder_format.type) and layout.bounds(o):
                obstacles.append(boxes.get('title') or layout.bounds(o))
        footer=r.get('footer',p.get('footer'))
        if footer:obstacles.append(boxes.get('footer') or p.get('footer_box') or [.05*w,.933*h,.9*w,.054*h])
        for holder in (l,l.slide_master):
            for o in holder.shapes:
                fixed=layout.bounds(o)
                if not o.is_placeholder and fixed and fixed[2]*fixed[3]<.65*w*h:
                    obstacles.append(fixed)
        if _inside(box,canvas) and not any(_touch(box,o) for o in obstacles):continue
        kind='TABLE' if 'table' in f or f.get('kind')=='table' else 'CHART' if 'series' in f or f.get('data') else 'PICTURE'
        usable=[]
        for candidate in choices:
            if candidate.placeholder_format.idx==body.placeholder_format.idx or not matches(candidate,'figure'):continue
            if str(candidate.placeholder_format.type).split()[0] not in (kind,'OBJECT','BODY'):continue
            x,y,c,d=layout.bounds(candidate)
            x1,y1=max(x,0),max(y,0)
            x2,y2=min(x+c,w),min(y+d,h)
            spaces=[(x1,y1,x2,y2)]
            for ox,oy,ow,oh in obstacles:
                rest=[]
                for a,b,z,t in spaces:
                    if not _touch([a,b,z-a,t-b],[ox,oy,ow,oh]):
                        rest.append((a,b,z,t))
                        continue
                    for sub in ((a,b,ox-4,t),(ox+ow+4,b,z,t),(a,b,z,oy-4),(a,oy+oh+4,z,t)):
                        if sub[2]-sub[0]>=80 and sub[3]-sub[1]>=60:rest.append(sub)
                spaces=sorted(set(rest),key=lambda q:(q[2]-q[0])*(q[3]-q[1]),reverse=True)[:20]
            for a,b,z,t in spaces:
                ch=f.get('caption_h',40) if f.get('caption') else 0
                if z-a<90 or t-b-ch<55:continue
                if 'table' in f and t-b-ch<len(f['table'])*(f.get('pt',16)*1.24+5):continue
                usable.append(((z-a)*(t-b),candidate.placeholder_format.idx,[a,b,z-a,t-b]))
        if not usable and len(choices)==1 and slots.get('figure','auto')=='auto' and 'body' not in boxes:
            # Keep the original body placeholder. Use the original engine's native
            # shared-slot geometry for the visual, without inventing a placeholder.
            x,y,width,height=bb
            gap=.02*w
            frac=float(r.get('body_fraction',.38))
            if not .2<=frac<=.8:raise ValueError(f'p{i} invalid body_fraction for shared space')
            left=(width-gap)*frac
            dest=[x+left+gap,y,width-gap-left,height]
            text_area=[x,y,left,height]
            lines=r['body'] if isinstance(r['body'],list) else [r['body']]
            cap=f.get('caption_h',40) if f.get('caption') else 0
            enough=dest[2]>=130 and dest[3]-cap>=max(60,len(f.get('table',[]))*(f.get('pt',16)*1.24+5))
            enough=enough and layout.measure(lines,text_area,18,True)<=height
            if enough and _inside(bb,canvas) and not any(_touch(bb,o) for o in obstacles[1:]):
                f.pop('box',None)
                boxes.pop('figure',None)
                r['slots']={**slots,'body':body.placeholder_format.idx,'figure':None}
                r['fit_report']=dict(original=box,placed=dest,body_slot=body.placeholder_format.idx,
                                     figure_slot=None,split_body=text_area,layout=lid,unit='pt')
                continue
        if not usable:raise ValueError(f'p{i} no safe second slot, choose a compatible layout or shorten the caption')
        _,idx,dest=max(usable)
        r['slots']={**slots,'body':body.placeholder_format.idx,'figure':idx}
        f['box']=dest
        if 'figure' in boxes:boxes['figure']=dest
        r['fit_report']=dict(original=box,placed=dest,body_slot=body.placeholder_format.idx,
                             figure_slot=idx,layout=lid,obstacles=obstacles,unit='pt')
    return p
