"""Reconcile source partitions and final eligibility, including conversions and duplicate conflicts."""
from collections import defaultdict,Counter
import csv
from handoff import read,need,dump
from records import save
from publish import load

def produce(p,verify=False):
    source=read(p/'source.json')
    multi='partitions' in source
    partitions=source.get('partitions',{'source':source})
    def locate(row):
        key,r=row.split(':',1) if multi else ('source',row)
        need(key in partitions,'unknown partition')
        return key,r
    rows=load(p/'decisions.csv');parts=defaultdict(Counter)
    for s in rows:
        key,r=locate(s['row'])
        parts[key]['input']+=1
        parts[key][s['disposition']]+=1
        if s['review'] and s['disposition']=='kept':parts[key]['retained_under_review']+=1
    groups=[]
    for g in read(p/'quality.json')['duplicates']:
        ids=sorted(set(locate(r)[0] for r in g['rows']))
        if len(ids)>1:groups.append(dict(group=g['group'],partitions=ids,key=g['key'],rows=g['rows'],
                   kind='duplicate' if g['equal'] else 'conflict',survivor=g['survivor'],policy=g['policy']))
    records={}
    for cell in load(p/'cells.csv'):
        if cell['kind']=='number':records[cell['row'],cell['field']]=cell
    ledger=[];counters=defaultdict(Counter)
    fields='source file source_row row raw_column field metric raw_value raw_unit canonical_unit factor offset target_unit value status reason row_reason survivor basis'.split()
    for r in load(p/'eligibility.csv'):
        tag,line=locate(r['row']);info=partitions[tag]
        z=records.pop((r['row'],r['field']))
        inv={v:k for k,v in info['mapping'].items()}
        stats=counters[tag,r['metric'],r['field'],r['source_unit'],z['target_unit']]
        stats['total']+=1;stats[r['status']]+=1
        if r['cell_reason']=='unknown_unit':stats['unknown_unit']+=1
        if r['status']=='eligible' and r['source_unit']!=z['target_unit']:stats['unit_changed']+=1
        ledger.append(dict(source=tag,file=info['file'],source_row=line,row=r['row'],raw_column=inv[r['field']],
            field=r['field'],metric=r['metric'],raw_value=z['before'],raw_unit=z['raw_unit'],canonical_unit=z['unit'],
            factor=z['factor'],offset=z['offset'],target_unit=z['target_unit'],value=r['value'],status=r['status'],
            reason=r['cell_reason'],row_reason=r['row_reason'],survivor=r['selected_row'],basis=r['basis']))
    need(not records and len(ledger)==read(p/'eligibility.json')['numeric_cells'],'numeric coverage')
    partition={}
    for k,t in partitions.items():
        n=parts[k];need(n['input']==n['kept']+n['excluded']==t['n'],'partition reconciliation')
        partition[k]=dict(file=t['file'],sha256=t['sha256'],**{c:n[c] for c in ['input','kept','excluded','retained_under_review']})
    units=[]
    for (tag,m,k,u,target),n in sorted(counters.items()):
        need(sum(n[s] for s in ('eligible','review','excluded','unavailable'))==n['total'],'unit coverage')
        units.append(dict(source=tag,metric=m,field=k,raw_unit=u,target_unit=target,
             **{c:n[c] for c in ('total','eligible','review','excluded','unavailable','unit_changed','unknown_unit')}))
    q=dict(partitions=partition,by_unit=units,cross_source_groups=groups,numeric_cells=len(ledger),
           conflicts=sum(g['kind']=='conflict' for g in groups),duplicates=sum(g['kind']=='duplicate' for g in groups))
    j=p/'provenance.json';f=p/'provenance.csv'
    if verify:
        need({j.name,f.name}<=set(read(p/'hashes.json')) and read(j)==q and load(f)==ledger,'partition provenance drift')
        with f.open(encoding='utf8',newline='') as h:need(next(csv.reader(h))==fields,'partition header drift')
    else:dump(j,q);save(f,ledger,fields)
