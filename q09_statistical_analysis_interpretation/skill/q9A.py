"""独立两组均值差的分组删一法。jackknife.json 按独立样本层分别重算删一值和方差贡献，标识最大影响行，保留所有观测。只作稳健性诊断。"""
import csv,math,statistics
def run(cfg,out,r):
 ans=[]
 if not any(t.get('method') in ('welch','student') and t.get('status')=='estimated' for t in r['tests']):return ans
 with (out/'cohort.csv').open(encoding='utf-8-sig',newline='') as f:pool={x['_row']:x for x in csv.DictReader(f)}
 for j,t in enumerate(r['tests']):
  if t.get('method') not in ('welch','student') or t.get('status')!='estimated':continue
  contributions=[]
  for k,ids in enumerate(t['rows']):
   vals=[float(pool[i][t['outcome']]) for i in ids];n=len(vals);mu=statistics.fmean(vals)
   changes=[(-1)**k*(mu-x)/(n-1) for x in vals]
   maxid=max(range(n),key=lambda i:abs(changes[i]))
   contributions.append(dict(group=t['levels'][k],variance=(n-1)/n*math.fsum(x*x for x in changes),max_row=ids[maxid],
      change=changes[maxid],min_estimate=t['effect']+min(changes),max_estimate=t['effect']+max(changes)))
  ans.append(dict(test=j,unit=t['effect_unit'],strata=contributions,se=math.sqrt(sum(x['variance'] for x in contributions))))
 return ans
