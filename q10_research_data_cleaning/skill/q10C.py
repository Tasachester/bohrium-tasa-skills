"""候选键复核。collisions.json 按复合键追踪原始拼写归一后产生的碰撞，分列一致、冲突字段及去留，不能仅据相似度删行。"""
import csv,json,collections
from records import compare_cell
def run(cfg,out,r):
 def tab(name):
  with (out/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
 keys=cfg.get('key',[])
 if not keys:return []
 raw={x['_row']:x for x in tab('snapshot')};cells={(x['row'],x['field']):x for x in tab('cells')}
 groups=collections.defaultdict(list)
 for x in tab('decisions'):
  if x['key'] and 'missing_or_invalid_key' not in x['reasons'].split(';'):groups[x['key']].append(x)
 result=[]
 for k,items in groups.items():
  if len(items)<2:continue
  ids=[x['row'] for x in items];spelling=[tuple(raw[i][c] for c in keys) for i in ids]
  fields=cfg.get('revision',{}).get('fields') or cfg.get('compare_fields') or [c for c in next(iter(raw.values())) if c not in keys+['_row']]
  conflicts=[]
  for c in fields:
   vals=[compare_cell(cells[i,c],cfg) for i in ids]
   if len(set(vals))>1:conflicts.append(c)
  result.append(dict(key=json.loads(k),original=spelling,collapsed=len(set(spelling))>1,conflicts=conflicts,rows=ids,actions=[x['disposition'] for x in items]))
 return result
