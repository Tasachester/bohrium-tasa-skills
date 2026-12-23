"""Standalone audit using only the Python standard library. Does not import the reporting code."""
import argparse,csv,hashlib,json,math,sys
from pathlib import Path
from decimal import Decimal,localcontext
from html import escape
from xml.etree import ElementTree as ET

def check(b,msg):
    if not b:raise ValueError(msg)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    def unique(pairs):
        check(len(pairs)==len(dict(pairs)),'duplicate JSON keys')
        return dict(pairs)
    return json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=unique)
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def clean_text(s):return escape(str(s)).replace('|','&#124;').replace('\n',' ').replace('\r',' ')
def close(a,b):
    if b is None:return a is None
    return type(a) in (int,float) and math.isfinite(a) and abs(Decimal(str(a))-b)<=Decimal('1E-9')
def display(v):
    if v is None:return '—'
    return format(float(v),'.12g')
def audit(root,w,out):
    snap=read(w/'snapshot.json')
    check(snap['version']=='reviewed-endpoints/1','unsupported snapshot')
    check(snap['inputs']=={p.relative_to(root).as_posix():digest(p) for p in root.rglob('*') if p.is_file()},'source changed')
    for name,d in snap['files'].items():
        p=(w/name).resolve()
        check(p.is_relative_to(w.resolve()) and digest(p)==d,'sealed input changed '+name)
    case=read(root/'case.json')
    graph=ET.parse(out/'figure.svg').getroot()
    ns='{http://www.w3.org/2000/svg}'
    groups=graph.findall(ns+'g')
    text=(out/'report.md').read_text(encoding='utf8')
    doc=read(out/'result.json')
    v=snap['values']
    check(doc['case_id']==snap['case_id']==case['case_id'],'case_id changed')
    check(v==read(w/'values.json'),'snapshot values differ')
    check(digest(out/'clean.csv')==snap['files']['run/clean.csv'],'cleaned table changed')
    raw=rows(w/'run/snapshot.csv')
    kept=rows(out/'clean.csv')
    lost=rows(w/'run/excluded.csv')
    cfg=read(w/'run/recipe.json')
    selected=[r for r in kept if all(r[k] in allowed for k,allowed in cfg.get('filter_in',{}).items())]
    check(selected==rows(w/'run/cohort.csv') and selected,'filter cannot be replayed')
    check(len(kept)+len(lost)==len(raw),'partition count')
    counts=dict(raw_n=len(raw),retained=len(kept),excluded=len(lost),included=len(selected),filtered=len(kept)-len(selected))
    check(all(v[k]==x for k,x in counts.items()),'snapshot count mismatch')
    expected_line=f"原始 {len(raw)} 行，清洗排除 {len(lost)} 行，保留 {len(kept)} 行。筛除 {len(kept)-len(selected)} 行，纳入 {len(selected)} 行。"
    check(expected_line in text.splitlines(),'report denominator mismatch')
    check(digest(w/'snapshot.json') in text,'report snapshot id missing')
    check(read(w/'plan.json')['recipe']==cfg,'plan versus run disagreement')
    expected_units=cfg['describe'][0]['units']
    csv_data=rows(out/'metrics.csv')
    md=[s for s in text.splitlines() if s.startswith('|')][2:]
    summary=read(w/'run/descriptive.json')
    check(len(groups)==len(summary)==len(csv_data)==len(md)==len(v['metrics'])==len(snap['units']),'metric coverage')
    check([e.text for e in graph.findall(ns+'text')][-5:]==['0%','25%','50%','75%','100%'],'axis mismatch')
    diff=[]
    for i,(field,unit) in enumerate(snap['units'].items()):
        check(expected_units[field]==unit,'unit not in summary scheme')
        values=[Decimal(r[field]) for r in selected if r[field]!='']
        check(all(x.is_finite() for x in values),'nonfinite observation')
        n=len(values);m=len(selected)-n
        with localcontext() as ctx:
            ctx.prec=80
            total=sum(values,Decimal(0)) if n else None
            mean=total/n if n else None
        item=v['metrics'][i]
        for entry in (item,summary[i]):
            check((entry['field'],entry['unit'],entry['n'],entry['missing'])==(field,unit,n,m),'endpoint population mismatch '+field)
            check(close(entry.get('mean'),mean),'mean mismatch '+field)
        check(close(item['total'],total),'sum mismatch '+field)
        c=csv_data[i]
        check((c['field'],c['unit'],c['n'],c['missing'])==(field,unit,str(n),str(m)),'table count mismatch')
        for k,target in [('total',total),('mean',mean)]:
            check(close(float(c[k]) if c[k] else None,target),'table value mismatch '+field)
        row='|'.join([clean_text(field),clean_text(unit),display(total),str(n),str(m),display(mean)])
        check(md[i]=='|'+row+'|','report metric row mismatch '+field)
        g=groups[i]
        check((g.get('data-field'),g.get('data-valid'),g.get('data-total'))==(field,str(n),str(len(selected))),'figure group mismatch')
        bars=g.findall(ns+'rect')
        labels=[e.text for e in g.findall(ns+'text')]
        check(labels==[field,f'{n} / {len(selected)}  ({100*n/len(selected):.1f}%)'],'figure text mismatch')
        check(len(bars)==2 and bars[0].get('width')=='500' and bars[1].get('x')==bars[0].get('x')=='238','figure position mismatch')
        delta=abs(float(bars[1].get('width'))-500*n/len(selected))
        check(delta<=1e-7,'figure width mismatch')
        diff.append(dict(field=field,n=n,missing=m,mean_delta=None if not n else float(abs(Decimal(str(item['mean']))-mean)),
            total_delta=None if not n else float(abs(Decimal(str(item['total']))-total)),bar_px_delta=delta))
    if 'result' not in read(w/'plan.json'):
        check(type(doc['raw_n'])==int and doc['raw_n']==len(raw) and type(doc['main']['included'])==int and
            doc['main']['included']==len(selected),'result denominator mismatch')
        check(doc['main']['metrics']==v['metrics'],'result metric mismatch')
        check(doc['status']==('partial' if any(not r['n'] for r in diff) else 'ok'),'status mismatch')
    for k,d in read(out/'run.log')['report'].items():
        p=(out/k).resolve()
        check(p.is_relative_to(out.resolve()) and digest(p)==d,'delivery digest mismatch '+k)
    if (w/'receipt.json').exists():
        receipt=read(w/'receipt.json')
        check(receipt['files']=={p.relative_to(out).as_posix():digest(p) for p in out.rglob('*') if p.is_file()},'delivered file or result changed')
    return dict(status='verified',scope='re-filter cleaned rows, Decimal recomputation, CSV, Markdown, SVG geometry, default result schema, source hashes',
        counts=counts,deltas=diff,snapshot=digest(w/'snapshot.json'))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ['root','work','out']:parser.add_argument('--'+key,type=Path,required=True)
    a=parser.parse_args()
    try:print(json.dumps(audit(a.root,a.work,a.out),ensure_ascii=False,allow_nan=False))
    except Exception as exc:
        print(type(exc).__name__+': '+str(exc),file=sys.stderr)
        sys.exit(2)
