"""Validate a declared parent/detail join against the actual read-only projection."""
from collections import Counter,defaultdict
import csv,json
from handoff import read,dump,need,sha
import records,align9

def audit(root,plan,w):
    rel=plan['relation']
    source=plan['recipe']['source']
    need(set(rel)<=set('left right on add basis cardinality child coverage'.split()),'unexpected relation parameter')
    relation=rel['cardinality']
    need(relation in ('1:1','1:m') and rel.get('coverage')=='both','declare 1:1 or 1:m with bilateral coverage')
    witness=align9.inventory(root,rel)
    left,lt=records.table(root,rel['left'])
    right,rt=records.table(root,rel['right'])
    spec={k:rel[k] for k in ('left','right','on','add','basis')}
    on,add,_=align9.validate(spec,dict(left=lt,right=rt))
    child=rel.get('child',[])
    need(isinstance(child,list) and len(set(child))==len(child) and set(child)<=set(add)
         and (relation=='1:1' or child),'declare child identifiers in the right projection')
    def group(data,fields):
        index=defaultdict(list)
        for r in data:
            key=tuple(r[k] for k in fields)
            need(key and all(x.strip() for x in key),'empty relation key at row '+r['_row'])
            index[key].append(r)
        return index
    par=group(left,on);det=group(right,on.values())
    full=group(right,[*on.values(),*child])
    def dup(index):return [dict(key=list(k),count=len(rows),rows=[r['_row'] for r in rows]) for k,rows in index.items() if len(rows)>1]
    parent_dups=dup(par);detail_repeats=dup(det);child_dups=dup(full)
    left_gap=sorted(par.keys()-det.keys());right_gap=sorted(det.keys()-par.keys())
    projected=sum(len(par[k])*len(det[k]) for k in par.keys()&det.keys())
    report=dict(contract=rel,sources=dict(left=lt,right=rt),input_sha256=witness,
        before=dict(parents=len(left),details=len(right)),expected_inner=projected,actual=None,
        parent_only=left_gap,detail_only=right_gap,duplicate_parents=parent_dups,
        repeated_parent_in_details=detail_repeats,duplicate_measurements=child_dups,sql=source,
        recovery='Check declared grain and missing keys against the source. Repair the projection or obtain a revised source, then rerun in fresh directories.')
    def stop(reason):
        report.update(status='failed',reason=reason)
        dump(w/'join.json',report)
        raise ValueError(reason)
    try:
        observed,trace=records.table(root,source)
    except Exception as e:
        stop('query failed: '+str(e))
    report.update(actual=len(observed),query_trace=trace,ordered_rows=ordered_digest(observed))
    if parent_dups or relation=='1:1' and detail_repeats:stop('cardinality conflict: repeated key in declared unique side')
    if child_dups:stop('duplicate child identity in one-to-many join')
    if left_gap or right_gap:stop('coverage gap: unmatched parent or detail keys')
    if len(observed)!=projected:stop('join count mismatch')
    # Each detail must map to one parent. Recheck this direction separately by SQL.
    lineage=[];expected=[]
    cols=[*lt['mapping'].values(),*add.values()]
    for r in right:
        k=tuple(r[x] for x in on.values())
        parent=par[k][0]
        merged={n:parent[n] for n in lt['mapping'].values()}
        merged.update({dest:r[orig] for orig,dest in add.items()})
        expected.append(merged)
        lineage.append(dict(left_row=r['_row'],right_row=parent['_row'],status='selected'))
    report['crosscheck']=align9.crosscheck(right,left,{v:k for k,v in on.items()},{},{},lineage)
    if set(observed[0])!=set(cols)|{'_row'}:stop('query projection field mismatch')
    def vals(row):return tuple(row[c] for c in cols)
    exp=Counter(map(vals,expected));actual=Counter(map(vals,observed))
    if actual!=exp:
        report.update(fields=cols,missing_rows=list((exp-actual).elements())[:25],unexpected_rows=list((actual-exp).elements())[:25])
        stop('joined values differ from declared projection; check column swap, keys or filters')
    positions=defaultdict(list)
    for row in observed:positions[vals(row)].append(row['_row'])
    links=[dict(parent_row=link['right_row'],detail_row=link['left_row'],source_row=positions[vals(row)].pop(),
        key=json.dumps([row[k] for k in on],ensure_ascii=False)) for row,link in zip(expected,lineage)]
    records.save(w/'join-rows.csv',links)
    need(witness==align9.inventory(root,rel),'source changed during join validation')
    report.update(status='verified',link_hash=sha(w/'join-rows.csv'),projection=cols)
    dump(w/'join.json',report)
    return (f"关联按 {relation} 核对。名册 {len(left)} 行，明细 {len(right)} 行，连接得到 {len(observed)} 行。"
            f"双向未匹配均为 0，明细中有 {len(detail_repeats)} 个父键出现多次。逐行对应见 join-rows.csv。")

def confirm(w):
    audit=read(w/'join.json')
    need(audit['status']=='verified' and audit['query_trace']==read(w/'run/source.json'),'join source trace changed')
    with (w/'run/snapshot.csv').open(encoding='utf8',newline='') as f:
        observed=list(csv.DictReader(f))
    need(len(observed)==audit['actual'],'source row count changed after join')
    need(audit['ordered_rows']==ordered_digest(observed),'join row order or values changed during processing')

def ordered_digest(rows):
    import hashlib
    return hashlib.sha256(json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
