"""Derive figure-specific records directly from the displayed marks; no hidden answers."""
from collections import defaultdict
from statistics import correlation,median
from handoff import need,read,dump
def association(x,y):
    if len(x)<3:return dict(n=len(x),r=None,reason="fewer than three complete pairs")
    if len(set(x))==1 or len(set(y))==1:return dict(n=len(x),r=None,reason="constant")
    return dict(n=len(x),r=correlation(x,y),reason=None)
def statement(a):
    return ('r = %.4g'%a['r'] if a['r'] is not None else 'r unavailable ('+a['reason']+')')+f", n = {a['n']}"
def describe(m):
    cfg=m['config']
    kind=cfg['kind']
    result=dict(id=cfg['id'],kind=kind)
    lines=[]
    if kind=='corr':
        cells=[s for s in m['cells'] if s['x']!=s['y']]
        valid=[s for s in cells if s['value'] is not None]
        result.update(pair_count=len(cells),estimable_pairs=len(valid),method=m['method'])
        lines.append(f"{len(valid)} of {len(cells)} off-diagonal pairs estimable using pairwise complete cases.")
        if valid:
            best=max(abs(s['value']) for s in valid)
            tied=[s for s in valid if abs(abs(s['value'])-best)<1e-12]
            result['largest_absolute']=[{k:s[k] for k in ('x','y','n','value')} for s in tied]
            a=tied[0]
            lines.append(f"Descriptive maximum |{m['method']}|, {len(tied)} pair(s). First: {a['x']} / {a['y']}, coefficient {a['value']:.4g} (n = {a['n']}). No multiple-testing inference.")
    else:
        result.update(omitted=m['omitted'],series=[])
        xall=[];yall=[];locations=defaultdict(list)
        for s in m['series']:
            label=s['series'] or 'All'
            y=s['values']
            summary=dict(group=s['series'],n=len(y),minimum=min(y),maximum=max(y),median=median(y))
            line=f"{label}: n = {len(y)}"
            if kind=="scatter":
                x=list(map(float,s['x']))
                for a,b,row in zip(x,y,s['rows']):locations[a,b].append(row)
                xall.extend(x);yall.extend(y)
                if cfg.get('association_check'):
                    summary["association"]=association(x,y)
                    line=f"{label}: {statement(summary['association'])}"
            if kind in ('line','time'):
                summary.update(first=[s['x'][0],y[0]],last=[s['x'][-1],y[-1]],missing_breaks=len(s['breaks']))
                line+=f", first {s['x'][0]} → {y[0]:.5g}, last {s['x'][-1]} → {y[-1]:.5g}, explicit missing responses {len(s['breaks'])}"
            if kind in ('mean','bar'):
                summary.update({k:s[k] for k in ('mean','lower','upper','error')})
                line+=f", mean {s['mean']:.5g}"
                if s['error']!='none':line+=f", {s['error']} endpoints [{s['lower']:.5g}, {s['upper']:.5g}]"
            else:line+=f", median {median(y):.5g}, range {min(y):.5g} to {max(y):.5g}"
            lines.append(line+".")
            result['series'].append(summary)
        if kind=='scatter':
            result['coincident']=[dict(x=x,y=y,rows=r) for (x,y),r in locations.items() if len(r)>1]
            result['unique_positions']=len(locations)
            lines.append(f"{len(xall)} observations at {len(locations)} distinct coordinate pairs. Overlap can hide observations.")
            if cfg.get('association_check'):
                overall=association(xall,yall);result['pooled']=overall
                lines.append('Descriptive Pearson correlation on untransformed plotted values. Association does not establish causation.')
                if cfg.get('group'):
                    lines.append('Pooled: '+statement(overall)+'.')
                    result['opposite_to_pooled']=[s['group'] for s in result['series']
                        if (s['association']['r'] or 0)*(overall['r'] or 0)<-1e-14]
                    if result['opposite_to_pooled']:lines.append('Review sign reversals against the pooled trend: '+', '.join(result['opposite_to_pooled'])+'.')
    result['observations']=lines
    return result

def publish(p,charts,verify=False):
    summary=[];md=['# Figure readings','','Numeric summaries of displayed observations only. Use the linked chart ledger to trace each value to the cohort.']
    for entry in charts:
        m=read(p/entry['ledger'])
        a=describe(m);summary.append(a)
        md+=['','## '+entry['name'],'',entry['caption'],'']+['- '+x for x in a['observations']]+['',f"Source ledger: {entry['ledger']}"]
    text='\n'.join(md)+'\n'
    if not verify:
        dump(p/'readout.json',summary)
        (p/'readout.md').write_text(text,encoding='utf8')
    need(read(p/'readout.json')==summary and (p/'readout.md').read_text(encoding='utf8')==text,'figure readout differs from verified marks')
