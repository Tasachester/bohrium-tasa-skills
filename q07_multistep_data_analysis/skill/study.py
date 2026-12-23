"""Deliver ungrouped endpoint means and observed fractions from a reviewed run recipe."""
import argparse,csv,hashlib,inspect,json,math,shutil,sys,time,subprocess
from decimal import Decimal,localcontext
from html import escape
from pathlib import Path
import handoff as h
import records,run,verify
from handoff import read,need,dump,inside,sha
FEATURES=('A', 'B', 'C')
HERE=Path(__file__).resolve().parent

def table(p):
    with p.open(encoding='utf-8-sig',newline='') as s:return list(csv.DictReader(s))
def tree(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
def fmt(v):
    return '—' if v is None else format(v,'.12g') if type(v)==float else str(v)
def safe(s):
    return escape(str(s)).replace('|','&#124;').replace('\n',' ').replace('\r',' ')
def format_chart(obj):
    rows=obj['metrics']
    height=140+len(rows)*76
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" viewBox="0 0 960 {height}" font-family="Arial, Microsoft YaHei, sans-serif">',
      '<title>纳入测量中的指标可用率</title>','<rect width="100%" height="100%" fill="#fff"/>',
      '<text x="24" y="34" font-size="22" fill="#10394a" font-weight="bold">各指标的有效读数占比</text>',
      '<text x="24" y="60" font-size="15" fill="#435968">每条测量等权 · 灰色部分为缺测 · 分母为筛选纳入行数</text>']
    for i in range(5):
        x=238+125*i
        parts += [f'<text x="{x}" y="98" font-size="14" text-anchor="middle" fill="#465c6d">{i*25}%</text>',
                  f'<path d="M{x} 106 V{height-20}" stroke="#dfe7ea"/>']
    for i,m in enumerate(rows):
        n=m['n'];d=obj['included']; y=122+i*76
        label=m['field']
        need(len(label)<=16 and label.strip() and not any(ord(c)<32 for c in label),'use a short display field alias (1–16 characters)')
        parts.extend([f'<g id="metric-{i}" data-field="{escape(label,quote=True)}" data-valid="{n}" data-total="{d}">',
          f'<text x="24" y="{y+18}" fill="#10394a" font-size="16">{escape(label)}</text>',
          f'<rect x="238" y="{y}" width="500" height="24" fill="#e4eaec"/>',
          f'<rect class="valid" x="238" y="{y}" width="{500*n/d:.8f}" height="24" fill="#08776c"/>',
          f'<text x="758" y="{y+18}" font-size="16" fill="#10394a">{n} / {d}  ({100*n/d:.1f}%)</text></g>'])
    return '\n'.join(parts+['</svg>'])+'\n'

def make_values(folder,cfg,units):
    src=read(folder/'report.json')
    cohort=table(folder/'cohort.csv')
    q=src['quality']
    need(not cfg.get('melt') and [s['field'] for s in src['summary']]==list(units) and all(not s['group'] for s in src['summary']),
         'one ungrouped summary per metric, in order, no reshape')
    values=[]
    for item in src['summary']:
        field=item['field']
        need(item['unit']==units[field] and isinstance(item['unit'],str) and item['unit'].strip(),'unit mismatch '+field)
        valid=[Decimal(r[field]) for r in cohort if r[field]!='']
        n=item['n']
        need(len(valid)==n and item['missing']+n==len(cohort),'invalid endpoint denominator')
        with localcontext() as ctx:
            ctx.prec=60
            s=sum(valid,Decimal(0))
            need(not n or math.isclose(float(s/n),item['mean'],abs_tol=1e-10,rel_tol=1e-12),'mean disagreement')
        values.append(dict(field=field,unit=item['unit'],n=n,missing=item['missing'],total=float(s) if n else None,mean=item.get('mean')))
    return dict(raw_n=q['input'],retained=q['output'],excluded=q['excluded'],included=len(cohort),filtered=q['output']-len(cohort),
        metrics=values,status='partial' if any(not m['n'] for m in values) or src['status']=='partial' else 'ok')

def render(v,cfg,w,notes):
    title=safe(cfg['title'])
    lines=['# '+title,'',safe(cfg['purpose']),'',
        f"原始 {v['raw_n']} 行，清洗排除 {v['excluded']} 行，保留 {v['retained']} 行。筛除 {v['filtered']} 行，纳入 {v['included']} 行。",
        '','|指标|单位|合计|有效数|缺测数|均值|','|---|---|---:|---:|---:|---:|']
    for m in v['metrics']:
        lines.append('|'+ '|'.join(safe(fmt(m[k])) for k in ('field','unit','total','n','missing','mean'))+'|')
    lines += ['','![各指标有效读数占纳入行数的比例](figure.svg)','',
        '均值按每个指标的有效读数计算。分母为零时，合计和均值均标为“—”，结果标注部分完成。','',
        '## 方法与范围','',safe(cfg['basis']),'',f"原始来源为 {safe(cfg['source']['file'])}。按字典记录处理依据，详细步骤见 run.log。"]
    lines.extend(['',*notes,'',*[safe(x) for x in cfg['limits']]])
    (w/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf8',newline='\n')
    records.save(w/'metrics.csv',v['metrics'])
    (w/'figure.svg').write_text(format_chart(v),encoding='utf8',newline='\n')
def deliver(plan,root,w,out):
    t=time.perf_counter()
    stage='inputs'
    original=tree(root)
    dump(w/'plan.json',plan)
    dump(w/'inputs.json',original)
    try:
        case=read(inside(root,'case.json'))
        inside(root,'task.md')
        cfg=plan['recipe']
        units=plan['metrics']
        need(units and cfg.get('limits') and cfg.get('references'),'specify measures, limitations and source dictionary')
        need(not set(plan)-{'recipe','metrics','identifiers','relation','result','deliver_evidence'},'unknown plan option')
        need(not cfg.get('tests') and not cfg.get('charts') and not cfg.get('melt') and not cfg.get('strata_checks'),
             'this entry covers descriptive reports only; use desk.py for other tasks')
        notes=[]
        extra=[]
        if 'B' in FEATURES and 'relation' in plan:
            stage='join'
            import relation
            notes.append(relation.audit(root,plan,w))
            extra+=['join.json','join-rows.csv']
        if 'A' in FEATURES:
            stage='identity'
            import lineage
            identities=lineage.identify(root,plan,w)
        stage='compute'
        folder=w/'run'
        run.main(cfg,root,folder)
        stage='review'
        if 'B' in FEATURES and 'relation' in plan:relation.confirm(w)
        if 'root' in inspect.signature(verify.check).parameters:verify.check(folder,root)
        else:verify.check(folder)
        v=make_values(folder,cfg,units)
        if 'A' in FEATURES:
            stage='lineage'
            notes.append(lineage.finish(w,identities,v))
            extra+=['lineage.json','disposition.csv']
        dump(w/'values.json',v)
        if 'C' in FEATURES:
            stage='snapshot'
            import snapshot
            v=snapshot.seal(w,case,notes)
            extra+=['snapshot.json']
            notes.append('审定版本 '+sha(w/'snapshot.json')+'。表、图和正文均可按该版本复核。')
        stage='render'
        render(v,cfg,w,notes)
        shutil.copyfile(folder/'clean.csv',w/'clean.csv')
        ship=['report.md','metrics.csv','clean.csv','figure.svg','run.log']
        if plan.get('deliver_evidence') is True:ship.extend(extra)
        dump(w/'run.log',dict(case_id=case['case_id'],inputs=original,versions=h.versions(),program=sha(Path(__file__)),
            code={p.name:sha(p) for p in sorted(Path(run.__file__).parent.glob('*.py'))},recipe=cfg,features=FEATURES,
            evidence={k:sha(w/k) for k in extra},funnel={k:n for k,n in v.items() if type(n) is int},
            rules='dictionary → import/clean → filter → endpoint complete cases → arithmetic mean',values=sha(w/'values.json'),
            report={k:sha(w/k) for k in ship if k!='run.log'},seconds_before_handoff=time.perf_counter()-t))
        stage='delivery'
        src='@json:values.json#/'
        result=plan.get('result',dict(raw_n=src+'raw_n',main=dict(included=src+'included',metrics=src+'metrics'),
               status=src+'status',sources=[cfg['source']['file'],*cfg['references']],changes=['run.log','clean.csv'],uncertainty=cfg['limits']))
        hand=dict(result=result,files=ship,run_dir='run',acknowledge_partial=v['status']=='partial')
        dump(w/'ship.json',hand)
        preview=w/'preview'
        if 'root' in inspect.signature(h.finish).parameters:h.finish(case,w,preview,hand,root)
        else:h.finish(case,w,preview,hand)
        if 'C' in FEATURES:
            stage='independent_recount'
            snapshot.check(root,w,preview)
        need(tree(root)==original,'input change during run')
        stage='publish'
        need(not out.exists() or not any(out.iterdir()),'output changed')
        out.mkdir(exist_ok=True,parents=True)
        for k in ship+['result.json']:
            with (preview/k).open('rb') as a,(out/k).open('xb') as b:shutil.copyfileobj(a,b)
            need(sha(preview/k)==sha(out/k),'copy failed')
        dump(w/'receipt.json',dict(status=v['status'],seconds=time.perf_counter()-t,files=tree(out),inputs=original))
        print(json.dumps(dict(case_id=case['case_id'],**v),ensure_ascii=False))
    except Exception as exc:
        detail=read(w/'run/progress.json') if (w/'run/progress.json').exists() else {}
        stage=detail.get('failed',stage)
        dump(w/'failure.json',dict(stage=stage,reason=str(exc),error=type(exc).__name__,seconds=time.perf_counter()-t,
             recovery='Check source, schema and plan. Re-run into new work and output directories. Never reuse stale results.'))
        raise

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path)
    for k,default in [('root','/input'),('work','/app/work/study'),('out','/app/output')]:
        parser.add_argument('--'+k,type=Path,default=Path(default))
    args=parser.parse_args()
    root,w,out=[p.resolve() for p in (args.root,args.work,args.out)]
    for a,b in ((root,w),(root,out),(w,out)):
        need(not a.is_relative_to(b) and not b.is_relative_to(a),'separate input, work and output')
    for p in (w,out):need(not p.exists() or not any(p.iterdir()),'choose a new or empty work and output directory')
    need(root.is_dir(),'input directory missing')
    w.mkdir(parents=True,exist_ok=True)
    deliver(read(args.plan),root,w,out)
if __name__=='__main__':main()
