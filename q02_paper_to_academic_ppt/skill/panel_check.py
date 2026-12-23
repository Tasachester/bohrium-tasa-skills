"""Use actual caption lines, their locations and quoted text to identify a source panel."""
import re
import unicodedata
from contextlib import ExitStack
from pathlib import Path
import media
from story import ids

HEAD = re.compile(r'^(?:fig(?:ure)?|tab(?:le)?|图|表)\.?\s*[Ss]?\d+(?:[.-]\d+)*(?:\s*\([a-z]\)|[a-z](?![a-z]))?', re.I)
PROSE = re.compile(r'^(?:shows?|presents?|illustrates?|is|was|demonstrates?|provides?|compares?|depicts?|gives?|summari[sz]es?|lists?|reports?|can be|in |and |for |见|显示|提供|介绍|展示|表明|说明|给出|是)', re.I)
def norm(s):
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())
def label(s):
    return re.sub('[a-z]$','',s)
def title(s):
    return re.sub(r'[\W_]+','',HEAD.sub('',norm(s)))
def anchors(page):
    lines=[]
    for block in page.get_text('dict',flags=0)['blocks']:
        for line in block.get('lines',[]):
            s=norm(''.join(span['text'] for span in line['spans']))
            head=HEAD.match(s)
            if not head or not ids(s):continue
            rest=s[head.end():].strip()
            if not rest or PROSE.match(rest):continue
            if rest[0] not in '.:、|—–- ' and not (s.startswith(('图','表')) or len(rest.split())>=2):continue
            box=[round(q/d,6) for q,d in zip(line['bbox'],(page.rect.width,page.rect.height)*2)]
            lines.append(dict(id=label(ids(s)[0]),text=s,box=box))
    return lines
def check(row,f,page,all_lines,position):
    tags=set(label(s) for s in ids(f.get('caption','')) if s[0] in 'FT')
    if len(tags)!=1 or page.rotation:return dict(status='review',reason='multi-label, missing label or rotation')
    tag=next(iter(tags))
    lines=[a for a in all_lines if a['id'][0]==tag[0]]
    target=[a for a in lines if a['id']==tag]
    refs=[norm(e.get('quote','')) for e in row.get('evidence',[]) if e.get('file')==f['file'] and e.get('loc')=='p'+str(f['page'])]
    x,y,u,v=f.get('crop',[0,0,1,1])
    def near(a):
        l,t,r,b=a['box']
        dx=max(x-r, l-u,0)
        dy=max(y-b, t-v,0)
        # Preserve the start of a caption in multi-column text.
        return (dx*dx+dy*dy)**.5 + .35*max(0,x-l,l-u)
    def contains(a):
        l,t,r,b=a['box']
        return x-.002<=l<=u and y-.002<=.5*(t+b)<=v+.002
    inside=[a for a in lines if contains(a)]
    conflicting=[a for a in inside if a['id']!=tag]
    manual=str(f.get('crop_review') or '').strip()
    record=dict(file=f['file'],page=f['page'],crop=[x,y,u,v],label=tag,captions=lines[:24],status='review')
    def conflict(reason):
        if manual:
            record.update(reason=reason,manual=manual)
            return record
        raise ValueError(position+' panel conflict: '+reason+'; verify physical page and crop against the original PDF')
    if conflicting and not any(contains(a) for a in target):
        return conflict('crop includes '+conflicting[0]['id']+' instead of '+tag)
    if not target:
        record['reason']='no isolated matching caption'
        return record
    matching=[a for a in target if any(a['text'] in q or (q and q in a['text'] and tag in [label(z) for z in ids(q)]) for q in refs)]
    if len(target)>1 and len(matching)==1:target=matching
    if len(target)!=1:
        record['reason']='duplicate labels, cite the complete original caption'
        return record
    correct=target[0]
    others=[a for a in lines if a!=correct]
    if others:
        nearest=min(others,key=near)
        if (near(nearest)<.027 and near(correct)>near(nearest)+.046) or (contains(nearest) and not contains(correct)):
            return conflict('nearest caption is '+nearest['text'][:90]+'; expected '+correct['text'][:90])
    # The source_caption field is explicitly an exact transcription, not a translation.
    explicit=f.get('source_caption')
    if explicit and (not HEAD.match(norm(explicit)) or not title(explicit) or
                     not any(norm(explicit) in q for q in refs) or
                     not (norm(explicit) in correct['text'] or correct['text'] in norm(explicit))):
        return conflict('source_caption differs from cited caption line for '+tag)
    if matching:
        record.update(status='located',anchor=correct)
    else:
        record['reason']='only a cross-reference or abbreviated caption was found'
    return record

def edge_guard(page,fig,position):
    """Protect nearly complete page objects cut by a few points. Never include new words."""
    from paper_map import _bounds
    if page.rotation or not fig.get('crop') or not hasattr(page,'get_drawings'):
        return {'status':'review','reason':'rotation, missing crop or drawing API'}
    original=list(_bounds(fig['crop']))
    w,h=page.rect.width,page.rect.height
    a,b,c,d=[x*y for x,y in zip(original,(w,h,w,h))]
    area=(c-a)*(d-b)
    objects=[tuple(x['rect']) for x in page.get_drawings() if x.get('type') in ('s','fs')]
    objects.extend(tuple(x['bbox']) for x in page.get_image_info())
    candidates=[]
    for x,y,u,v in objects:
        if u-x<15 or v-y<15 or (u-x)*(v-y)<.012*area:continue
        hit=max(0,min(c,u)-max(a,x))*max(0,min(d,v)-max(b,y))
        cut=max(0,a-x,b-y,u-c,v-d)
        if .1<cut<=min(8,.018*min(w,h)) and hit>=.90*(u-x)*(v-y):
            candidates.append([x,y,u,v])
    if not candidates:return {'status':'no_nearby_cut','original':original}
    bounds=[max(0,min(a,min(r[0] for r in candidates)-2)),max(0,min(b,min(r[1] for r in candidates)-2)),
            min(w,max(c,max(r[2] for r in candidates)+2)),min(h,max(d,max(r[3] for r in candidates)+2))]
    def intersects(rect,word):
        x,y,u,v=rect
        return min(u,word[2])>max(x,word[0]) and min(v,word[3])>max(y,word[1])
    if any(intersects(bounds,s) and not intersects((a,b,c,d),s) for s in page.get_text('words')):
        raise ValueError(position+' extra text next to clipped graphic; set crop manually')
    proposal=[round(x/y,7) for x,y in zip(bounds,(w,h,w,h))]
    record=dict(status='review',original=original,proposed=proposal,objects=len(candidates))
    if fig.get('protect_edges') is True:
        fig['crop']=proposal
        record['status']='expanded'
    return record

def process(p,root,case):
    try:import fitz
    except ImportError:fitz=None
    with ExitStack() as scope:
        docs={};cache={}
        for n,row in enumerate(p['slides'],1):
            row.pop('panel_checks',None)
            for j,f in enumerate([row.get('figure'),*row.get('extra_figures',[])],1):
                name=(f or {}).get('file','')
                if not name.lower().endswith('.pdf') or name.startswith('@'):continue
                records=row.setdefault('panel_checks',[])
                if fitz is None:
                    records.append(dict(status='review',reason='PyMuPDF unavailable'))
                    continue
                path=media.source(Path(root),name)
                if path not in docs:docs[path]=scope.enter_context(fitz.open(path))
                doc=docs[path]
                if doc.needs_pass:raise ValueError('encrypted PDF needs an authorized readable copy')
                k=f.get('page')
                if type(k)!=int or not 1<=k<=len(doc):raise ValueError('invalid PDF page')
                page=doc[k-1]
                if (path,k) not in cache:cache[path,k]=anchors(page)
                pos=f'p{n} visual {j}'
                edge=None
                if f.get('protect_edges') is True:
                    if p.get('edits'):raise ValueError('a scoped edit cannot change the source crop')
                    edge=edge_guard(page,f,pos)
                rec=check(row,f,page,cache[path,k],pos)
                if edge:rec['edges']=edge
                records.append(rec)
    return p
