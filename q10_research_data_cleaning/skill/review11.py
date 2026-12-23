"""Opt-in dictionary review for transcribed aggregate measurements. Standard library only."""
import collections, copy, json, re
from decimal import Decimal as D, InvalidOperation
from handoff import read, dump, need, inside, sha
from records import decimal, normalized, numstr, compiled_rules
from publish import load

def text11(value):
    return isinstance(value,str) and bool(value.strip())

def pointer11(key):
    return key.replace('~','~0').replace('/','~1')

def configure(config,root):
    cfg=copy.deepcopy(config)
    opt=cfg['review11']
    need(isinstance(opt,dict) and set(opt) in ({'dictionary','features'},{'dictionary','features','transcription','authority_sha256'}),'review11 requires a dictionary and feature set or a pinned transcription')
    flags=opt['features']
    need(text11(flags) and len(flags)==len(set(flags)) and set(flags)<=set(MODULES),'unavailable or repeated review11 feature')
    path=opt['dictionary']
    need(path in cfg.get('references',[]) and root is not None,'bind review dictionary in references and supply input root')
    authority=inside(root,path)
    if 'transcription' in opt:
        need(opt['authority_sha256']==sha(authority),'source dictionary changed since transcription')
        doc=opt['transcription']
        need(isinstance(doc,dict) and text11(doc.get('locator')),'state the source section or page for the transcribed rules')
    else:doc=read(authority)
    m=cfg['metric']
    need(isinstance(m.get('value'),str) and m['field']==doc['metric_column'] and m['value']==doc['value'],'select one matching long-table measurement')
    need('resolved11' not in cfg and 'roles' not in m and 'catalog' not in m and 'column_roles' not in cfg,'review11: do not combine separate rule compilers')
    src=cfg.get('sources') or [cfg.get('source')]
    need(src==doc['sources'] and len(src)==len({s['file'] for s in src}) and all(s['file'] for s in src),'dictionary/source selection disagreement')
    if 'source_sha256' in doc:
        need(doc['source_sha256']=={s['file']:sha(inside(root,s['file'])) for s in src},'source digest mismatch: never recalibrate an edited or processed export')
    cfg['resolved11']=dict(book=doc,sha256=sha(authority))
    if 'transcription' in opt:path='recipe.json#/review11/transcription'
    for feature,(compile_,_) in MODULES.items():
        if feature in flags:compile_(cfg,doc,path)
    return cfg

def artifacts(folder,cfg,q,verify=False):
    spec=cfg['review11'];bound=cfg['resolved11'];source=read(folder/'source.json')
    cells=load(folder/'cells.csv');raw=load(folder/'snapshot.csv')
    states={r['row']:r for r in load(folder/'decisions.csv')}
    source_map=source.get('partitions',{'':source})
    def locate(row):
        tag,_,pos=row.rpartition(':')
        return dict(file=source_map[tag]['file'],source_row=pos,sha256=source_map[tag]['sha256'])
    trace=dict(dictionary=spec['dictionary'],sha256=bound['sha256'],features=spec['features'])
    if 'transcription' in spec:trace.update(locator=bound['book']['locator'],rule_source='recipe.json#/review11/transcription')
    stats=q['review11']={}
    for key,(_,produce) in MODULES.items():
        if key in spec['features']:
            info,totals=produce(cfg,bound['book'],cells,raw,states,q,locate)
            trace[key]=info
            stats[key]=totals
    dest=folder/'evidence11.json'
    if verify:
        need(dest.name in read(folder/'hashes.json') and read(dest)==trace,'stage, semantic or repeat evidence differs')
    else:dump(dest,trace)

def section(q):
    lines=['','## Dictionary checks','See evidence11.json for source positions and explicit decisions.']
    for k,total in q['review11'].items():
        lines.extend(['','### '+MODULES[k][1].__doc__,'','~~~json',json.dumps(total,ensure_ascii=False,indent=2),'~~~'])
    return '\n'.join(lines)+'\n'


def exact11(x):
    need(type(x) in (str,int),'supply decimal strings or integers, never floating-point coefficients')
    return decimal(x)

def setup_A(cfg,book,path):
    m=cfg['metric'];field=m['value']
    need('by_name' not in m and 'source_sha256' in book,'calibration requires pinned raw sources and a single calibration dictionary')
    v=cfg.setdefault('rules',{}).setdefault(field,{'type':'number'})
    need(not set(v)&{'scale','offset','unit_column','unit_offsets','factors','target_unit','min','max'},'ambiguous second calibration or bounds')
    need(v.get('actions',{}).get('unknown_unit','quarantine')=='quarantine','unknown units must be quarantined')
    by=m['by_name']={}
    dims={}
    for name,d in book['metrics'].items():
        need(set(d)=={'dimension','target','units','steps','limits'} and text11(d['dimension']) and text11(name),'declare dimension, target, units, steps and limits')
        target=d['target'];units=d['units']
        need(target in units and isinstance(d['steps'],list),'missing identity unit or step list')
        for u,r in units.items():
            need(text11(u) and set(r)=={'dimension','factor','offset'} and r['dimension']==d['dimension']==dims.setdefault(u,r['dimension']),'unit dimension mismatch: '+u)
            need(exact11(r['factor'])>0,'non-positive unit factor')
            b=exact11(r['offset'])
            if u==target:need(exact11(r['factor'])==1 and not b,'target must be identity before calibration')
        mult,add=D(1),D(0);seen=set()
        for step in d['steps']:
            need(set(step)=={'id','scale','offset','basis'} and text11(step['id']) and step['id'] not in seen and text11(step['basis']),'missing basis or duplicated calibration step')
            seen.add(step['id']);a=exact11(step['scale']);b=exact11(step['offset'])
            need(a>0,'only increasing affine calibration preserves direction')
            mult*=a;add=add*a+b
        limits=d['limits']
        need(isinstance(limits,list) and len(limits)==2 and exact11(limits[0])<=exact11(limits[1]),'invalid output interval')
        by[name]=dict(unit_column=book['unit_column'],target_unit=target,factors={u:str(v['factor']) for u,v in units.items()},
              unit_offsets={u:str(v['offset']) for u,v in units.items()},scale=str(mult),offset=str(add),
              min=str(limits[0]),max=str(limits[1]),basis=path+'#/metrics/'+pointer11(name))
    need(by,'empty calibration dictionary')

def proof_A(cfg,book,cells,raw,states,q,locate):
    """Calibration paths by metric, including censored thresholds"""
    rules=compiled_rules(cfg,list(raw[0]))
    data=[];stats=collections.defaultdict(collections.Counter)
    for cell in cells:
        if cell['field']!=book['value']:continue
        row,metric,unit=cell['row'],cell['metric'],cell['unit']
        tr=dict(row=row,field=cell['field'],metric=metric,raw=cell['before'],raw_unit=cell['raw_unit'],unit=unit,
                basis=cell['basis'],reason=cell['reason'],source=locate(row),operator='',stages=[],result=None,disposition=states[row]['disposition'])
        data.append(tr);counts=stats[metric];counts['input']+=1
        if not cell['converted'] and cell['reason']!='censored':
            counts['not_converted']+=1;continue
        spec=book['metrics'][metric];rule=rules[metric][cell['field']]
        if cell['reason']=='censored':
            match=re.fullmatch(r'\s*(<=|>=|<|>|≤|≥)\s*(.+)',cell['token'])
            need(match,'unresolved threshold')
            tr['operator']=match[1];x=decimal(numstr(match[2],rule));counts['limits']+=1
        else:
            x=decimal(cell['parsed']);counts['quantitative']+=1
        factor=spec['units'][unit];target=spec['target']
        tr.update(dimension=spec['dimension'],target=target)
        def apply(stage,slope,shift,ref,authority,initial_unit):
            nonlocal x
            product=x*exact11(slope);y=product+exact11(shift)
            tr['stages'].append(dict(id=stage,input=str(x),output=str(y),input_unit=initial_unit,output_unit=target,
                scale=str(slope),product=str(product),offset=str(shift),source=ref,basis=authority))
            x=y
        ref=cell['basis']+'/units/'+pointer11(unit)
        apply('unit',factor['factor'],factor['offset'],ref,ref,unit)
        for i,s in enumerate(spec['steps']):
            apply(s['id'],s['scale'],s['offset'],cell['basis']+'/steps/'+str(i),s['basis'],target)
        tr['result']=str(x);counts['steps']+=len(tr['stages'])
        if tr['operator']:
            check=decimal(numstr(match[2],rule))*decimal(rule['factors'][unit])+decimal(rule['unit_offsets'][unit])
            need(x==check*decimal(rule['scale'])+decimal(rule['offset']) and not cell['after'],'threshold became a point or changed')
        else:need(x==decimal(cell['converted']),'step-by-step and compiled results disagree')
    return data,{k:dict(v) for k,v in stats.items()}


def setup_B(cfg,book,path):
    sem=book['semantics'];codes=('unknown','not_measured','below_limit')
    need(set(sem)=={'basis',*codes} and text11(sem['basis']),'provide distinct missing classes and authority')
    v=book['value'];r=cfg.setdefault('rules',{}).setdefault(v,{'type':'number'})
    need(not {'missing','numeric_sentinels','map'}&set(r),'conflicting missing rules')
    seen={}
    for key in codes:
        need(isinstance(sem[key],list),'declare literal tokens as arrays')
        for tok in sem[key]:
            need(text11(tok) and tok==normalized(tok,r) and tok not in seen,'duplicate, blank or noncanonical missing token')
            try:zero=decimal(tok)==0
            except (InvalidOperation,ValueError):zero=False
            n=numstr(tok,r)
            need(not zero and (n is None or decimal(n)!=0) and not re.fullmatch(r'\s*(?:<=|>=|<|>|≤|≥)\s*[+-]?[.,0-9].*',tok),'do not erase a true zero or quantitative threshold')
            seen[tok]=key
    r['missing']=seen
    actions=r.setdefault('actions',{})
    for code in (*codes,'blank','source_absent','source_null','censored'):
        need(actions.setdefault(code,'null') in ('null','quarantine'),'missing values must remain empty')
    for code in ('invalid_number','unknown_unit','malformed_limit','damaged_text','inline_unit_conflict'):
        need(actions.setdefault(code,'quarantine')=='quarantine','unsafe invalid-value policy')
    need(actions.setdefault('range','quarantine') in ('quarantine','flag'),'specify quarantine or explicit flag for range')
    for metric,s in cfg['metric']['by_name'].items():
        need(not {'missing','numeric_sentinels','map','actions','columns'}&set(s) and 'min' in s and 'max' in s,
             'review11 semantics require an unambiguous common policy and metric bounds')

def classify_B(rec,rule):
    if rec['category']=='missing' and rec['reason']=='below_limit':
        rec.update(category='censored',after='')
    return rec

def proof_B(cfg,book,cells,raw,states,q,locate):
    """Disjoint value classes and availability by metric and field"""
    rec=[];stats=collections.defaultdict(lambda:collections.defaultdict(collections.Counter))
    for c in cells:
        if c['field']!=book['value']:continue
        row=c['row'];s=states[row];reason=c['reason']
        raw_zero=bool(c['parsed'] and c['category']!='missing' and decimal(c['parsed'])==0)
        output_zero=bool(c['category']=='valid' and c['after'] and decimal(c['after'])==0)
        if c['category']=='valid':
            label='true_zero' if raw_zero else 'calibrated_zero' if output_zero else 'observed'
        elif c['category']=='outlier':label='outlier'
        elif reason=='censored':label='below_limit' if c['token'].lstrip()[0] in '<≤' else 'above_limit'
        elif reason in ('source_null','source_absent'):label='unknown'
        else:label=reason
        if c['category'] in ('missing','censored'):need(not c['after'],'unavailable value was imputed')
        if c['category']=='outlier':need(c['action'] in ('flag','quarantine'),'unmarked outlier')
        if s['disposition']=='excluded':status='excluded'
        elif s['review'] or c['action']=='flag':status='review'
        elif c['category']=='valid':status='eligible'
        else:status='unavailable'
        b=stats[(c['metric'],c['field'])]
        for k in ('input',status):b[k][label]+=1
        if status=='eligible' and output_zero:b['output_zeros'][label]+=1
        rec.append(dict(row=row,metric=c['metric'],field=c['field'],raw=c['before'],new=c['after'],kind=label,
               reason=reason,action=c['action'],availability=status,raw_zero=raw_zero,output_zero=output_zero,
               limits=[c['minimum'],c['maximum']],basis=[book['semantics']['basis'],c['basis']],
               row_issues=s['reasons'],source=locate(row)))
    summary=[]
    for (metric,field),b in sorted(stats.items()):
        need(sum(b['input'].values())==sum(sum(b[k].values()) for k in ('eligible','excluded','unavailable','review')),'semantic partition')
        summary.append(dict(metric=metric,field=field,counts={k:dict(v) for k,v in b.items()}))
    return rec,summary


def setup_C(cfg,book,path):
    spec=book['replicate'];base=book['key'];f=spec['field'];allowed=spec['allowed'];meta=spec['metadata']
    need(set(spec)=={'field','allowed','metadata','basis'} and text11(spec['basis']),'replicate basis required')
    need(isinstance(base,list) and len(set(base))==len(base)>=2 and all(map(text11,base)) and book['metric_column'] in base,'require compound measurement key')
    need(text11(f) and f not in base and isinstance(allowed,list) and len(allowed)==len(set(allowed))>0 and all(text11(x) and x==x.strip() for x in allowed),'ambiguous replicate codes')
    need(isinstance(meta,list) and len(meta)==len(set(meta)) and all(map(text11,meta)) and not set(meta)&{*base,f,book['value'],book['unit_column']},'metadata cannot hide identifiers or values')
    need(not cfg.get('revision') and not cfg.get('key') and not {'duplicates','conflicts','compare_fields','compare_numbers','priority'}&set(cfg),'review11 controls repeat identity, separate from revisions')
    r=cfg.setdefault('rules',{})
    need(f not in r,'replicate codes must use the dictionary, no implicit coercion')
    r[f]=dict(allowed=allowed,basis=spec['basis'])
    cfg.update(key=[*base,f],duplicates='first',conflicts='quarantine',compare_numbers=[book['value']])

def comparison_C(cfg,cols):
    spec=cfg['resolved11']['book']['replicate']
    need(set(spec['metadata'])<=set(cols),'unknown source metadata')
    return [f for f in cols if f not in spec['metadata']]

def proof_C(cfg,book,cells,raw,states,q,locate):
    """Replicate and duplicate decisions after row QC"""
    source={r['_row']:r for r in raw};ledger={(c['row'],c['field']):c for c in cells}
    spec=book['replicate'];key=book['key'];f=spec['field']
    labels=collections.defaultdict(list);groups=[];counts=collections.Counter()
    compare=comparison_C(cfg,[k for k in raw[0] if k!='_row'])
    def group(kind,ids,fields,chosen,reason):
        counts[kind]+=1
        for i in ids:labels[i].append(kind)
        groups.append(dict(kind=kind,rows=ids,key=[ledger[ids[0],k]['after'] for k in key],
            replicate_ids=[ledger[i,f]['after'] for i in ids],selected=chosen,differing_fields=fields,rule=reason,basis=spec['basis']))
    for g in q['duplicates']:
        ids=g['rows']
        differing=[k for k in compare if len({source[i][k] for i in ids})>1]
        if g['equal']:
            need(g['survivor']==ids[0] and states[ids[0]]['disposition']=='kept','invalid repeat winner')
            group('equivalent' if differing else 'exact',ids,differing,[ids[0]],'first by declared partition and row order')
        else:
            need(not g['survivor'] and all(states[i]['disposition']=='excluded' for i in ids),'conflict requires adjudication')
            group('conflict',ids,differing,[],'quarantine entire conflicting replicate')
    known=collections.defaultdict(list)
    for i,s in states.items():
        if s['disposition']=='kept':
            need(ledger[i,f]['after'] in spec['allowed'],'unauthorized replicate')
            known[tuple(ledger[i,k]['after'] for k in key)].append(i)
    for ids in known.values():
        if len(ids)>1:
            need(len(ids)==len({ledger[i,f]['after'] for i in ids}),'duplicate selected replicate')
            group('retest',ids,[k for k in compare if len({source[i][k] for i in ids})>1],ids,'retain each distinct authorized replicate')
    details=[]
    for c in cells:
        i=c['row'];s=states[i];winner=s['survivor'] or (i if s['disposition']=='kept' else '')
        k=c['field']
        details.append(dict(row=i,field=k,source=locate(i),before=c['before'],normalized=c['after'],
            after=ledger[winner,k]['after'] if winner else None,selected=winner,selected_source=locate(winner) if winner else None,
            disposition=s['disposition'],issues=s['reasons'],classes=labels[i] or ['unique' if winner else 'qc_excluded'],
            action=c['action'],rule=c['reason'],basis=c['basis'],decision_basis=spec['basis']))
    return dict(groups=groups,fields=details),dict(groups=dict(counts),fields=len(details),rows=len(raw))

MODULES={'A':(setup_A,proof_A),'B':(setup_B,proof_B),'C':(setup_C,proof_C)}
