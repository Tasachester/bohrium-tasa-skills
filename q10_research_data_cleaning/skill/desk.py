"""Build, replay and deliver one reviewed work order. No network or generated code."""
import argparse, csv, json, re, shutil, time, tempfile
from collections import Counter
from pathlib import Path
from handoff import read, dump, inside, need, sha, pointer, inspect, input_hashes, versions, finish
from output_rules import schemas
ANALYSIS = False
marker = "<<<review>>>"

def skeleton(spec):
    obj={}
    for s in schemas(spec):
        for k in s.get('required',[]):
            sub=s.get('properties',{}).get(k)
            if isinstance(sub,dict) and ('properties' in sub or 'fields' in sub):
                obj[k]=skeleton(sub) or marker
            else:
                obj[k]=marker
    if isinstance(spec,dict) and "case_id" in spec and not {"properties","required","type","fields"}&spec.keys():
        def placeholders(v):
            return {k:placeholders(item) for k,item in v.items()} if isinstance(v,dict) and v else marker
        obj=placeholders(spec)
    return obj

def targets(spec):
    if not isinstance(spec,dict):return
    if "case_id" in spec:
        for value in spec.values():
            if isinstance(value,str) and re.fullmatch(r"[\w.-]+\.(?:csv|tsv|txt|json|md|html)",value) and value!="result.json":
                yield value
    for key in ('required_files','required_artifacts'):
        group=spec.get(key,[])
        if not isinstance(group,list):continue
        for f in group:
            if isinstance(f,dict):
                if f.get('required') is False:continue
                f=f.get('path',f.get('filename'))
            if isinstance(f,str):
                f=f.removeprefix('/app/output/').removeprefix('./')
                if f!='result.json':yield f

def draft(args,case,ls):
    from records import table
    path=args.card
    need(not path.exists(),'choose a new card path')
    spec=case.get('output_contract',{})
    result=skeleton(spec)
    result.pop('case_id',None)
    opt=read(args.options) if args.options else {'file':args.source or marker}
    if args.table:opt['table']=args.table
    inv=dict(case_id=case['case_id'],contract=spec,files=ls,versions=versions())
    if opt['file']!=marker:
        try:
            rows,trace=table(args.root,opt)
            inv.update(source=trace,profile=review_fields(rows,trace['mapping'].values()))
        except Exception as e:inv['source_error']=str(e)
    dump(path.with_suffix('.inventory.json'),inv)
    cfg=dict(source=opt,title=marker,purpose=marker,basis=marker,references=[],rules={},key=[],limits=[],case_id=case['case_id'])
    dump(path,dict(recipe=cfg,result=result,files={k:marker for k in targets(spec)}))
    print('Read task.md and dictionary. Review',path,'and inventory.',json.dumps({k:v for k,v in inv.items() if k in ('profile','source_error')},ensure_ascii=False)[:2300])

def review_fields(rows,fields):
    """Lexical clues, never automatically enable conversions or assign a key."""
    from records import profile
    info=profile(rows,fields)
    number=re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')
    for k,d in info.items():
        tokens=Counter()
        loc={}
        d.update(decimal_tokens=0,leading_zero=0,whitespace=0)
        for r in rows:
            v=r[k].strip()
            d['whitespace']+=int(v!=r[k])
            if not v:continue
            if number.fullmatch(v):
                d['decimal_tokens']+=1
                d['leading_zero']+=int(bool(re.match('^0[0-9]',v)))
            else:
                tokens[v]+=1
                loc.setdefault(v,r['_row'])
        d['other_examples']=[dict(token=t,n=n,first_row=loc[t]) for t,n in tokens.most_common(8)]
    return info

def open_table(file,root='/input',**options):
    """Return the uncoerced string records, source trace and observed field profile."""
    from records import table
    rows,source=table(Path(root),dict(file=file,**options))
    return rows,source,review_fields(rows,source['mapping'].values())

def expand(card):
    fields={'recipe','files','result','report','bindings','bulk','select','acknowledge_partial','disclose_unavailable'}
    if ANALYSIS:fields.add('summaries')
    need(not set(card)-fields,'unknown card options '+str(set(card)-fields))
    cfg=json.loads(json.dumps(card['recipe']))
    rules=cfg.setdefault('rules',{})
    for block in card.get('bulk',[]):
        need(set(block)=={'fields','rule'} and isinstance(block['fields'],list) and block['fields'],'bulk fields and rule required')
        for k in block['fields']:
            need(k not in rules,'conflicting rule for '+k)
            rules[k]=block['rule']
    for s in card.get('summaries',[]):
        need(set(s)<={'by','units'} and s['units'],'summary needs units')
        u=s['units']
        cfg.setdefault('describe',[]).append(dict(fields=list(u),units=u,by=s.get('by',[])))
    need(marker not in json.dumps(cfg),'complete recipe first')
    return cfg

def index(folder,selectors):
    # Resolve on this run, never assume the first group has the same meaning.
    refs={}
    for key,s in selectors.items():
        need(re.fullmatch(r'[A-Za-z_]\w*',key),'selector name')
        need(set(s)<={'in','where','get'} and s.get('where'),'declare an exact filter')
        name,_,sub=s['in'].partition('#')
        need(name in read(folder/'hashes.json') and name.endswith('.json'),'selector source')
        a=pointer(read(inside(folder,name)),sub)
        need(isinstance(a,list),'selector expects list: '+key)
        def matches(row):
            for p,v in s['where'].items():
                try:actual=pointer(row,p)
                except (KeyError,IndexError):return False
                if type(actual)!=type(v) or actual!=v:return False
            return True
        hits=[i for i,r in enumerate(a) if matches(r)]
        need(len(hits)==1,f'{key}: {len(hits)} matches, require exactly one')
        dest=sub+'/'+str(hits[0])+s.get('get','')
        pointer(read(folder/name),dest)
        refs['$'+key]='@json:run/'+name+'#'+dest
    return refs

def signature(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        # Compare bags, preserving duplicate multiplicity without assigning identities.
        return Counter(tuple(sorted((k,v) for k,v in r.items() if k!='_row')) for r in csv.DictReader(f))

def delta(old,new):
    need(read(old/'case.json')['case_id']==read(new/'case.json')['case_id'],'different case')
    info={}
    for w in (old,new):
        for k,h in read(w/'run/hashes.json').items():
            need(sha(inside(w/'run',k))==h,'changed comparison artifact '+k)
    for k in ['snapshot.csv','clean.csv']:
        a,b=[signature(w/'run'/k) for w in (old,new)]
        info[k]=dict(added=sum((b-a).values()),removed=sum((a-b).values()),shared=sum((a&b).values()))
    for k in ['recipe.json','versions.json']:
        info[k]=sha(old/'run'/k)!=sha(new/'run'/k)
    inputs=[read(w/'inputs.json') for w in (old,new)]
    info['input_changes']=[k for k in sorted(set().union(*inputs)) if inputs[0].get(k)!=inputs[1].get(k)]
    dump(new/'delta.json',info)

def render(card,w,folder):
    refs=index(folder,card.get('select',{}))
    chosen=card.get('files',{})
    need(isinstance(chosen,dict),'files maps destination to run filename')
    manifest=read(folder/'hashes.json')
    plan={'result':card['result'],'files':list(chosen)}
    if ANALYSIS:
        plan.update(run_dir='run',result_bindings=card.get('bindings',{}),acknowledge_partial=card.get('acknowledge_partial',False))
    else:need(not card.get('bindings'),'use direct result pointers')
    def link(x):
        if isinstance(x,list):return list(map(link,x))
        if isinstance(x,dict):return {k:link(v) for k,v in x.items()}
        if isinstance(x,str) and x.startswith('$'):
            need(x in refs,'undefined selector '+x)
            return refs[x]
        if isinstance(x,str) and x.startswith('@json:'):
            name=x[6:].partition('#')[0]
            need(name.startswith('run/') and name[4:] in manifest,'unverified JSON reference')
        return x
    plan=link(plan)
    need(marker not in json.dumps(card),'finish contract slots, see run/report.json')
    def sub(m):
        ref=link(m.group(1).strip())
        need(ref.startswith('@json:'),'use a JSON reference or a named selector')
        name,_,ptr=ref[6:].partition('#')
        value=pointer(read(inside(w,name)),ptr)
        need(type(value) in (int,float,str,bool),'missing or non-scalar report field '+ref)
        return str(value)
    def interpolate(obj):
        if isinstance(obj,dict):return {k:interpolate(v) for k,v in obj.items()}
        if isinstance(obj,list):return [interpolate(x) for x in obj]
        if isinstance(obj,str) and "{{" in obj:
            text=re.sub(r'\{\{([^{}]+)\}\}',sub,obj)
            need(not text.startswith(("@json:","@csv:","@file:")),"template result cannot be a reference")
            return text
        return obj
    plan["result"]=interpolate(plan["result"])
    for dest,source in chosen.items():
        target=inside(w,dest,False)
        need(Path(dest).as_posix()==dest and '..' not in Path(dest).parts and not Path(dest).is_absolute() and not target.exists() and not target.is_relative_to(folder) and dest.lower() not in ('result.json','ship.json','resolved.json','receipt.json','failure.json'),'reserved or reused delivery name '+dest)
        target.parent.mkdir(parents=True,exist_ok=True)
        if source=='@report':
            need(target.suffix.lower() in ('.md','.txt'),'text report only')
            text=re.sub(r'\{\{([^{}]+)\}\}',sub,card['report'])
            need(text.strip() and '{{' not in text and '}}' not in text,'empty or malformed template')
            target.write_text(text,encoding='utf8')
        else:
            need(source in manifest and target.suffix==Path(source).suffix,'unknown artifact or changed file type '+source)
            shutil.copyfile(inside(folder,source),target)
            need(sha(target)==manifest[source],'copy mismatch')
    dump(w/'resolved.json',refs)
    dump(w/'ship.json',plan)
    return plan

def main(a):
    a.root=a.root.resolve()
    case=read(inside(a.root,'case.json'))
    need(not a.card.resolve().is_relative_to(a.root),'card outside input')
    if a.mode=='copy':
        need(a.out and a.card.is_dir(),'copy REVISION --out EMPTY_DIRECTORY')
        return deliver(a.card,a.root,a.out)
    if a.mode=='plan':
        need(not a.card.with_suffix('.inventory.json').exists(),'inventory exists')
        return draft(a,case,inspect(a.root))
    return execute(read(a.card),a.root,a.work,a.out,a.against)

def deliver(revision,root,out):
    w,root,out=[Path(p).resolve() for p in (revision,root,out)]
    receipt=read(w/'receipt.json')
    need(receipt['output'] is None,'choose a preview')
    for p in (w,root):
        need(not out.is_relative_to(p) and not p.is_relative_to(out),'separate output')
    need(not out.exists() or not list(out.iterdir()),'empty output required')
    need(read(w/'inputs.json')==input_hashes(root),'inputs changed, rerun')
    need(read(w/'case.json')==read(root/'case.json'),'case changed')
    files=receipt['sha256']
    need(set(files)=={'result.json',*read(w/'ship.json')['files']},'changed file list')
    for f,h in files.items():
        need(not Path(f).is_absolute() and '..' not in Path(f).parts and Path(f).as_posix()==f,'invalid delivery path')
        need(sha(inside(w,f))==h,'preview changed '+f)
    out.mkdir(exist_ok=True,parents=True)
    for f in sorted(files,key=lambda x:x=='result.json'):
        p=inside(out,f,False)
        p.parent.mkdir(parents=True,exist_ok=True)
        with inside(w,f).open('rb') as src,p.open('xb') as dst:shutil.copyfileobj(src,dst)
        need(sha(p)==files[f],'delivery changed '+f)
    print('Copied verified preview to',out)
    return out

def execute(card,root='/input',work='/app/work',out=None,against=None):
    """Run a JSON-compatible work order and return its immutable revision directory."""
    import run
    a=argparse.Namespace(root=Path(root).resolve(),work=Path(work),
                         out=Path(out) if out is not None else None,
                         against=Path(against) if against is not None else None)
    case=read(inside(a.root,'case.json'))
    card=json.loads(json.dumps(card,ensure_ascii=False,allow_nan=False))
    cfg=expand(card)
    w=a.work.resolve()
    need(not w.is_relative_to(a.root) and not a.root.is_relative_to(w),'separate work and source')
    if a.out:
        a.out=a.out.resolve()
        for p in (a.root,w):
            need(not a.out.is_relative_to(p) and not p.is_relative_to(a.out),'separate output')
        need(not a.out.exists() or not list(a.out.iterdir()),'empty output required')
    w.mkdir(exist_ok=True,parents=True)
    w=Path(tempfile.mkdtemp(prefix='revision-',dir=w))
    print('Workspace',w,flush=True)
    begin=time.monotonic()
    stage='inputs'
    try:
        original=input_hashes(a.root)
        dump(w/'inputs.json',original)
        dump(w/'case.json',case)
        dump(w/'card.json',card)
        folder=w/'run'
        stage='compute'
        run.main(cfg,a.root,folder)
        if a.against:delta(a.against,w)
        stage='contract'
        plan=render(card,w,folder)
        need(input_hashes(a.root)==original and read(a.root/'case.json')==case,'source changed')
        stage='verify'
        # Keep output separate until all validation has succeeded.
        with tempfile.TemporaryDirectory(prefix='check-',dir=w) as tmp:
            preview=Path(tmp)
            finish(case,w,preview,plan,a.root,required_runs=('run',))
            doc=read(preview/'result.json')
            if not ANALYSIS:
                r=read(folder/'report.json')
                if r['status'].startswith('partial') or r['quality']['unresolved']:
                    from relations10 import disclosed
                    need((card.get('acknowledge_partial') is True and str(doc.get('status','')).lower() in ('partial','部分完成'))
                         or disclosed(card,r,doc,folder),'review unresolved values, disclose partial status')
            need(input_hashes(a.root)==original,'source changed during validation')
            stage='copy'
            wanted={f:sha(inside(preview,f)) for f in [*plan['files'],'result.json']}
            if a.out:
                a.out.mkdir(exist_ok=True,parents=True)
                need(not list(a.out.iterdir()),'output was populated')
                for f,h in wanted.items():
                    p=inside(a.out,f,False)
                    p.parent.mkdir(parents=True,exist_ok=True)
                    with inside(preview,f).open('rb') as src,p.open('xb') as dst:shutil.copyfileobj(src,dst)
                    need(sha(p)==h,'delivery changed '+f)
            else:dump(w/'result.json',doc)
        dump(w/'receipt.json',dict(case_id=case['case_id'],output=str(a.out) if a.out else None,seconds=time.monotonic()-begin,sha256=wanted))
        print('Review',a.out or w,'local delivery' if a.out else 'local preview only')
        return w
    except (Exception,SystemExit) as exc:
        dump(w/'failure.json',dict(step=stage,error=str(exc),seconds=time.monotonic()-begin))
        raise

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('plan','run','copy'))
    p.add_argument('card',type=Path,nargs='?',default=Path('card.json'))
    for name,default in [('root','/input'),('work','/app/work'),('out',None),('against',None),('options',None)]:
        p.add_argument('--'+name,type=Path,default=Path(default) if default else None)
    p.add_argument('--source')
    p.add_argument('--table')
    main(p.parse_args())
