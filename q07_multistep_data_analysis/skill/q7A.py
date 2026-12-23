"""从行到图的逐组对照。flow.json 记录 Welch/Student 每组分析行、缺失行、未选组及同指标均值图标记。按名称连接，组序不必一致；若口径漂移停止交付。"""
import csv,json,math,statistics
def run(cfg,out,r):
 ans=[]
 if not (out/'cohort.csv').exists():return ans
 with (out/'cohort.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
 for i,t in enumerate(r['tests']):
  if t['method'] not in ('welch','student') or t.get('effect') is None:continue
  y=t['outcome'];opts=[x for x in cfg.get('tests',[]) if x.get('y')==y and x.get('levels')==t['levels'] and x.get('method')==t['method']]
  if len(opts)!=1 or t.get('stratum') is not None:continue
  g=opts[0]['group'];groups=[]
  for k,label in enumerate(t['levels']):
   pool=[a for a in rows if a[g]==label];valid={a['_row']:float(a[y]) for a in pool if a[y]!=''}
   if set(valid)!=set(t['rows'][k]) or len(valid)!=t['n'][k]:raise ValueError('flow: test rows diverged')
   mean=statistics.fmean(valid.values());links=[]
   for c in r['charts']:
    marks=json.loads((out/c['ledger']).read_text(encoding='utf8'));m=marks['config']
    if (m.get('kind'),m.get('group'),m.get('y'))!=('mean',g,y):continue
    for a in marks['series']:
     if a['series']!=label:continue
     if set(a['rows'])!=set(valid) or not math.isclose(a['mean'],mean,abs_tol=1e-10):raise ValueError('flow: chart population or mean drift')
     links.append(c['ledger'])
   groups.append(dict(level=label,mean=mean,used=list(valid),missing=[a['_row'] for a in pool if not a[y]],ledgers=links))
  ans.append(dict(test=i,groups=groups,other=[a['_row'] for a in rows if a[g] not in t['levels']]))
 return ans
