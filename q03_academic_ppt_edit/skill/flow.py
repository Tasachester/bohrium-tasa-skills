"""R11. A narrow adapter for the actual R10a pipeline. Run once per process."""
import sys,json,shutil,argparse,importlib
from pathlib import Path
import advance,enrich,deck,media,template,anchor,edit
FEATURES='ABC'
def need(ok,msg):
    if not ok:raise ValueError(msg)
def hard_locks(doc,ops,case,plan):
    # Same ancestor and merged-region semantics as locking.py, now also for locked_objects.
    for op in ops:
        n=op['page'];sid=op.get('shape')
        if op['op']=='add_figure':continue
        if op['op']!='notes':
            shape=edit._shape(doc.slides[n-1],sid)
            ids={sid}|{int(p.xpath('./p:nvGrpSpPr/p:cNvPr/@id')[0]) for p in shape._element.iterancestors() if p.tag.endswith('}grpSp')}
        else:ids=set()
        for scope in [plan,case,case.get("constraints") or {}]:
            for field in ('protected_objects','locked_objects'):
                for lock in scope.get(field,[]):
                    need(isinstance(lock,dict) and type(lock.get('page'))==int,'invalid protected object')
                    if lock['page']!=n:continue
                    if lock.get('op')=='notes':
                        need(op['op']!='notes','locked speaker notes')
                        continue
                    need(type(lock.get('shape'))==int,'protected object needs a shape ID')
                    if lock['shape'] not in ids:continue
                    if op['op']=='cell' and lock['shape']==sid:
                        i,j=op['row'],op['col'];c=shape.table.cell(i-1,j-1)
                        if lock.get('row',i) not in range(i,i+c.span_height) or lock.get('col',j) not in range(j,j+c.span_width):continue
                    raise ValueError(f'p{n} protected object or ancestor {lock["shape"]}')
def execute(args):
    root,work,plan,out=args.root,args.work,args.plan,args.out
    for x in (root,work,out):
        for y in (root,work,out):
            if x is not y:need(not x.is_relative_to(y),'separate input, work and output')
    need(not (plan.is_relative_to(out) or plan.is_relative_to(root)) or plan.is_file(),'missing plan')
    need(args.mode=='check' or not (args.pdf or args.before_pdf),'only check accepts supplied exports')
    req=deck.load(plan)
    tx=('transaction_id' in req or any(o.get('op')=='linked' for o in req.get('edits',[])))
    if tx:
        need('C' in FEATURES,'linked transactions unavailable in this edition')
        need(isinstance(req.get('transaction_id'),str) and req['transaction_id'].strip() and req.get('edits'),'explicit transaction_id and edits required')
        import commit11
        if args.mode!='lint':
            old=commit11.pre(root,plan,work,out)
            if old and (args.mode=='produce' or old['mode']=='check'):
                if args.mode=='check':
                    need(args.pdf and media.digest(args.pdf)==old.get('pdf'),'different PDF on replay')
                    if old.get('before_pdf'):need(args.before_pdf and media.digest(args.before_pdf)==old['before_pdf'],'different before PDF on replay')
                print(json.dumps(dict(replayed=True,stage=old['mode'],original_exit=old['exit'],sha256=old['after'])))
                return old['exit']
            if args.mode=='check':need(old is not None,'transaction needs the original produce receipt')
            origin=commit11.fingerprint(root,plan)
    work.mkdir(parents=True,exist_ok=True)
    audit=work/('enhanced-check.json' if args.mode=='check' else 'enhanced.json')
    report=dict(features=enrich.ENABLED+list(FEATURES),issues=[],warnings=[],mode=args.mode)
    with audit.open('x',encoding='utf8') as fh:
        try:
            if tx and args.mode=='produce':
                before=media.source(root,req['starter'])
                need(media.digest(before)==req['starter_sha256'],'wrong starter version')
                need(not out.exists() or not any(out.iterdir()),'fresh destination required')
                with before.open('rb') as source,(work/'before.pptx').open('xb') as dest:shutil.copyfileobj(source,dest)
            with advance.extension():
                prepare10,inspect10=enrich.prepare,enrich.inspect
                def prepare(root,p,r):
                    if not p.get('edits'):return prepare10(root,p,r)
                    starter=media.source(root,p['starter'])
                    need(media.digest(starter)==p.get('starter_sha256'),'wrong starter version')
                    doc=template.open_deck(starter);expanded=[]
                    for op in p['edits']:
                        kind=op['op']
                        if kind=='locate' and 'A' in FEATURES:
                            import address11
                            expanded.extend(address11.expand(doc,op,r))
                        elif kind=='sync_region' and 'B' in FEATURES:
                            import series11
                            expanded.extend(series11.expand(root,doc,op,p,r))
                        elif kind=='linked' and 'C' in FEATURES:
                            expanded.extend(commit11.expand(doc,op,r))
                        else:
                            need(kind not in ('locate','sync_region','linked'),'operation unavailable in this edition: '+kind)
                            expanded.append(op)
                    p=prepare10(root,{**p,'edits':expanded},r)
                    if not r['issues']:
                        resolved=anchor.resolve(p,root)
                        hard_locks(doc,resolved['edits'],deck.load(root/'case.json'),p)
                    return p
                def inspect(root,p,path,r):
                    inspect10(root,p,path,r)
                    if 'B' in FEATURES:importlib.import_module('series11').inspect(root,path,r)
                    if tx:commit11.inspect(path,r)
                enrich.prepare,enrich.inspect=prepare,inspect
                try:
                    from delta9 import exact_cells
                    with exact_cells(report):rc=enrich.run(args,report)
                finally:enrich.prepare,enrich.inspect=prepare10,inspect10
            if tx and args.mode!='lint' and (out/'changes.json').exists() and (out/'deck.pptx').is_file():
                if rc==0 or (args.mode=='produce' and (work/'preflight.json').exists() and deck.load(work/'preflight.json').get('stage')=='native_verified'):
                    commit11.record(root,plan,work,out,origin,rc,args.mode)
                    if args.before_pdf:
                        item=deck.load(work/'transaction.json');item['before_pdf']=media.digest(args.before_pdf)
                        commit11.store(work/'transaction.json',item)
        except Exception as ex:
            rc=1;report['issues'].append(type(ex).__name__+': '+str(ex))
        report.update(exit=rc,stage='blocked_or_partial' if rc else ('preflight' if args.mode=='lint' else 'needs_review'))
        json.dump(report,fh,ensure_ascii=False,indent=2,default=str)
    print(json.dumps(dict(report=str(audit),stage=report['stage'],issues=report['issues'][:8]),ensure_ascii=False))
    return rc
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['lint','produce','check'])
    for name,default in [('root','/input'),('plan','/app/work/plan.json'),('work','/app/work/run'),('out','/app/output'),('pdf',None),('before-pdf',None)]:p.add_argument('--'+name,type=Path,default=default)
    args=p.parse_args()
    for name in ['root','work','plan','out']:
        setattr(args,name,getattr(args,name).resolve())
    try:sys.exit(execute(args))
    except Exception as err:
        print(json.dumps(dict(blocked=True,reason=str(err)),ensure_ascii=False));sys.exit(1)
