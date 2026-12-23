"""缺失敏感性。仅在 recipe 的 outcome_bounds 按指标给出明确授权的 {min,max,unit,source} 时，bounds.json 计算两组均值差最坏/最好界，不插补、不当置信区间。"""
import csv,math
def run(cfg,out,r):
 ans=[]
 if not cfg.get('outcome_bounds'):return ans
 with (out/'cohort.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
 for i,t in enumerate(r['tests']):
  y=t['outcome'];spec=cfg['outcome_bounds'].get(y)
  if not spec or t['method'] not in ('welch','student') or t.get('effect') is None:continue
  opts=[x for x in cfg.get('tests',[]) if x.get('y')==y and x.get('levels')==t['levels'] and x.get('method')==t['method']]
  if len(opts)!=1 or t.get('stratum') is not None:raise ValueError('bounds require one explicit unstratified design')
  a,b=map(float,(spec['min'],spec['max']))
  if not spec['source'].strip() or spec['unit']!=t['unit'] or not math.isfinite(a+b) or a>b:raise ValueError('bounds source, units or range invalid')
  limits=[]
  for level in t['levels']:
   g=opts[0]['group'];pool=[x for x in rows if x[g]==level]
   valid=[float(x[y]) for x in pool if x[y]];m=len(pool)-len(valid)
   if not all(a<=v<=b for v in valid):raise ValueError('observed value outside sensitivity bounds')
   limits.append([(math.fsum(valid)+m*v)/len(pool) for v in (a,b)])
  ans.append(dict(test=i,levels=t['levels'],source=spec,lower=limits[0][0]-limits[1][1],upper=limits[0][1]-limits[1][0],interpretation='Identification bounds for missing outcomes, not confidence limits'))
 return ans
