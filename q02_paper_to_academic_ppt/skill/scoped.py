"""Local replacements in a real starter, with byte checks outside authorized parts."""
import hashlib
from zipfile import ZipFile
from lxml import etree as ET
import media,template

NS={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
    'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
def sha(b):return hashlib.sha256(b).hexdigest()
def _check(condition,msg):
    if not condition:raise ValueError('scoped edit: '+msg)

def process(p,root,case):
    if 'edits' not in p:return p
    _check(isinstance(p['edits'],list) and p['edits'] and p.get('starter'),'need a starter and explicit edits')
    if not p.get('template'):p['template']=p['starter']
    pages=len(p['slides'])
    for op in p['edits']:
        _check(isinstance(op,dict) and op.get('op') in ('text','notes'),'only text and notes are supported')
        n=op.get('page')
        _check(type(n)==int and 1<=n<=pages,'invalid page')
        if op['op']=='text':_check(type(op.get('shape'))==int and op['shape']>0,'shape ID required')
        else:_check('shape' not in op,'notes use the notes body only')
        _check(set(op)<={'op','page','shape','before','after','reason'},'unknown edit parameter')
        a,b=op.get('before'),op.get('after')
        _check(all(isinstance(s,str) and s.strip() and not any(c in s for c in '\r\n\t') for s in (a,b))
               and a!=b,'before/after must be different complete runs')
        row=p['slides'][n-1]
        body=row.get('body',[])
        if isinstance(body,str):body=[body]
        planned=[row.get('title'),*body] if op['op']=='text' else [row.get(k) for k in ('notes','transition','qa','uncertainty')]
        _check(b in planned,'replacement must equal a checked field of the target slide')
        for scope in (p,case,case.get('constraints') or {}):
            if not isinstance(scope,dict):continue
            if scope.get('allowed_pages') is not None:
                _check(n in scope['allowed_pages'],'outside allowed pages')
            for k in ('protected_pages','locked_pages'):
                _check(n not in (scope.get(k) or []),'protected page')
            if op['op']=='notes':
                _check(scope.get('allow_notes') is not False and scope.get('allow_notes_edits') is not False,'notes locked')
                _check(n not in (scope.get('protected_notes_pages') or []),'protected notes')
            else:
                sid=op['shape']
                if scope.get('allowed_shapes') is not None:
                    _check(sid in scope['allowed_shapes'].get(str(n),[]),'shape outside allowed scope')
                for k in ('locked_shapes','protected_shapes'):
                    _check(sid not in (scope.get(k) or {}).get(str(n),[]),'protected shape')
    return p

def _parse(raw):
    return ET.fromstring(raw,parser=ET.XMLParser(resolve_entities=False,load_dtd=False,no_network=True))
def _run(xml,op,word):
    if op['op']=='text':
        nodes=xml.xpath('./p:cSld/p:spTree/p:sp[p:nvSpPr/p:cNvPr/@id=$sid]',namespaces=NS,sid=str(op['shape']))
    else:
        nodes=xml.xpath('./p:cSld/p:spTree/p:sp[p:nvSpPr/p:nvPr/p:ph/@type="body"]',namespaces=NS)
    _check(len(nodes)==1,'missing or ambiguous editable object')
    hits=[t for t in nodes[0].xpath('./p:txBody/a:p/a:r/a:t',namespaces=NS) if t.text==word]
    _check(len(hits)==1,'need exactly one matching text run on page '+str(op['page']))
    return hits[0]
def _part(slide,op):
    if op['op']=='notes':
        _check(slide.has_notes_slide,'missing starter notes')
        return str(slide.notes_slide.part.partname).lstrip('/')
    return str(slide.part.partname).lstrip('/')
def _edit_and_check(path,dest,prs,ops):
    with ZipFile(path) as src:
        names=src.namelist()
        _check(len(names)==len(set(names)) and not any(x.startswith('_xmlsignatures/') for x in names),
               'duplicate or signed package requires manual review')
        modified={};targets=set();by_part={}
        for op in ops:
            name=_part(prs.slides[op['page']-1],op)
            if name not in modified:modified[name]=_parse(src.read(name))
            xml=modified[name]
            target=_run(xml,op,op['before'])
            identity=(name,xml.getroottree().getpath(target))
            _check(identity not in targets,'same run edited twice')
            targets.add(identity)
            target.text=op['after']
            by_part.setdefault(name,[]).append(op)
        with ZipFile(dest,'x') as out:
            out.comment=src.comment
            for item in src.infolist():
                name=item.filename
                val=src.read(name) if name not in modified else ET.tostring(modified[name],encoding='UTF-8',xml_declaration=True,standalone=True)
                # ZipFile.writestr mutates its ZipInfo argument. Keep the original archive index intact.
                from copy import copy
                out.writestr(copy(item),val)
        parts=[]
        with ZipFile(dest) as saved:
            _check(saved.namelist()==names,'package inventory changed')
            for name in names:
                old,new=src.read(name),saved.read(name)
                if name not in modified:
                    _check(old==new,'unexpected part changed: '+name)
                    continue
                restored=_parse(new)
                for op in reversed(by_part[name]):_run(restored,op,op['after']).text=op['before']
                _check(ET.tostring(restored,method='c14n')==ET.tostring(_parse(old),method='c14n'),
                       'change outside target runs in '+name)
                parts.append(dict(part=name,before=sha(old),after=sha(new)))
    return dict(changed=parts,unchanged_parts=len(names)-len(parts),exact_restoration=True)

def construct(plan,root,work,out,changes,issues,warnings):
    starter=media.source(root,plan['starter'])
    tpl=media.source(root,plan['template'])
    prs=template.open_deck(starter)
    _check(len(prs.slides)==len(plan['slides']),'annotate every original slide, keep the original page count')
    orig_hash=media.digest(starter)
    target=out/'deck.pptx'
    proof=_edit_and_check(starter,target,prs,plan['edits'])
    _check(media.digest(starter)==orig_hash,'input changed during edit')
    saved=template.open_deck(target)
    pages=[];elapsed=0
    for n,(slide,row) in enumerate(zip(saved.slides,plan['slides']),1):
        notes=slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else ''
        _check(notes.strip(),f'p{n} missing notes')
        visuals=[o for o in slide.shapes if o.has_table or o.has_chart or o._element.tag.endswith('}pic')]
        figs=[]
        for fig in ([row['figure']] if row.get('figure') else [])+row.get('extra_figures',[]):
            matches=[o for o in visuals if o.shape_id==fig.get('starter_shape')] if fig.get('starter_shape') else visuals
            _check(len(matches)==1,f'p{n} set starter_shape to the original visual ID')
            obj=matches[0]
            _check(all(f['shape']!=obj.shape_id for f in figs),'one annotation per existing visual')
            item=dict(shape=obj.shape_id,caption=fig.get('caption',''))
            if fig.get('file'):
                _check(hasattr(obj,'image'),'expected original picture')
                name=fig['file']
                src=media.source(work,name[1:]) if name.startswith('@') else media.source(root,name)
                item.update(sha256=media.digest(src),image_sha256=sha(obj.image.blob))
                warnings.append(f'p{n} preserved picture: compare original crop and cited source visually')
            figs.append(item)
        _check(len(visuals)==len(figs),f'p{n} annotate every original visual')
        end=elapsed+row['seconds']
        pages.append(dict(page=n,layout=row['layout'],layout_name=slide.slide_layout.name,title=row['title'],
                          start_s=elapsed,end_s=end,text=[],figures=figs,delivered_notes=notes,issues=[],warnings=[],
                          changes=[op for op in plan['edits'] if op['page']==n],role=row.get('role','')))
        elapsed=end
    changes.update(template=plan['template'],template_sha256=media.digest(tpl),size_pt=[prs.slide_width/12700,prs.slide_height/12700],
                   starter=dict(file=plan['starter'],sha256=orig_hash),scoped_verification=proof,
                   pages=pages,seconds=elapsed,budget=plan.get('seconds'),audience=plan.get('audience'),deck_sha256=media.digest(target))
    (out/'notes.md').write_text('\n\n'.join(f"## {r['page']}  {r['title']}  ({r['start_s']}–{r['end_s']} s)\n\n"+r['delivered_notes']
                                            for r in pages),encoding='utf-8')
    return tpl
