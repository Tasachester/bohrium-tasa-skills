"""从分析行重建误差棒。marks.json 按均值图的实际行重算样本 SD、SEM 或 t 区间，检查轴范围与分组记录，列出读图坐标和数据行。适用独立连续变量均值图。"""
import statistics as st,json,csv,math
def run(cfg,out,r):
 ans=[]
 for item in r['charts']:
  m=json.loads((out/item['ledger']).read_text(encoding='utf8'));s=m['config']
  if s.get('kind') not in ('mean','bar'):continue
  with (out/'cohort.csv').open(encoding='utf-8-sig',newline='') as f:rows={x['_row']:x for x in csv.DictReader(f)}
  for g in m['series']:
   ids=g['rows'];values=[float(rows[i][s['y']]) for i in ids]
   if len(set(ids))!=g['n'] or (s.get('group') and any(rows[i][s['group']]!=g['series'] for i in ids)):raise ValueError('row or group mismatch')
   mu=st.mean(values);mode=s.get('error','none');h=0
   if mode in ('sd','sem','ci95'):
    sd=st.stdev(values);h=sd if mode=='sd' else sd/math.sqrt(len(values))
    if mode=='ci95':
     from scipy.stats import t
     h*=float(t.isf(.025,len(values)-1))
   for k,v in [('mean',mu),('lower',mu-h),('upper',mu+h)]:
    if k!='mean' and mode=='none':continue
    if not math.isclose(g[k],v,abs_tol=1e-9):raise ValueError('interval reconstruction mismatch '+k)
   lo,hi=m['ylim']
   if not lo<=mu-h<=mu+h<=hi:raise ValueError('cropped interval')
   ans.append(dict(name=item['name'],group=g['series'],rows=ids,mean=mu,mode=mode,lower=mu-h,upper=mu+h,unit=cfg.get('units',{}).get(s['y'])))
 return ans
