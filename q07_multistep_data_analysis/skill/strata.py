"""Compare total and group-centered associations on exactly the same records."""
from collections import defaultdict
from statistics import mean
import math,csv
from handoff import need,read,dump
from brief import label,num
def centered(data):
    xbar,ybar=(mean(v[k] for v in data) for k in (1,2))
    pairs=[(x-xbar,y-ybar) for _,x,y in data]
    xx=math.fsum(x*x for x,y in pairs)
    yy=math.fsum(y*y for x,y in pairs)
    xy=math.fsum(x*y for x,y in pairs)
    return dict(n=len(data),xbar=xbar,ybar=ybar,xx=xx,yy=yy,xy=xy,
                r=ratio(xx,yy,xy),rows=[r[0] for r in data])
def ratio(xx,yy,xy):
    if min(xx,yy)<=0:return None
    return max(-1.,min(1.,(xy/math.sqrt(xx))/math.sqrt(yy)))
def split(rows,c,cfg):
    x,y,g=c['x'],c['y'],c['group']
    need(c.get('rationale') and len(set([x,y,g]))==3 and {x,y,g}<=set(rows[0])-{'_row'},'strata_checks requires distinct fields and rationale')
    for field,key in [(x,'x_unit'),(y,'unit')]:
        u=c.get(key)
        need(isinstance(u,str) and u.strip() and u.strip().lower() not in ('?','unknown','未知') and
             cfg.get('rules',{}).get(field,{}).get('target_unit',u)==u,'strata_checks: missing or inconsistent units')
    groups=defaultdict(list);keep=[];missing=[]
    for r in rows:
        if not all(r[k].strip() for k in (x,y,g)):
            missing.append(r['_row']);continue
        a,b=float(r[x]),float(r[y]);need(math.isfinite(a) and math.isfinite(b),'nonfinite stratum data')
        item=(r['_row'],a,b)
        keep.append(item);groups[r[g]].append(item)
    out=dict(spec=c,n=len(keep),excluded=missing)
    if not keep:return dict(out,status='unavailable',reason='No complete observations')
    pooled=centered(keep)
    parts=[dict(group=k,**centered(v)) for k,v in sorted(groups.items())]
    xx,yy,xy=[math.fsum(v[k] for v in parts) for k in ('xx','yy','xy')]
    between=math.fsum(v['n']*(v['xbar']-pooled['xbar'])*(v['ybar']-pooled['ybar']) for v in parts)
    tol=1e-9*max(1.,math.sqrt(pooled['xx'])*math.sqrt(pooled['yy']))
    need(abs(pooled['xy']-xy-between)<=tol,'unstable scatter decomposition; inspect scale or center input')
    a=pooled['r'];b=ratio(xx,yy,xy)
    ok=a is not None and b is not None and len(parts)>=2
    return dict(out,status='descriptive' if ok else 'unavailable',
                reason=None if ok else 'Insufficient groups or zero spread',
                groups=parts,pooled_r=a,centered_r=b,total_xy=pooled['xy'],within_xy=xy,between_xy=between,
                opposite_signs=bool(a*b<0 and min(abs(a),abs(b))>1e-12) if ok else None)
def extension(folder,verify):
    cfg=read(folder/'recipe.json')
    jobs=cfg.get('strata_checks',[])
    if not jobs:return ''
    need(isinstance(jobs,list),'strata_checks requires an array')
    with (folder/'cohort.csv').open(encoding='utf8',newline='') as f:rows=list(csv.DictReader(f))
    data=[split(rows,c,cfg) for c in jobs]
    file=folder/'strata.json'
    if verify:need(file.name in read(folder/'hashes.json') and read(file)==data,'strata decomposition drift')
    else:dump(file,data)
    lines=['','## 组别构成与相关方向','','在同一批配对完整且分组明确的记录上，分别计算总体 Pearson 相关和各组内去均值后的合并相关。后者并非各组相关系数的简单平均。']
    for i,z in enumerate(data):
        c=z['spec']
        lines+=['',f"### {label(c['x'])} 与 {label(c['y'])}，按 {label(c['group'])} 分层",'',
                label(c['rationale'])+f"。有效 {z['n']} 行，因缺失排除 {len(z['excluded'])} 行。见 strata.json#/{i}。"]
        if z['status']=='unavailable':
            lines+=['无法可靠比较。'+z['reason']];continue
        lines+=[f"总体 r 为 {num(z['pooled_r'])}，组内去均值后为 {num(z['centered_r'])}。"
                +('方向相反，需检查组间构成。' if z['opposite_signs'] else '未观察到明确的方向翻转。'),
                '交叉离差和可分为组内与组间两部分，'
                +f"{num(z['total_xy'])} = {num(z['within_xy'])} + ({num(z['between_xy'])})，各项已四舍五入。",
                '','|组别|有效 n|组内 r|','|---|---:|---:|']
        for v in z['groups']:lines+=['|'+label(v['group'])+'|'+str(v['n'])+'|'+num(v['r'])+'|']
    lines+=['','相关仅作描述，单组恒定或样本不足时不估计该组相关。需查原始散点和样本独立性，不能推断组别的因果影响。']
    return '\n'.join(lines)+'\n'
