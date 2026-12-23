"""工单与来源闭环。按哈希绑定 case.json、task.md、分表、字典、镜像与附加查询。在复查与交付时核对原件，包括仅通过 @json 内联的结果。查询可设 expected_rows，数量不符停止。"""
from pathlib import Path
from handoff import sha,read,need,inside
def context(cfg,root):
 files={k for k in ('case.json','task.md') if (root/k).is_file()}
 files.update(cfg.get('references',[]))
 for d in [cfg.get('source'),*cfg.get('sources',[]),*cfg.get('queries',[]),cfg.get('check'),(cfg.get('roster') or {}).get('source'),cfg.get('metric',{}).get('catalog',{}).get('source')]:
  if not d:continue
  name=d['file'];files.add(name)
  if Path(name).suffix.lower() in ('.db','.sqlite','.sqlite3'):
   need(not Path(str(inside(root,name))+'-wal').exists(),'use frozen database snapshot')
 if 'case.json' in files:
  case=read(root/'case.json');need(cfg.get('case_id',case['case_id'])==case['case_id'],'case_id mismatch')
 return {k:sha(inside(root,k)) for k in sorted(files)}
def pointers(obj):
 if isinstance(obj,dict):
  for value in obj.values():yield from pointers(value)
 elif isinstance(obj,list):
  for value in obj:yield from pointers(value)
 elif isinstance(obj,str) and obj.startswith('@json:'):yield obj[6:].partition('#')[0]
