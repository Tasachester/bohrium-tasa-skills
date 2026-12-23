"""Read-time identity, endpoint lineage and an extra guard for unbound row-count fields."""
import csv,hashlib,json,math
from collections import Counter,defaultdict
from decimal import Decimal,localcontext
from pathlib import Path
from handoff import read,dump,need,inside,sha,pointer
from records import table,save

def rows(p):
    with p.open(encoding='utf8',newline='') as f:return list(csv.DictReader(f))

def guard(plan,doc,src,declared):
    # Explicit user bindings are checked separately by binding.check.
    if not plan.get('run_dir'):return
    folder=inside(src,plan['run_dir'],False)
    if not (folder/'population.json').exists():return
    pop=read(folder/'population.json')
    quality=read(folder/'quality.json')
    buckets={'raw':quality['input'],'retained':quality['output'],'included':pop['selected'],'analysis':pop['analysis_rows']}
    aliases={'raw_n':'raw','n_raw':'raw','input_n':'raw','included':'included','selected_n':'included',
             'n_selected':'included','included_n':'included','n_included':'included','纳入数':'included',
             'retained_n':'retained','analysis_rows':'analysis'}
    def visit(value,path=''):
        if isinstance(value,list):
            for i,x in enumerate(value):visit(x,path+'/'+str(i))
        if not isinstance(value,dict):return
        for k,x in value.items():
            loc=path+'/'+k.replace('~','~0').replace('/','~1')
            if any(loc==p or loc.startswith(p+'/') for p in declared):continue
            role=aliases.get(k.casefold())
            if role and type(x) in (float,int):
                need(type(x)==int and x==buckets[role],
                     f'denominator scope mismatch at {loc}: {x!r}, expected {role}={buckets[role]}. Declare a source binding for other populations.')
            visit(x,loc)
    visit(doc)

def identify(root,plan,w):
    cfg=plan['recipe']
    fields=plan.get('identifiers')
    need(isinstance(fields,list) and fields and len(set(fields))==len(fields) and '_row' not in fields,
         'declare unique measurement key columns; the import position is not an identity')
    raw,trace=table(root,cfg['source'])
    need(set(fields)<=set(trace['mapping'].values()),'unknown identity field')
    seen={}
    loc={}
    for r in raw:
        key=[r[k] for k in fields]
        need(all(k.strip() for k in key),'empty measurement key at input row '+r['_row'])
        token=json.dumps([list(zip(fields,key))],ensure_ascii=False,separators=(',',':')).encode()
        uid=hashlib.sha256(token).hexdigest()
        if uid in seen:
            dump(w/'identity-conflict.json',dict(key=key,positions=[seen[uid],r['_row']]))
            raise ValueError('duplicate measurement identity, inspect identity-conflict.json')
        seen[uid]=r['_row']
        loc[r['_row']]=dict(uid=uid,key=key,raw=r)
    dump(w/'identities.json',dict(source=trace,fields=fields,index=loc))
    return loc

def finish(w,loc,v):
    folder=w/'run'
    raw=rows(folder/'snapshot.csv')
    need([a['raw'] for a in loc.values()]==raw,'input changed between identity capture and analysis')
    key=lambda r:r['_row']
    clean={key(r):r for r in rows(folder/'clean.csv')}
    excluded={key(r) for r in rows(folder/'excluded.csv')}
    cohort={key(r):r for r in rows(folder/'cohort.csv')}
    reasons=defaultdict(list)
    for c in rows(folder/'changes.csv'):reasons[c['row']].append(c)
    pop=read(folder/'population.json')
    failed={f['row']:f['failed'] for f in pop['filtered']}
    need(set(clean)|excluded==set(loc) and set(clean).isdisjoint(excluded)
         and set(clean)==set(cohort)|set(failed) and not set(cohort)&set(failed),'lineage partition')
    stages={s:[] for s in ('imported','retained','quarantined','removed','filtered','included')}
    log=[]
    for i,a in loc.items():
        uid=a['uid']
        stages['imported'].append(uid)
        if i in excluded:
            action='quarantined' if any(c['action']=='quarantine' for c in reasons[i]) else 'removed'
        else:
            stages['retained'].append(uid)
            action='filtered' if i in failed else 'included'
        stages[action].append(uid)
        log.append(dict(uid=uid,source_row=i,identity=json.dumps(a['key'],ensure_ascii=False),decision=action,
                        filter_fields=json.dumps(failed.get(i,[])),events=json.dumps(reasons[i],ensure_ascii=False)))
    save(w/'disposition.csv',log)
    measurements={}
    for j,m in enumerate(v['metrics']):
        field=m['field']
        observed={loc[i]['uid']:r[field] for i,r in cohort.items() if r[field]!=''}
        missing=[loc[i]['uid'] for i,r in cohort.items() if r[field]=='']
        with localcontext() as ctx:
            ctx.prec=60
            total=sum(map(Decimal,observed.values()),Decimal(0))
            n=len(observed)
            need(n==m['n'] and len(missing)==m['missing'] and (n==0 and m['mean'] is None or n and
                 math.isclose(float(total/n),m['mean'],abs_tol=1e-10,rel_tol=1e-12)),'lineage mismatch '+field)
        measurements[field]=dict(pointer=f'/main/metrics/{j}',unit=m['unit'],numerator=str(total) if n else None,
          denominator=n,contributions=observed,missing=missing,coverage_denominator=len(cohort),
          source_rows=read(folder/'descriptive.json')[j]['source_rows'])
    dump(w/'lineage.json',dict(stages=stages,metrics=measurements,identities=loc,
       source=read(folder/'source.json'),evidence=sha(w/'disposition.csv')))
    return ('逐行核对见 lineage.json 的 stages 和 metrics，行号见 disposition.csv。'
            f"隔离 {len(stages['quarantined'])} 行，按其他清洗规则剔除 {len(stages['removed'])} 行。")
