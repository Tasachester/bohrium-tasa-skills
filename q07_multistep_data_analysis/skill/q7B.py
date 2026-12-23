"""逐一删除影响分析。influence.json 按 Welch/Student 预设顺序复算均值差的所有单行删除结果，定位最敏感的行与方向变化。只做敏感性分析，不自动删样本。"""
import csv,math
def run(cfg,out,r):
 ans=[]
 if not (out/'cohort.csv').exists():return ans
 with (out/'cohort.csv').open(encoding='utf-8-sig',newline='') as f:rows={a['_row']:a for a in csv.DictReader(f)}
 for j,t in enumerate(r['tests']):
  if t['method'] not in ('welch','student') or t.get('effect') is None:continue
  groups=[[(i,float(rows[i][t['outcome']])) for i in ids] for ids in t['rows']]
  if min(map(len,groups))<2:continue
  sums=[math.fsum(v for _,v in g) for g in groups]
  diffs=[]
  for k,g in enumerate(groups):
   for i,v in g:
    new=(-1)**k*((sums[k]-v)/(len(g)-1)-sums[1-k]/len(groups[1-k]))
    diffs.append(dict(omit=i,effect=new,change=new-t['effect']))
  effects=[a['effect'] for a in diffs]
  ans.append(dict(test=j,levels=t['levels'],unit=t['effect_unit'],baseline=t['effect'],minimum=min(effects),maximum=max(effects),crosses_zero=min(effects)<=0<=max(effects),most_sensitive=max(diffs,key=lambda a:abs(a['change']))['omit'],deletions=diffs))
 return ans
