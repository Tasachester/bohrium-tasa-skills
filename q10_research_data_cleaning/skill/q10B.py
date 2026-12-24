"""可逆校验。undo.json 只保留还原所需差异及原行序，用 clean.csv、excluded.csv 加补丁恢复原始逻辑表并逐行比对。只恢复读入后的字段，不重建工作簿样式。"""
import csv
from handoff import need,sha
def run(cfg,out,r):
 def read(name):
  with (out/(name+'.csv')).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
 raw=read('snapshot');kept=read('clean');lost=read('excluded')
 material={x['_row']:dict(x) for x in kept+lost}
 if len(material)!=len(raw) or len(raw)!=len(kept)+len(lost):raise ValueError('undo partition error')
 patch=[]
 for x in raw:
  row=material[x['_row']]
  for key,v in x.items():
   if row[key]!=v:patch.append([x['_row'],key,row[key],v])
 for i,key,clean,old in patch:
  if material[i][key]!=clean:raise ValueError('patch precondition failed')
  material[i][key]=old
 order=[x['_row'] for x in raw]
 if [material[i] for i in order]!=raw:raise ValueError('undo mismatch')
 restored=out/'restored.csv'
 with restored.open('w',encoding='utf-8',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(raw[0]),extrasaction='raise')
  w.writeheader();w.writerows([material[i] for i in order])
 snapshot=out/'snapshot.csv'
 need(sha(restored)==sha(snapshot),'restored CSV differs from snapshot logical table')
 return dict(order=order,patch=patch,fields=['row','field','clean','original'],verified_rows=len(raw),
             restored_file=restored.name,restored_sha256=sha(restored),snapshot_sha256=sha(snapshot),
             restored_matches_snapshot=True)
