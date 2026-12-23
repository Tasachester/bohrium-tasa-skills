"""预设对称界值的双单侧检验。仅对有 equivalence_margins 的两组均值差启用，按结局填写 delta、unit、source，输出 equivalence.json。等效族另行 Bonferroni 校正，原差异检验不变。"""
import math
from decisions import expanded
def run(cfg,out,r):
 if r['tests']:from scipy.stats import t as student
 specs=cfg.get('equivalence_margins',{});ans=[]
 if not specs:return ans
 chosen=[(j,t) for j,t in enumerate(r['tests']) if t.get('outcome') in specs]
 if set(specs)!={t['outcome'] for _,t in chosen}:raise ValueError('margin without matching outcome')
 for j,t in chosen:
  spec=specs[t['outcome']];d=float(spec['delta'])
  if not (math.isfinite(d) and d>0 and spec['source'].strip() and spec['unit']==t.get('unit',expanded(cfg)[j].get('unit'))):raise ValueError('equivalence margin source, scale or unit mismatch')
  if t['method'] not in ('welch','student','paired') or t.get('status')!='estimated' or not t.get('se') or not t.get('df'):
   ans.append(dict(test=j,status='not_estimable'));continue
  a=float(student.sf((t['effect']+d)/t['se'],t['df']))
  b=float(student.cdf((t['effect']-d)/t['se'],t['df']))
  adj=min(1,max(a,b)*len(chosen))
  ans.append(dict(test=j,margin=spec,p_lower=a,p_upper=b,p_family=adj,size=len(chosen),alpha=t['alpha'],decision='equivalent' if adj<t['alpha'] else 'insufficient evidence for equivalence'))
 return ans
