"""图表引文回查。对 Table/Figure/图/表 与补充编号自动核对页内图题和证据引文，输出逐图索引。多源混排仍要人工核对。"""
import re
def refs(s):
 return {('T' if a.lower().startswith(('tab','表')) else 'F')+b.upper() for a,b in re.findall(r'(?<![a-z])(fig(?:ure)?s?\.?|tables?|图|表)\s*([sS]?\d+(?:\.\d+)?)',s,re.I)}
def prepare(p,root,case):
 for i,r in enumerate(p['slides'],1):
  ev=r.get('evidence',[]);tags=[refs(str(e.get('quote',''))+' '+str(e.get('loc',''))) for e in ev]
  idx=[]
  for f in ([r['figure']] if r.get('figure') else [])+r.get('extra_figures',[]):
   for tag in sorted(refs(f.get('caption',''))):
    links=[j for j,t in enumerate(tags,1) if tag in t]
    if not links and any(tags):raise ValueError(f'p{i} unsupported caption reference {tag}')
    idx.append(dict(tag=tag,evidence=links))
  if idx:r['citation_index']=idx
 return p
