"""独立核对 SQL 人群。population_query 给出与 source 同库的只读 sql、params 及复合键 keys，用独立查询与原始提取逐键比对。要求每个键恰好一行，不符时写 population-gap.json，停止后续估计。"""
from collections import Counter
def audit(root,cfg,out):
 import csv
 from records import table
 from handoff import dump
 c=cfg.get('population_query')
 if not c:return {'applicable':False}
 src=cfg['source'];keys=c['keys']
 if not keys or not isinstance(keys,list) or len(set(keys))!=len(keys) or not c.get('sql') or c['sql'].strip()==src.get('sql','').strip():raise ValueError('independent population query required')
 expected,log=table(root,dict(file=src['file'],sql=c['sql'],params=c.get('params',[])))
 with (out/'snapshot.csv').open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
 def counts(data):
  cnt=Counter(tuple(r[k] for k in keys) for r in data)
  if any(not t.strip() for row in cnt for t in row):raise ValueError('empty population key')
  return cnt
 a,b=counts(expected),counts(rows)
 report=dict(keys=keys,expected=len(expected),actual=len(rows),absent=sorted((a-b).elements()),unexpected=sorted((b-a).elements()),duplicate=[list(k) for k in sorted(set(a)|set(b)) if max(a[k],b[k])>1],query=log)
 if not a or a!=b or report['duplicate']:
  dump(out/'population-gap.json',report)
  raise ValueError('population gap: inspect source filters, joins and duplicate keys')
 return report
