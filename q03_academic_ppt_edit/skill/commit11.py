"""Explicitly linked replacements with an input-bound, replay-safe local journal."""
from pathlib import Path
from zipfile import ZipFile
import json,hashlib,shutil,os,uuid,re
import media,deck,edit,template
def require(ok,msg):
    if not ok:raise ValueError(msg)
def expand(doc,op,report):
    n=op['page'];ops=[];s=doc.slides[n-1]
    require(type(n)==int and 1<=n<=len(doc.slides),'invalid linked page')
    require(isinstance(op['links'],list) and op['links'],'missing explicit linked edits')
    targets=report.setdefault('linked',[])
    for rule in op['links']:
        old,new=rule['old'],rule['new']
        require(all(isinstance(v,str) and v.strip() for v in [old,new]) and old!=new,'distinct nonempty literals required')
        ids=rule['shapes']
        require(isinstance(ids,list) and all(type(i)==int and i>0 for i in ids) and type(rule.get('notes',False))==bool,'list exact text object IDs and a notes boolean')
        require(ids or rule.get('notes'),'no linked targets')
        for sid in ids+([None] if rule.get('notes') else []):
            action='text' if sid is not None else 'notes'
            if sid is None:
                require(s.has_notes_slide and s.notes_slide.notes_text_frame is not None,'missing original notes')
                text=s.notes_slide.notes_text_frame.text
            else:
                shape=edit._shape(s,sid)
                require(shape.has_text_frame,'linked target is not a text frame')
                text=shape.text
            prior=[item for item in targets if item['page']==n and item['id']==sid]
            require(not any(old in item['old'] or item['old'] in old for item in prior),'overlapping linked replacements')
            require(text.find(old)>=0 and text.find(old)==text.rfind(old),'linked original must match exactly once')
            require(not (old in new and new in text),'replacement already present, use original receipt or confirm a new edit')
            spot=text.index(old)
            require(not (old[-1].isdigit() and text[spot+len(old):spot+len(old)+1].isdigit())
                    and not (old[0].isdigit() and spot and text[spot-1].isdigit()),'ambiguous numeric boundary in linked reference')
            before=prior[-1]['after'] if prior else text
            require(before.find(old)>=0 and before.find(old)==before.rfind(old),'linked replacement conflict')
            targets.append(dict(page=n,id=sid,old=old,new=new,before=before,after=before.replace(old,new,1)))
            step=dict(page=n,op=action,old=old,new=new,reason=op['reason'])
            if sid is not None:step['shape']=sid
            ops.append(step)
    return ops
def inspect(path,report):
    if not report.get('linked'):return
    doc=template.open_deck(path)
    targets={(e['page'],e['id']):e['after'] for e in report['linked']}
    for (n,sid),after in targets.items():
        slide=doc.slides[n-1]
        actual=edit._shape(slide,sid).text if sid is not None else slide.notes_slide.notes_text_frame.text
        require(actual==after,'stale linked target or unexpected follow-on replacement')
def fingerprint(root,plan):
    return dict(request=media.digest(plan),inputs={p.relative_to(root).as_posix():media.digest(media.source(root,p.relative_to(root))) for p in sorted(root.rglob('*')) if p.is_file()})
def members(path):
    with ZipFile(path) as z:
        names=z.namelist()
        require(len(names)==len(set(names)),'duplicate package member')
        return {k:hashlib.sha256(z.read(k)).hexdigest() for k in names}
def store(path,data):
    tmp=path.parent/(uuid.uuid4().hex+'.tmp')
    with tmp.open('x',encoding='utf8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    os.replace(tmp,path)
def pre(root,plan,work,out):
    log=work/'transaction.json'
    if not log.exists():return None
    item=deck.load(log)
    require(item['origin']==fingerprint(root,plan),'transaction conflicts with input or plan')
    require(item['destination']==str(out.resolve()),'transaction destination changed')
    require(media.digest(work/'before.pptx')==item['before'],'rollback copy changed')
    require(media.digest(out/'deck.pptx')==item['after'],'output changed since transaction')
    require(media.digest(work/'expanded.json')==item['expanded'],'expanded request changed')
    if item.get('pdf'):require(media.digest(out/'deck.pdf')==item['pdf'],'export changed')
    for k,h in item['evidence'].items():require(media.digest(media.source(out,k))==h,'transaction artifact changed: '+k)
    if (out/'final-check.json').exists():
        final=deck.load(out/'final-check.json')
        require(final.get('result_sha256')==media.digest(out/'result.json') and not final['issues'] and final['review_sha256']==media.digest(out/'review.json'),'invalid finalized artifact')
    else:require(media.digest(out/'result.json')==item['result'],'result changed')
    return item
def record(root,plan,work,out,origin,rc,mode):
    request=deck.load(plan)
    if 'transaction_id' not in request or not (out/'deck.pptx').exists():return
    require(origin==fingerprint(root,plan),'inputs changed mid-transaction')
    before=work/'before.pptx';after=out/'deck.pptx'
    require(media.digest(before)==request['starter_sha256'],'rollback copy mismatch')
    old,new=members(before),members(after)
    diff=[dict(part=k,old=old.get(k),new=new.get(k)) for k in sorted(old.keys()|new.keys()) if old.get(k)!=new.get(k)]
    changes=deck.load(out/'changes.json')
    require(changes['deck_sha256']==media.digest(after),'unbound result')
    events=[{k:e.get(k) for k in ('page','shape','op','row','col','before','after','reason') if k in e} for e in changes['edits']]
    keep={p.relative_to(out).as_posix():media.digest(p) for p in out.rglob('*') if p.is_file() and p.relative_to(out).as_posix() not in ('review.json','final-check.json','result.json')}
    item=dict(id=request['transaction_id'],origin=origin,destination=str(out.resolve()),before=media.digest(before),after=media.digest(after),
        expanded=media.digest(work/'expanded.json'),evidence=keep,result=media.digest(out/'result.json'),mode=mode,exit=rc,changed_parts=diff,events=events,
        pdf=media.digest(out/'deck.pdf') if (out/'deck.pdf').exists() else None)
    store(work/'transaction.json',item)
